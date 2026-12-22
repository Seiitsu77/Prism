"""Stand-in for backend.domains.recommend using the three synthetic works in contracts/flow.json.

Same signature and ordering rules as the real engine. Scores are fixed, not computed.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.schemas import LENGTH_FIELD, LIMIT_FIELD

MODEL_VERSION = "fake-1"

CATALOG: tuple[dict[str, Any], ...] = (
    {"item_key": "anime:demo:2", "title": "纸上迷宫", "score": 0.8, "themes": ["心理博弈"], "episodes": 12},
    {"item_key": "movie:demo:1", "title": "倒数第七步", "score": 0.9, "themes": ["心理博弈"], "minutes": 100},
    {"item_key": "movie:demo:2", "title": "弈局尽头", "score": 0.8, "themes": ["心理博弈"], "minutes": 100},
)


class FakeEngine:
    def __init__(self, catalog: Iterable[dict[str, Any]] = CATALOG) -> None:
        self._catalog = tuple(catalog)

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str]) -> list[dict[str, Any]]:
        domain, themes = filters["domain"], filters["themes"]
        cap, length_field = filters.get(LIMIT_FIELD[domain]), LENGTH_FIELD[domain]
        found: dict[str, dict[str, Any]] = {}
        for work in self._catalog:
            key, length = work["item_key"], work.get(length_field)
            matched = [t for t in themes if t in work["themes"]]
            if not key.startswith(domain + ":") or key in excluded or (themes and not matched):
                continue
            if cap is not None and (length is None or length > cap):
                continue
            found.setdefault(key, {
                "item_key": key, "title": work["title"], "score": work["score"],
                "evidence": matched, length_field: length,
            })
        return sorted(found.values(), key=lambda i: (-i["score"], i["item_key"]))[:limit]
