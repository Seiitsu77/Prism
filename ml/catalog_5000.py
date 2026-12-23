"""Offline-only conversion checks for the pinned Wikidata batch. Never connects to a DB."""

import argparse
import hashlib
import io
import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from types import MappingProxyType

from . import wikidata as wd
from .adapters import WikidataMovieAdapter
from .ingest import _rows, write_pair
from .wikidata_audit import TIERS, classify, tier_features

DRAFT = Path(__file__).with_name("catalog_5000_vocabulary.json")
SNAPSHOT = "wikidata-2026-12-23"
SIZE = 5000
CATALOG_SHA = "e6492055d51c2da100189d37e263878d210aca24e2a7277d45d724ec1ebc6884"
MANIFEST_SHA = "02e73f29d65a9d6dc9d9566a40bd0e34d6525a698fdd05d946d8ad6193fd88dd"


def checked_input(path, stream):
    manifest = path.with_name(path.name + ".manifest.json").read_bytes()
    if hashlib.sha256(manifest).hexdigest() != MANIFEST_SHA:
        raise ValueError("manifest checksum mismatch")
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    if digest.hexdigest() != CATALOG_SHA:
        raise ValueError("catalog checksum mismatch")
    data = json.loads(manifest, object_pairs_hook=wd.distinct_keys)
    if (data["file"], data["films"], data["snapshot"], data["sha256"], data["bytes"]) != (
            path.name, SIZE, SNAPSHOT, CATALOG_SHA, stream.tell()):
        raise ValueError("unexpected manifest")
    stream.seek(0)


def proposal():
    data = json.loads(DRAFT.read_text(encoding="utf-8"), object_pairs_hook=wd.distinct_keys)
    vocab = wd.Vocabulary.from_data(data)
    if (data.get("version") != 3 or data["P921"] or len(data["P136"]) != 13
            or vocab.genres or len({v["term"] for v in data["P136"].values()}) != 13):
        raise ValueError("expected frozen v3 proposal")
    return data


def approved(path):
    draft = proposal()
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=wd.distinct_keys)
    vocab = wd.Vocabulary.from_data(data)
    if (data.get("version", 0) <= draft["version"] or data["P921"] or vocab.proposals
            or set(vocab.genres) != set(draft["P136"])):
        raise ValueError("expected all 13 signed mappings in a new version and no topics")
    for key, entry in draft["P136"].items():
        if any(data["P136"][key][k] != entry[k] for k in ("term", "basis")):
            raise ValueError("term or evidence changed since preview")
    return vocab


def validate_pair(catalog, presentations, vocab, snapshot, expected):
    """Use the actual backend import parsers only in this offline command."""
    from app.catalog.presentations import PresentationRecord
    from app.catalog.records import parse, parse_records

    works, rejected = parse_records(catalog)
    cards, errors = parse(presentations, PresentationRecord, lambda m: (m.item_key, m.source))
    if rejected or errors or len(works) != expected or len(cards) != expected:
        raise ValueError(f"unexpected batch sizes or rejections: {len(works)}, {len(cards)}, "
                         f"{len(rejected)}, {len(errors)}")
    sources = {r.media.item_key: r.provenance for r in works}
    # Media.to_database_record adds these three fields to the catalog only.
    extra = {"dataset": "wikidata", "source_revision": snapshot, "semantic_fields": []}
    for card in cards:
        if (card.media.source != "wikidata" or extra.keys() & card.provenance.keys()
                or sources.get(card.media.item_key) != {**card.provenance, **extra}):
            raise ValueError("unpaired keys or inconsistent provenance")
    allowed = set(vocab.genres.values())
    counts = Counter()
    for record in works:
        item, source = record.media, record.provenance
        if (not item.item_key.startswith("movie:wikidata:") or source.get("snapshot") != snapshot
                or source.get("adapter") != vocab.adapter or source.get("review")
                or item.themes or set(item.genres) - allowed or item.quality_prior is not None
                or item.rating_count is not None or item.popularity is not None):
            raise ValueError("unexpected source, review flag, feature or score")
        counts.update(set(item.genres))
    return dict(catalog=len(works), presentations=len(cards), rejected=0, orphans=0,
                genres=counts, without_genre=sum(not w.media.genres for w in works))


def chinese_title(entity, title):
    def chinese(code):
        return (wd.label_code(code) or "").split("-")[0] == "zh"

    if any(chinese(code) and label == title for code, label in wd.valid_labels(entity)):
        return "label"
    if any(chinese(wd.obj(v).get("language")) and wd.text(wd.obj(v).get("text")) == title
           for v in wd.values(entity, "P1476")):
        return "original"
    return "other"


