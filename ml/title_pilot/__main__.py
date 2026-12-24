"""python -B -S -m ml.title_pilot --help"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from .. import bilingual_titles as bt
from . import audit
from .cases import SYNTHETIC, compact, digest, smoke, synthetic
from .models import GOOGLE, LOCAL, Ollama, Pause
from .pipeline import Journal, Limits, review, summary

ROOT = bt.RAW / "phase27a"


def run_local(args, rows):
    if args.model in GOOGLE:
        return {"status": "cloud_disabled"}
    try:
        adapter = Ollama(args.model)
    except Pause as exc:
        return {"status": str(exc)}
    except (KeyError, ValueError, TypeError, AttributeError):
        return {"status": "invalid_local_inventory"}
    # Fixed scratch location, never open a caller-supplied database.
    path = ROOT / "pilot.sqlite3"
    bt.ignored_json(ROOT / "guard.json")
    if path.is_symlink():
        raise ValueError("unsafe journal")
    ROOT.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        result = Journal(db).execute(rows, adapter, Limits(args.rpm, args.tpm, args.rpd),
                                     SYNTHETIC if args.smoke else SYNTHETIC + "-200",
                                     continue_after_check=args.continue_after_check)
    report = summary(result, rows)
    if result["status"] == "complete" and args.review:
        file = review(result)
        if file["items"]:
            report["review_sha256"] = bt.save_new(file, args.review)
        else:
            report["status"] = "no_reviewable_items"
    return report


def main():
    parser = argparse.ArgumentParser(description="Aggregate audit and synthetic-only title pilot")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("audit").add_argument("catalog", type=Path)
    commands.add_parser("freeze").add_argument("output", type=Path)
    check = commands.add_parser("check")
    check.add_argument("cases", type=Path)
    run = commands.add_parser("run")
    run.add_argument("model", choices=LOCAL + GOOGLE)
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--smoke", type=Path, help="only the pinned toolkit example")
    source.add_argument("--synthetic", action="store_true", help="built-in fixed 200")
    run.add_argument("--continue-after-check", action="store_true")
    run.add_argument("--review", type=Path, help="new ignored JSON file")
    run.add_argument("--rpm", type=int, default=20)
    run.add_argument("--tpm", type=int, default=100000)
    run.add_argument("--rpd", type=int, default=200)
    args = parser.parse_args()
    if args.command == "audit":
        report = audit.run(args.catalog)
    elif args.command == "freeze":
        sample = synthetic()
        report = {"sha256": bt.save_new(sample, args.output),
                  **{k: v for k, v in sample.items() if k != "cases"}}
    elif args.command == "check":
        rows = smoke(args.cases)
        report = {"n": len(rows), "sample_sha256": digest(rows)}
    else:
        rows = smoke(args.smoke) if args.smoke else synthetic()["cases"]
        report = run_local(args, rows)
    print(compact(report))


if __name__ == "__main__":
    main()
