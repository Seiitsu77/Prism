"""Offline synthetic identity and permitted-use audit. No external inputs or persistence."""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from types import MappingProxyType

from backend.domains.media import clean

SNAPSHOT = "prism-6a-synth-v1"


@dataclass(frozen=True)
class Film:
    titles: tuple[str, ...]
    year: int
    minutes: int


FILMS = {
    "F1": Film(("Tide Archive", "潮汐档案"), 2001, 104),
    "F2": Film(("Tide Archive", "潮汐档案"), 2019, 118),
    "F3": Film(("Glass Ferry", "玻璃渡船"), 2020, 92),
    "F4": Film(("Glass Ferry", "玻璃渡船"), 2020, 109),
    "F5": Film(("Paper Orbit", "纸上轨道"), 2023, 97),
}


@dataclass(frozen=True)
class SyntheticRecord:
    # A delivery number labels a test case. It is never an identity or an entitlement.
    delivery: int = field(compare=False)
    source: str
    upstream: int
    revision: int = 1
    namespace: str = SNAPSHOT
    key: str | None = None
    verified: bool = False
    title: str | None = None
    year: int | None = None
    minutes: int | None = None
    edition: str | None = None
    bundle: tuple[str, ...] = ()
    # Equality compares headers only. Text is checked separately after permission.
    body: str = field(default="", repr=False, compare=False)
    confirmed: bool = False
    spoiler: bool = False
    attribution: str | None = None

    def __post_init__(self):
        if self.source not in {"synth-community", "synth-third-party", "synth-self", "synth-plot", "synth-product"}:
            raise ValueError("synthetic fixtures only")
        if any(type(n) is not int or n <= 0 for n in (self.delivery, self.upstream, self.revision)):
            raise ValueError("expected positive fixture counters")
        if any(type(v) is not bool for v in (self.verified, self.confirmed, self.spoiler)):
            raise ValueError("expected explicit fixture flags")

    @property
    def record_id(self):
        return self.source, self.upstream, self.revision


def _manifest():
    """Reviewed synthetic originals and maximum purposes, independent of incoming deliveries."""
    first = SyntheticRecord(1, "synth-community", 101, key="F1", verified=True, year=2001,
                            body="前半段很慢，但伏笔回收真过瘾")
    third = SyntheticRecord(8, "synth-third-party", 109, key="F5", verified=True, year=2023)
    personal = SyntheticRecord(9, "synth-self", 102, key="F2", verified=True, year=2019,
                               body="喜欢伏笔回收，但今晚不想看慢热的", confirmed=True)
    plot = SyntheticRecord(10, "synth-plot", 103, key="F1", verified=True, year=2001,
                           body="最后一卷录音来自未来的灯塔", spoiler=True,
                           attribution="虚构资料馆 · 潮汐档案 · v1")
    reviewed = (
        (first, ("aggregate",)),
        (third, ()),  # Identity only. No text access, including during duplicate checks.
        (personal, ("session_preference", "tonight_constraint")),
        (plot, ("attributed_display",)),
        (replace(personal, delivery=19, upstream=519, body="今晚不想看慢热的"), ()),
        # Independently cleared test reviews outside the original ten deliveries.
        (replace(first, delivery=15, upstream=515), ("aggregate",)),
        (replace(first, delivery=16, upstream=516, body=first.body + "！"), ("aggregate",)),
    )
    return MappingProxyType({record.record_id: (record, purposes) for record, purposes in reviewed})


_REVIEWED = _manifest()


def fixture():
    first, third, personal, plot = (replace(_REVIEWED[key][0]) for key in (
        ("synth-community", 101, 1), ("synth-third-party", 109, 1),
        ("synth-self", 102, 1), ("synth-plot", 103, 1)))
    records = (
        first, replace(first, delivery=2),
        SyntheticRecord(3, "synth-community", 104, title="Tide Archive"),
        SyntheticRecord(4, "synth-community", 105, title="Glass Ferry", year=2020),
        SyntheticRecord(5, "synth-community", 106, key="F1", verified=True, year=2019),
        SyntheticRecord(6, "synth-product", 107, bundle=("F1", "F2"), body="盒子坏了"),
        SyntheticRecord(7, "synth-community", 108, title="North Pier Almanac", year=1980),
        third, personal, plot,
    )
    # Only explicit local fixture grants. Replaying with an empty ledger grants nothing.
    grants = {first.record_id: "aggregate", plot.record_id: "attributed_display",
              personal.record_id: frozenset({"session_preference", "tonight_constraint"})}
    return records, grants


def identify(row):
    """Return diagnostic candidates separately from the sole verified work, if any."""
    if row.bundle or row.source == "synth-product":
        return "product_excluded", "bundle" if row.bundle else "product", [], None
    title = clean(row.title).casefold() if row.title else None
    candidates = [k for k, film in FILMS.items() if title and title in {t.casefold() for t in film.titles}
                  and (row.year is None or row.year == film.year)]
    if row.namespace != SNAPSHOT:
        return "unmatched", "foreign_namespace", [], None
    if row.edition is not None:
        return "edition_review", "cut_not_verified", candidates, None
    if row.verified:
        film = FILMS.get(row.key)
        if not film:
            return "unmatched", "unknown_key", [], None
        if row.year is not None and row.year != film.year:
            return "conflict", "year_disagrees", [], None
        if row.title is not None and row.key not in candidates:
            return "conflict", "title_disagrees", [], None
        if row.minutes is not None and row.minutes != film.minutes:
            return "edition_review", "runtime_disagrees", [], None
        return "matched", "verified_key", [], row.key
    if len(candidates) > 1:
        reason = "same_year_title" if len({FILMS[k].year for k in candidates}) == 1 else "multiple_years"
        return "ambiguous", reason, candidates, None
    if candidates:
        return "candidate", "verification_required", candidates, None
    return "unmatched", "no_candidate", [], None


