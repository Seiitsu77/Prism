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
from app.errors import CatalogUnavailable, EngineUnavailable, ServiceUnavailable
from app.schemas import ITEM_MODEL, LENGTH_FIELD, AnimeFilters, Item, Locale, MovieFilters
from app.session import Display, ServingIdentity, Signals
from app.telemetry import note, timed

logger = logging.getLogger("prism.engine")

MAX_LIMIT = 50  # The most that contracts/README.md lets anybody ask an engine for.


class RecommendFn(Protocol):
    """An engine that brings its own catalogue, as described in contracts/README.md."""

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str]) -> list[dict[str, Any]]: ...


class Ranking(NamedTuple):
    items: list[dict[str, Any]]
    catalog_revision: int
    variant: str = ""  # Added to the engine's version if something else than its default ranked the list.
    display: Display | None = None  # If a language was asked for: how the titles were chosen.


class CatalogRecommendFn(Protocol):
    """An engine over a catalogue that changes, so every list says which revision it came from.

    `avoided` are labels that no item may have, and it is only passed if there are any. The same goes for `locale`,
    the language in which every item has to have a title.
    """

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str],
                 avoided: tuple[str, ...] = (), locale: Locale | None = None) -> Ranking: ...


class PersonalRecommendFn(Protocol):
    """The same, for what somebody likes.

    `excluded` already contains the liked items of this domain. They only say what to look for.
    """

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str], signals: Signals,
                 avoided: tuple[str, ...] = (), locale: Locale | None = None) -> Ranking: ...


@dataclass(frozen=True)
class Ranked:
    items: tuple[Item, ...]
    identity: ServingIdentity
    display: Display | None = None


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
                 identity: ServingIdentity = ServingIdentity("injected"), *, personal: bool = False,
                 over_catalog: bool = False) -> None:
        self._recommend = recommend
        self._identity = identity
        self._personal = personal  # Whether the engine is a PersonalRecommendFn. Others never learn of any taste.
        self._over_catalog = over_catalog  # Whether it knows `avoided` and `locale`. The contract does not.

    def recommend(self, filters: AnimeFilters | MovieFilters, limit: int, excluded: Sequence[str],
                  signals: Signals = Signals(), avoided: tuple[str, ...] = (), locale: Locale | None = None) -> Ranked:
        """An engine with its own catalogue has no names in other languages. Then the answer says nothing about any."""
        note(domain=filters.domain, **vars(self._identity))
        identity, display = self._identity, None
        extra: dict[str, Any] = {"signals": signals} if self._personal else {}
        if locale and self._over_catalog:
            extra["locale"] = locale
        try:
            with timed("engine_ms"):
                if avoided and self._over_catalog:
                    extra["avoided"] = avoided
                elif avoided:
                    excluded = [*excluded, *self._with_any_of(avoided, filters, excluded)]
                raw = self._recommend(filters=filters.to_wire(), limit=limit, excluded=list(excluded), **extra)
            if isinstance(raw, Ranking):
                identity, display = replace(identity, catalog_revision=raw.catalog_revision), raw.display
                if raw.variant:
                    identity = replace(identity, model_version=(identity.model_version or "") + raw.variant)
                raw = raw.items
            if not isinstance(raw, list):
                raise ValueError("expected a list")
            items = tuple(ITEM_MODEL[filters.domain].model_validate(r) for r in raw)
            _check(items, filters, limit, excluded)
        except ServiceUnavailable:
            raise CatalogUnavailable() from None  # An outage that was already logged.
        except Exception as exc:
            logger.exception("Recommendation engine failed for domain %s", filters.domain)
            raise EngineUnavailable() from exc
        note(returned=len(items), catalog_revision=identity.catalog_revision, model_version=identity.model_version)
        if display:
            note(locale=display.locale, display_policy=display.policy, title_revision=display.title_revision)
        return Ranked(items, identity, display)

    def _with_any_of(self, themes: tuple[str, ...], filters: AnimeFilters | MovieFilters,
                     excluded: Sequence[str]) -> list[str]:
        """What an engine with its own catalogue would recommend for these themes, by asking it for all of it.

        Items whose genres it does not know are not among them. The approved catalogue leaves those out too.
        """
        found: list[str] = []
        while True:
            page = self._recommend(filters={**filters.to_wire(), "themes": list(themes)}, limit=MAX_LIMIT,
                                   excluded=[*excluded, *found])
            new = {item["item_key"] for item in page} - {*excluded, *found}
            found += sorted(new)
            if len(page) < MAX_LIMIT or not new:
                return found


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
