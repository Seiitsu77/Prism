"""Local synthetic 6C replay. Only run_trial is shared with the advisor."""

from backend.domains.evidence_v3 import VERSION, Annotation
from ml import phase6b_trial as base


def _check_slate(slate, state, eligible):
    """Check the one-to-one mapping before attaching any direct preference."""
    if not isinstance(slate, dict) or slate.keys() != {"snapshot", "order", "likes", "rows"}:
        raise ValueError("invalid 6B result")
    order, rows = slate["order"], slate["rows"]
    likes = [base._REFERENCE] if state["liked"] else []
    if (slate["snapshot"] != base.SNAPSHOT or slate["likes"] != likes
            or type(order) is not list or type(rows) is not list
            or len(order) != len(rows) or len(order) != len(eligible)
            or not all(type(code) is str for code in order) or set(order) != eligible):
        raise ValueError("incomplete or stale 6B slate")
    for rank, (code, row) in enumerate(zip(order, rows), 1):
        if (not isinstance(row, dict) or row.get("snapshot") != base.SNAPSHOT
                or row.get("version") != VERSION or row.get("item_key") != base._PREFIX + code
                or not isinstance(row.get("selection"), dict)
                or type(row["selection"].get("rank")) is not int or row["selection"]["rank"] != rank):
            raise ValueError("misaligned 6B evidence")


def _trial(state, variant, *, catalog=base._CATALOG, notes=base._NOTES, revoked=frozenset()):
    """Private fixture overrides allow isolated counterfactual and permission tests."""
    base._validate(state)
    if state["max_minutes"] != 110 or type(variant) is not str or variant not in ("control", "direct"):
        raise ValueError("expected the fixed 6C limit and variant")

    catalog = tuple(catalog)
    items = {m.item_key: m for m in catalog}
    if len(items) != len(catalog) or items.keys() != {m.item_key for m in base._CATALOG}:
        raise ValueError("unexpected, duplicate or missing film")

    # No reference annotation is needed for a cold slate, even for comparisons.
    current = []
    if state["evidence"]:
        for note in notes:
            if not isinstance(note, Annotation):
                raise ValueError("expected a 6B annotation")
            if state["liked"] or note.item_key != base._REFERENCE:
                current.append(note)
    slate = base._trial(state, catalog=catalog, notes=current, revoked=revoked)
    facts = base._reviewed(current, items)

    def authorized(key, dimension, purpose):
        fact = facts.get((key, dimension))
        if fact and (fact.locator, purpose) not in revoked:
            return fact.value
        return None

    # The fixed pool fits in 6B's limit. Check completeness without adding any film.
    eligible = {m.external_id for key, m in items.items()
                if key != base._REFERENCE and m.minutes and m.minutes <= state["max_minutes"]
                and (not state["tonight"] or authorized(key, "pacing", "filter") == "fast")}
    _check_slate(slate, state, eligible)

    direct = variant == "direct" and not state["liked"] and state["taste"] and state["evidence"]
    matches, rest = [], []
    for code in slate["order"]:
        if direct and authorized(base._PREFIX + code, "narrative", "rank") == "payoff":
            matches.append(code)
        else:
            rest.append(code)
    return {"snapshot": base.SNAPSHOT, "variant": variant, "base": slate,
            "order": matches + rest, "matches": matches}


def run_trial(state: dict, variant: str) -> dict:
    """Apply one stable partition to an intact 6B result using trusted session flags."""
    return _trial(state, variant)
