"""Stream a local, authorized snapshot to JSON Lines. No network or catalog writes."""

import argparse
import csv
import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

from backend.domains.media import Media

from .adapters import ADAPTERS, MovieLensAdapter


def _rows(stream: TextIO, source: str) -> Iterator[tuple[int, dict | None]]:
    if source == "movielens":
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(MovieLensAdapter.columns):
            raise ValueError("expected movies.csv header")
        yield from enumerate(reader, 1)
        return
    for number, line in enumerate(stream, 1):
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            row = None
        yield number, row if isinstance(row, dict) else None


def ingest(
    stream: TextIO, *, source: str, snapshot: str, output: TextIO, errors: TextIO,
    after: int = 0, database: bool = False,
) -> Counter:
    """Resume an immutable snapshot by rebuilding the seen-key set through 'after'."""
    if database and source == "movielens":
        raise ValueError("MovieLens is research-only")
    seen: set[str] = set()
    stats = Counter(accepted=0, duplicate=0, malformed=0, skipped=0)
    adapter = ADAPTERS[source]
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
                    if database:
                        if not isinstance(record, Media):
                            raise ValueError("expected catalog media")
                        payload = record.to_database_record()
                    else:
                        payload = record.record()
                    print(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     allow_nan=False), file=output)
        if number > after:
            stats[issue] += 1
            if issue in ("malformed", "duplicate"):
                print(json.dumps({"record": number, "issue": issue}), file=errors)
    if after > number:
        raise ValueError("checkpoint beyond input")
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=ADAPTERS)
    parser.add_argument("path", type=Path)
    parser.add_argument("--snapshot", required=True, help="immutable source revision")
    parser.add_argument("--after", type=int, default=0, help="last processed record")
    parser.add_argument("--database", action="store_true",
                        help="emit normalized media_items JSONL without connecting to a database")
    args = parser.parse_args()
    if args.database and args.source == "movielens":
        parser.error("MovieLens is research-only and cannot be exported to media_items")
    if args.after < 0 or not args.snapshot.strip():
        parser.error("expected nonnegative offset and nonempty snapshot")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        with args.path.open(encoding="utf-8-sig", newline="") as stream:
            stats = ingest(stream, source=args.source, snapshot=args.snapshot, after=args.after,
                           database=args.database, output=sys.stdout, errors=sys.stderr)
    except (OSError, csv.Error, ValueError):
        parser.error("check local file, encoding, CSV format and checkpoint")
    print(json.dumps(stats, sort_keys=True), file=sys.stderr)
    return int(bool(stats["duplicate"] or stats["malformed"]))


if __name__ == "__main__":
    raise SystemExit(main())
