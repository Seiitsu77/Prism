"""Opt-in Anime V1 experiment. No default catalog, session state or learned parameters."""

from collections import Counter
from collections.abc import Iterable
from math import fsum, log

from . import recommend_from
from .cold_start import ColdStart
from .media import Media
from .ranking import Score, TagSimilarity, distinct_families, features

VERSION = "anime-idf-1"
STRATEGIES = ("jaccard", "idf")
# A conservative pilot policy, not a learned confidence estimate.
GENERIC_FRACTION = 0.90


def _unique(items: Iterable[Media]) -> tuple[dict[str, Media], set[str]]:
    """Collapse exact duplicates. Never choose a conflicting revision by input order."""
    by_key, conflicts = {}, set()
    for item in items:
        if item.domain != "anime":
            continue
        if by_key.setdefault(item.item_key, item) != item:
            conflicts.add(item.item_key)
    for key in conflicts:
        del by_key[key]
    return by_key, conflicts


class AnimeRanking:
    """Build once per request from an approved snapshot and current explicit likes."""

    def __init__(self, items: Iterable[Media], liked: Iterable[Media], *, seed: str = ""):
        self.items, self.conflicts = _unique(items)
        likes = tuple(item for item in liked if item.domain == "anime")
        self.liked_keys = frozenset(item.item_key for item in likes)
        unique, _ = _unique(likes)
        # If the current catalog has a newer description, use it even if now tagless.
        self.support = {}
        for key in sorted(unique):
            if key not in self.conflicts:
                labels = features(self.items.get(key, unique[key]))
                if labels:
                    self.support[key] = labels
        interests = frozenset().union(*self.support.values())
        self.baseline = TagSimilarity(interests)
        self.cold = ColdStart(salt=seed)

        # Counts are per title, before exclusions and query filters. Untagged titles
        # cannot establish whether a label is rare or ubiquitous.
        self.documents = 0
        self.df = Counter()
        for item in self.items.values():
            labels = features(item)
            if labels:
                self.documents += 1
                self.df.update(labels)
        self.weights = {
            t: 0.0 if n / self.documents >= GENERIC_FRACTION else log((1 + self.documents) / (1 + n))
            for t, n in self.df.items()
        }
        self.active = frozenset(t for t in interests if self.weights.get(t, 0) > 0)
        self.mass = self._weight(self.active)

    def _weight(self, labels: Iterable[str]) -> float:
        return fsum(self.weights[t] for t in sorted(labels))

    def score(self, item: Media) -> Score:
        """ScoringStrategy for a candidate from the same, unambiguous snapshot."""
        if self.items.get(item.item_key) != item:
            raise ValueError("candidate outside anime snapshot")
        labels = features(item)
        shared = self.active & labels
        if not shared:
            # No preference evidence. Keep deterministic exploration entirely below
            # the positive-match band, including when the whole request is cold.
            return Score(self.cold.score(item).value / 2)
        union = self.mass + self._weight(labels - self.active)
        return Score(0.5 + 0.5 * self._weight(shared) / union, tuple(sorted(shared)))

    def recommend(self, *, filters: dict, limit: int, excluded: list[str], strategy: str = "idf") -> list[dict]:
        if not isinstance(filters, dict) or filters.get("domain") != "anime":
            raise ValueError("expected anime filters")
        if strategy not in STRATEGIES:
            raise ValueError("unknown anime strategy")
        if not isinstance(excluded, list):
            raise ValueError("expected list of excluded keys")
        return recommend_from(
            catalog=self.items.values, filters=filters, limit=limit,
            excluded=excluded + sorted(self.liked_keys),
            score=self.baseline if strategy == "jaccard" else self.score,
            rerank=distinct_families,
        )
