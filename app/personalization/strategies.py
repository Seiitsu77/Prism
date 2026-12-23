"""What puts a personalised list in order, as a part that can be exchanged. docs/agent/ranking-strategies.md

The engine reads the catalogue, hides what has to be hidden and has every condition applied. A strategy
only fills the two places that backend.domains.recommend_from leaves open: the score of a candidate
and, if it wants to, another order for the best of them.

To add one, put it into STRATEGIES, and its name into PERSONALIZATION in app/config.py. Formulas belong to
the recommendation module, so all that is needed here is a class that hands it what a Context holds.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Any, ClassVar, Protocol

from backend.domains.cold_start import ColdStart
from backend.domains.media import Media
from backend.domains.ranking import RerankingStrategy, ScoringStrategy

from app.personalization.profile import VERSION, DomainTaste, TasteProfile
from app.personalization.scoring import TasteScore


@dataclass(frozen=True)
class Context:
    """All that a strategy learns about a request. Who asks and when is not part of it, so the same
    likes and the same catalogue always give the same list, for everybody and also when a past list is
    computed again.
    """

    domain: str
    filters: Mapping[str, Any]  # As in the contract. They were applied already.
    profile: TasteProfile
    taste: DomainTaste  # The part of the profile that counts in this domain.
    liked: tuple[Media, ...]  # What is still approved of it, from all domains, the most recent like first.
    candidates: tuple[Media, ...]  # Everything that qualifies, in no particular order. Liked items are not in it.
    near: Mapping[str, float] = field(default_factory=dict)  # Similarity by vectors. Only with `semantic`.


@dataclass(frozen=True)
class Plan:
    """How to rank for one request."""

    score: ScoringStrategy
    # Gets the items of the finished list, and says which of the strategy's `versions` it rests on. None
    # if nothing in it has to do with this person: then they get the same list as everybody else.
    rests_on: Callable[[Sequence[Media]], str | None]
    # May leave items out and change order and scores, as long as the scores still fall. Nothing else.
    rerank: RerankingStrategy | None = None


class Strategy(Protocol):
    """One object serves all requests at the same time, so it must not remember anything between them."""

    name: str  # The value of PRISM_PERSONALIZATION, recorded with every list.
    # What a list can rest on, and the version to record for it. `name` is the one that is meant to be used.
    # The log counts any other as a fallback. Whatever changes a list needs a new version.
    versions: Mapping[str, str]

    def plan(self, context: Context) -> Plan | None:
        """None if there is nothing to go by. Also called for people without any likes."""
        ...


@dataclass(frozen=True)
class Labels:
    """The overlap of labels, or as `semantic` the similarity in Context.near as well. See scoring.py."""

    name: str = "labels"
    versions: ClassVar[Mapping[str, str]] = {"labels": VERSION, "semantic": f"{VERSION}+semantic"}

    def plan(self, context: Context) -> Plan | None:
        if not context.taste.support:
            return None
        score = TasteScore(context.taste, context.near)
        return Plan(score, partial(_effect, score))


def _effect(score: TasteScore, shown: Sequence[Media]) -> str | None:
    """What the returned items owe to taste. If nothing, the prior alone gives the same list."""
    matches = [score.match(media) for media in shown]
    if any(match.by_meaning for match in matches):
        return "semantic"
    return "labels" if any(match.value for match in matches) else None


# Goes with the settings of ColdStart below. A test fails if the lists change without a new one.
COLD_START = "cold-start-1"


@dataclass(frozen=True)
class LabelsWithColdStart:
    """Like `labels`, but whoever gives it nothing to go by sees different genres and decades.

    Without likes that is what the product owner decided on 2026-12-23. The same goes for likes that no
    candidate has anything in common with. Otherwise, liking a film without a genre would replace
    the whole page by the one in the order of the item keys.
    """

    name: str = "labels_cold_start"
    versions: ClassVar[Mapping[str, str]] = {"labels_cold_start": VERSION, "cold_start": COLD_START}

    def plan(self, context: Context) -> Plan | None:
        if context.taste.support:
            score = TasteScore(context.taste, context.near)
            if any(score.match(media).value for media in context.candidates):
                return Plan(score, lambda shown: self.name if _effect(score, shown) else None)
        if any(media.quality_prior is not None for media in context.candidates):
            return None  # ColdStart knows nothing of quality, and would throw away what is known about it.
        # The salt stands for what was asked and not for who asked, as the recommendation module does it.
        explore = ColdStart(salt=json.dumps(context.filters, sort_keys=True))
        return Plan(explore.score, lambda shown: "cold_start", explore.rerank)


# By the value of PRISM_PERSONALIZATION.
STRATEGIES: Mapping[str, Callable[[], Strategy]] = {
    "labels": Labels,
    "labels_cold_start": LabelsWithColdStart,
    "semantic": partial(Labels, "semantic"),
}


def check(strategy: Strategy) -> Strategy:
    """Its words end up in the log and next to every list, so they are looked at before the first request."""
    words = [strategy.name, *strategy.versions]
    if not all(re.fullmatch(r"[a-z][a-z0-9_]{0,39}", word) for word in words) or {"off", "prior"} & {*words}:
        raise ValueError(f"a ranking strategy needs names like 'labels', and not 'off' or 'prior': {words}")
    if strategy.name not in strategy.versions:
        raise ValueError(f"the ranking strategy {strategy.name!r} has no version for {strategy.name!r}")
    if not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,79}", version) for version in strategy.versions.values()):
        raise ValueError(f"the ranking strategy {strategy.name!r} needs versions like 'taste-2'")
    return strategy
