"""Computes past lists again, each with the strategy that made it, and says whether they come out the same.

A list names its settings (`config_revision`), what ranked it (`model_version`) and the revision of the
catalogue. With the feedback of that moment, this is all that a strategy is given, so changing the
setting must not change what is found out about lists from before.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from backend.domains import MODEL_VERSION
from sqlalchemy import Engine, text

from app.catalog.display import POLICY
from app.catalog.permissions import NEEDS, Permissions
from app.catalog.serving import PostgresCatalog
from app.engine.catalog import CatalogEngine
from app.personalization.engine import PersonalizedEngine
from app.personalization.strategies import STRATEGIES, Strategy
from app.session import Exclusions, Signals
from app.storage.postgres import active_feedback

_LISTS = text("""
    SELECT r.*, ARRAY(SELECT jsonb_build_object('item_key', item_key, 'title', title, 'score', score,
                                                'evidence', evidence) || details
                        FROM snapshot_items i WHERE (i.session_id, i.snapshot_id) = (r.session_id, r.snapshot_id)
                       ORDER BY position) AS items
      FROM recommendation_snapshots r
     WHERE catalog_revision IS NOT NULL AND (CAST(:since AS timestamptz) IS NULL OR created_at >= :since)
     ORDER BY session_id, state_version""")
# From which revision on each source had something in the catalogue, and until when.
_SOURCES = text("""
    SELECT split_part(item_key, ':', 2) AS source, domain, min(from_revision) AS first,
           CASE WHEN bool_and(to_revision IS NOT NULL) THEN max(to_revision) END AS last
      FROM catalog_entries GROUP BY 1, 2""")


@dataclass(frozen=True)
class Replayed:
    strategy: str  # The setting at that time. `off` without personalisation.
    # `same`, `different`, or why it was not tried: `vectors` are replaced when they are computed again, of
    # `another_version` the code is gone, with `names_removed` the names of a source are, or may not be shown, and with
    # `not_permitted` a source of the works themselves may not be used now.
    outcome: str


def strategy_of(config_revision: str | None) -> str:
    found = re.search(r"(?:^|;)personalization=([^;]+)", config_revision or "")
    return found[1] if found else "off"


def replay(engine: Engine, strategies: Mapping[str, Callable[[], Strategy]] = STRATEGIES,
           since: datetime | None = None) -> Iterator[Replayed]:
    """Every list of the approved catalogue in the database, or those stored after a moment. Only reads."""
    catalog = PostgresCatalog(engine)
    made: dict[str, Any] = {name: PersonalizedEngine(catalog, strategy=build()) for name, build in strategies.items()}
    versions = {name: {MODEL_VERSION, *(f"{MODEL_VERSION}+{v}" for v in build().versions.values())}
                for name, build in strategies.items()}
    made["off"], versions["off"] = CatalogEngine(catalog), {MODEL_VERSION}
    with engine.begin() as db:
        rows = db.execute(_LISTS, {"since": since}).all()
        removed = db.scalar(text("SELECT max(revision) FROM title_revisions WHERE action = 'remove'")) or 0
        permissions = Permissions(db, hold=False)
        hidden = any(permissions.problem(source, *NEEDS["titles"])
                     for source in db.scalars(text("SELECT DISTINCT source FROM localized_titles")))
        barred = [row for row in db.execute(_SOURCES) if permissions.problem(row.source, *NEEDS["served"])]

    def missing(row: Any, name: str) -> bool:
        """Whether the catalogue then had works that may not be used now. Likes count from all domains."""
        return any(one.first <= row.catalog_revision and (one.last is None or row.catalog_revision < one.last)
                   and (name != "off" or one.domain == row.filters["domain"]) for one in barred)

    for row in rows:
        config, name = row.config_revision or "", strategy_of(row.config_revision)
        if "embedding=" in config:
            yield Replayed(name, "vectors")
        elif row.model_version not in versions.get(name, ()) or row.display_policy not in (None, POLICY):
            yield Replayed(name, "another_version")
        elif missing(row, name):
            yield Replayed(name, "not_permitted")
        elif row.title_revision is not None and (hidden or row.title_revision < removed):
            yield Replayed(name, "names_removed")
        else:
            yield Replayed(name, "same" if _again(engine, made[name], row, config) else "different")


def _again(engine: Engine, ranks: Any, row: Any, config: str) -> bool:
    with engine.begin() as db:
        active = active_feedback(db, row.session_id, row.state_version)
    hours = re.search(r"skip_ttl_seconds=(\d+)", config)
    rules = Exclusions(timedelta(seconds=int(hours[1])) if hours else Exclusions.skip_ttl, liked="liked=hidden" in config)
    domain = row.filters["domain"]
    extra = {} if isinstance(ranks, CatalogEngine) else {"signals": Signals.of(active)}
    found = ranks(filters=row.filters, limit=row.item_limit, excluded=rules.keys(domain, active, row.ranked_at),
                  avoided=tuple(row.avoided) if domain == "movie" else (), revision=row.catalog_revision,
                  locale=row.display_locale, title_revision=row.title_revision, **extra)
    return found.items == row.items and MODEL_VERSION + found.variant == row.model_version


def summary(replayed: Iterator[Replayed]) -> dict[str, dict[str, int]]:
    """How often each outcome came up, for every strategy."""
    counts: dict[str, Counter[str]] = {}
    for one in replayed:
        counts.setdefault(one.strategy, Counter())[one.outcome] += 1
    return {name: dict(sorted(counts[name].items())) for name in sorted(counts)}
