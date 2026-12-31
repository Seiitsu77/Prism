"""Sessions in PostgreSQL. They survive restarts and can be shared by several processes.

`load` and `commit` are separate short transactions. Nothing stays open in between, where a model
may take seconds to answer. `commit` therefore repeats every check while holding the session row.

Reads are bound to the version they start from. History only grows, so a write that lands between
two queries of a load cannot mix two versions.
"""
from __future__ import annotations

import hashlib
from collections.abc import Collection
from dataclasses import asdict, fields
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, Select, and_, bindparam, delete, exists, func, insert, null, select, update

from app.db.connection import available, check_ready
from app.db.tables import (
    idempotency_records,
    interaction_events,
    recommendation_snapshots,
    search_hits,
    searches,
    sessions,
    snapshot_items,
)
from app.errors import IdempotencyConflict, StaleState
from app.schemas import ITEM_MODEL, parse_filters
from app.session import (
    ABOUT,
    Answer,
    Display,
    FeedbackEvent,
    Origin,
    Search,
    ServingIdentity,
    SessionState,
    Snapshot,
    item_to_wire,
)
from app.storage.base import Loaded, RequestKey, Write, new_token

# How precisely `last_seen_at` is kept, so that reading does not mean writing every time.
_TOUCH_EVERY = timedelta(minutes=5)
# A search stays this much longer than it can be used, so that none disappears under a like that has just been checked.
_SEARCH_KEPT = timedelta(hours=1)
_ITEM_COLUMNS = ("item_key", "title", "score", "evidence")
_IDENTITY_COLUMNS = tuple(f.name for f in fields(ServingIdentity))
_EVENT_COLUMNS = [interaction_events.c[name] for name in (
    "event_id", "action", "item_key", "title", "snapshot_id", "search_id", "target_event_id", "state_version",
    "created_at")]
_ORIGIN_COLUMNS = ("catalog_revision", "title_revision", "created_at")  # In the order of Origin.


