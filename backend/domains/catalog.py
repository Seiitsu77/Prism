"""Only synthetic records are installed in the public demo catalog."""

from collections.abc import Iterable
from dataclasses import fields
from typing import Protocol

from .media import Media, Provenance, TEXT_FIELDS, split_key


class CatalogProvider(Protocol):
    def __call__(self) -> Iterable[Media]: ...


class SyntheticCatalogAdapter:
    """Internal synthetic input uses the schema's constructor fields."""

    def normalize(self, row: dict, *, snapshot: str) -> Media:
        allowed = {f.name for f in fields(Media) if f.init} - {"provenance"}
        if not isinstance(row, dict) or row.keys() - allowed:
            raise ValueError("invalid synthetic fields")
        if not {"item_key", "title"} <= row.keys():
            raise ValueError("missing item key or title")
        if split_key(row["item_key"])[1] not in {"demo", "synthetic", "test"}:
            raise ValueError("expected synthetic source")
        return Media(**row, provenance=Provenance(snapshot, TEXT_FIELDS))


CATALOG = tuple(
    SyntheticCatalogAdapter().normalize(
        {**row, "themes": ["心理博弈"]}, snapshot="phase-1"
    )
    for row in (
        dict(item_key="anime:demo:2", title="纸上迷宫", episodes=12, quality_prior=0.8),
        dict(item_key="movie:demo:1", title="倒数第七步", minutes=100, quality_prior=0.9),
        dict(item_key="movie:demo:2", title="弈局尽头", minutes=100, quality_prior=0.8),
    )
)
