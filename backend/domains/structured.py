"""Opt-in structured movie scoring. No session state, storage or model dependencies."""

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from heapq import heappop, heappush
from typing import NamedTuple

from . import recommend_from
from .catalog import CatalogProvider
from .cold_start import ColdStart
from .media import Media, clean
from .ranking import Hit, Score, distinct_families, features, match_themes, scan

VERSION = "structured-movie-2"
MMR_VERSION = "mmr-1"
EVIDENCE_VERSION = "structured-evidence-2"
NEAR_YEARS, NEAR_MINUTES = 3, 10


class Contributions(NamedTuple):
    """Additive raw relevance components for the winning interest, before reranking."""

    genres: float
    repetition: float
    creators: float
    studios: float
    year: float
    minutes: float
    family: float


class Explanation(NamedTuple):
    relevance: float
    parts: Contributions
    evidence: tuple[str, ...]
    reference_key: str | None = None

    @property
    def positive(self) -> dict[str, float]:
        return {key: value for key, value in self.parts._asdict().items() if value > 0}

    @property
    def has_substantive_match(self) -> bool:
        """Year and duration alone cannot justify a preference explanation."""
        p = self.parts
        return p.genres + p.repetition > 0 or p.creators > 0 or p.studios > 0 or p.family > 0


class Preference(NamedTuple):
    """Internal facts to permission-check before rendering. Never infer a creator's role."""

    reference_key: str
    genres: tuple[str, ...]
    creators: tuple[str, ...]
    studios: tuple[str, ...]
    same_family: bool
    year_gap: int | None
    minute_gap: int | None


class Exploration(NamedTuple):
    """Available inputs to genre/era exploration. No claim about a particular rank."""

    genres: tuple[str, ...]
    decade: int | None


class ShownEvidence(NamedTuple):
    themes: tuple[str, ...]
    max_minutes: int | None
    preference: Preference | None
    exploration: Exploration | None
    mmr_applied: bool


_EMPTY = Explanation(0.0, Contributions(*(0.0,) * 7), ())


def _near(a: int, b: int, scale: int) -> float:
    return scale / (scale + abs(a - b))


def _family(item: Media):
    return (item.domain, item.source, item.family_id) if item.family_id else None


@dataclass(frozen=True)
class _Interest:
    key: str
    genres: frozenset[str]
    creators: frozenset[str]
    studios: frozenset[str]
    year: int | None
    minutes: int | None
    family: tuple[str, str, str] | None

    @classmethod
    def of(cls, item: Media):
        return cls(item.item_key, frozenset(item.genres), frozenset(item.creators), frozenset(item.studios),
                   item.release_year, item.minutes, _family(item))


class StructuredTaste:
    """Pass only distinct active likes resolved from the approved movie snapshot."""

    def __init__(self, liked: Iterable[Media]):
        known = {m.item_key: m for m in liked if m.domain == "movie"}
        self.liked_keys = frozenset(known)
        interests = (_Interest.of(known[k]) for k in sorted(known))
        self.interests = tuple(i for i in interests if i.genres or i.creators or i.studios
                               or i.year or i.minutes or i.family)
        counts = Counter(g for i in self.interests for g in i.genres)
        self._strength = {g: 1 - 0.5 ** n for g, n in counts.items()}
        self.confidence = len(self.interests) / (len(self.interests) + 2)

    def _best(self, item: Media):
        if item.domain != "movie":
            return 0.0, None
        family = _family(item)
        best = 0.0
        winner = None
        for i in self.interests:
            # Only mutually observed fields participate. Shrink the available-weight
            # average towards zero evidence so a single field cannot carry full weight.
            mass = genre = repeat = director = studio = year = duration = series = 0.0
            shared = ()
            if item.genres and i.genres:
                mass += 0.46
                shared = i.genres.intersection(item.genres)
                if shared:
                    genre = 0.30 * (2 * len(shared) / (len(i.genres) + len(item.genres)))
                    repeat = 0.16 * max(map(self._strength.__getitem__, shared))
            if item.creators and i.creators:
                mass += 0.18
                if not i.creators.isdisjoint(item.creators):
                    director = 0.18
            if item.studios and i.studios:
                mass += 0.06
                if not i.studios.isdisjoint(item.studios):
                    studio = 0.06
            if item.release_year and i.year:
                mass += 0.13
                year = 0.13 * _near(item.release_year, i.year, 10)
            if item.minutes and i.minutes:
                mass += 0.09
                duration = 0.09 * _near(item.minutes, i.minutes, 20)
            if family and i.family and family[:2] == i.family[:2]:
                mass += 0.08
                if family == i.family:
                    series = 0.08
            scale = 2 * self.confidence / (1 + mass)
            value = (genre + repeat + director + studio + year + duration + series) * scale
            if value > best:
                best = value
                winner = (i.key, shared, scale, (genre, repeat, director, studio, year, duration, series))
        return best, winner

    def explain(self, item: Media) -> Explanation:
        best, winner = self._best(item)
        if winner is None:
            return _EMPTY
        key, labels, scale, parts = winner
        return Explanation(best, Contributions(*(v * scale for v in parts)), tuple(sorted(labels)), key)

    def score(self, item: Media) -> Score:
        best, winner = self._best(item)
        return Score(best, tuple(sorted(winner[1])) if winner else ())

    def explain_shown(
        self, shown: Iterable[Media], *, filters: dict, version: str,
        allowed_reference_keys: Iterable[str] | None = None,
    ) -> dict[str, ShownEvidence]:
        """Use the original ranking's likes. Optionally restrict references after picking the winner.

        Omitting the restriction assumes the caller has revalidated every reference.
        An empty collection withholds every preference, even when the raw score is positive.
        """
        cold = version == "cold-start-1"
        diverse = version == f"{VERSION}+{MMR_VERSION}"
        if filters.get("domain") != "movie" or not (cold or diverse or version == VERSION):
            raise ValueError("unsupported movie evidence context")
        if isinstance(allowed_reference_keys, str):
            raise ValueError("expected a collection of reference keys")
        allowed = self.liked_keys if allowed_reference_keys is None else frozenset(allowed_reference_keys)
        interests = {i.key: i for i in self.interests}
        cap = filters.get("max_minutes")
        themes = filters["themes"]
        result = {}
        for item in shown:
            matched = match_themes(item, themes)
            if (item.domain != "movie" or item.item_key in result or item.item_key in self.liked_keys
                    or (themes and not matched) or (cap is not None and (not item.minutes or item.minutes > cap))):
                raise ValueError("inconsistent movie evidence input")
            detail = _EMPTY if cold else self.explain(item)
            preference = None
            if detail.reference_key in allowed and detail.has_substantive_match:
                ref = interests[detail.reference_key]
                parts = detail.parts
                year = abs(item.release_year - ref.year) if parts.year else None
                minutes = abs(item.minutes - ref.minutes) if parts.minutes else None
                preference = Preference(
                    ref.key, detail.evidence, tuple(sorted(ref.creators.intersection(item.creators))),
                    tuple(sorted(ref.studios.intersection(item.studios))), parts.family > 0,
                    year if year is not None and year <= NEAR_YEARS else None,
                    minutes if minutes is not None and minutes <= NEAR_MINUTES else None,
                )
            exploration = None
            if cold:
                decade = item.release_year // 10 * 10 if item.release_year else None
                exploration = Exploration(item.genres, decade)
            result[item.item_key] = ShownEvidence(matched, cap, preference, exploration, diverse)
        return result