class PostgreSQLSessionStore:
    def __init__(self, engine: Engine, *, ttl: timedelta = timedelta(days=30)) -> None:
        self._engine = engine
        self._ttl = ttl

    def create(self) -> str:
        with available(), self._engine.begin() as db:
            token, _ = _new_session(db, version=0)
            return token

    def load(self, token: str | None, key: RequestKey | None = None, snapshot_id: str | None = None,
             search_id: str | None = None) -> Loaded | None:
        if not token:
            return None
        with available():
            # All reads see the same moment. Otherwise a copy of this request that is stored in between
            # would be half visible, and look like a different use of its id.
            snapshot = self._engine.execution_options(isolation_level="REPEATABLE READ")
            with snapshot.begin() as db:
                idle = func.now() - sessions.c.last_seen_at
                row = db.execute(select(
                    sessions.c.id, sessions.c.state_version, sessions.c.offer, (idle > _TOUCH_EVERY).label("touch"),
                ).where(*self._owned_by(token))).one_or_none()
                if row is None:
                    return None
                loaded = Loaded(
                    _state(db, row.id, row.state_version, row.offer),
                    _original(db, row.id, key) if key else None,
                    _snapshot(db, row.id, recommendation_snapshots.c.snapshot_id == snapshot_id)
                    if snapshot_id else None,
                    _search(db, row.id, search_id) if search_id else None,
                )
            if row.touch:
                with self._engine.begin() as db:
                    db.execute(update(sessions).where(sessions.c.id == row.id).values(last_seen_at=func.now()))
            return loaded

    def commit(self, token: str | None, write: Write) -> tuple[str, Answer]:
        with available(), self._engine.begin() as db:
            if token is not None:
                row = db.execute(select(sessions.c.id, sessions.c.state_version)
                                 .where(*self._owned_by(token)).with_for_update()).one_or_none()
                if row is None:
                    raise StaleState()  # Expired since it was loaded.
                session_id = row.id
                if (original := _original(db, session_id, write.key)) is not None:
                    return token, original
                if row.state_version != write.base_version:
                    raise StaleState()
            if write.still:
                write.still(db)
            if token is None:
                token, session_id = _new_session(db, write.state.version, write.state.offer)
            else:
                db.execute(update(sessions).where(sessions.c.id == session_id)
                           .values(state_version=write.state.version, offer=_json(write.state.offer),
                                   last_seen_at=func.now()))
            if write.state.version != write.base_version:
                _insert_snapshot(db, session_id, write.state)
                if write.event:
                    db.execute(insert(interaction_events).values(
                        session_id=session_id, **{c.name: getattr(write.event, c.name) for c in _EVENT_COLUMNS}))
            db.execute(insert(idempotency_records).values(
                session_id=session_id, kind=write.key.kind, key=write.key.id, fingerprint=write.key.fingerprint,
                state_version=write.state.version, response=write.answer.body))
        return token, write.answer

    def told(self, token: str | None, request_ids: Collection[str]) -> dict[str, Any]:
        if not token:
            return {}
        record = idempotency_records.c
        asked = select(record.key, record.response["agent"][ABOUT]).join(sessions).where(
            *self._owned_by(token), record.kind == "request", record.key.in_(request_ids))
        with available(), self._engine.execution_options(postgresql_readonly=True).begin() as db:
            return {key: about for key, about in db.execute(asked)}

    def remember(self, token: str | None, search: Search, now: datetime) -> str:
        with available(), self._engine.begin() as db:
            session_id = db.scalar(select(sessions.c.id).where(*self._owned_by(token))) if token else None
            if session_id is None:
                token, session_id = _new_session(db, version=0)
            used = exists().where(interaction_events.c.session_id == session_id,
                                  interaction_events.c.search_id == searches.c.search_id)
            db.execute(delete(searches).where(
                searches.c.session_id == session_id, searches.c.expires_at < now - _SEARCH_KEPT, ~used))
            ids = {"session_id": session_id, "search_id": search.search_id}
            db.execute(insert(searches).values(
                **ids, **_display_columns(search.display), catalog_revision=search.catalog_revision,
                expires_at=search.expires_at, **({"created_at": search.at} if search.at else {})))
            db.execute(insert(search_hits), [ids | {"item_key": key, "title": title}
                                             for key, title in search.titles.items()])
        return token

    def history(self, token: str) -> list[FeedbackEvent]:
        with available(), self._engine.begin() as db:
            rows = db.execute(select(*_EVENT_COLUMNS).join(sessions).where(*self._owned_by(token))
                              .order_by(interaction_events.c.state_version))
            return [FeedbackEvent(**row._mapping) for row in rows]

    def check(self) -> None:
        check_ready(self._engine)

    def close(self) -> None:
        self._engine.dispose()

    def _owned_by(self, token: str) -> tuple[Any, ...]:
        return sessions.c.token_hash == _hash(token), sessions.c.last_seen_at > func.now() - self._ttl


def _hash(token: str) -> str:
    # The token is 256 random bits, so a plain hash cannot be guessed back.
    return hashlib.sha256(token.encode()).hexdigest()


def _json(offer: Any) -> Any:
    return null() if offer is None else dict(offer)  # Not the JSON value null, which is something.


def _new_session(db: Connection, version: int, offer: Any = None) -> tuple[str, UUID]:
    token = new_token()
    return token, db.execute(insert(sessions).values(token_hash=_hash(token), state_version=version, offer=_json(offer))
                             .returning(sessions.c.id)).scalar_one()


def _state(db: Connection, session_id: UUID, version: int, offer: Any) -> SessionState:
    if version == 0:
        return SessionState(offer=offer)
    current = _snapshot(db, session_id, recommendation_snapshots.c.state_version == version)
    return SessionState(version, current, active_feedback(db, session_id, version), offer)


def _search(db: Connection, session_id: UUID, search_id: str) -> Search | None:
    row = db.execute(select(searches).where(
        searches.c.session_id == session_id, searches.c.search_id == search_id)).one_or_none()
    if row is None:
        return None
    hits = db.execute(select(search_hits.c.item_key, search_hits.c.title).where(
        search_hits.c.session_id == session_id, search_hits.c.search_id == search_id))
    return Search(search_id, {hit.item_key: hit.title for hit in hits},
                  Display(row.display_locale, row.display_policy, row.title_revision), row.catalog_revision,
                  row.expires_at, row.created_at)


