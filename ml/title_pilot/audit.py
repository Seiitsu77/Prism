"""Aggregate-only audit of the approved movie snapshot."""

import hashlib
import io
import json
from collections import Counter

from .. import bilingual_titles as bt
from .. import wikidata as wd
from ..catalog_5000 import SNAPSHOT, checked_input
from ..ingest import _rows

HINTS = ("zh-hans", "zh", "zhwiki", "zh-hk", "zh-tw")
CORRECTIONS_SHA = "5c629bb7132534b013331f6e16e666c663e06621062d53e166e96f6e345e16d7"
TITLES_SHA = "07a75b3850f69fb8defeed5be51bf27b96f47df31f0865a432aa7ed8ca7cdee7"


def hints(entity):
    labels = {k.lower(): bt.clean(v) for k, v in wd.valid_labels(entity)}
    wiki = wd.obj(wd.obj(entity.get("sitelinks")).get("zhwiki"))
    if wiki.get("site", "zhwiki") == "zhwiki":
        labels["zhwiki"] = bt.clean(wiki.get("title"))
    return {code: labels[code] for code in HINTS if labels.get(code)}


def extra_titles(entity):
    yield from wd.aliases(entity)
    for value in wd.values(entity, "P1476"):
        yield wd.obj(value).get("text")
    for code, name in wd.valid_labels(entity):
        if code.lower() not in bt.MAINLAND + bt.ENGLISH:
            yield name


def image_count(entity, prop):
    # Count *all* valid statements, even if both preferred and normal exist.
    return sum(1 for claim in wd.array(wd.obj(entity.get("claims")).get(prop))
               if wd.obj(claim).get("rank") in ("normal", "preferred")
               and bt.clean(wd.value(claim.get("mainsnak"), prop)))


def audit(rows, keys, snapshot, corrections):
    seen = set()
    languages, pictures = Counter(), Counter()
    before, after = [], []
    fields = ["missing", "union", *HINTS, *("first_" + code for code in HINTS)]
    raw_hints = Counter(dict.fromkeys(fields, 0))
    fixed_hints = raw_hints.copy()
    no_clue = zhwiki = 0
    for row in rows:
        title = bt.extract(row, snapshot)
        key = title["item_key"]
        if key in seen or key not in keys:
            raise ValueError("duplicate or unapproved key")
        seen.add(key)
        fixed = dict(title, title_zh_cn=corrections.get(key, title["title_zh_cn"]))
        before.append(title)
        after.append(fixed)
        entity = row["entity"]
        languages.update({k.lower() for k, v in wd.valid_labels(entity) if bt.clean(v)})
        clues = hints(entity)
        zhwiki += "zhwiki" in clues
        for record, counts in ((title, raw_hints), (fixed, fixed_hints)):
            if not record["title_zh_cn"]:
                counts["missing"] += 1
                counts.update(clues.keys())
                if clues:
                    counts["union"] += 1
                    counts["first_" + next(iter(clues))] += 1
        if not fixed["title_zh_cn"] and not fixed["title_en"] and not clues:
            no_clue += not any(bt.clean(v) for v in extra_titles(entity))
        flags = []
        for prop in ("P3383", "P18"):
            n = image_count(entity, prop)
            pictures[prop + "_statements"] += n
            pictures[prop + "_films"] += bool(n)
            flags.append(n > 0)
        pictures["both"] += all(flags)
        pictures["either"] += any(flags)

    if not seen or seen != keys or not corrections.keys() <= keys:
        raise ValueError("catalog keys differ")
    bundle = dict(schema_version=1, source="wikidata", snapshot=snapshot,
                  items=sorted(after, key=lambda r: r["item_key"]))
    payload = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")) + "\n"
    return dict(n=len(seen), before=bt.coverage(before), after=bt.coverage(after),
                titles_sha256=hashlib.sha256(payload.encode()).hexdigest(),
                hints_before=raw_hints, hints_after=fixed_hints, no_clue=no_clue,
                pictures=pictures, languages=languages, zhwiki=zhwiki)


def run(source):
    if source.name != "catalog-5000.jsonl":
        raise ValueError("expected approved acquisition")
    overrides = (bt.RAW / "phase26b/corrections.json").read_bytes()
    if hashlib.sha256(overrides).hexdigest() != CORRECTIONS_SHA:
        raise ValueError("correction snapshot changed")
    with source.open("rb") as raw:
        checked_input(source, raw)
        keys = bt.catalog_keys()
        changes = bt.corrections(json.loads(overrides, object_pairs_hook=wd.distinct_keys),
                                 SNAPSHOT, keys)
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            result = audit((row for _, row in _rows(stream, "wikidata")), keys, SNAPSHOT, changes)
    if result["titles_sha256"] != TITLES_SHA:
        raise ValueError("2.6B titles mismatch")
    return result
