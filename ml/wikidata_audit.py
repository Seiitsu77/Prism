"""Local Wikidata review queue and metadata audit. No serving or network access."""

import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from . import wikidata as wd
from .adapters import WikidataMovieAdapter
from .ingest import _rows
from .wikidata_diagnostics import award_count, editions, qualifier, score_format, votes

STRUCTURED = ("genres", "themes", "creators", "studios", "cast", "family")
FEATURES = (*STRUCTURED, "year", "runtime", "language", "wikipedia", "awards", "rating", "votes")
TIERS = ("tier1", "tier2", "tier3", "invalid")


def tier_features(item, row):
    entity = row["entity"]
    return dict(genres=item.genres or None, themes=item.themes or None,
                creators=item.creators or None, studios=item.studios or None,
                cast=wd.ids(entity, "P161") or None, family=item.family_id,
                year=item.release_year, runtime=item.minutes,
                language=wd.language(entity, row.get("referenced", {})))


def signals(item, row):
    """None means no usable observation. Numeric zero is an observation."""
    entity = row["entity"]
    scores, counts = [], []
    for statement in wd.statements(entity, "P444"):
        parsed = score_format(wd.value(statement.get("mainsnak"), "P444"))
        if parsed is not None:
            scores.append(parsed[0])
            count = qualifier(statement, "P7887", votes, set())
            if count is not None:
                counts.append(count)
    # Only distinguish absent, all zero and any positive. Never pool rating scales.
    return dict(**tier_features(item, row),
                wikipedia=editions(entity), awards=award_count(entity),
                rating=int(any(scores)) if scores else None,
                votes=int(any(counts)) if counts else None)


def classify(features):
    """Descriptive feature availability only. Never estimates movie quality."""
    present = {k for k in (*STRUCTURED, "year", "runtime", "language") if features[k] is not None}
    if len(present) >= 5 and "year" in present and present.intersection(("genres", "themes")):
        return "tier1"
    if len(present) >= 2 and present.intersection(STRUCTURED):
        return "tier2"
    return "tier3"


class ReviewQueue:
    """Count distinct requested identities by property, even for a titleless movie."""

    def __init__(self):
        self.identities = defaultdict(set)
        self.labels = defaultdict(lambda: defaultdict(set))
        self.proposals = set()

    def observe(self, row, mapping):
        for prop, known in (("P136", mapping.genres), ("P921", mapping.themes)):
            for key in wd.ids(row["entity"], prop):
                if key in known:
                    continue
                pair = prop, key
                self.identities[pair].add(row["item_id"])
                if pair in mapping.proposals:
                    self.proposals.add(pair)
                ref = wd.obj(row.get("referenced", {}).get(key))
                if ref.get("id", key) == key:
                    for lang, name in wd.valid_labels(ref):
                        self.labels[pair][lang].add(name)

    def report(self):
        counts = ((pair, len(keys)) for pair, keys in self.identities.items())
        return [
            dict(property=prop, qid=key, films=count,
                 status="proposed" if (prop, key) in self.proposals else "unmapped",
                 labels={k: sorted(v) for k, v in self.labels[prop, key].items()})
            for (prop, key), count in sorted(counts, key=lambda p: (-p[1], p[0]))
        ]


def audit(rows, *, snapshot, vocabulary=None):
    adapter = WikidataMovieAdapter(vocabulary)
    queue = ReviewQueue()
    seen = set()
    totals = Counter(dict.fromkeys(TIERS, 0))
    breakdown = {k: defaultdict(Counter) for k in ("era", "language", "genre", "wikipedia")}
    missing, zero, pairs = Counter(), Counter(), Counter()
    duplicates = malformed = titleless = 0

    def group(tier, *, year=None, language=None, genres=None, wikipedia=None):
        era = f"{year // 10 * 10}s" if year else "unknown"
        visibility = "unknown" if wikipedia is None else ("visible" if wikipedia else "none")
        totals[tier] += 1
        breakdown["era"][era][tier] += 1
        breakdown["language"][language or "unknown"][tier] += 1
        breakdown["wikipedia"][visibility][tier] += 1
        for genre in genres or ("unknown",):
            breakdown["genre"][genre][tier] += 1

    for row in rows:
        try:
            item = adapter.normalize(row, snapshot=snapshot)
        except (ValueError, RecursionError, OverflowError):
            malformed += 1
            group("invalid")
            continue
        queue.observe(row, vocabulary or wd.vocabulary(row))
        if item is None:
            titleless += 1
            group("invalid")
            continue
        if item.item_key in seen:
            duplicates += 1
            continue
        seen.add(item.item_key)
        features = signals(item, row)
        group(classify(features), year=item.release_year, language=features["language"],
              genres=item.genres, wikipedia=features["wikipedia"])
        absent = [k for k in FEATURES if features[k] is None]
        missing.update(absent)
        zero.update(k for k in FEATURES if features[k] == 0)
        pairs.update(combinations(absent, 2))

    n = len(seen)
    return dict(version=1, snapshot=snapshot, adapter=vocabulary.adapter if vocabulary else wd.ADAPTER_VERSION,
                valid=n, malformed=malformed, titleless=titleless, duplicates=duplicates,
                tiers=totals, by=breakdown, unmapped=queue.report(),
                features={k: dict(missing=missing[k], observed=n-missing[k], zero=zero[k],
                                  missing_fraction=missing[k]/n if n else None) for k in FEATURES},
                co_missing={f"{a}+{b}": pairs[a, b] for a, b in combinations(FEATURES, 2)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--vocabulary", type=Path)
    args = parser.parse_args()
    with args.path.open(encoding="utf-8-sig") as stream:
        report = audit((row for _, row in _rows(stream, "wikidata")), snapshot=args.snapshot,
                       vocabulary=wd.Vocabulary.load(args.vocabulary) if args.vocabulary else None)
    print(json.dumps(report, sort_keys=True, allow_nan=False))
