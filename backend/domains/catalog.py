"""Synthetic Phase 1 catalogue. No file, network or training dependencies."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    item_key: str
    title: str
    themes: tuple[str, ...]
    length: int | None  # episodes for anime, minutes for movies
    prior: float

    @property
    def domain(self) -> str:
        return self.item_key.partition(":")[0]


CATALOG = (
    Item("anime:demo:2", "纸上迷宫", ("心理博弈",), length=12, prior=0.8),
    Item("movie:demo:1", "倒数第七步", ("心理博弈",), length=100, prior=0.9),
    Item("movie:demo:2", "弈局尽头", ("心理博弈",), length=100, prior=0.8),
)
