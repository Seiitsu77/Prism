"""Stream a local, authorized snapshot to JSON Lines. No network or catalog writes."""

import argparse
import csv
import json
import sys
import tempfile
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

from backend.domains.media import Media

from . import wikidata as wd
from .adapters import ADAPTERS, MovieLensAdapter, WikidataMovieAdapter


def _rows(stream: TextIO, source: str) -> Iterator[tuple[int, dict | None]]:
    if source == "movielens":
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(MovieLensAdapter.columns):
            raise ValueError("expected movies.csv header")
        yield from enumerate(reader, 1)
        return
    for number, line in enumerate(stream, 1):
        try:
            row = json.loads(line, object_pairs_hook=wd.distinct_keys if source == "wikidata" else None)
        except (ValueError, RecursionError):
            row = None
        yield number, row if isinstance(row, dict) else None


def ingest(
    stream: TextIO, *, source: str, snapshot: str, output: TextIO, errors: TextIO,
    after: int = 0, database: bool = False, presentations: TextIO | None = None,
    vocabulary: wd.Vocabulary | None = None,
) -> Counter:
    """Resume an immutable snapshot by rebuilding the seen-key set through 'after'."""
    if database and source == "movielens":
        raise ValueError("MovieLens is research-only")
    if presentations is not None and (source != "wikidata" or output is presentations):
        raise ValueError("expected separate Wikidata presentation stream")
    seen: set[str] = set()
    stats = Counter(accepted=0, duplicate=0, malformed=0, skipped=0)
    if source == "wikidata":
        stats["presentations"] = 0
    if vocabulary and source != "wikidata":
        raise ValueError("Wikidata vocabulary for another source")
    adapter = WikidataMovieAdapter(vocabulary) if vocabulary else ADAPTERS[source]
    number = 0
    for number, row in _rows(stream, source):
        try:
            if row is None:
                raise ValueError("expected JSON object")
            record = adapter.normalize(row, snapshot=snapshot)
        except (ValueError, OverflowError, RecursionError):
            issue = "malformed"
        else:
            if record is None:
                issue = "skipped"
            elif record.item_key in seen:
                issue = "duplicate"
            else:
                seen.add(record.item_key)
                issue = "accepted"
                if number > after:
                    shown = None
                    if source == "wikidata":
                        mapping = vocabulary or wd.vocabulary(row)
                        payload, shown = wd.exports(row, record, adapter=mapping.adapter)
                        for prop, mapped in (("P136", mapping.genres), ("P921", mapping.themes)):
                            for key in wd.ids(row["entity"], prop):
                                if key not in mapped:
                                    stats[f"unmapped_{prop}:{key}"] += 1
                    elif database:
                        if not isinstance(record, Media):
                            raise ValueError("expected catalog media")
                        payload = record.to_database_record()
                    else:
                        payload = record.record()
                    print(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     allow_nan=False), file=output)
                    if shown is not None and presentations is not None:
                        print(json.dumps(shown, ensure_ascii=False, sort_keys=True,
                                         allow_nan=False), file=presentations)
                        stats["presentations"] += 1
        if number > after:
            stats[issue] += 1
            if issue in ("malformed", "duplicate"):
                print(json.dumps({"record": number, "issue": issue}), file=errors)
    if after > number:
        raise ValueError("checkpoint beyond input")
    return stats


def write_pair(stream, destination: Path, *, snapshot, errors, after=0, vocabulary=None):
    """Publish the pair together. Existing directories and partial writes never mix."""
    if destination.exists():
        raise ValueError("output directory exists")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "batch"
        stage.mkdir()
        with ((stage / "catalog.jsonl").open("x", encoding="utf-8", newline="\n") as catalog,
              (stage / "presentations.jsonl").open("x", encoding="utf-8", newline="\n") as shown):
            stats = ingest(stream, source="wikidata", snapshot=snapshot, output=catalog,
                           presentations=shown, errors=errors, after=after, vocabulary=vocabulary)
        stage.rename(destination)
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=ADAPTERS)
    parser.add_argument("path", type=Path)
    parser.add_argument("--snapshot", required=True, help="immutable source revision")
    parser.add_argument("--after", type=int, default=0, help="last processed record")
    parser.add_argument("--database", action="store_true",
                        help="emit normalized media_items JSONL without connecting to a database")
    parser.add_argument("--output-dir", type=Path, help="new directory for the Wikidata JSONL pair")
    parser.add_argument("--vocabulary", type=Path, help="reviewed local P136 and P921 maps")
    args = parser.parse_args()
    if args.vocabulary and args.source != "wikidata":
        parser.error("--vocabulary is only valid for Wikidata")
    if (args.source == "wikidata") != (args.output_dir is not None):
        parser.error("--output-dir is required for Wikidata and only valid for that source")
    if args.database and args.source == "movielens":
        parser.error("MovieLens is research-only and cannot be exported to media_items")
    if args.after < 0 or not args.snapshot.strip():
        parser.error("expected nonnegative offset and nonempty snapshot")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        with args.path.open(encoding="utf-8-sig", newline="") as stream:
            if args.output_dir is not None:
                stats = write_pair(stream, args.output_dir, snapshot=args.snapshot,
                                   errors=sys.stderr, after=args.after,
                                   vocabulary=wd.Vocabulary.load(args.vocabulary) if args.vocabulary else None)
            else:
                stats = ingest(stream, source=args.source, snapshot=args.snapshot, after=args.after,
                               database=args.database, output=sys.stdout, errors=sys.stderr)
    except (OSError, csv.Error, ValueError):
        parser.error("check input, encoding, vocabulary, CSV format, checkpoint and new output directory")
    print(json.dumps(stats, sort_keys=True), file=sys.stderr)
    return int(bool(stats["duplicate"] or stats["malformed"]))


if __name__ == "__main__":
    raise SystemExit(main())
