"""Recheck the local v4 pair against the original in-memory preview, without a database."""

import hashlib
import io
import json
from pathlib import Path
from unittest.mock import patch

from ml import catalog_5000 as batch
from ml import wikidata as wd

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT.parent / "prism-claude" / "data" / "catalog-5000.jsonl"
OUTPUT = ROOT / "ml" / "raw" / "catalog-5000-v4"
SIGNED = ROOT / "ml" / "catalog_5000_approved_v4.json"


def compare(lines, path, adapter):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for number, (line, raw) in enumerate(zip(lines, stream, strict=True), 1):
            expected = json.loads(line, object_pairs_hook=wd.distinct_keys)
            if expected["provenance"]["adapter"] != "preview-only-v3":
                raise ValueError("unexpected preview version")
            expected["provenance"]["adapter"] = adapter
            encoded = json.dumps(expected, ensure_ascii=False, sort_keys=True, allow_nan=False)
            if raw != (encoded + "\n").encode("utf-8"):
                raise ValueError(f"{path.name} differs from preview at line {number}")
            digest.update(raw)
    print(path, path.stat().st_size, digest.hexdigest())


def main():
    signed = batch.approved(SIGNED)
    validate = batch.validate_pair

    def check_pair(catalog, cards, preview, snapshot, expected):
        summary = validate(catalog, cards, preview, snapshot, expected)
        works = OUTPUT / "catalog.jsonl"
        shown = OUTPUT / "presentations.jsonl"
        with works.open("rb") as a, shown.open("rb") as b:
            formal = validate(a, b, signed, snapshot, batch.SIZE)
        if formal != summary or summary["without_genre"] != 542:
            raise ValueError("formal and preview coverage mismatch")
        compare(catalog, works, signed.adapter)
        compare(cards, shown, signed.adapter)
        return summary

    # Inspect the preview at its parser boundary without exporting any preview rows.
    with INPUT.open("rb") as raw:
        batch.checked_input(INPUT, raw)
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            with patch.object(batch, "validate_pair", side_effect=check_pair) as check:
                result = batch.preview(stream)
                check.assert_called_once()
    print(signed.adapter)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
