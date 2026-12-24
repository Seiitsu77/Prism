"""Deterministic sampling, blind inputs, and synthetic-only smoke fixtures."""

import hashlib
import json
import random
import unicodedata
from collections import Counter

from .. import bilingual_titles as bt
from .. import wikidata as wd
from .audit import extra_titles, hints

SYNTHETIC = "synthetic-prism27"
TARGETS = {"both": 100, "en_only": 50, "missing": 50}
SEED = 27
FIELDS = {"title_en", "year", "director", "candidates"}


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(compact(value).encode()).hexdigest()


def norm(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def blind_form(value):
    # Also catch punctuation, hidden formatting and variation selectors in aliases.
    return "".join(c for c in norm(value) if unicodedata.category(c)[0] in "LNS")


def validate(rows):
    if not 1 <= len(rows) <= 200:
        raise ValueError("expected 1..200 cases")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"case_id", "stratum", "input", "accepted"}:
            raise ValueError("invalid case fields")
        key = bt.clean(row["case_id"])
        if not key or key in seen or key != row["case_id"] or not bt.clean(row["stratum"]):
            raise ValueError("missing or duplicate identity")
        seen.add(key)
        data = row["input"]
        if not isinstance(data, dict) or set(data) != FIELDS:
            raise ValueError("only public title fields allowed")
        if any(data[k] is not None and (not bt.clean(data[k]) or len(data[k]) > 300) for k in ("title_en", "director")):
            raise ValueError("invalid text")
        year = data["year"]
        if year is not None and (type(year) is not int or not 1800 <= year <= 2100):
            raise ValueError("invalid year")
        clues, answers = data["candidates"], row["accepted"]
        if not isinstance(clues, list) or len(clues) > 8 or not all(bt.clean(v) and len(v) <= 300 for v in clues):
            raise ValueError("invalid clues")
        if not clues and not data["title_en"]:
            raise ValueError("unidentifiable")
        if answers is not None:
            if not isinstance(answers, list) or not answers or not all(map(bt.clean, answers)):
                raise ValueError("invalid reference")
            visible = [*clues, data["title_en"], data["director"], str(year) if year else None]
            if any(blind_form(a) in blind_form(t) for a in answers for t in visible if t):
                raise ValueError("reference leaked into input")


def features(row, snapshot):
    """For approved rows only. Never called by the real-data audit."""
    record = bt.extract(row, snapshot)
    entity = row["entity"]
    dates = (wd.time_parts(v) for v in wd.values(entity, "P577"))
    year = min((d.year for d in dates if d and 1800 <= d.year <= 2100), default=None)
    director = next(wd.names(entity, wd.obj(row.get("referenced")), "P57"), None)
    clues = [*hints(entity).values(), *extra_titles(entity)]
    return dict(**record, candidates=clues, year=year, director=bt.clean(director))


def freeze(records, excluded):
    pools = {k: [] for k in TARGETS}
    skipped, seen = Counter(), set()
    for record in records:
        key = record["item_key"]
        if key in seen:
            raise ValueError("duplicate key")
        seen.add(key)
        if key in excluded:
            skipped["corrected"] += 1
            continue
        en, cn = record["title_en"], record["title_zh_cn"]
        if cn and not en:
            skipped["cn_only"] += 1
            continue
        group = "both" if cn else "en_only" if en else "missing"
        answer = norm(cn) if cn else None
        hidden = blind_form(cn) if cn else None
        if cn and hidden in blind_form(en):
            skipped["leak"] += 1
            continue
        director = record["director"]
        if hidden and director and hidden in blind_form(director):
            director = None
        distinct = {}
        for value in record["candidates"]:
            if (name := bt.clean(value)) and name != en:
                distinct.setdefault(norm(name), name)
        # Record only the unblinded exact lookup baseline, never the answers in input.
        lookup = bool(answer and answer in distinct)
        clues = [v for v in distinct.values() if not hidden or hidden not in blind_form(v)][:8]
        if not en and not clues:
            skipped["unidentifiable"] += 1
            continue
        year = record["year"]
        if hidden and year and hidden in str(year):
            year = None
        data = dict(title_en=en, year=year, director=director, candidates=clues)
        case = dict(case_id=key, stratum=group, input=data, accepted=[cn] if cn else None)
        pools[group].append((case, lookup))

    rng = random.Random(SEED)
    selected = []
    sizes = {}
    for group, limit in TARGETS.items():
        pool = sorted(pools[group], key=lambda pair: pair[0]["case_id"])
        sizes[group] = min(len(pool), limit)
        selected.extend(rng.sample(pool, sizes[group]))
    rng.shuffle(selected)
    rows = [case for case, _ in selected]
    if rows:
        validate(rows)
    return dict(seed=SEED, sizes=sizes, skipped=dict(skipped), cases=rows,
                unblinded_lookup=dict(matches=sum(hit for _, hit in selected), n=sizes["both"]),
                sample_sha256=digest(rows))


def approved_sample(rows, keys, snapshot, corrections):
    """Pure sampling step for the authorized local pilot. No transport."""
    records = [features(row, snapshot) for row in rows]
    if {r["item_key"] for r in records} != keys or not corrections.keys() <= keys:
        raise ValueError("catalog keys differ")
    return freeze(records, corrections)


def synthetic():
    """Mechanical coverage fixture, unsuitable for assessing translation quality."""
    records = []
    for i in range(240):
        cn = f"纸月观测台第{i}站" if i < 120 else None
        en = f"Paper Moon Station {i}" if i < 180 else None
        records.append(dict(item_key=f"movie:wikidata:Q{900001+i}", title_en=en, title_zh_cn=cn,
                            year=1980 + i % 40, director=None, candidates=[cn, f"雨色月台{i}号"]))
    return freeze(records, set())


def smoke(path):
    # Only the two supplied fictional cases, even if a file claims to be synthetic.
    payload = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(payload).hexdigest() != "018da641fe69fc94d4b7b8a7bae9bc9fd4b04add105f33ebb9268cfac98fd3d5":
        raise ValueError("unknown smoke fixture")
    rows = json.loads(payload)
    validate(rows)
    for i, row in enumerate(rows):
        row["case_id"] = f"movie:wikidata:Q{900001+i}"
    return rows
