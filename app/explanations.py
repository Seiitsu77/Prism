"""Why an item is on the current list. docs/agent/phase4-api-proposal.md

Nobody guesses here, neither a model nor a template. A reason is the arithmetic that put the item there: it is done
again with the versions, conditions and likes that the list itself has on record, and left out if it does not come to
the same. What was withdrawn since is no reason any more, however true it was.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.errors import ItemUnavailable
from app.schemas import LIMIT_FIELD
from app.session import SessionState, Signals, Snapshot

if TYPE_CHECKING:
    from app.catalog.serving import Known, PostgresCatalog
    from app.personalization.engine import PersonalizedEngine

# What somebody did counts before what they asked for, and both before what we thought of ourselves.
_FIRST = ("preference", "filters", "exploration")


class Explainer:
    """Without a catalogue in the database there are only the conditions to go by, and those are in the list."""

    def __init__(self, catalog: PostgresCatalog | None = None, personal: PersonalizedEngine | None = None) -> None:
        self._catalog, self._personal = catalog, personal

    def explain(self, state: SessionState, item_key: str, *, compare: bool = False) -> dict[str, Any]:
        """`item_key` has to be on the current list. Raises ItemUnavailable if it cannot be shown any more.

        `compare` sets a film next to the liked one of a reason. That is no evidence, and it had no part in the ranking.
        """
        shown, signals = state.current, Signals.of(state.active)
        reasons: list[dict[str, Any]] = []
        if self._catalog and shown.identity.catalog_revision is not None:
            keys = {*signals.liked, *(item.item_key for item in shown.items)}
            known = self._catalog.known(keys, shown.identity.catalog_revision, state.locale)
            if known.shown.get(item_key) is None:
                raise ItemUnavailable()
            if self._personal:
                reasons += self._personal.reasons(shown, item_key, signals, known)
                if compare:
                    reasons = [one | {"comparison": found} if (found := _compared(one, item_key, known)) else one for one in reasons]
        reasons += _asked_for(shown, item_key)
        kinds = {reason["kind"] for reason in reasons}
        return {"snapshot_id": shown.snapshot_id, "item_key": item_key,
                "category": next((kind for kind in _FIRST if kind in kinds), "none"), "reasons": reasons}


def reason(kind: str, *evidence: tuple[str, Any], reference: dict[str, str] | None = None) -> dict[str, Any]:
    return {"kind": kind, "reference": reference,
            "evidence": [{"field": field, "values": list(values)} for field, values in evidence]}


def _compared(one: dict[str, Any], item_key: str, known: Known) -> dict[str, Any] | None:
    liked = one["reference"] and one["reference"]["item_key"]
    if one["kind"] != "preference" or not liked or known.shown.get(liked) is None:
        return None
    pick, other = known.records.get(item_key), known.records.get(liked)
    if not pick or not other or not pick.domain == other.domain == "movie":
        return None
    return {"pick_only": sorted({*pick.genres} - {*other.genres}), "liked_only": sorted({*other.genres} - {*pick.genres}),
            "minutes_delta": pick.minutes - other.minutes if pick.minutes and other.minutes else None}


def _asked_for(shown: Snapshot, item_key: str) -> list[dict[str, Any]]:
    """The conditions that the item meets. Every one of them was checked before anything was ranked."""
    filters = shown.filters
    item = next(item for item in shown.items if item.item_key == item_key)
    evidence: list[tuple[str, Any]] = []
    if filters.themes and item.evidence:
        evidence.append(("themes", item.evidence))
    if filters.length_limit is not None:
        evidence.append((LIMIT_FIELD[filters.domain], [filters.length_limit]))
    if shown.avoided and filters.domain == "movie":
        evidence.append(("avoided", shown.avoided))
    return [reason("filters", *evidence)] if evidence else []
