"""Synchronous entry point for the v2 API."""

from .catalog import CATALOG
from .ranking import LENGTH_FIELDS, rank

__all__ = ["recommend"]


def _strings(values: list[str], name: str) -> set[str]:
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError(f"{name} must be a list of strings")
    return set(values)


def recommend(*, filters: dict, limit: int, excluded: list[str]) -> list[dict]:
    """Rank one domain without retaining user state. Invalid inputs raise ValueError."""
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

    return rank(
        CATALOG,
        domain=domain,
        themes=_strings(filters.get("themes"), "themes"),
        maximum=maximum,
        excluded=_strings(excluded, "excluded"),
        limit=limit,
    )
