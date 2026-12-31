"""Ranks the approved catalogue for what a session likes, and like everybody else's if nothing is known.

The recommendation module still applies every constraint and decides the order. This only supplies
what a strategy from strategies.py wants to be used, and says truthfully what the answer rests on.
"""
from __future__ import annotations

import json
import logging
import threading
from array import array
from collections import OrderedDict
from collections.abc import Callable, Collection, Iterator, Sequence
from functools import partial
from math import isclose
from typing import Any

from backend.domains import MODEL_VERSION, recommend_from
from backend.domains.media import Media
from backend.domains.ranking import Hit, RerankingStrategy

from app.catalog.semantic import Approximate, Neighbours, SemanticRetrieval
from app.catalog.serving import Candidates, Known, PostgresCatalog
from app.db.embeddings import EmbeddingSpace
from app.engine.adapter import Ranking
from app.explanations import reason
from app.personalization.profile import DomainTaste, TasteProfile
from app.personalization.strategies import Context, Labels, Plan, Strategy, Structured, check, names_its_reference
from app.schemas import LIMIT_FIELD, Locale
from app.session import Signals, Snapshot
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
        # Ranking only computes. Several at once would not be done any sooner, but slow each other down, and even more
        # everybody who is just talking to the database.
        self._turn = threading.Lock()
        self._shared = SharedLists()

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
        if isinstance(self._strategy, Structured) and not names_its_reference():
            logger.warning("This version of the recommendation module does not say which film a score rests on, or says "
                           "it in an unknown way. Lists are not affected, but explanations give no personal reason")
        if self._semantic and not self._semantic.knows(self._space):
            logger.warning("No vectors for %s %s yet, so only labels count. Run: python -m app.db import-embeddings "
                           "--help", self._space.model, self._space.version)

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str], signals: Signals,
                 avoided: tuple[str, ...] = (), locale: Locale | None = None, revision: int | None = None,
                 title_revision: int | None = None) -> Ranking:
        """The revisions rank an earlier state of the catalogue and its names, to compute a past list again."""
        domain = filters["domain"]
        with timed("catalog_ms"):
            found = self._catalog.candidates(
                domain, themes=filters["themes"], maximum=filters.get(LIMIT_FIELD[domain]), excluded=excluded,
                avoided=avoided, revision=revision, named=signals.liked, locale=locale, title_revision=title_revision)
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
        with timed("turn_ms"):
            self._turn.acquire()
        try:
            with timed("profile_ms"):  # Whatever the strategy prepares for this person is part of it.
                approved = {media.item_key: media for media in found.named}
                plan = self._strategy.plan(Context(
                    domain, filters, profile, taste, tuple(approved[key] for key in signals.liked if key in approved),
                    tuple(found.items), near.similarity))
            with timed("rank_ms"):
                if plan and plan.for_everybody:
                    basis, items = self._shared.get(found.items, filters, limit, excluded,
                                                    partial(_ranked, rank, plan, found.items))
                else:
                    basis, items = _ranked(rank, plan, found.items)
        finally:
            self._turn.release()
        variant = f"+{self._strategy.versions[basis]}" if basis else ""
        as_meant = basis == (plan and plan.meant or self._strategy.name)
        note(strategy=basis or "prior",
             fallback=None if as_meant else self._why_not(basis, signals, profile, taste, near))
        return Ranking(found.titled(items), found.revision, variant, found.display)

    def reasons(self, shown: Snapshot, item_key: str, signals: Signals, known: Known) -> list[dict[str, Any]]:
        """Why this item is on this list, as far as this strategy had a part in it. `known` are the same records.

        Nothing is said if the strategy no longer has the version that made the list, or if the score comes out differently.
        """
        base, _, version = (shown.identity.model_version or "").partition("+")
        basis = next((name for name, one in self._strategy.versions.items() if one == version), None)
        media, item = known.records.get(item_key), next(item for item in shown.items if item.item_key == item_key)
        if not basis or not media or base != MODEL_VERSION:
            return []
        if basis == "cold_start":
            decade = [("decade", [media.release_year // 10 * 10])] if media.release_year else []
            return [reason("exploration", *([("genres", media.genres)] if media.genres else []), *decade)]
        if signals.withheld:
            return []  # One of the likes may not be used any more. What is left of them is not what ranked the list.
        liked = tuple(known.records[key] for key in signals.liked if key in known.records)
        profile = TasteProfile.build(signals, liked)
        plan = self._strategy.plan(Context(media.domain, shown.filters.to_wire(), profile, profile.within(media.domain),
                                           liked, (media,)))
        if not plan or not plan.because:
            return []
        value = plan.score(media).value
        if not plan.rescored and not isclose(value, item.score, abs_tol=1e-9):
            return []
        found, reasons = plan.because(media), []
        if found and found.liked.item_key in known.shown:
            title = known.shown[found.liked.item_key]
            reasons.append(reason("preference", *found.evidence, reference=title and {
                "item_key": found.liked.item_key, "title": title}))
        if plan.rescored:
            later = shown.items[shown.items.index(item) + 1:]
            if any(plan.score(known.records[other.item_key]).value > value for other in later
                   if other.item_key in known.records):
                reasons.append(reason("diversity"))  # Something that is closer to the likes had to stand back.
        return reasons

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


Listed = tuple[str | None, list[dict[str, Any]]]


def _ranked(rank: Callable[..., list[dict[str, Any]]], plan: Plan | None, candidates: Sequence[Media]) -> Listed:
    """The list, and what it rests on, or None if that is not the plan."""
    if plan and (items := rank(score=plan.score, rerank=plan.rerank and partial(_reordered, plan.rerank))):
        keys = [item["item_key"] for item in items]
        wanted = {*keys}
        shown = {media.item_key: media for media in candidates if media.item_key in wanted}
        if basis := plan.rests_on([shown[key] for key in keys]):
            return basis, items
    # Also if there is taste, but none of these items has anything to do with it.
    return None, rank()


class SharedLists:
    """The latest lists that do not depend on who asks. Only to be used by one thread at a time.

    A list is found again by all that went into it: the very same records to choose from, the filters and the length.
    So nothing has to be deleted when something is approved, withdrawn or renamed, or when a permission ends.
    """

    def __init__(self, most: int = 32) -> None:
        self._most = most
        # With the records, because the key only has their addresses, which must not be used for anything else meanwhile.
        self._kept: OrderedDict[tuple[str, int, bytes], tuple[Listed, Sequence[Media]]] = OrderedDict()

    def get(self, candidates: Sequence[Media], filters: dict[str, Any], limit: int, excluded: Collection[str],
            compute: Callable[[], Listed]) -> Listed:
        hidden = {*excluded}
        addresses = array("Q", sorted(id(media) for media in candidates if media.item_key not in hidden))
        key = json.dumps(filters, sort_keys=True), limit, addresses.tobytes()
        note(reused=key in self._kept)
        if key not in self._kept:
            self._kept[key] = compute(), candidates
            if len(self._kept) > self._most:
                self._kept.popitem(last=False)
        self._kept.move_to_end(key)
        basis, items = self._kept[key][0]
        return basis, [dict(item) for item in items]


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
