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
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any, ClassVar, Protocol

from backend.domains import structured
from backend.domains.cold_start import ColdStart
from backend.domains.media import Media
from backend.domains.ranking import RerankingStrategy, ScoringStrategy, distinct_families, features
from backend.domains.structured import MMR_VERSION, StructuredTaste, mmr
from backend.domains.structured import VERSION as STRUCTURED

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
class Because:
    """What put an item on a personal list: one thing that somebody liked, and what the two have in common."""

    liked: Media
    # Fields of EvidenceField in app/schemas.py with what can be said about them, the weightiest first. Only what added
    # to the score, and only if it is worth mentioning.
    evidence: tuple[tuple[str, tuple[str | int, ...]], ...]


@dataclass(frozen=True)
class Plan:
    """How to rank for one request."""

    score: ScoringStrategy
    # Gets the items of the finished list, and says which of the strategy's `versions` it rests on. None
    # if nothing in it has to do with this person: then they get the same list as everybody else.
    rests_on: Callable[[Sequence[Media]], str | None]
    # May leave items out and change order and scores, as long as the scores still fall. Nothing else.
    rerank: RerankingStrategy | None = None
    # What this list is meant to rest on, if that is not what the strategy is named after. For example,
    # in a domain that it leaves to another one on purpose.
    meant: str | None = None
    # Explains the score of an item, or says that there is nothing worth telling.
    because: Callable[[Media], Because | None] | None = None
    rescored: bool = False  # Whether `rerank` replaces the scores, so that a list does not show those of `score`.
    # Whether nothing but the filters and the candidates has a part in it, so that others can get the same list
    # without computing it again.
    for_everybody: bool = False


class Strategy(Protocol):
    """One object serves all requests at the same time, so it must not remember anything between them."""

    name: str  # The value of PRISM_PERSONALIZATION, recorded with every list.
    # What a list can rest on, and the version to record for it. `name` is the one that is meant to be used,
    # unless a plan says otherwise. The log counts any other as a fallback. Whatever changes a list needs
    # a new version.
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
        return Plan(score, partial(_effect, score), because=partial(_shared_labels, score, context))


def _shared_labels(score: TasteScore, context: Context, item: Media) -> Because | None:
    """Several likes add to such a score. The one to name has most of the labels, or is the latest of those."""
    match = score.match(item)
    if match.by_meaning or not match.labels:
        return None
    # Of what comes from another domain only the themes count.
    common = [(len(labels), media, labels) for media in context.liked if (labels := {*match.labels}.intersection(
        media.themes, item.themes) if media.domain != item.domain else features(media).intersection(match.labels))]
    if not common:
        return None
    _, liked, labels = max(common, key=lambda one: one[0])
    return Because(liked, (("labels", tuple(sorted(labels))),))


def _effect(score: TasteScore, shown: Sequence[Media]) -> str | None:
    """What the returned items owe to taste. If nothing, the prior alone gives the same list."""
    matches = [score.match(media) for media in shown]
    if any(match.by_meaning for match in matches):
        return "semantic"
    return "labels" if any(match.value for match in matches) else None


# Goes with the settings of ColdStart below. A test fails if the lists change without a new one.
COLD_START = "cold-start-1"


def _explore(context: Context) -> Plan:
    """Different genres and decades. The same for everybody who asks for the same."""
    # The salt stands for what was asked and not for who asked, as the recommendation module does it.
    # The filters are stored with every list, so it can be computed again.
    explore = ColdStart(salt=json.dumps(context.filters, sort_keys=True))
    return Plan(explore.score, lambda shown: "cold_start", explore.rerank, for_everybody=True)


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
                return Plan(score, lambda shown: self.name if _effect(score, shown) else None,
                            because=partial(_shared_labels, score, context))
        if any(media.quality_prior is not None for media in context.candidates):
            return None  # ColdStart knows nothing of quality, and would throw away what is known about it.
        return _explore(context)


@dataclass(frozen=True)
class Structured:
    """The structured ranking of the recommendation module for films, with one film of each series.

    Decided by the product owner on 2026-12-23: people without a film to go by get the cold start, and
    anime stays with `labels`. This is what recommend_movies() does, in the parts that the engine needs
    to measure and check. Quality values play no role in any of it, so they do not end the cold start.
    """

    name: str = "structured"
    rerank: RerankingStrategy = distinct_families
    version: str = STRUCTURED

    @property
    def versions(self) -> Mapping[str, str]:
        return {self.name: self.version, "cold_start": COLD_START, "labels": VERSION}

    def plan(self, context: Context) -> Plan | None:
        if context.domain != "movie":
            plan = Labels().plan(context)
            return plan and replace(plan, meant="labels")
        taste = StructuredTaste(context.liked)  # Only looks at the films among them.
        if taste.interests and any(taste.score(media).value for media in context.candidates):
            # The best ones come first, also after reranking, so there is always something personal in it.
            return Plan(taste.score, lambda shown: self.name, self.rerank,
                        because=partial(_closest, taste, context.liked), rescored=self.rerank is mmr)
        return _explore(context)


# Every two films are some years and minutes apart, and that always adds a little. It is only worth mentioning
# next to something else, and if they really are close.
NEAR_YEARS, NEAR_MINUTES = 3, 10
# What the recommendation module can say about its own scores. In all of these versions explain() names the film that
# a score rests on, and splits the score in the way that _closest expects. A new version is only added here after
# somebody has compared the two again, which tests/agent/test_structured_strategy.py helps with.
KNOWN_EVIDENCE = ("structured-evidence-1", "structured-evidence-2")


def names_its_reference() -> bool:
    return getattr(structured, "EVIDENCE_VERSION", None) in KNOWN_EVIDENCE


def _closest(taste: StructuredTaste, liked: Sequence[Media], item: Media) -> Because | None:
    """The one film that the score rests on, and what of it added to the score.

    Which film that is only the recommendation module knows. From a version that does not say so, or says it in a way
    that nobody has looked at yet, there is no reason rather than a guess.
    """
    if not names_its_reference():
        return None
    found = taste.explain(item)
    media = next((media for media in liked if media.item_key == found.reference_key), None)
    if media is None:
        return None
    parts = found.parts
    main = [(parts.genres + parts.repetition, "genres", found.evidence), (parts.creators, "creators", ()),
            (parts.studios, "studios", ()), (parts.family, "series", ())]
    if not any(weight > 0 for weight, *_ in main):
        return None
    if parts.year > 0 and abs(item.release_year - media.release_year) <= NEAR_YEARS:
        main.append((parts.year, "release_year", (item.release_year, media.release_year)))
    if parts.minutes > 0 and abs(item.minutes - media.minutes) <= NEAR_MINUTES:
        main.append((parts.minutes, "minutes", (item.minutes, media.minutes)))
    return Because(media, tuple((field, values) for weight, field, values in
                                sorted(main, key=lambda one: -one[0]) if weight > 0))


# By the value of PRISM_PERSONALIZATION.
STRATEGIES: Mapping[str, Callable[[], Strategy]] = {
    "labels": Labels,
    "labels_cold_start": LabelsWithColdStart,
    "semantic": partial(Labels, "semantic"),
    "structured": Structured,
    "structured_mmr": partial(Structured, "structured_mmr", mmr, f"{STRUCTURED}+{MMR_VERSION}"),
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
