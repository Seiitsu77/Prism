"""Candidate generation, hard constraints, scoring and selection are independent."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from math import isfinite
from typing import NamedTuple, Protocol

from .catalog import CatalogProvider
from .media import Media, clean

LENGTH_FIELDS = {"anime": "episodes", "movie": "minutes"}


class CandidateRetriever(Protocol):
    def __call__(self, catalog: CatalogProvider, domain: str) -> Iterable[Media]: ...


def scan(catalog: CatalogProvider, domain: str) -> Iterable[Media]:
    return (item for item in catalog() if item.domain == domain)


class Score(NamedTuple):
    value: float
    evidence: tuple[str, ...] = ()


class ScoringStrategy(Protocol):
    def __call__(self, item: Media) -> Score: ...


def prior(item: Media) -> Score:
    return Score(item.quality_prior if item.quality_prior is not None else 0.0)


def features(item: Media) -> frozenset[str]:
    return frozenset(item.themes + item.genres + item.tags)


def match_themes(item: Media, requested: Iterable[str]) -> tuple[str, ...]:
    """Return exact catalog labels using the same NFC and whitespace rules as Media."""
    if not requested:
        return ()
    matches = features(item).intersection(clean(label) for label in requested)
    return tuple(sorted(matches))


@dataclass(frozen=True)
class TagSimilarity:
    """Jaccard similarity against query or visible liked-item labels."""

    interests: frozenset[str]
    extract: Callable[[Media], frozenset[str]] = features

    def __call__(self, item: Media) -> Score:
        tags = self.extract(item)
        shared = tags & self.interests
        union = tags | self.interests
        return Score(len(shared) / len(union) if union else 0.0, tuple(sorted(shared)))


class Hit(NamedTuple):
    item: Media
    score: Score


class RerankingStrategy(Protocol):
    def __call__(self, ordered: list[Hit]) -> Iterable[Hit]: ...


def distinct_families(ordered: list[Hit]) -> Iterable[Hit]:
    seen = set()
    for hit in ordered:
        item = hit.item
        if item.family_id:
            family = (item.domain, item.source, item.family_id)
            if family in seen:
                continue
            seen.add(family)
        yield hit


def rank(
    candidates: Iterable[Media],
    *,
    domain: str,
    themes: set[str],
    maximum: int | None,
    excluded: set[str],
    limit: int,
    score: ScoringStrategy = prior,
    rerank: RerankingStrategy | None = None,
) -> list[dict]:
    """Constraints are checked even if a retriever returns unrelated candidates."""
    best: dict[str, Hit] = {}
    length_field = LENGTH_FIELDS[domain]
    for item in candidates:
        key = item.item_key
        if item.domain != domain or key in excluded:
            continue
        length = getattr(item, length_field)
        if maximum is not None and (not length or length > maximum):
            continue
        matched = match_themes(item, themes)
        if themes and not matched:
            continue
        result = score(item)
        if not isfinite(result.value):
            raise ValueError("non-finite recommendation score")
        if key in best and best[key].score.value >= result.value:
            continue
        evidence = matched or match_themes(item, result.evidence)
        best[key] = Hit(item, Score(result.value, evidence))

    ordered = sorted(best.values(), key=lambda h: (-h.score.value, h.item.item_key))
    selected = rerank(ordered) if rerank is not None else ordered
    output = []
    for item, result in selected:
        output.append({
            "item_key": item.item_key,
            "title": item.title,
            "score": result.value,
            "evidence": list(result.evidence),
            length_field: getattr(item, length_field) or None,
        })
        if len(output) == limit:
            break
    return output
