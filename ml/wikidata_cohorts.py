"""Read the two local 250-film pilot files and their acquisition manifests separately."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import wikidata as wd
from .adapters import WikidataMovieAdapter
from .wikidata_audit import audit, classify, signals
from .wikidata_diagnostics import rating_report, score_format

SIZE = 250
VISIBILITY = [[0, 0], [1, 2], [3, 9], [10, 29], [30, None]]
VOCABULARY = Path(__file__).with_name("wikidata_vocabulary.json")


def read_cohort(path, *, visibility):
    manifest = json.loads(path.with_name(path.name + ".manifest.json").read_bytes(),
                          object_pairs_hook=wd.distinct_keys)
    selection = manifest["selection"]
    if (manifest["schema_version"] != 1 or manifest["films"] != SIZE
            or selection["visibility"] != (VISIBILITY if visibility else [])
            or not wd.text(selection["seed"])):
        raise ValueError("unexpected pilot manifest, sampling design or size")
    snapshot = manifest["snapshot"]
    rows, identities, review = [], set(), {}
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = json.loads(line, object_pairs_hook=wd.distinct_keys)
            entity = wd.validate(row, snapshot)
            if row["provenance"].get("revision") != str(entity["lastrevid"]):
                raise ValueError("revision mismatch")
            keys = {row["item_id"], entity["id"]}
            if identities.intersection(keys):
                raise ValueError("duplicate or redirected identity within cohort")
            identities.update(keys)
            if "review" in row["provenance"]:
                flags = row["provenance"]["review"]
                if not isinstance(flags, list) or not all(wd.text(v) for v in flags):
                    raise ValueError("invalid review markers")
                review[row["item_id"]] = flags
            rows.append(row)
            if len(rows) > SIZE:
                raise ValueError("oversized cohort")
    if len(rows) != SIZE or digest.hexdigest() != manifest["sha256"]:
        raise ValueError("incomplete or changed cohort")
    if review != manifest["report"]["review"]:
        raise ValueError("review markers differ from manifest")
    return rows, manifest, identities


def band(entity, visibility):
    if visibility:
        # Acquisition counts ALL Wikimedia sitelinks, unlike Wikipedia edition coverage.
        links = entity.get("sitelinks")
        if not isinstance(links, dict):
            return "unknown"
        for (low, high), name in zip(VISIBILITY, ("0", "1-2", "3-9", "10-29", "30+")):
            if high is None or len(links) <= high:
                return name
    year = min((d.year for v in wd.values(entity, "P577") if (d := wd.time_parts(v))), default=None)
    return f"{year // 10 * 10}s" if year else "unknown"


def summarize(rows, manifest, *, visibility, vocabulary, as_of):
    snapshot = manifest["snapshot"]
    adapter = WikidataMovieAdapter(vocabulary)
    bands = defaultdict(Counter)
    for row in rows:
        entity = row["entity"]
        group = bands[band(entity, visibility)]
        item = adapter.normalize(row, snapshot=snapshot)
        group["films"] += 1
        group["review"] += int(bool(row["provenance"].get("review")))
        group["display_title"] += int(item is not None)
        group["chinese_label"] += int(any(code.split("-")[0] == "zh"
                                          for code, _ in wd.valid_labels(entity)))
        group["raw_genre"] += int(bool(wd.ids(entity, "P136")))
        group["mapped_genre"] += int(bool(item and item.genres))
        group["runtime"] += int(bool(item and item.minutes))
        group["rated"] += int(any(score_format(v) is not None for v in wd.values(entity, "P444")))
        tier = classify(signals(item, row)) if item else "invalid"
        group[tier] += 1

    return dict(films=len(rows), snapshot=snapshot, sha256=manifest["sha256"],
                seed=manifest["selection"]["seed"], acquisition_strata=manifest["report"]["strata"],
                bands=bands, metadata=audit(rows, snapshot=snapshot, vocabulary=vocabulary),
                ratings=rating_report(rows, snapshot=snapshot, as_of=as_of,
                                      vocabulary=vocabulary, method_codes={}))


def analyze(years, visibility, *, as_of, vocabulary=VOCABULARY):
    mapping = wd.Vocabulary.load(vocabulary)
    a, first, ids = read_cohort(years, visibility=False)
    b, second, other = read_cohort(visibility, visibility=True)
    if first["selection"]["seed"] == second["selection"]["seed"]:
        raise ValueError("pilot seeds must differ")
    if not ids.isdisjoint(other):
        raise ValueError("overlapping requested or redirected identities across cohorts")
    return {
        "years": summarize(a, first, visibility=False, vocabulary=mapping, as_of=as_of),
        "visibility": summarize(b, second, visibility=True, vocabulary=mapping, as_of=as_of),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", type=Path, required=True)
    parser.add_argument("--visibility", type=Path, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--vocabulary", type=Path, default=VOCABULARY)
    args = parser.parse_args()
    try:
        result = analyze(**vars(args))
        print(json.dumps(result, sort_keys=True, allow_nan=False))
    except (OSError, KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        parser.error(f"check local pilot files and manifests ({exc})")
