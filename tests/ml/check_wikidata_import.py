"""Run explicitly in an environment with the backend parser dependencies, without a database."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from app.catalog.presentations import PresentationRecord
from app.catalog.records import parse, parse_records
from ml.wikidata_fixture import claim, film, year

ROOT = Path(__file__).resolve().parents[2]


def cli(module, *args):
    proc = subprocess.run([sys.executable, "-S", "-m", module, *map(str, args)], cwd=ROOT,
                          capture_output=True, check=True)
    return proc.stdout, proc.stderr


def smoke(root, options):
    """Five invented titles with conflicting originals and missing metadata."""
    rows = []
    for number, code in enumerate(("zh", "en", "ja", "mul", "fr"), 1):
        row = film(number, P1476=[{"text": "First"}, {"text": "Second"}],
                   P577=[year(2000)], P136=["Q888888"])
        row["entity"]["labels"] = {code: {"language": code, "value": f"Film {number}"}}
        if code == "ja":
            row["entity"]["claims"]["P364"] = [claim("P364", "Q9")]
            row["referenced"]["Q9"] = {"claims": {"P218": [claim("P218", "ja")]}}
            row["entity"]["labels"]["mul"] = {"value": "Other"}
        if number <= 3:
            raw = ("3/5", "2.5/5", "2,5/5")[number - 1]
            row["entity"]["claims"]["P444"] = [claim("P444", raw, P447=["Q4"], P459=["Q5"])]
        if number == 1:
            row["provenance"]["review"] = ["P921 Q888888 synthetic topic"]
        rows.append(row)
    path = root / "smoke.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    batch = root / "smoke"
    cli("ml.ingest", "wikidata", path, *options, "--output-dir", batch)
    works, bad = parse_records((batch / "catalog.jsonl").read_bytes().splitlines())
    cards, errors = parse((batch / "presentations.jsonl").read_bytes().splitlines(),
                          PresentationRecord, lambda m: (m.item_key, m.source))
    assert not bad and not errors and len(works) == len(cards) == 5
    assert {v.media.item_key for v in cards} == {v.media.item_key for v in works}
    assert {v.media.title for v in works} == {f"Film {i}" for i in range(1, 6)}
    assert all(v.media.original_title is None and v.media.quality_prior is None
               and v.media.rating_count is None for v in works)
    for records in (works, cards):
        flagged = [v.provenance["review"] for v in records if "review" in v.provenance]
        assert flagged == [rows[0]["provenance"]["review"]]
    report = json.loads(cli("ml.wikidata_audit", path, *options, "--vocabulary",
                            ROOT / "ml/wikidata_vocabulary.json")[0])
    assert report["valid"] == report["unmapped"][0]["films"] == 5
    assert report["features"]["rating"]["missing"] == 2
    print("Five synthetic movies, 5 catalog rows, 5 presentations, 0 rejected, 0 orphans")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "entities.jsonl"
        path.write_bytes(cli("ml.wikidata_fixture")[0])
        options = ["--snapshot", "synthetic-wikidata-v1"]
        smoke(root, options)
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