def redundancy(left: Media, right: Media) -> float:
    """Missing fields supply no evidence of redundancy."""
    shared = len(set(left.genres).intersection(right.genres))
    value = 0.0
    if shared:
        value += 0.60 * shared / (len(left.genres) + len(right.genres) - shared)
    if left.release_year and right.release_year and left.release_year // 10 == right.release_year // 10:
        value += 0.20
    if left.creators and not set(left.creators).isdisjoint(right.creators):
        value += 0.15
    if left.studios and not set(left.studios).isdisjoint(right.studios):
        value += 0.05
    return value


def mmr(ordered: list[Hit]) -> Iterator[Hit]:
    """Exact greedy MMR. Equal utilities prefer higher relevance then smaller key."""
    if not ordered:
        return
    penalty = ordered[0].score.value / 3
    # Raw order already satisfies the heap invariant. Adding a selected item
    # can only lower a candidate's utility, so stale entries are upper bounds.
    heap = [(-hit.score.value, index, 0) for index, hit in enumerate(ordered)]
    chosen: list[Media] = []
    families = set()
    while heap:
        bound, index, checked = heappop(heap)
        hit = ordered[index]
        family = _family(hit.item)
        if family in families:
            continue
        for step in range(checked, len(chosen)):
            cost = penalty * redundancy(hit.item, chosen[step])
            bound = max(bound, cost - hit.score.value)
        if heap and (bound, index) > heap[0][:2]:
            heappush(heap, (bound, index, len(chosen)))
            continue
        chosen.append(hit.item)
        if family:
            families.add(family)
        # Keep relevance available via explain(). The wire score orders the slate.
        yield Hit(hit.item, Score(1 / len(chosen), hit.score.evidence))


def recommend_movies(
    *, catalog: CatalogProvider, filters: dict, limit: int, excluded: list[str],
    liked: Iterable[Media], avoided: Iterable[str] = (), seed: str = "", diversify: bool = False,
) -> list[dict]:
    """Request-local entry point. Callers still exclude unavailable likes, watches and skips."""
    if filters.get("domain") != "movie":
        raise ValueError("structured ranking requires movie filters")
    taste = StructuredTaste(liked)
    blocked = frozenset(map(clean, avoided))
    cold = ColdStart(salt=seed)

    def retrieve(provider, domain):
        for item in scan(provider, domain):
            if blocked:
                labels = features(item)
                if not labels or not blocked.isdisjoint(labels):
                    continue
            yield item

    def select(ordered):
        if ordered and ordered[0].score.value == 0:
            # No comparable signals after hard filters. Keep filter evidence.
            salted = [Hit(h.item, Score(cold.score(h.item).value, h.score.evidence)) for h in ordered]
            salted.sort(key=lambda h: (-h.score.value, h.item.item_key))
            return cold.rerank(salted)
        return mmr(ordered) if diversify else distinct_families(ordered)

    return recommend_from(
        catalog=catalog, filters=filters, limit=limit,
        excluded=[*excluded, *taste.liked_keys], retrieve=retrieve,
        score=taste.score if taste.interests else cold.score,
        rerank=select if taste.interests else cold.rerank,
    )
