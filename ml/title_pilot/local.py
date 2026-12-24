"""Phase 2.7B. One pinned sample, one local Ollama model, no cloud path."""

import argparse
import hashlib
import io
import json
import re
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from contextlib import closing

from .. import bilingual_titles as bt
from .. import wikidata as wd
from ..catalog_5000 import SNAPSHOT, checked_input
from ..ingest import _rows
from . import audit, cases, models, pipeline
from .telemetry import GpuMonitor

CLAUDE = bt.ROOT.parent / "prism-claude"
PERMISSIONS = CLAUDE / "data/title-review"
CATALOG = CLAUDE / "data/catalog-5000.jsonl"
TITLES = bt.RAW / "phase26b/titles-v1.json"
CORRECTIONS = bt.RAW / "phase26b/corrections.json"
OUTPUT = bt.RAW / "phase27b"
MODEL = "qwen3.5:9b"
SAMPLE_SHA = "1578e9ceeeb9b3ea9096d9950949ff560b199ac50c1525a76e50b5643c9cbfc9"
LIMITS = pipeline.Limits(20, 100_000, 200)
CHECKLIST = [
    "核对快照、模型摘要和 20 条首批统计，逐条检查建议、拒答及非法输出。",
    "确认没有泄露盲测答案，没有执行模型文本中的命令。",
    "逐条检查同名电影、地区译名和无依据的翻译，不确定时留待复核。",
    "核对耗时、显存和异常比例，仅在同意继续本轮试验后传入首批文件摘要。",
]


def backend(*args):
    # Use our interpreter and the sibling's actual CLI. No shell or bytecode writes.
    return subprocess.run(
        [sys.executable, "-B", "-E", "-s", "-X", "utf8", "-m", "app.catalog",
         *args, "--folder", str(PERMISSIONS)],
        cwd=CLAUDE, capture_output=True, timeout=60, check=True).stdout


def check_model():
    reply = backend("check-model", "--source", "wikidata", "--snapshot", SNAPSHOT,
                    "--provider", "ollama", "--model", MODEL)
    decision = json.loads(reply, object_pairs_hook=wd.distinct_keys)
    if not isinstance(decision, dict) or decision.get("allowed") is not True or decision.get("use") != "local_inference":
        raise PermissionError("missing local permission")


def pinned_json(path, sha):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError("changed title snapshot or corrections")
    return json.loads(data, object_pairs_hook=wd.distinct_keys)


def sample():
    if SNAPSHOT != "wikidata-2026-12-23":
        raise ValueError("unsupported snapshot")
    keys = bt.catalog_keys()
    changes = bt.corrections(pinned_json(CORRECTIONS, audit.CORRECTIONS_SHA), SNAPSHOT, keys)
    bundle = pinned_json(TITLES, audit.TITLES_SHA)
    if bundle["source"] != "wikidata" or bundle["snapshot"] != SNAPSHOT:
        raise ValueError("title origin")
    titles = {item["item_key"]: item for item in bundle["items"]}
    if titles.keys() != keys or len(bundle["items"]) != len(keys):
        raise ValueError("title keys")

    def verified(stream):
        for _, row in _rows(stream, "wikidata"):
            title = bt.extract(row, SNAPSHOT)
            key = title["item_key"]
            if key in changes:
                title["title_zh_cn"] = changes[key]
            if titles.get(key) != title:
                raise ValueError("display titles do not match catalog and corrections")
            yield row

    with CATALOG.open("rb") as raw:
        checked_input(CATALOG, raw)
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            frozen = cases.approved_sample(verified(stream), keys, SNAPSHOT, changes)
    if (frozen["sample_sha256"] != SAMPLE_SHA or frozen["sizes"] != cases.TARGETS
            or any(r["case_id"] in changes for r in frozen["cases"])):
        raise ValueError("unexpected pilot composition")
    return frozen


def publish(name, data):
    path = bt.ignored_json(OUTPUT / name)
    if path.exists():
        content = path.read_bytes()
        if json.loads(content, object_pairs_hook=wd.distinct_keys) != data:
            raise ValueError("existing output differs")
        return hashlib.sha256(content).hexdigest()
    return bt.save_new(data, path)


