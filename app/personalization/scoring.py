"""How taste and the quality prior make up a score. A ScoringStrategy for backend.domains.recommend_from.

    score = (1 - w) * prior + w * taste        w = influence * confidence
    taste = 0.4 * similarity + 0.3 * themes + 0.3 * genres

All parts are from 0 to 1. The numbers are engineering defaults that nobody has evaluated yet.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import NamedTuple

from backend.domains.media import Media
from backend.domains.ranking import Score, features, prior

from app.personalization.profile import SHARED, DomainTaste


@dataclass(frozen=True)
class Weights:
    influence: float = 0.7  # What taste counts at full confidence. The rest is always the quality prior.
    similarity: float = 0.4
    themes: float = 0.3
    genres: float = 0.3

    def __post_init__(self) -> None:
        parts = (self.similarity, self.themes, self.genres)
        if not 0 <= self.influence <= 1 or min(parts) < 0 or abs(sum(parts) - 1) > 1e-9:
            raise ValueError("influence must be from 0 to 1, and the other weights must add up to 1")


class Match(NamedTuple):
    """What the user's interests have to do with an item."""

    value: float = 0.0  # 0 means nothing at all.
    labels: tuple[str, ...] = ()  # Those that they have in common.
    by_meaning: bool = False  # Whether the vectors found it more similar than the labels did.


NOTHING = Match()


class _Closest:
    """The highest TagSimilarity to any of several sets of labels.

    One TagSimilarity for each of them would look at the same labels again and again. This looks up
    each label of the item once, which is several times faster for somebody who likes many items.
    """

    def __init__(self, interests: Iterable[Iterable[str]]) -> None:
        self._having: dict[str, list[int]] = {}  # Which of them have a label,
        self._sizes: list[int] = []  # and how many labels each has.
        for number, labels in enumerate(map(set, interests)):
            self._sizes.append(len(labels))
            for label in labels:
                self._having.setdefault(label, []).append(number)

    def __call__(self, labels: Collection[str], common: Iterable[str]) -> float:
        """`common` has to include all of the distinct `labels` that any of the sets has."""
        overlaps: dict[int, int] = {}
        for label in common:
            for number in self._having.get(label, ()):
                overlaps[number] = overlaps.get(number, 0) + 1
        return max((n / (len(labels) + self._sizes[number] - n) for number, n in overlaps.items()), default=0.0)


class TasteScore:
    """Similarity is that to the closest liked item, so that several interests stay apart.

    It is the overlap of the labels, exactly as in TagSimilarity, or the cosine in `near` if that is
    higher. Without vectors this is therefore the same as without semantic retrieval. Items of other
    domains are compared by their themes only, and count as SHARED.
    """

    def __init__(self, taste: DomainTaste, near: Mapping[str, float] | None = None,
                 weights: Weights = Weights()) -> None:
        self._influence = weights.influence * taste.confidence
        self._taste, self._near, self._weights = taste, near or {}, weights
        self._liked = {i.item_key for i in taste.own if i.item_key}
        self._own = _Closest((*i.themes, *i.genres, *i.tags) for i in taste.own)
        self._shared = _Closest(i.themes for i in taste.shared)
        self._known = frozenset().union(taste.themes, taste.genres, taste.tags)

    def __call__(self, item: Media) -> Score:
        match = self.match(item)
        return Score((1 - self._influence) * prior(item).value + self._influence * match.value, match.labels)

    def match(self, item: Media) -> Match:
        if item.item_key in self._liked:
            return NOTHING  # Liking an item is a reason to show others like it, not the item itself.
        near = self._near.get(item.item_key, 0.0)
        labels = features(item)
        common = self._known & labels
        if not common and near <= 0:
            return NOTHING
        weights, taste = self._weights, self._taste
        overlap = self._own(labels, common)
        if taste.shared:
            themes = common.intersection(item.themes)
            overlap = max(overlap, SHARED * self._shared(frozenset(item.themes), themes))
        value = (weights.similarity * max(overlap, near)
                 + weights.themes * max((taste.themes.get(label, 0.0) for label in common), default=0.0)
                 + weights.genres * max((taste.genres.get(label, 0.0) for label in common), default=0.0))
        return Match(value, tuple(sorted(common)), near > overlap)
