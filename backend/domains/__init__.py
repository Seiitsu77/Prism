"""Synchronous entry point for the v2 API."""

from .catalog import CATALOG, CatalogProvider
from .ranking import (
    LENGTH_FIELDS, CandidateRetriever, RerankingStrategy, ScoringStrategy, prior, rank, scan,
)

# Snapshot identity for the public ranking rules and bundled catalog.
MODEL_VERSION = "prism-prior-2.1.1"

__all__ = ["MODEL_VERSION", "recommend"]


def _strings(values: list[str], name: str) -> set[str]:
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError(f"{name} must be a list of strings")
    return set(values)


def recommend(*, filters: dict, limit: int, excluded: list[str]) -> list[dict]:
    """Rank one domain without retaining user state. Invalid inputs raise ValueError."""
    return recommend_from(
        catalog=lambda: CATALOG, filters=filters, limit=limit, excluded=excluded
    )


def recommend_from(
    *,
    catalog: CatalogProvider,
    filters: dict,
    limit: int,
    excluded: list[str],
    retrieve: CandidateRetriever = scan,
    score: ScoringStrategy = prior,
    rerank: RerankingStrategy | None = None,
) -> list[dict]:
    """Internal composition point. Do not pass strategies over the public API."""
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("limit must be an integer in [1, 50]")
    if not isinstance(filters, dict):
        raise ValueError("filters must be a dictionary")
    domain = filters.get("domain")
    if not isinstance(domain, str) or domain not in LENGTH_FIELDS:
        raise ValueError("unsupported domain")
    cap = "max_" + LENGTH_FIELDS[domain]
    if filters.keys() - {"domain", "themes", cap}:
        raise ValueError(f"unexpected filter for {domain}")
    maximum = filters.get(cap)
    if cap in filters and (type(maximum) is not int or maximum <= 0):
        raise ValueError(f"{cap} must be a positive integer")

    themes = _strings(filters.get("themes"), "themes")
    exclusions = _strings(excluded, "excluded")
    return rank(
        retrieve(catalog, domain),
        domain=domain,
        themes=themes,
        maximum=maximum,
        excluded=exclusions,
        limit=limit,
        score=score,
        rerank=rerank,
    )
