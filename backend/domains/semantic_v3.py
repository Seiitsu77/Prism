"""Opt-in synthetic movie experiment. No model, storage, or application registration."""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import fsum, hypot, isfinite
from types import MappingProxyType
from typing import Protocol

from . import recommend_from
from .cold_start import ColdStart
from .media import Media, clean, required, split_key
from .ranking import Hit, Score, distinct_families, features
from .structured import MMR_VERSION, VERSION, Explanation, StructuredTaste, mmr, redundancy


@dataclass(frozen=True)
class Neighbour:
    item_key: str
    reference_key: str
    cosine: float


class Retrieval(Protocol):
    """A single immutable space. Return pairs before pooling, after hard filters."""

    snapshot: str
    version: str
    kind: str

    def recall(self, references: Sequence[str], eligible: frozenset[str]) -> Iterable[Neighbour]: ...


@dataclass(frozen=True)
class ExactVectors:
    """Exact baseline over precomputed synthetic features or item interaction columns."""

    snapshot: str
    version: str
    kind: str
    vectors: Mapping[str, Sequence[float]]

    def __post_init__(self):
        if not self.snapshot.startswith("synthetic-") or self.kind not in ("semantic", "cf"):
            raise ValueError("unsupported space")
        required(self.version)
        unit = {}
        dimension = None
        for key, values in self.vectors.items():
            if split_key(key)[:2] != ("movie", "synthetic"):
                raise ValueError("expected synthetic movie vectors")
            row = tuple(values)
            if dimension is None:
                dimension = len(row)
            if len(row) != dimension or any(type(x) not in (float, int) or not isfinite(x) for x in row):
                raise ValueError("invalid vector")
            length = hypot(*row)
            if not length or not isfinite(length):
                raise ValueError("invalid norm")
            unit[key] = tuple(x / length for x in row)
        object.__setattr__(self, "vectors", MappingProxyType(unit))

    def recall(self, references, eligible):
        for key in sorted(eligible.intersection(self.vectors)):
            vector = self.vectors[key]
            for ref in references:
                if ref in self.vectors:
                    value = fsum(x * y for x, y in zip(vector, self.vectors[ref]))
                    yield Neighbour(key, ref, max(-1.0, min(value, 1.0)))


@dataclass(frozen=True)
class Decision:
    """Keep replay inputs internal. Only project permission-checked evidence for display."""

    item: Media
    structured: Explanation | None
    neighbour: Neighbour | None
    share: float
    relevance: float
    penalty: float


@dataclass(frozen=True)
class Slate:
    rows: list[dict]
    decisions: tuple[Decision, ...]
    likes: Mapping[str, Media]
    filters: Mapping
    avoided: tuple[str, ...]
    strategy: str
    space: str | None
    requested_share: float
    selection: str


def _unique(items, snapshot):
    known = {}
    for item in items:
        if (item.domain != "movie" or item.source != "synthetic"
                or item.provenance.snapshot != snapshot):
            raise ValueError("expected one synthetic movie snapshot")
        if known.setdefault(item.item_key, item) != item:
            raise ValueError("conflicting item")
    return known


def _closest(channel, references, eligible):
    winners = {}
    for pair in channel.recall(tuple(sorted(references)), eligible):
        if (pair.item_key not in eligible or pair.reference_key not in references
                or type(pair.cosine) not in (int, float) or not -1 <= pair.cosine <= 1):
            raise ValueError("invalid retrieval result")
        old = winners.get(pair.item_key)
        if pair.cosine > 0 and (old is None or (-pair.cosine, pair.reference_key)
                                < (-old.cosine, old.reference_key)):
            winners[pair.item_key] = pair
    return winners


def experiment(
    *, catalog: Iterable[Media], snapshot: str, liked: Iterable[Media], filters: dict,
    excluded: list[str], avoided: Iterable[str] = (), limit: int = 10,
    channel: Retrieval | None = None, share: float, diversify: bool = False,
) -> Slate:
    """share=0 freezes structured, 1 isolates retrieval. Intermediate shares require an experiment."""
    if (not snapshot.startswith("synthetic-") or not isinstance(filters, dict) or filters.get("domain") != "movie"
            or type(share) not in (int, float) or not 0 <= share <= 1
            or (channel is None) != (share == 0) or isinstance(avoided, str)
            or not isinstance(excluded, list) or type(diversify) is not bool):
        raise ValueError("invalid experiment")
    if channel is not None:
        required(channel.version)
        if channel.snapshot != snapshot or channel.kind not in ("semantic", "cf"):
            raise ValueError("inconsistent retrieval space")
    likes = _unique(liked, snapshot)
    items = _unique(catalog, snapshot)
    if any(key in items and items[key] != item for key, item in likes.items()):
        raise ValueError("conflicting reference")
    blocked = frozenset(map(clean, avoided))
    taste = StructuredTaste(likes.values())
    chosen = []
    selection = "empty"

    def candidates():
        for item in items.values():
            labels = features(item)
            if not blocked or (labels and blocked.isdisjoint(labels)):
                yield item

    def select(eligible: list[Hit]):
        nonlocal selection
        if not eligible:
            return
        keys = frozenset(hit.item.item_key for hit in eligible)
        near = _closest(channel, likes, keys) if channel is not None and likes else {}
        # A wholly absent channel must not change the scoring scale of structured.
        weight = share if near or share == 1 else 0.0
        ranked = []
        details = {}
        for hit in eligible:
            item = hit.item
            key = item.item_key
            part = taste.explain(item) if weight < 1 else None
            pair = near.get(key)
            score = (1 - weight) * (part.relevance if part else 0.0) + weight * (pair.cosine if pair else 0.0)
            details[key] = (part, pair, score)
            ranked.append(Hit(item, Score(score, hit.score.evidence or (part.evidence if part else ()))))
        ranked.sort(key=lambda h: (-h.score.value, h.item.item_key))
        peak = ranked[0].score.value
        if not peak:
            selection = "cold-start-1"
            cold = ColdStart(salt=json.dumps(filters, sort_keys=True))
            salted = [Hit(h.item, Score(cold.score(h.item).value, h.score.evidence)) for h in ranked]
            ordered = cold.rerank(sorted(salted, key=lambda h: (-h.score.value, h.item.item_key)))
        else:
            if weight == 1:
                ranked = [h for h in ranked if h.score.value > 0]
            selection = MMR_VERSION if diversify else "families"
            ordered = mmr(ranked) if diversify else distinct_families(ranked)
        for hit in ordered:
            part, pair, value = details[hit.item.item_key]
            cost = 0.0
            if selection == MMR_VERSION:
                cost = peak / 3 * max((redundancy(hit.item, d.item) for d in chosen), default=0.0)
            chosen.append(Decision(hit.item, part, pair, weight, value, cost))
            yield hit

    rows = recommend_from(catalog=candidates, filters=filters, limit=limit,
                          excluded=[*excluded, *likes], score=lambda _: Score(0.0), rerank=select)
    strategy = VERSION if channel is None else channel.kind if share == 1 else VERSION + "+" + channel.kind
    frozen_filters = MappingProxyType({**filters, "themes": tuple(filters["themes"])})
    return Slate(rows, tuple(chosen), MappingProxyType(likes), frozen_filters,
                 tuple(sorted(blocked)), strategy, channel.version if channel is not None else None, share, selection)
