"""Calls an engine and refuses any result that breaks contracts/README.md.

The engine belongs to another module, so its output is checked here before it can reach a snapshot.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from importlib import import_module
from typing import Any, NamedTuple, Protocol

from app.engine.fake import FakeEngine
from app.errors import EngineUnavailable, ServiceUnavailable
from app.schemas import ITEM_MODEL, LENGTH_FIELD, AnimeFilters, Item, MovieFilters
from app.session import ServingIdentity, Signals
from app.telemetry import note, timed

logger = logging.getLogger("prism.engine")


class RecommendFn(Protocol):
    """An engine that brings its own catalogue, as described in contracts/README.md."""

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str]) -> list[dict[str, Any]]: ...


class Ranking(NamedTuple):
    items: list[dict[str, Any]]
    catalog_revision: int
    variant: str = ""  # Added to the engine's version if something else than its default ranked the list.


class CatalogRecommendFn(Protocol):
    """An engine over a catalogue that changes, so every list says which revision it came from."""

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str]) -> Ranking: ...


class PersonalRecommendFn(Protocol):
    """The same, for what somebody likes. Without `signals.liked` it has to be the default ranking.

    `excluded` already contains the liked items of this domain. They only say what to look for.
    """

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str], signals: Signals) -> Ranking: ...


@dataclass(frozen=True)
class Ranked:
    items: tuple[Item, ...]
    identity: ServingIdentity


def load_engine(name: str) -> RecommendFn:
    """`fake` or `domains`. A missing real engine stops startup instead of falling back to fake data."""
    if name == "fake":
        return FakeEngine()
    if name == "domains":
        try:
            return import_module("backend.domains").recommend
        except (ImportError, AttributeError) as exc:
            raise RuntimeError("PRISM_ENGINE=domains requires backend.domains.recommend") from exc
    raise RuntimeError(f"Unknown PRISM_ENGINE: {name!r}")


def describe_engine(name: str) -> ServingIdentity:
    """The engine's own MODEL_VERSION, or None until it publishes one. Never a guess."""
    module = import_module({"fake": "app.engine.fake", "domains": "backend.domains"}[name])
    return ServingIdentity(name, getattr(module, "MODEL_VERSION", None))


class EngineAdapter:
    """Every failure ends here as an error. There is no second engine or catalogue to fall back to."""

    def __init__(self, recommend: RecommendFn | CatalogRecommendFn | PersonalRecommendFn,
                 identity: ServingIdentity = ServingIdentity("injected"), *, personal: bool = False) -> None:
        self._recommend = recommend
        self._identity = identity
        self._personal = personal  # Whether the engine is a PersonalRecommendFn. Others never learn of any taste.

    def recommend(self, filters: AnimeFilters | MovieFilters, limit: int, excluded: Sequence[str],
                  signals: Signals = Signals()) -> Ranked:
        note(domain=filters.domain, **vars(self._identity))
        identity = self._identity
        taste = {"signals": signals} if self._personal else {}
        try:
            with timed("engine_ms"):
                raw = self._recommend(filters=filters.to_wire(), limit=limit, excluded=list(excluded), **taste)
            if isinstance(raw, Ranking):
                identity = replace(identity, catalog_revision=raw.catalog_revision)
                if raw.variant:
                    identity = replace(identity, model_version=(identity.model_version or "") + raw.variant)
                raw = raw.items
            if not isinstance(raw, list):
                raise ValueError("expected a list")
            items = tuple(ITEM_MODEL[filters.domain].model_validate(r) for r in raw)
            _check(items, filters, limit, excluded)
        except ServiceUnavailable:
            raise  # An outage that was already logged.
        except Exception as exc:
            logger.exception("Recommendation engine failed for domain %s", filters.domain)
            raise EngineUnavailable() from exc
        note(returned=len(items), catalog_revision=identity.catalog_revision, model_version=identity.model_version)
        return Ranked(items, identity)


def _check(items: tuple[Item, ...], filters: AnimeFilters | MovieFilters, limit: int,
           excluded: Sequence[str]) -> None:
    keys = [i.item_key for i in items]
    if len(keys) > limit:
        raise ValueError("more items than the limit")
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate items")
    if set(keys) & set(excluded):
        raise ValueError("excluded item returned")
    if list(items) != sorted(items, key=lambda i: (-i.score, i.item_key)):
        raise ValueError("unstable order")
    cap = filters.length_limit
    if cap is not None:
        lengths = [getattr(i, LENGTH_FIELD[filters.domain]) for i in items]
        if any(length is None or length > cap for length in lengths):
            raise ValueError("length limit ignored")