def _approved_uses(key, grant):
    """The caller supplies current consent, which can only narrow the trusted review."""
    if key not in _REVIEWED:
        return []
    choices = frozenset({grant}) if type(grant) is str else grant
    approved, maximum = _REVIEWED[key]
    if type(choices) is not frozenset or not choices.issubset(maximum):
        return []
    if choices == {"aggregate"}:
        return ["community_experience"]
    if choices == {"attributed_display"}:
        return ["work_fact"]
    return [use for use in maximum if use in choices] if approved.confirmed else []


def permitted(row, grant):
    """Compare exact approved content only after checking permission. None denotes a conflict."""
    selected = _approved_uses(row.record_id, grant)
    if not selected:
        return []
    approved = _REVIEWED[row.record_id][0]
    if row != approved or row.body != approved.body:
        return None
    return selected


class AuditState:
    """One synthetic replay stream. Retain metadata and conflict decisions, never review bodies."""

    def __init__(self):
        self.groups = defaultdict(list)
        self.conflicts = set()
        self.checked = set()

    def receive(self, records, grants):
        for row in records:
            if type(row) is not SyntheticRecord:
                raise ValueError("synthetic fixtures only")
            key = row.record_id
            # Supplying body explicitly prevents dataclasses.replace from reading it.
            header = replace(row, body="")
            group = self.groups[key]
            if group and group[0] != header:
                self.conflicts.add(key)
            group.append(header)
            if key in self.conflicts or identify(header)[3] is None:
                continue
            if key in _REVIEWED and header != _REVIEWED[key][0]:
                self.conflicts.add(key)
                continue
            actions = permitted(row, grants.get(key))
            if actions is None:
                self.conflicts.add(key)
            elif actions:
                self.checked.add(key)

    def uses(self, key, grants):
        if key not in self.checked or key in self.conflicts:
            return []
        selected = _approved_uses(key, grants.get(key))
        if not selected:
            self.checked.discard(key)
        return selected


def audit(records, grants, *, state=None):
    """Rebuild all counts from the stream on every call, including empty revocation batches."""
    if state is None:
        state = AuditState()
    state.receive(records, grants)
    groups = state.groups
    cases = []
    statuses, uses = Counter(), Counter()
    matched, community = set(), Counter()
    revisions = Counter(key[:2] for key in groups)
    for key in sorted(groups):
        batch = sorted(groups[key], key=lambda r: r.delivery)
        primary = batch[0]
        entry = {"case": f"R{primary.delivery}", "candidates": [], "work": None, "uses": []}
        if key in state.conflicts:
            for row in batch:
                cases.append({**entry, "case": f"R{row.delivery}", "status": "quarantined",
                              "reason": "record_key_conflict"})
            statuses["quarantined"] += 1
            continue
        if revisions[key[:2]] > 1:
            # Revision numbers are labels. No approved as-of selection can be inferred.
            status, reason, candidates, work = "revision_review", "multiple_revisions", [], None
        else:
            status, reason, candidates, work = identify(primary)
            if work and key not in _REVIEWED:
                status, reason, work = "unmatched", "unreviewed_key", None
        statuses[status] += 1
        actions = state.uses(key, grants) if work else []
        entry.update(status=status, reason=reason, candidates=candidates, work=work, uses=actions)
        if work:
            matched.add(work)
            entry["permission"] = "eligible" if actions else "no_permitted_use"
        if "community_experience" in actions:
            community[work] += 1
        if "work_fact" in actions:
            entry["display"] = {"attribution": primary.attribution, "collapsed": primary.spoiler}
        uses.update(actions)
        cases.append(entry)
        for row in batch[1:]:
            cases.append({"case": f"R{row.delivery}", "status": "duplicate", "reason": "same_record_revision",
                          "duplicate_of": entry["case"], "candidates": [], "work": None, "uses": []})

    def coverage(n):
        return {"films": n, "denominator": len(FILMS)}

    return {
        "snapshot": SNAPSHOT,
        "cases": sorted(cases, key=lambda c: (int(c["case"][1:]), c["status"])),
        "summary": {
            "raw": len(cases), "unique_keys": len(groups),
            "duplicates": sum(c["status"] == "duplicate" for c in cases),
            "statuses": dict(statuses),
            "uses": {k: uses[k] for k in ("community_experience", "work_fact",
                                          "session_preference", "tonight_constraint")},
            "identity_coverage": coverage(len(matched)), "community_coverage": coverage(len(community)),
            "community_per_film": {k: community[k] for k in FILMS},
        },
    }


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(audit(*fixture()), ensure_ascii=True, sort_keys=True, indent=2))
