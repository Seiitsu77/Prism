"""Domain-local ranking over a stream of candidates."""

from collections.abc import Callable, Iterable
from math import isfinite
from operator import attrgetter

from .catalog import Item

LENGTH_FIELDS = {"anime": "episodes", "movie": "minutes"}


def rank(
    candidates: Iterable[Item],
    *,
    domain: str,
    themes: set[str],
    maximum: int | None,
    excluded: set[str],
    limit: int,
    score: Callable[[Item], float] = attrgetter("prior"),
) -> list[dict]:
    """Apply hard constraints before scoring, then keep the best hit per full key."""
    best: dict[str, dict] = {}
    for item in candidates:
        key = item.item_key
        if item.domain != domain or key in excluded:
            continue
        if maximum is not None and (item.length is None or item.length > maximum):
            continue
        evidence = sorted(themes.intersection(item.themes))
        if themes and not evidence:
            continue

        value = score(item)
        if not isfinite(value):
            raise ValueError("non-finite recommendation score")
        if key in best and best[key]["score"] >= value:
            continue
        best[key] = {
            "item_key": key,
            "title": item.title,
            "score": value,
            "evidence": evidence,
            LENGTH_FIELDS[domain]: item.length,
        }

    ordered = sorted(best.values(), key=lambda hit: (-hit["score"], hit["item_key"]))
    return ordered[:limit]