def _active() -> Select[Any]:
    session_id, version = bindparam("session_id"), bindparam("version")
    event, undo, shown, search = interaction_events.c, interaction_events.alias("undo").c, recommendation_snapshots.c, searches.c
    undone = exists().where(undo.session_id == session_id, undo.target_event_id == event.event_id,
                            undo.state_version <= version)
    # On its own first, or the database also looks up where the title of everything came from that was undone.
    active = select(*_EVENT_COLUMNS).where(
        event.session_id == session_id, event.state_version <= version, event.action != "undo", ~undone,
    ).cte("active").prefix_with("MATERIALIZED")
    # Each title is as it was in the list or the search in which somebody clicked it, so that is where it comes from.
    listed = and_(shown.session_id == session_id, shown.snapshot_id == active.c.snapshot_id)
    found = and_(search.session_id == session_id, search.search_id == active.c.search_id)
    return select(
        *(active.c[column.name] for column in _EVENT_COLUMNS),
        *(func.coalesce(shown[name], search[name]) for name in _ORIGIN_COLUMNS),
    ).select_from(active.outerjoin(recommendation_snapshots, listed).outerjoin(searches, found)).order_by(active.c.state_version)


_ACTIVE = _active()  # Nearly every request asks this, and putting it together takes longer than the answer.


def active_feedback(db: Connection, session_id: UUID, version: int) -> tuple[FeedbackEvent, ...]:
    """Feedback that was in effect at `version`. The history only grows, so this never changes."""
    rows = db.execute(_ACTIVE, {"session_id": session_id, "version": version})
    known = len(_EVENT_COLUMNS)
    names = [column.name for column in _EVENT_COLUMNS]
    return tuple(FeedbackEvent(**dict(zip(names, row)), origin=Origin(*row[known:])) for row in rows)


def _original(db: Connection, session_id: UUID, key: RequestKey) -> Answer | None:
    record, event, shown = idempotency_records.c, interaction_events.c, recommendation_snapshots.c
    listed = and_(shown.session_id == record.session_id, shown.state_version == record.state_version)
    row = db.execute(select(
        record.fingerprint, record.state_version, record.response, *(shown[name] for name in _ORIGIN_COLUMNS),
    ).select_from(idempotency_records.outerjoin(recommendation_snapshots, listed)).where(
        record.session_id == session_id, record.kind == key.kind, record.key == key.id)).one_or_none()
    if row is None:
        if key.kind == "event" and db.execute(select(event.event_id).where(
                event.session_id == session_id, event.event_id == key.id)).first():
            raise IdempotencyConflict()  # Taken by an event that a chat turn created.
        return None
    if row.fingerprint != key.fingerprint:
        raise IdempotencyConflict()
    return Answer(row.response, active_feedback(db, session_id, row.state_version), Origin(*row[3:]))


def _snapshot(db: Connection, session_id: UUID, which: Any) -> Snapshot | None:
    row = db.execute(select(recommendation_snapshots).where(
        recommendation_snapshots.c.session_id == session_id, which)).one_or_none()
    if row is None:
        return None
    filters = parse_filters(row.filters)
    items = db.execute(select(snapshot_items).where(
        snapshot_items.c.session_id == session_id, snapshot_items.c.snapshot_id == row.snapshot_id,
    ).order_by(snapshot_items.c.position))
    return Snapshot(
        row.snapshot_id, filters,
        tuple(ITEM_MODEL[filters.domain].model_validate(
            {name: getattr(item, name) for name in _ITEM_COLUMNS} | item.details) for item in items),
        row.item_limit, ServingIdentity(**{name: getattr(row, name) for name in _IDENTITY_COLUMNS}), row.ranked_at,
        tuple(row.avoided),
        Display(row.display_locale, row.display_policy, row.title_revision) if row.display_locale else None,
        row.created_at,
    )


def _display_columns(display: Display) -> dict[str, Any]:
    return {"display_locale": display.locale, "display_policy": display.policy, "title_revision": display.title_revision}


def _insert_snapshot(db: Connection, session_id: UUID, state: SessionState) -> None:
    snapshot = state.current
    ids = {"session_id": session_id, "snapshot_id": snapshot.snapshot_id}
    db.execute(insert(recommendation_snapshots).values(
        **ids, state_version=state.version, filters=snapshot.filters.to_wire(), item_limit=snapshot.limit,
        ranked_at=snapshot.ranked_at, avoided=list(snapshot.avoided), **asdict(snapshot.identity),
        **(_display_columns(snapshot.display) if snapshot.display else {})))
    rows = []
    for position, item in enumerate(snapshot.items, start=1):
        wire = item_to_wire(item)
        rows.append(ids | {"position": position} | {name: wire.pop(name) for name in _ITEM_COLUMNS}
                    | {"details": wire})
    if rows:
        db.execute(insert(snapshot_items), rows)
