"""Ranking strategies that only exist to test how one is plugged in. None of them is a good idea."""
from collections import Counter
from dataclasses import dataclass, field
from types import MappingProxyType

from app.personalization.strategies import Plan
from backend.domains.ranking import Hit, Score


@dataclass(frozen=True)
class Shortest:
    """The shortest first, whoever asks. So it has something to offer to new users as well."""

    name: str = "shortest"
    versions: dict = field(default_factory=lambda: MappingProxyType({"shortest": "shortest-1"}))

    def plan(self, context):
        return Plan(lambda item: Score(1 / (1 + (item.minutes or item.episodes or 9999))), lambda shown: "shortest")


@dataclass(frozen=True)
class TakingTurns:
    """The genres of what somebody likes, taking turns. For new users the genres of everything.

    It uses all that a strategy may use: a score, another order, and a version of its own for people
    about whom nothing is known.
    """

    name: str = "taking_turns"
    versions: dict = field(default_factory=lambda: MappingProxyType(
        {"taking_turns": "turns-1", "everything": "turns-1+everything"}))

    def plan(self, context):
        wanted = {genre for media in context.liked if media.domain == context.domain for genre in media.genres}

        def score(item):
            common = tuple(sorted(wanted.intersection(item.genres)))
            return Score(len(common) / (1 + len(item.genres)), common)

        def rerank(ordered):
            left, seen = list(ordered), Counter()
            for position in range(len(left)):
                best = min(left, key=lambda hit: (not wanted.intersection(hit.item.genres) if wanted else False,
                                                  min((seen[genre] for genre in hit.item.genres), default=99)))
                left.remove(best)
                seen.update(best.item.genres)
                yield Hit(best.item, Score(1 / (1 + position), best.score.evidence))

        def rests_on(shown):
            if not wanted:
                return "everything"
            return "taking_turns" if any(wanted.intersection(item.genres) for item in shown) else None
        return Plan(score, rests_on, rerank)
