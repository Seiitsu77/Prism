"""Ranks the approved catalogue for what a session likes, and like everybody else's if nothing is known.

The recommendation module still applies every constraint and decides the order. This only supplies
its scoring strategy, and says truthfully which one the answer rests on.
"""
from __future__ import annotations

import json
import logging
from functools import partial
from typing import Any

from backend.domains import recommend_from

from app.catalog.semantic import Approximate, Neighbours, SemanticRetrieval
from app.catalog.serving import Candidates, PostgresCatalog
from app.db.embeddings import EmbeddingSpace
from app.engine.adapter import Ranking
from app.personalization.profile import VERSION, DomainTaste, TasteProfile
from app.personalization.scoring import TasteScore
from app.schemas import LIMIT_FIELD
from app.session import Signals
from app.telemetry import note, timed

logger = logging.getLogger("prism.personalization")

# How many neighbours of each liked item count. Beyond that, an item is not similar enough to matter.
NEIGHBOURS = 100

# Added to the recommendation module's version. A list that taste did not change has none.
VARIANT = {"prior": "", "labels": f"+{VERSION}", "semantic": f"+{VERSION}+semantic"}


class PersonalizedEngine:
    """`semantic` and `space` add the similarity of approved texts to that of labels."""

    def __init__(self, catalog: PostgresCatalog, semantic: SemanticRetrieval | None = None,
                 space: EmbeddingSpace | None = None) -> None:
        self._catalog, self._semantic, self._space = catalog, semantic, space

    @property
    def revision(self) -> str:
        """The settings, as they are recorded with every list."""
        if not self._semantic:
            return "personalization=labels"
        space = [self._space.model, self._space.version, self._space.dimension]
        return f"personalization=semantic;embedding={json.dumps(space, ensure_ascii=False)}"

    def check(self) -> None:
        """Raises ValueError if the stored vectors have another dimension than the settings say."""
        if self._semantic and not self._semantic.knows(self._space):
            logger.warning("No vectors for %s %s yet, so only labels count. Run: python -m app.db import-embeddings "
                           "--help", self._space.model, self._space.version)

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str], signals: Signals,
                 avoided: tuple[str, ...] = (), revision: int | None = None) -> Ranking:
        """`revision` ranks an earlier state of the catalogue, to compute a past list again."""
        domain = filters["domain"]
        with timed("catalog_ms"):
            found = self._catalog.candidates(
                domain, themes=filters["themes"], maximum=filters.get(LIMIT_FIELD[domain]), excluded=excluded,
                avoided=avoided, revision=revision, named=signals.liked)
        note(candidates=len(found.items))
        with timed("profile_ms"):
            profile = TasteProfile.build(signals, found.named)
            taste = profile.within(domain)
        rank = partial(recommend_from, catalog=lambda: found.items, filters=filters, limit=limit, excluded=excluded)

        near = Neighbours(found.revision)
        if self._semantic and taste.own:
            with timed("semantic_ms"):
                near = self._neighbours(taste, filters, excluded, avoided, found, revision)
            note(semantic_candidates=len(near.similarity))
        strategy, items = "prior", None
        with timed("rank_ms"):
            if taste.support:
                score = TasteScore(taste, near.similarity)
                items = rank(score=score)
                strategy = _effect(score, items, found)
            if strategy == "prior":
                # Also if there is taste, but none of these items has anything to do with it.
                items = rank()
        note(strategy=strategy, fallback=self._why_not(strategy, signals, profile, taste, near))
        return Ranking(items, found.revision, VARIANT[strategy])

    def _neighbours(self, taste: DomainTaste, filters: dict[str, Any], excluded: list[str],
                    avoided: tuple[str, ...], found: Candidates, revision: int | None) -> Neighbours:
        """Each liked item is a query of its own. An average of several would be similar to none of them."""
        search = partial(self._semantic.neighbours, self._space, [i.item_key for i in taste.own], filters,
                         limit=NEIGHBOURS, excluded=excluded, avoided=avoided, approximate=Approximate())
        near = search(revision=revision)
        # Something was approved or withdrawn since the candidates were read, so look at theirs again.
        return near if near.revision == found.revision else search(revision=found.revision)

    def _why_not(self, strategy: str, signals: Signals, profile: TasteProfile, taste: DomainTaste,
                 near: Neighbours) -> str | None:
        """Why this was not ranked in the way that is configured. Only ever one of these words."""
        if strategy == "semantic" or strategy == "labels" and not self._semantic:
            return None
        if not signals.liked:
            return "no_likes"
        if not profile.interests:
            return "likes_unavailable"
        if not taste.support:
            return "no_shared_themes"
        if strategy == "labels" and not near.interests:
            return "no_vectors"
        return "no_match"


def _effect(score: TasteScore, items: list[dict[str, Any]], found: Candidates) -> str:
    """What the returned items owe to taste. If nothing, the prior alone gives the same list."""
    shown = {item["item_key"] for item in items}
    matches = [score.match(media) for media in found.items if media.item_key in shown]
    if any(match.by_meaning for match in matches):
        return "semantic"
    return "labels" if any(match.value for match in matches) else "prior"
