"""Offline display-only mainland Chinese / English titles for the pinned movie snapshot."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

from backend.domains.media import check_catalog_metadata, check_catalog_text

from . import wikidata as wd
from .catalog_5000 import SIZE, SNAPSHOT, checked_input
from .ingest import _rows

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "ml" / "raw"
V4 = RAW / "catalog-5000-v4" / "catalog.jsonl"
V4_SHA = "4c8361373f026852f0a35a120edef1e36efd2a5bc128740f3fae3c573b8a06a2"
MAINLAND = ("zh-cn", "zh-hans-cn")
ENGLISH = ("en", "en-us", "en-gb")


def clean(value):
    if not isinstance(value, str):
        return None
    name = unicodedata.normalize("NFC", " ".join(value.split()))
    if not 1 <= len(name) <= 300 or any(unicodedata.category(c) in ("Cc", "Cs") for c in name):
        return None
    return name


def extract(row, snapshot):
    row = wd.obj(row)
    provenance = wd.obj(row.get("provenance"))
    check_catalog_metadata(provenance, provenance=True)
    qid = wd.qid(row.get("item_id"))
    entity = row.get("entity")
    if (not qid or not isinstance(entity, dict) or provenance.get("snapshot") != snapshot
            or provenance.get("review") or provenance.get("research_only", False) is not False):
        raise ValueError("invalid identity, review state or snapshot")
    found = {}
    for code, label in wd.obj(entity.get("labels")).items():
        if not isinstance(code, str) or not isinstance(label, dict):
            continue
        if label.get("language", code) != code or code.lower() not in MAINLAND + ENGLISH:
            continue
        value = clean(label.get("value"))
        check_catalog_text(value)
        if value and found.setdefault(code.lower(), value) != value:
            raise ValueError("conflicting labels for the same language code")

    def first(codes):
        return next((found[c] for c in codes if c in found), None)

    return dict(item_key="movie:wikidata:" + qid, title_zh_cn=first(MAINLAND), title_en=first(ENGLISH))


def coverage(items):
    names = {(True, True): "both", (True, False): "cn_only",
             (False, True): "en_only", (False, False): "missing"}
    counts = Counter(names[bool(r["title_zh_cn"]), bool(r["title_en"])] for r in items)
    return {**{name: counts[name] for name in names.values()},
            "fallback_to_en": counts["en_only"] / len(items),
            "without_cn": (counts["en_only"] + counts["missing"]) / len(items)}


def corrections(data, snapshot, keys):
    if (not isinstance(data, dict) or set(data) != {"schema_version", "snapshot", "items"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["snapshot"] != snapshot or not isinstance(data["items"], dict)):
        raise ValueError("invalid corrections or snapshot")
    result = {}
    for key, entry in data["items"].items():
        if (key not in keys or not isinstance(entry, dict) or set(entry) != {"title_zh_cn", "basis"}
                or not clean(entry["title_zh_cn"]) or not clean(entry["basis"])):
            raise ValueError("correction requires a catalog key, mainland title and review basis")
        result[key] = clean(entry["title_zh_cn"])
        check_catalog_text(result[key])
    return result


def convert(rows, *, keys, snapshot, overrides=None):
    titles = {}
    for row in rows:
        record = extract(row, snapshot)
        key = record["item_key"]
        if key in titles:
            raise ValueError("duplicate acquisition key")
        titles[key] = record
    if not titles or titles.keys() != keys:
        raise ValueError("title keys do not match the approved catalog")
    items = [titles[key] for key in sorted(titles)]
    before = coverage(items)
    changes = corrections(overrides, snapshot, keys) if overrides is not None else {}
    for key, value in changes.items():
        titles[key]["title_zh_cn"] = value
    bundle = dict(schema_version=1, source="wikidata", snapshot=snapshot, items=items)
    return bundle, dict(total=len(items), before=before, after=coverage(items), corrections=len(changes))


def catalog_keys():
    content = V4.read_bytes()
    if hashlib.sha256(content).hexdigest() != V4_SHA:
        raise ValueError("unexpected v4 catalog checksum")
    keys = set()
    for line in content.splitlines():
        row = json.loads(line, object_pairs_hook=wd.distinct_keys)
        if row["provenance"]["snapshot"] != SNAPSHOT or row["item_key"] in keys:
            raise ValueError("unexpected v4 snapshot or duplicate key")
        keys.add(row["item_key"])
    if len(keys) != SIZE:
        raise ValueError("unexpected v4 catalog size")
    return keys


def ignored_json(path: Path) -> Path:
    # Never follow a final symlink, including one pointing to an as-yet absent file.
    if path.is_symlink() or path.suffix != ".json":
        raise ValueError("expected a local JSON file")
    target = path.resolve()
    if RAW not in target.parents:
        raise ValueError("only ml/raw is allowed")
    check = subprocess.run(["git", "check-ignore", "--quiet", "--", target.relative_to(ROOT).as_posix()],
                           cwd=ROOT)
    if check.returncode:
        raise ValueError("file must be ignored by Git")
    return target


def save_new(data, path):
    target = ignored_json(path)
    if target.exists():
        raise FileExistsError("choose a new output filename")
    payload = (json.dumps(data, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")) + "\n").encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    file = tempfile.NamedTemporaryFile(dir=target.parent, suffix=".partial", delete=False)
    try:
        with file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        os.link(file.name, target)
    finally:
        Path(file.name).unlink(missing_ok=True)
    return hashlib.sha256(payload).hexdigest()


def run(source, *, overrides=None, output=None):
    if source.name != "catalog-5000.jsonl":
        raise ValueError("expected catalog-5000.jsonl")
    if output is not None:
        ignored_json(output)
    with source.open("rb") as raw:
        checked_input(source, raw)
        keys = catalog_keys()
        data = None
        if overrides is not None:
            data = json.loads(ignored_json(overrides).read_text(encoding="utf-8-sig"),
                              object_pairs_hook=wd.distinct_keys)
            if not isinstance(data, dict):
                raise ValueError("expected corrections object")
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            rows = (row for _, row in _rows(stream, "wikidata"))
            bundle, report = convert(rows, keys=keys, snapshot=SNAPSHOT, overrides=data)
    if output is not None:
        report["sha256"] = save_new(bundle, output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--overrides", type=Path, help="local reviewed mainland title corrections")
    parser.add_argument("--output", type=Path, help="new ignored .json under ml/raw, omit to audit")
    args = parser.parse_args()
    print(json.dumps(run(args.source, overrides=args.overrides, output=args.output), sort_keys=True))


if __name__ == "__main__":
    main()
