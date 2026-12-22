"""What a session likes: worked out from its feedback and the approved catalogue whenever it is needed.

Nothing here is stored. The feedback events are the only record of what the user said, so an undo, a
withdrawn item or a corrected label counts from the next request on, and there is nothing to rebuild.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from backend.domains.media import Media

from app.session import Signals

# Names the profile and the formula in scoring.py together. It is recorded with every personalised
# list, so any change to either needs a new name. In taste-1, liked items were still recommended.
VERSION = "taste-2"

# What an interest from another domain counts, compared with one from the same domain.
SHARED = 0.5


@dataclass(frozen=True)
class Interest:
    """One thing the user said yes to: for now, always an item they liked.

    Interests from other origins, such as "I love time travel" in a conversation, need no item.
    """

    domain: str
    themes: tuple[str, ...] = ()
    genres: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    item_key: str | None = None


@dataclass(frozen=True)
class DomainTaste:
    """The part of a profile that says something about one domain."""

    own: tuple[Interest, ...] = ()  # From this domain, the most recent first.
    shared: tuple[Interest, ...] = ()  # From other domains. Only their themes say something here.
    # How sure we are of each label, from 0 to 1. One interest gives 0.5, two 0.75, three 0.875.
    # Labels do not compete: a new interest never makes an earlier one weaker.
    themes: Mapping[str, float] = field(default_factory=dict)  # Shared by all domains.
    genres: Mapping[str, float] = field(default_factory=dict)
    tags: Mapping[str, float] = field(default_factory=dict)
    support: float = 0.0  # How many interests this rests on. Those of other domains count as SHARED.

    @property
    def confidence(self) -> float:
        """From 0 for a new user towards 1. One interest gives 0.5, three 0.75, nine 0.9."""
        return self.support / (self.support + 1)


@dataclass(frozen=True)
class TasteProfile:
    interests: tuple[Interest, ...] = ()  # The most recent first.
    # Items with each kind of feedback. Only likes are interests: watching or saving is not liking,
    # and skipping is no dislike.
    counts: Mapping[str, int] = field(default_factory=dict)
    unavailable: int = 0  # Liked items that are not in the approved catalogue any more.
    version: str = VERSION

    @classmethod
    def build(cls, signals: Signals, approved: Iterable[Media]) -> TasteProfile:
        """`approved` are the liked items as the catalogue describes them now. Missing ones say nothing."""
        known = {media.item_key: media for media in approved}
        liked = [known[key] for key in signals.liked if key in known]
        return cls(tuple(Interest(m.domain, m.themes, m.genres, m.tags, m.item_key) for m in liked),
                   signals.counts, len(signals.liked) - len(liked))

    def within(self, domain: str) -> DomainTaste:
        """Themes are shared by all domains. Genres, tags and the items themselves stay in their own."""
        own = tuple(i for i in self.interests if i.domain == domain)
        shared = tuple(i for i in self.interests if i.domain != domain and i.themes)
        return DomainTaste(
            own, shared,
            _strengths([(i.themes, 1.0) for i in own] + [(i.themes, SHARED) for i in shared]),
            _strengths([(i.genres, 1.0) for i in own]),
            _strengths([(i.tags, 1.0) for i in own]),
            len(own) + SHARED * len(shared))


def _strengths(evidence: Iterable[tuple[tuple[str, ...], float]]) -> dict[str, float]:
    counts: dict[str, float] = {}
    for labels, weight in evidence:
        for label in labels:
            counts[label] = counts.get(label, 0.0) + weight
    return {label: 1 - 0.5 ** counts[label] for label in counts}
