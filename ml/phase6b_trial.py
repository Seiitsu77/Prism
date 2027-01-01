"""Local Phase 6B experiment. Only run_trial is for handoff, never a service endpoint."""

from dataclasses import dataclass

from backend.domains.evidence_v3 import Annotation, project
from backend.domains.media import Media, Provenance
from backend.domains.semantic_v3 import ExactVectors, experiment

SNAPSHOT = "synthetic-prism-6b-v1"
_PREFIX = "movie:synthetic:"
_REFERENCE = _PREFIX + "f2"
_METHOD = "editorial-6b-v1"
_CODES = {"payoff": (1, 0), "chase": (0, 1)}
_FIELDS = {"pacing": ("slow", "fast"), "narrative": tuple(_CODES)}


@dataclass(frozen=True)
class _Film:
    id: str
    zh: str
    en: str
    year: int
    minutes: int
    pacing: str | None
    narrative: str | None
    premise_zh: str | None
    premise_en: str | None


# Approved synthetic fixture only. No synopsis or translated title enters Media.
_FILMS = (
    _Film("f2", "潮汐档案", "Tide Archive", 2019, 118, "slow", "payoff",
          "档案员对照几个月的潮汐日志，早先的笔误后来成为线索。",
          "An archivist compares months of tide logs. Early slips of the pen become clues."),
    _Film("b1", "静水索引", "Stillwater Index", 2021, 98, "slow", "payoff",
          "编目员逐周整理渡口来信，先前错位的页码慢慢显出联系。",
          "A clerk sorts ferry letters week by week. Misplaced page numbers gradually connect."),
    _Film("b2", "零点急件", "Midnight Dispatch", 2021, 98, "fast", "chase",
          "发车铃一响，骑手立刻追赶送错的邮车。",
          "At the first bell, a rider races after a misrouted mail truck."),
    _Film("b3", "失拍一秒", "A Beat Missing", 2021, 98, "fast", "payoff",
          "开场直播就断了一秒。导播立刻追查，开头两次不起眼的杂音后来都派上用场。",
          "A live broadcast drops a second as the film opens. The director investigates at once. Two faint noises from the opening matter later."),
    _Film("b4", "长夜回铃", "Long Night Callback", 2021, 124, "fast", "payoff",
          "开场电话就被切断，接线员马上追查，先前的停顿后来成为线索。",
          "The first call cuts out. An operator investigates immediately. An early pause becomes a clue."),
    _Film("b5", "雾站", "Fog Station", 2021, 98, None, None, None, None),
)
_CATALOG = tuple(Media(item_key=_PREFIX + f.id, title=f.en, release_year=f.year, minutes=f.minutes,
                       genres=("mystery", "thriller"), provenance=Provenance(SNAPSHOT)) for f in _FILMS)
_NOTES = tuple(
    Annotation(_PREFIX + f.id, SNAPSHOT, dim, getattr(f, dim), "fact", f"{f.id}.{dim}", _METHOD)
    for f in _FILMS for dim in _FIELDS if getattr(f, dim) is not None
)


def _validate(state):
    if (type(state) is not dict or set(state) != {"liked", "max_minutes", "taste", "tonight", "evidence"}
            or state["liked"] not in ([], ["f2"])
            or type(state["max_minutes"]) is not int or state["max_minutes"] <= 0
            or any(type(state[name]) is not bool for name in ("taste", "tonight", "evidence"))):
        raise ValueError("expected the fixed synthetic trial state")


def _reviewed(notes, items):
    by_field = {}
    for note in notes:
        item = items.get(note.item_key)
        if (not item or note.snapshot != SNAPSHOT or note.method_version != _METHOD
                or note.origin != "fact" or note.value not in _FIELDS.get(note.dimension, ())
                or note.locator != f"{item.external_id}.{note.dimension}"):
            raise ValueError("invalid or stale trial annotation")
        if by_field.setdefault((note.item_key, note.dimension), note) != note:
            raise ValueError("conflicting trial annotations")
    return by_field


def _trial(state, *, catalog=_CATALOG, notes=_NOTES, revoked=frozenset()):
    """Private test seam for order, conflict and (locator, purpose) withdrawal checks."""
    _validate(state)
    items = {}
    for movie in catalog:
        if movie.provenance.snapshot != SNAPSHOT or items.setdefault(movie.item_key, movie) != movie:
            raise ValueError("stale or conflicting trial film")
    if _REFERENCE not in items:
        raise ValueError("missing trial reference")
    facts = _reviewed(notes, items) if state["evidence"] else {}

    def value(key, dimension, purpose):
        note = facts.get((key, dimension))
        if note and (note.locator, purpose) not in revoked:
            return note.value
        return None

    active = frozenset(_PREFIX + code for code in state["liked"])
    # The reference is outside the candidate pool even after Like is undone.
    pool = [m for k, m in items.items() if k != _REFERENCE
            and (not state["tonight"] or value(k, "pacing", "filter") == "fast")]
    cap = state["max_minutes"]
    channel = None
    if state["taste"] and _REFERENCE in active and state["evidence"]:
        # V3 enforces the cap. Only create a channel when there is a usable pair.
        keys = [_REFERENCE, *(m.item_key for m in pool if m.minutes and m.minutes <= cap)]
        vectors = {k: _CODES[label] for k in keys if (label := value(k, "narrative", "rank"))}
        if _REFERENCE in vectors and len(vectors) > 1:
            channel = ExactVectors(SNAPSHOT, "trial-narrative-v1", "semantic", vectors)

    slate = experiment(catalog=pool, snapshot=SNAPSHOT, liked=[items[k] for k in active],
                       filters={"domain": "movie", "themes": [], "max_minutes": cap},
                       limit=10, excluded=[], diversify=False, channel=channel, share=.5 if channel else 0)
    rows = project(slate, snapshot=SNAPSHOT, active_likes=active, allowed_keys=frozenset(items),
                   annotations=(n for n in facts.values() if (n.locator, "explain") not in revoked))
    return {"snapshot": SNAPSHOT, "order": [d.item.external_id for d in slate.decisions],
            "likes": sorted(slate.likes), "rows": rows}


def run_trial(state: dict) -> dict:
    """Rebuild from trusted, current session flags. No text, prior response or cached vector input."""
    return _trial(state)
