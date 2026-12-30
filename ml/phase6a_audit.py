"""Offline synthetic identity and permitted-use audit. No external inputs or persistence."""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace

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
    body: str = field(default="", repr=False)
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


def fixture():
    first = SyntheticRecord(1, "synth-community", 101, key="F1", verified=True, year=2001,
                            body="前半段很慢，但伏笔回收真过瘾")
    personal = SyntheticRecord(9, "synth-self", 102, key="F2", verified=True, year=2019,
                               body="喜欢伏笔回收，但今晚不想看慢热的", confirmed=True)
    plot = SyntheticRecord(10, "synth-plot", 103, key="F1", verified=True, year=2001,
                           body="最后一卷录音来自未来的灯塔", spoiler=True,
                           attribution="虚构资料馆 · 潮汐档案 · v1")
    records = (
        first, replace(first, delivery=2),
        SyntheticRecord(3, "synth-community", 104, title="Tide Archive"),
        SyntheticRecord(4, "synth-community", 105, title="Glass Ferry", year=2020),
        SyntheticRecord(5, "synth-community", 106, key="F1", verified=True, year=2019),
        SyntheticRecord(6, "synth-product", 107, bundle=("F1", "F2"), body="盒子坏了"),
        SyntheticRecord(7, "synth-community", 108, title="North Pier Almanac", year=1980),
        SyntheticRecord(8, "synth-third-party", 109, key="F5", verified=True, year=2023),
        personal, plot,
    )
    # Only explicit local fixture grants. Replaying with an empty ledger grants nothing.
    grants = {first.record_id: "aggregate", personal.record_id: "session", plot.record_id: "attributed_display"}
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


def permitted(row, grant):
    """Only called for a verified work. No raw text or preference values leave the simulation."""
    if row.source == "synth-community" and grant == "aggregate" and clean(row.body):
        return ["community_experience"]
    if row.source == "synth-self" and grant == "session" and row.confirmed:
        uses = []
        clauses = {clean(part).removeprefix("但") for part in row.body.split("，")}
        if "喜欢伏笔回收" in clauses:
            uses.append("session_preference")
        if "今晚不想看慢热的" in clauses:
            uses.append("tonight_constraint")
        return uses
    if row.source == "synth-plot" and grant == "attributed_display":
        expected = f"虚构资料馆 · {FILMS[row.key].titles[1]} · v{row.revision}"
        if row.attribution == expected and clean(row.body):
            return ["work_fact"]
    return []


def audit(records, grants):
    """Group before matching so a conflicting delivery invalidates the entire record key."""
    groups = defaultdict(list)
    for row in records:
        if type(row) is not SyntheticRecord:
            raise ValueError("synthetic fixtures only")
        groups[row.record_id].append(row)
    cases = []
    statuses, uses = Counter(), Counter()
    matched, community = set(), Counter()
    revisions = Counter(key[:2] for key in groups)
    for key in sorted(groups):
        batch = sorted(groups[key], key=lambda r: r.delivery)
        primary = batch[0]
        entry = {"case": f"R{primary.delivery}", "candidates": [], "work": None, "uses": []}
        if any(row != primary for row in batch):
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
        statuses[status] += 1
        actions = permitted(primary, grants.get(key)) if work else []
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
