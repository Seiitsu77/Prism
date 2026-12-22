"""Calls an engine and refuses any result that breaks contracts/README.md.

The engine belongs to another module, so its output is checked here before it can reach a snapshot.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from importlib import import_module
from typing import Any, Protocol

from app.engine.fake import FakeEngine
from app.errors import EngineUnavailable
from app.schemas import ITEM_MODEL, LENGTH_FIELD, AnimeFilters, Item, MovieFilters
from app.session import EngineSource

logger = logging.getLogger("prism.engine")


class RecommendFn(Protocol):
    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str]) -> list[dict[str, Any]]: ...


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


def describe_engine(name: str) -> EngineSource:
    """The engine's own MODEL_VERSION, or None until it publishes one. Never a guess."""
    module = import_module({"fake": "app.engine.fake", "domains": "backend.domains"}[name])
    return EngineSource(name, getattr(module, "MODEL_VERSION", None))


class EngineAdapter:
    def __init__(self, recommend: RecommendFn) -> None:
        self._recommend = recommend

    def recommend(self, filters: AnimeFilters | MovieFilters, limit: int,
                  excluded: Sequence[str]) -> tuple[Item, ...]:
        try:
            raw = self._recommend(filters=filters.to_wire(), limit=limit, excluded=list(excluded))
            if not isinstance(raw, list):
                raise ValueError("expected a list")
            items = tuple(ITEM_MODEL[filters.domain].model_validate(r) for r in raw)
            _check(items, filters, limit, excluded)
        except Exception as exc:
            logger.exception("Recommendation engine failed for domain %s", filters.domain)
            raise EngineUnavailable() from exc
        return items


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
