"""Ranks the approved catalogue for what a session likes, and like everybody else's if nothing is known.

The recommendation module still applies every constraint and decides the order. This only supplies
what a strategy from strategies.py wants to be used, and says truthfully what the answer rests on.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from functools import partial
from typing import Any

from backend.domains import recommend_from
from backend.domains.ranking import Hit, RerankingStrategy

from app.catalog.semantic import Approximate, Neighbours, SemanticRetrieval
from app.catalog.serving import Candidates, PostgresCatalog
from app.db.embeddings import EmbeddingSpace
from app.engine.adapter import Ranking
from app.personalization.profile import DomainTaste, TasteProfile
from app.personalization.strategies import Context, Labels, Strategy, check
from app.schemas import LIMIT_FIELD
from app.session import Signals
from app.telemetry import note, timed

logger = logging.getLogger("prism.personalization")

# How many neighbours of each liked item count. Beyond that, an item is not similar enough to matter.
NEIGHBOURS = 100


class PersonalizedEngine:
    """`semantic` and `space` let the strategy know the similarity of approved texts as well."""

    def __init__(self, catalog: PostgresCatalog, semantic: SemanticRetrieval | None = None,
                 space: EmbeddingSpace | None = None, *, strategy: Strategy | None = None) -> None:
        self._catalog, self._semantic, self._space = catalog, semantic, space
        self._strategy = check(strategy or Labels("semantic" if semantic else "labels"))

    @property
    def revision(self) -> str:
        """The settings, as they are recorded with every list."""
        chosen = f"personalization={self._strategy.name}"
        if not self._semantic:
            return chosen
        space = [self._space.model, self._space.version, self._space.dimension]
        return f"{chosen};embedding={json.dumps(space, ensure_ascii=False)}"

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
        with timed("profile_ms"):  # Whatever the strategy prepares for this person is part of it.
            approved = {media.item_key: media for media in found.named}
            plan = self._strategy.plan(Context(
                domain, filters, profile, taste, tuple(approved[key] for key in signals.liked if key in approved),
                tuple(found.items), near.similarity))
        basis, items = None, []
        with timed("rank_ms"):
            if plan:
                items = rank(score=plan.score, rerank=plan.rerank and partial(_reordered, plan.rerank))
                keys = [item["item_key"] for item in items]
                wanted = {*keys}
                shown = {media.item_key: media for media in found.items if media.item_key in wanted}
                basis = plan.rests_on([shown[key] for key in keys]) if items else None
            if basis is None:
                # Also if there is taste, but none of these items has anything to do with it.
                items = rank()
        variant = f"+{self._strategy.versions[basis]}" if basis else ""
        as_meant = basis == (plan and plan.meant or self._strategy.name)
        note(strategy=basis or "prior",
             fallback=None if as_meant else self._why_not(basis, signals, profile, taste, near))
        return Ranking(items, found.revision, variant)

    def _neighbours(self, taste: DomainTaste, filters: dict[str, Any], excluded: list[str],
                    avoided: tuple[str, ...], found: Candidates, revision: int | None) -> Neighbours:
        """Each liked item is a query of its own. An average of several would be similar to none of them."""
        search = partial(self._semantic.neighbours, self._space, [i.item_key for i in taste.own], filters,
                         limit=NEIGHBOURS, excluded=excluded, avoided=avoided, approximate=Approximate())
        near = search(revision=revision)
        # Something was approved or withdrawn since the candidates were read, so look at theirs again.
        return near if near.revision == found.revision else search(revision=found.revision)

    def _why_not(self, basis: str | None, signals: Signals, profile: TasteProfile, taste: DomainTaste,
                 near: Neighbours) -> str:
        """Why this was not ranked in the way that is configured. Only ever one of these words."""
        if not signals.liked:
            return "no_likes"
        if not profile.interests:
            return "likes_unavailable"
        if not taste.support:
            return "no_shared_themes"
        if basis and self._semantic and not near.interests:
            return "no_vectors"
        return "no_match"


def _reordered(rerank: RerankingStrategy, ordered: list[Hit]) -> Iterator[Hit]:
    """What `rerank` makes of the list, measured, and refused if it changes more than order and scores.

    recommend_from checks its candidates before this step and none of them afterwards. So an item that
    comes from somewhere else would get around the filters and the hidden items.
    """
    left = {hit.item.item_key: hit for hit in ordered}
    with timed("rerank_ms"):
        hits = iter(rerank(ordered))
    while True:
        with timed("rerank_ms"):  # A generator does its work here, and only for as many as are shown.
            hit = next(hits, None)
        if hit is None:
            return
        before = left.pop(hit.item.item_key, None)
        if before is None or hit.item is not before.item:
            raise ValueError("reranking returned an item twice, or one that was not a candidate")
        if tuple(hit.score.evidence) != tuple(before.score.evidence):
            raise ValueError("reranking changed the evidence of an item")
        yield hit
