"""Frozen Phase 2.4C pilot analysis. Local inputs only, aggregate outputs only."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.domains import recommend_from
from backend.domains.cold_start import ColdStart
from backend.domains.media import Media
from backend.domains.ranking import distinct_families
from . import wikidata as wd
from .adapters import WikidataMovieAdapter
from .wikidata_audit import FEATURES, TIERS, classify, signals
from .wikidata_cohorts import VOCABULARY, band, read_cohort
from .wikidata_diagnostics import qualifier, score_format

AS_OF = date(2026, 12, 23)
# ecae080:docs/agent/catalog-5000-plan.md, in acquisition order.
PINS = {
    "pilot-years.jsonl": "4f4a9fbd94498390ea63e54951b1cbe520e311591aab36cef34f85a37d19bb23",
    "pilot-years.jsonl.manifest.json": "915d561aa5fcbaf9dd85b6ca8d54078641a85bb54d40736d9755bfdebbc36e54",
    "pilot-visibility.jsonl": "e218f1b534dca734ed6231d9ae70894d2fc01a91348655afd6a7c9d2faf19fb3",
    "pilot-visibility.jsonl.manifest.json": "a4d3382e9019cd8603584313caa0f8d19d2b2d9d5d56c0121d12ddb2baac0d79",
}
PROPERTIES = dict(genres="P136", themes="P921", creators="P57", studios="P272",
                  cast="P161", family="P179", year="P577", runtime="P2047", language="P364")


def verify(directory):
    for name, expected in PINS.items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"checksum mismatch: {name}")


def released(value):
    day = wd.time_parts(value)
    if day is None:
        return False
    if value["precision"] == 9:
        return day.year < AS_OF.year
    if value["precision"] == 10:
        return (day.year, day.month) < (AS_OF.year, AS_OF.month)
    return day <= AS_OF


@dataclass
class Observation:
    item: Media
    visibility: str
    era: str
    review: bool
    chinese: bool
    statements: dict
    raw: dict
    verified: dict
    preview: dict

    def eligible(self, minimum):
        return (self.raw["year"] and (self.raw["genres"] or self.raw["themes"])
                and sum(self.raw.values()) >= minimum)

    def normalized(self):
        # QID features before a product vocabulary is applied.
        return dict(self.verified, genres=self.raw["genres"], themes=self.raw["themes"])


def observe(row, adapter, draft):
    entity = row["entity"]
    item = adapter.normalize(row, snapshot=row["provenance"]["snapshot"])
    # The frozen cohort has no titleless records. Fail closed on denominator drift.
    if item is None:
        raise ValueError("unexpected titleless pilot record")
    raw = {k: bool(wd.ids(entity, p)) for k, p in PROPERTIES.items() if k not in ("year", "runtime")}
    raw["year"] = any(map(released, wd.values(entity, "P577")))
    raw["runtime"] = any(v is not None for v in wd.values(entity, "P2047"))
    observed = signals(item, row)
    verified = {k: v is not None for k, v in observed.items()}
    statements = {
        prop: any(v is not None for v in wd.values(entity, prop))
        for prop in ("P1476", "P444", "P166")
    }
    statements["P7887"] = any(
        wd.value(snak, "P7887") is not None for st in wd.statements(entity, "P444")
        for snak in wd.array(wd.obj(st.get("qualifiers")).get("P7887"))
    )
    statements["zero_wikipedia"] = observed["wikipedia"] == 0
    preview = {}
    for field in ("genres", "themes"):
        prop = PROPERTIES[field]
        preview[field] = tuple(sorted({draft[prop][key]["term"] for key in wd.ids(entity, prop)
                                       if key in draft[prop]}))
    return Observation(item, band(entity, True), band(entity, False), bool(row["provenance"].get("review")),
                       any(k.split("-")[0] == "zh" for k, _ in wd.valid_labels(entity)),
                       statements, raw, verified, preview)


def tier(fields):
    return classify({k: True if flag else None for k, flag in fields.items()})


def summary(items):
    fields = Counter()
    for obs in items:
        fields.update(obs.statements)
        fields["review"] += obs.review
        fields["title"] += bool(obs.item.title)
        fields["zh_label"] += obs.chinese
        fields["original"] += bool(obs.item.original_title)
        for prefix, stage in (("raw", obs.raw), ("norm", obs.normalized()), ("verified", obs.verified)):
            fields[prefix + "_" + tier(stage)] += 1
            for key, value in stage.items():
                if prefix == "verified" and key not in ("genres", "themes"):
                    continue
                fields[prefix + "_" + key] += int(value)
        for key, labels in obs.preview.items():
            fields["preview_" + key] += bool(labels)
        fields["preview_genre_and_runtime"] += bool(obs.preview["genres"] and obs.item.minutes)
        fields["preview_tier1"] += tier(dict(obs.verified, **obs.preview)) == "tier1"
    keys = ["review", "title", "zh_label", "original", "P1476", "P444", "P7887", "P166", "zero_wikipedia"]
    for prefix, columns in (("raw", PROPERTIES), ("norm", FEATURES), ("verified", ("genres", "themes"))):
        keys.extend(prefix + "_" + k for k in (*columns, *TIERS))
    keys.extend(("preview_genres", "preview_themes", "preview_tier1", "preview_genre_and_runtime"))
    return dict(n=len(items), **{key: fields[key] for key in keys})


def strata(cohort, items):
    yield dict(cohort=cohort, axis="all", group="all", **summary(items))
    for axis in ("visibility", "era"):
        groups = defaultdict(list)
        for obs in items:
            groups[getattr(obs, axis)].append(obs)
        for key in sorted(groups):
            yield dict(cohort=cohort, axis=axis, group=key, **summary(groups[key]))


def thresholds(cohort, items):
    for group in ("3-9", "10-29", "30+"):
        pool = [o for o in items if o.visibility == group]
        for minimum in (0, 4, 5, 6):
            kept = [o for o in pool if not minimum or o.eligible(minimum)]
            yield dict(cohort=cohort, group=group, minimum=minimum, base=len(pool),
                       before_2000=sum(o.item.release_year < 2000 for o in kept),
                       after_review_hold=sum(not o.review for o in kept), **summary(kept))


def missing(cohort, items):
    for stage, columns, data in (("raw", PROPERTIES, [o.raw for o in items]),
                                 ("norm", FEATURES, [o.normalized() for o in items]),
                                 ("verified", FEATURES, [o.verified for o in items])):
        for first, second in combinations(columns, 2):
            yield dict(cohort=cohort, stage=stage, n=len(data), first=first, second=second,
                       first_missing=sum(not f[first] for f in data),
                       second_missing=sum(not f[second] for f in data),
                       both_missing=sum(not f[first] and not f[second] for f in data))


def providers(cohort, rows):
    counts, parsed, names = Counter(), Counter(), {}
    for row in rows:
        all_ids, good_ids = set(), set()
        for st in wd.statements(row["entity"], "P444"):
            value = wd.value(st.get("mainsnak"), "P444")
            if value is None:
                continue
            provider = qualifier(st, "P447", wd.item_id, set()) or "unknown"
            all_ids.add(provider)
            if score_format(value):
                good_ids.add(provider)
            label = wd.label(row["referenced"].get(provider, {}), ("en", "zh", "mul"))
            if label:
                names[provider] = label
        counts.update(all_ids)
        parsed.update(good_ids)
    for key in sorted(counts, key=lambda k: (-counts[k], k)):
        yield dict(cohort=cohort, provider=key, label=names.get(key, ""),
                   raw_films=counts[key], parsed_films=parsed[key])

def inventory(cohorts, draft):
    """Include even suppressed statements. Count each property and ID once per film."""
    labels = defaultdict(lambda: defaultdict(set))
    counts = defaultdict(Counter)
    for cohort, rows in cohorts.items():
        for row in rows:
            for prop in ("P136", "P921"):
                entity = row["entity"]
                active = set(wd.ids(entity, prop))
                keys = {wd.item_id(wd.value(s.get("mainsnak"), prop))
                        for s in entity["claims"].get(prop, [])}
                for key in keys - {None}:
                    pair = prop, key
                    counts[pair][cohort] += 1
                    counts[pair][cohort + "_active"] += key in active
                    for code, name in wd.valid_labels(row["referenced"].get(key, {})):
                        labels[pair][code].add(name)

    def order(pair):
        return pair[0], -(counts[pair]["A"] + counts[pair]["B"]), pair[1]

    for pair in sorted(counts, key=order):
        prop, key = pair
        entry = draft[prop].get(key, {})
        names = {lang: sorted(values) for lang, values in labels[pair].items()}
        yield dict(property=prop, qid=key, **{k: counts[pair][k] for k in ("A", "B", "A_active", "B_active")},
                   status=entry.get("status", "unmapped"), term=entry.get("term", ""),
                   labels=names)


def ranking(cohort, observations):
    """Separate approved-only era control and in-memory, explicitly unapproved preview."""
    pool = [o for o in observations if not o.review]
    for mode in ("verified", "preview"):
        items = [o.item if mode == "verified" else replace(o.item, **o.preview) for o in pool]
        if any(m.quality_prior is not None or m.rating_count is not None for m in items):
            raise ValueError("unexpected rating input")
        for strategy in ("prior_distinct", "cold"):
            shown = set()
            for cap in (None, 90, 120, 150):
                filters = dict(domain="movie", themes=[])
                if cap:
                    filters["max_minutes"] = cap
                policy = ColdStart(salt=json.dumps(filters, sort_keys=True))
                options = (dict(score=policy.score, rerank=policy.rerank) if strategy == "cold"
                           else dict(rerank=distinct_families))
                hits = recommend_from(catalog=lambda: items, filters=filters, excluded=[], limit=10, **options)
                valid = {m.item_key: m for m in items if not cap or m.minutes and m.minutes <= cap}
                chosen = [valid[h["item_key"]] for h in hits]
                if (len({m.family_id or m.item_key for m in chosen}) != len(hits)
                        or len(hits) != min(10, len({m.family_id or m.item_key for m in valid.values()}))):
                    raise ValueError("ineligible, incomplete or duplicate ranking")
                shown.update(m.item_key for m in chosen)
                known = [set(m.genres) for m in chosen if m.genres]
                distances = [1 - len(a & b) / len(a | b) for a, b in combinations(known, 2)]
                yield dict(cohort=cohort, mode=mode, strategy=strategy, cap=cap or "open",
                           eligible=len(valid), returned=len(hits), cumulative_unique=len(shown),
                           decades=len({m.release_year // 10 for m in chosen if m.release_year}),
                           known=len(known), distinct_genres=len(set().union(*known)),
                           eligible_genres=len({g for m in valid.values() for g in m.genres}),
                           pairs=len(distances), ild=round(sum(distances)/len(distances), 5) if distances else "")


def tables(directory):
    verify(directory)
    mapping = wd.Vocabulary.load(VOCABULARY)
    draft = json.loads(VOCABULARY.read_text(encoding="utf-8"))
    adapter = WikidataMovieAdapter(mapping)
    groups = {}
    seen = set()
    outputs = defaultdict(list)
    for key, filename in (("A", "pilot-years.jsonl"), ("B", "pilot-visibility.jsonl")):
        rows, _, identities = read_cohort(directory / filename, visibility=key == "B")
        if seen.intersection(identities):
            raise ValueError("overlap between cohorts")
        seen.update(identities)
        groups[key] = rows
        items = [observe(row, adapter, draft) for row in rows]
        for name, function in (("coverage", strata), ("thresholds", thresholds),
                               ("missing", missing), ("ranking", ranking)):
            outputs[name].extend(function(key, items))
        outputs["providers"].extend(providers(key, rows))
    outputs["vocabulary"].extend(inventory(groups, draft))
    return outputs


def publish(outputs, destination):
    if destination.exists():
        raise ValueError("use a new report directory")
    with TemporaryDirectory(dir=destination.parent) as directory:
        stage = Path(directory) / "aggregates"
        stage.mkdir()
        for name, rows in outputs.items():
            with (stage / (name + ".json")).open("x", newline="\n", encoding="utf-8") as stream:
                # One line per aggregate for reviewable diffs.
                entries = (json.dumps(row, ensure_ascii=False, allow_nan=False) for row in rows)
                stream.write("[\n  " + ",\n  ".join(entries) + "\n]\n")
        stage.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="read-only pilot directory from ecae080")
    parser.add_argument("output", type=Path, help="new directory for aggregate JSON files")
    args = parser.parse_args()
    publish(tables(args.data), args.output)
