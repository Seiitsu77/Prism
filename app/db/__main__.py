"""python -m app.db check | seed | import FILE [--strict], using PRISM_DATABASE_URL."""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.catalog.importer import ImportReport, import_records
from app.db.connection import DatabaseNotReady, check_ready, make_engine
from app.engine.fake import CATALOG


def seed(engine: Engine) -> ImportReport:
    """Imports the three invented works from contracts/flow.json."""
    return import_records(engine, [json.dumps({
        "schema_version": 1, "item_key": work["item_key"], "title": work["title"], "themes": work["themes"],
        "quality_prior": work["score"], "episodes": work.get("episodes"), "minutes": work.get("minutes"),
        "provenance": {"dataset": "synthetic", "snapshot": "contracts/flow.json"},
    }) for work in CATALOG], strict=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.db", description="Uses PRISM_DATABASE_URL.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="is the database reachable and at the right revision?")
    commands.add_parser("seed", help="add three synthetic works")
    importing = commands.add_parser("import", help="import catalogue records")
    importing.add_argument("file", type=Path, help="JSON Lines: one record per line, UTF-8")
    importing.add_argument("--strict", action="store_true", help="write nothing if any record is rejected")
    args = parser.parse_args(argv)
    if not (url := os.environ.get("PRISM_DATABASE_URL")):
        raise SystemExit("Set PRISM_DATABASE_URL first. See app/infra/.env.example.")
    engine = make_engine(url)
    try:
        check_ready(engine)
        if args.command == "check":
            print("Database is ready.")
            return 0
        if args.command == "seed":
            report = seed(engine)
        else:
            with args.file.open("rb") as lines:
                report = import_records(engine, lines, strict=args.strict)
    except DatabaseNotReady as exc:
        raise SystemExit(str(exc)) from None
    except OSError as exc:
        raise SystemExit(f"Cannot read {args.file}: {exc.strerror}") from None
    except SQLAlchemyError as exc:
        # The first line names the rule that was broken. Later ones would repeat the data.
        reason = str(getattr(exc, "orig", None) or type(exc).__name__).partition("\n")[0]
        raise SystemExit(f"Nothing was written: {reason}") from None
    finally:
        engine.dispose()
    print(json.dumps(asdict(report), indent=2))
    return 1 if report.rejected else 0


if __name__ == "__main__":
    raise SystemExit(main())
