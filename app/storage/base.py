"""The storage interface. Both stores must behave the same: tests run against either."""
from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from app.session import Answer, FeedbackEvent, Search, SessionState, Snapshot


@dataclass(frozen=True)
class RequestKey:
    """Identifies a request within its session. The same key must always carry the same content."""

    kind: Literal["request", "event"]
    id: str
    fingerprint: str

    @classmethod
    def of(cls, kind: Literal["request", "event"], id: str, request: BaseModel) -> RequestKey:
        body = request.model_dump(mode="json")
        if body.get("locale", "") is None:
            del body["locale"]  # A request without it is the same as before there was such a field.
        # Hashed, so that stores never keep what the user typed.
        content = json.dumps([type(request).__name__, body], sort_keys=True)
        return cls(kind, id, hashlib.sha256(content.encode()).hexdigest())


@dataclass(frozen=True)
class Loaded:
    """Everything one request needs, read at a single point in time."""

    state: SessionState
    original: Answer | None = None  # The first answer, if this request was handled before.
    seen: Snapshot | None = None  # The snapshot asked for, if this session has it.
    search: Search | None = None  # The same for a search. It may have expired.


@dataclass(frozen=True)
class Write:
    """The outcome of one request. An unchanged version means that only the answer is recorded."""

    key: RequestKey
    base_version: int
    state: SessionState
    event: FeedbackEvent | None
    answer: Answer
    # Looks once more whether this may be written and answered, and raises if not. Called after all other checks, also
    # for a new session. A store in the database of the catalogue passes its connection, so that the look is part of the
    # same transaction. Then nothing at all has been written if it raises.
    still: Callable[[Any | None], None] | None = None


class SessionStore(Protocol):
    """Sessions belong to whoever holds the token. Nothing is locked between `load` and `commit`."""

    def create(self) -> str:
        """Start an empty session and return its token."""

    def load(self, token: str | None, key: RequestKey | None = None, snapshot_id: str | None = None,
             search_id: str | None = None) -> Loaded | None:
        """None if the token is missing, unknown or expired.

        Raises IdempotencyConflict if `key` was used for something else.
        """

    def commit(self, token: str | None, write: Write) -> tuple[str, Answer]:
        """Store all of `write` or nothing, and return the token and the answer to send.

        Without a token this starts a session. If another copy of the request got there first, its
        answer is returned instead. Raises StaleState if the session has moved on since `load`, and
        IdempotencyConflict as `load` does.
        """

    def told(self, token: str | None, request_ids: Collection[str]) -> dict[str, Any]:
        """What the answers to these requests go by, by request id and as Answer.about has it: None without a note, which
        a list never has.

        Only what this session has asked for. Anything else is left out, whatever the reason. Only reads: it does not
        even count as a use of the session.
        """

    def remember(self, token: str | None, search: Search, now: datetime) -> str:
        """Store what a search found and return the token. An unknown one is replaced by that of a new session.

        The session itself does not change. Its searches that ended before `now` may be forgotten, except for
        those that a like refers to.
        """

    def history(self, token: str) -> list[FeedbackEvent]:
        """Every event in order, including undone ones and the undos themselves."""

    def check(self) -> None:
        """Raises if the store cannot serve requests."""

    def close(self) -> None: ...


def new_token() -> str:
    return secrets.token_urlsafe(32)
