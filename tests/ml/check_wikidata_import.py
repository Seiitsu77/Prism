"""Run explicitly in an environment with the backend parser dependencies, without a database."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from app.catalog.presentations import PresentationRecord
from app.catalog.records import parse, parse_records

ROOT = Path(__file__).resolve().parents[2]


def cli(module, *args):
    proc = subprocess.run([sys.executable, "-S", "-m", module, *map(str, args)], cwd=ROOT,
                          capture_output=True, check=True)
    return proc.stdout, proc.stderr


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "entities.jsonl"
        path.write_bytes(cli("ml.wikidata_fixture")[0])
        options = ["--snapshot", "synthetic-wikidata-v1"]
        for name in ("first", "again"):
            _, log = cli("ml.ingest", "wikidata", path, *options, "--output-dir", root/name)
            stats = json.loads(log)
            assert stats == {"accepted": 6, "skipped": 1, "malformed": 0, "duplicate": 0,
                             "presentations": 3, "unmapped_P136:Q999900": 2}

        def lines(filename):
            data = (root/"first"/filename).read_bytes()
            assert data == (root/"again"/filename).read_bytes()
            return data.splitlines()

        works, bad = parse_records(lines("catalog.jsonl"))
        cards, errors = parse(lines("presentations.jsonl"), PresentationRecord,
                              lambda m: (m.item_key, m.source))
        assert not bad and not errors and len(works) == 6 and len(cards) == 3
        assert {v.media.item_key for v in cards} <= {v.media.item_key for v in works}
        assert all(m.media.rating_count is None and m.media.quality_prior is None for m in works)
        report = json.loads(cli("ml.wikidata_diagnostics", path, *options, "--as-of", "2026-12-22")[0])
        assert report["films"] == 6 and report["coverage"]["rated"]["films"] == 3
        print("Two byte-identical conversions, 6 catalog rows, 3 presentations, 0 rejected, 0 orphans")
        print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
