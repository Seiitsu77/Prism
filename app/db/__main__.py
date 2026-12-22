"""python -m app.db check | seed | import | approve | withdraw | catalog, using PRISM_DATABASE_URL."""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path

from backend.domains.media import TEXT_FIELDS
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.catalog.approval import approve, overview, withdraw
from app.catalog.importer import ImportReport, import_records
from app.db.connection import DatabaseNotReady, check_ready, make_engine
from app.engine.fake import CATALOG


def seed(engine: Engine) -> ImportReport:
    """Imports and approves the three invented works from contracts/flow.json."""
    return import_records(engine, [json.dumps({
        "schema_version": 1, "item_key": work["item_key"], "title": work["title"], "themes": work["themes"],
        "quality_prior": work["score"], "episodes": work.get("episodes"), "minutes": work.get("minutes"),
        "provenance": {"dataset": "synthetic", "snapshot": "contracts/flow.json"},
    }) for work in CATALOG], strict=True, approve="invented for contracts/flow.json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.db", description="Uses PRISM_DATABASE_URL.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="is the database reachable and at the right revision?")
    commands.add_parser("seed", help="import and approve three synthetic works")
    importing = commands.add_parser("import", help="import catalogue records, which are not served until approved")
    importing.add_argument("file", type=Path, help="JSON Lines: one record per line, UTF-8")
    importing.add_argument("--strict", action="store_true", help="write nothing if any record is rejected")
    importing.add_argument("--approve", metavar="BASIS", type=_basis,
                           help="also approve the records, if they were reviewed: say on what basis")
    approving = commands.add_parser("approve", help="serve the imported records as they are now")
    approving.add_argument("--snapshot", help="only records from this snapshot of the source")
    approving.add_argument("--semantic-fields", nargs="+", default=[], metavar="FIELD", choices=TEXT_FIELDS,
                           help="texts that are cleared for semantic use, by default none")
    withdrawing = commands.add_parser("withdraw", help="stop serving items")
    for command in (approving, withdrawing):
        selection = command.add_mutually_exclusive_group(required=True)
        selection.add_argument("--source", help="everything from this source")
        selection.add_argument("--item", dest="items", nargs="+", metavar="ITEM_KEY")
        command.add_argument("--basis", required=True, type=_basis, help="why, for the record")
    commands.add_parser("catalog", help="what is imported and what is served")
    args = parser.parse_args(argv)
    if not (url := os.environ.get("PRISM_DATABASE_URL")):
        raise SystemExit("Set PRISM_DATABASE_URL first. See app/infra/.env.example.")
    engine = make_engine(url)
    try:
        check_ready(engine)
        if args.command == "check":
            print("Database is ready.")
            return 0
        refused = ()
        if args.command == "catalog":
            report = overview(engine)
        elif args.command == "withdraw":
            report = asdict(withdraw(engine, basis=args.basis, source=args.source, items=args.items))
        elif args.command == "approve":
            result = approve(engine, basis=args.basis, source=args.source, snapshot=args.snapshot, items=args.items,
                             semantic_fields=args.semantic_fields)
            report, refused = asdict(result), result.refused
        else:
            if args.command == "seed":
                result = seed(engine)
            else:
                with args.file.open("rb") as lines:
                    result = import_records(engine, lines, strict=args.strict, approve=args.approve)
            report = asdict(result)
            refused = result.rejected or (result.approval.refused if result.approval else ())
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
    print(json.dumps(report, indent=2))
    return 1 if refused else 0


def _basis(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be blank")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
