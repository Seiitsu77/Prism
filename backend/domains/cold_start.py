"""Opt-in, request-scoped exploration of unrated candidates. No user or model state."""

from collections import Counter
from dataclasses import dataclass
from hashlib import blake2b
from math import isfinite

from .media import Media
from .ranking import Hit, Score


@dataclass(frozen=True)
class ColdStart:
    """Supply score and rerank together to recommend_from on an unrated catalog.

    The salt identifies a stable request scenario, not a person. No quality estimate
    is inferred from labels, dates, vote counts or popularity.
    """

    salt: str = ""
    genre_weight: float = 1.0
    era_weight: float = 1.0
    prominent_keys: frozenset[str] = frozenset()
    prominent_interval: int = 5

    def __post_init__(self):
        if any(not isfinite(w) or w < 0 for w in (self.genre_weight, self.era_weight)):
            raise ValueError("expected nonnegative finite weights")
        if type(self.prominent_interval) is not int or self.prominent_interval < 1:
            raise ValueError("expected positive exposure interval")
        object.__setattr__(self, "prominent_keys", frozenset(self.prominent_keys))

    def score(self, item: Media) -> Score:
        # Stable across processes and input order. Only used to break diversity ties.
        key = (self.salt + "\0" + item.item_key).encode()
        digest = blake2b(key, digest_size=8, person=b"prism-cold-v1").digest()
        return Score((int.from_bytes(digest, "big") >> 11) / 2**53)

    def rerank(self, ordered: list[Hit]):
        # The caller consumes only the requested prefix. All eligible candidates
        # compete for every slot until selected or their franchise is represented.
        pool = []
        for hit in ordered:
            item = hit.item
            family = (item.domain, item.source, item.family_id) if item.family_id else None
            decade = item.release_year // 10 if item.release_year else None
            pool.append((hit, family, decade, item.item_key in self.prominent_keys))
        genres, eras = Counter(), Counter()
        families = set()
        exposed = 0
        for position in range(len(pool)):
            best = None
            best_key = None
            for index, entry in enumerate(pool):
                hit, family, era, prominent = entry
                if family in families:
                    continue
                labels = hit.item.genres
                bonus = 0.0
                if labels:
                    bonus += self.genre_weight * sum(1/(1+genres[g]) for g in labels) / len(labels)
                if era is not None:
                    bonus += self.era_weight / (1+eras[era])
                deferred = prominent and exposed > position // self.prominent_interval
                # Input is already sorted by the stable score and then item_key.
                priority = (not deferred, bonus)
                if best_key is None or priority > best_key:
                    best, best_key = index, priority
            if best is None:
                break
            chosen, family, era, prominent = pool.pop(best)
            if family is not None:
                families.add(family)
            genres.update(chosen.item.genres)
            if era is not None:
                eras[era] += 1
            exposed += int(prominent)
            # Monotone display order, not a calibrated rating or probability.
            yield Hit(chosen.item, Score(1/(position+1), chosen.score.evidence))