def metrics(result):
    records = result["records"]
    n = len(records)
    counts = Counter(r["decision"] for r in records)
    return dict(n=n, counts=dict(counts),
                structured_rate=(counts["suggest"] + counts["abstain"]) / n if n else None,
                abstention_rate=counts["abstain"] / n if n else None,
                completed_ms=round(sum(r["elapsed_ms"] for r in records), 3),
                invalid_keys=[r["item_key"] for r in records if r["decision"].startswith("invalid")])


def _run_session(db, frozen, adapter, reviewed):
    if (adapter.provider != "ollama" or adapter.model != MODEL
            or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", adapter.version)):
        raise ValueError("expected pinned local model digest")
    rows = frozen["cases"]
    identity = cases.digest([SNAPSHOT, frozen["sample_sha256"], models.configuration(adapter)])
    journal = pipeline.Journal(db)
    db.execute("CREATE TABLE IF NOT EXISTS pilot(id INTEGER PRIMARY KEY, identity TEXT, inspected TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS sessions(report TEXT)")
    with db:
        db.execute("INSERT OR IGNORE INTO pilot VALUES (1, ?, NULL)", (identity,))
    pinned, expected = db.execute("SELECT identity, inspected FROM pilot WHERE id=1").fetchone()
    if pinned != identity:
        raise ValueError("sample or model changed")
    if reviewed is not None:
        if not expected or reviewed != expected:
            raise ValueError("first batch must be inspected")
        pinned_json(OUTPUT / "first20.json", expected)

    started = time.monotonic()
    with GpuMonitor() as gpu:
        result = journal.execute(rows, adapter, LIMITS, SNAPSHOT, continue_after_check=reviewed is not None)
    report = pipeline.summary(result, rows)
    report.update(metrics(result), gpu=gpu.stats(), session_seconds=round(time.monotonic() - started, 3))
    with db:
        db.execute("INSERT INTO sessions VALUES (?)", (cases.compact(report),))
    if result["status"] not in ("complete", "inspect_first_20"):
        return report

    first = result["status"] == "inspect_first_20"
    name = "first20.json" if first else "candidates.json"
    file = pipeline.review(result)
    sha = publish(name, file)
    backend("list-titles", str(OUTPUT / name), "--titles", str(TITLES))
    report.update(file=name, sha256=sha, reviewable=len(file["items"]))
    if first:
        report["checklist"] = CHECKLIST
        with db:
            db.execute("UPDATE pilot SET inspected=? WHERE id=1", (sha,))
    return report


def run(action, reviewed=None):
    check_model()
    frozen = sample()
    if action == "check":
        return dict(status="ready_for_model_check", snapshot=SNAPSHOT, seed=frozen["seed"],
                    sizes=frozen["sizes"], sample_sha256=frozen["sample_sha256"])
    if action not in ("start", "resume") or (action == "resume") != (reviewed is not None):
        raise ValueError("unexpected phase")
    # Recheck after expensive catalog validation, before any Ollama access.
    check_model()
    path = OUTPUT / "pilot.sqlite3"
    bt.ignored_json(OUTPUT / "first20.json")
    if path.is_symlink() or (action == "resume" and not path.is_file()):
        raise ValueError("invalid journal")
    adapter = models.Ollama(MODEL)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=1)) as db:
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        return _run_session(db, frozen, adapter, reviewed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("check", help="read-only permission and catalog validation, no Ollama")
    commands.add_parser("start", help="stop after 20, including on restart")
    commands.add_parser("resume").add_argument("--reviewed", required=True, help="SHA-256 of inspected first20.json")
    args = parser.parse_args()
    try:
        report = run(args.action, getattr(args, "reviewed", None))
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"{exc.cmd[8]} failed ({exc.returncode}). Pilot stopped.") from None
    except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired, models.Pause) as exc:
        raise SystemExit(f"Pilot stopped: {exc}") from None
    print(cases.compact(report))
    if report["status"] not in ("ready_for_model_check", "complete", "inspect_first_20"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