def top_unmapped(frequencies, gains, labels, limit=15, *, by_gain=False):
    uncovered = set()
    report = []

    def order(key):
        return (-len(gains[key]) if by_gain else 0, -frequencies[key], key)

    for key in sorted(frequencies, key=order)[:limit]:
        uncovered.update(gains[key])
        report.append(dict(qid=key, labels=sorted(labels[key]), films=frequencies[key],
                           gain=len(gains[key]), cumulative=len(uncovered)))
    return report


def preview(stream, snapshot=SNAPSHOT, expected=SIZE):
    """Use the adapter in memory. The caller receives only aggregate statistics."""
    terms = {k: v["term"] for k, v in proposal()["P136"].items()}
    vocab = wd.Vocabulary(MappingProxyType(terms), wd.EMPTY.themes, "preview-only-v3")
    adapter = WikidataMovieAdapter(vocab)
    catalog, cards = [], []
    identities, entities, imdb, names = set(), set(), Counter(), Counter()
    tiers, titles, unknown = Counter(), Counter(), Counter()
    raw_genres = Counter()
    gains, labels = defaultdict(set), defaultdict(set)
    no_ids = no_runtime = duplicates = rows = 0
    for rows, row in _rows(stream, "wikidata"):
        if row is None or wd.obj(row.get("provenance")).get("review"):
            raise ValueError("invalid or flagged input")
        item = adapter.normalize(row, snapshot=snapshot)
        if item is None:
            raise ValueError("missing display title")
        if item.item_key in identities:
            duplicates += 1
            continue
        identities.add(item.item_key)
        entity = row["entity"]
        entities.add(entity["id"])
        names[item.title, item.release_year] += 1
        titles[chinese_title(entity, item.title)] += 1
        no_runtime += item.minutes is None
        tiers[classify(tier_features(item, row))] += 1
        # Acquisition counts include normal statements even when preferred ones exist.
        raw = {wd.item_id(wd.value(s.get("mainsnak"), "P136"))
               for s in wd.array(wd.obj(entity.get("claims")).get("P136"))
               if isinstance(s, dict) and s.get("rank", "normal") in ("normal", "preferred")}
        raw_genres.update(terms[key] for key in raw & terms.keys())
        ids = wd.ids(entity, "P136")
        no_ids += not ids
        for key in ids:
            if key in terms:
                continue
            unknown[key] += 1
            ref = wd.obj(row.get("referenced", {}).get(key))
            if ref.get("id", key) == key and (label := wd.label(ref, ("en", *wd.ZH))):
                labels[key].add(label)
            if not item.genres:
                gains[key].add(item.item_key)
        work, card = wd.exports(row, item, adapter=vocab.adapter)
        if code := work["metadata_json"].get("imdb_id"):
            imdb[code] += 1
        catalog.append(json.dumps(work, allow_nan=False))
        if card:
            cards.append(json.dumps(card, allow_nan=False))
    if rows != expected:
        raise ValueError("unexpected row count")
    report = validate_pair(catalog, cards, vocab, snapshot, expected - duplicates)
    return dict(report, rows=rows, duplicate_keys=duplicates,
                repeated_entity=len(identities) - len(entities),
                imdb_present=sum(imdb.values()), repeated_imdb=sum(imdb.values()) - len(imdb),
                same_title_year_groups=sum(n > 1 for n in names.values()),
                same_title_year_films=sum(n for n in names.values() if n > 1),
                tiers={key: tiers[key] for key in TIERS},
                titles={key: titles[key] for key in ("label", "original", "other")},
                no_runtime=no_runtime, no_genre_id=no_ids,
                raw_genres=raw_genres, distinct_unmapped=len(unknown),
                unmapped=top_unmapped(unknown, gains, labels),
                high_gain=top_unmapped(unknown, gains, labels, 10, by_gain=True))


def convert(stream, destination, signed):
    vocab = approved(signed)
    if destination.exists():
        raise ValueError("destination already exists")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        batch = Path(tmp) / "converted"
        stats = write_pair(stream, batch, snapshot=SNAPSHOT, errors=io.StringIO(), vocabulary=vocab)
        if (stats["accepted"] != SIZE or stats["presentations"] != SIZE
                or stats["duplicate"] or stats["malformed"] or stats["skipped"]):
            raise ValueError("incomplete conversion")
        with ((batch / "catalog.jsonl").open("rb") as works,
              (batch / "presentations.jsonl").open("rb") as cards):
            result = validate_pair(works, cards, vocab, SNAPSHOT, SIZE)
        batch.rename(destination)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("preview", "convert"):
        command = modes.add_parser(mode)
        command.add_argument("path", type=Path)
        if mode == "convert":
            command.add_argument("--signed", type=Path, required=True)
            command.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.path.name != "catalog-5000.jsonl":
        parser.error("only catalog-5000.jsonl is permitted")
    with args.path.open("rb") as raw:
        checked_input(args.path, raw)
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            if args.mode == "preview":
                report = preview(stream)
            else:
                report = convert(stream, args.output_dir, args.signed)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
