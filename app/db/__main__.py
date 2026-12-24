"""python -m app.db COMMAND, using PRISM_DATABASE_URL.

Commands: check | seed | allow | deny | permissions
          import | approve | withdraw | catalog | metadata-quality
          import-presentations | remove-presentations | import-titles | remove-titles
          export-texts | import-embeddings | index-embeddings | embeddings
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any, BinaryIO, get_args

from backend.domains.media import TEXT_FIELDS, Domain
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.catalog.approval import approve, overview, withdraw, withdrawn_in
from app.catalog.embeddings import coverage, import_embeddings
from app.catalog.importer import ImportReport, import_records
from app.catalog.permissions import USES, NotPermitted, Terms, decide
from app.catalog.permissions import overview as permissions
from app.catalog.presentations import import_presentations, remove_presentations
from app.catalog.quality import quality, render
from app.catalog.texts import export_texts
from app.catalog.titles import import_titles, remove_titles
from app.db.connection import DatabaseNotReady, check_ready, make_engine
from app.db.embeddings import EmbeddingSpace, build_index, index_name
from app.engine.fake import CATALOG


def seed(engine: Engine) -> ImportReport:
    """Imports and approves the three invented works from contracts/flow.json."""
    basis = "invented for contracts/flow.json"
    decide(engine, "demo", ("store", "display"), allowed=True, basis=basis, decided_by="project")
    return import_records(engine, [json.dumps({
        "schema_version": 1, "item_key": work["item_key"], "title": work["title"], "themes": work["themes"],
        "quality_prior": work["score"], "episodes": work.get("episodes"), "minutes": work.get("minutes"),
        "provenance": {"dataset": "synthetic", "snapshot": "contracts/flow.json"},
    }) for work in CATALOG], strict=True, approve=basis)


def _import_embeddings(engine: Engine, file: Path, space: EmbeddingSpace, **options: bool) -> tuple[dict[str, Any], bool]:
    with file.open("rb") as lines:
        result = import_embeddings(engine, lines, space, **options)
    # A wrong file rejects every line for the same reason, so a few examples say enough.
    return {**asdict(result), "rejected": result.reasons, "examples": [asdict(r) for r in result.rejected[:20]],
            }, bool(result.rejected)


def _index_embeddings(engine: Engine, space: EmbeddingSpace, memory: str) -> dict[str, str]:
    domains = sorted({found.domain for found in coverage(engine) if found.space == space and found.current})
    if not domains:
        raise ValueError(f"{space.model} {space.version} has no usable vectors of {space.dimension} dimensions")
    return {domain: ("built " if build_index(engine, space, domain, memory=memory) else "exists already: ")
            + index_name(space, domain) for domain in domains}


@contextmanager
def _opened(file: Path, sha256: str | None) -> Iterator[BinaryIO]:
    """The file, or with `sha256` exactly the content that was checked before, whatever happened to it since."""
    with file.open("rb") as lines:
        if sha256 is None:
            yield lines
            return
        content = lines.read()
    if (found := hashlib.sha256(content).hexdigest()) != sha256.lower():
        raise ValueError(f"{file} has another SHA-256: {found}")
    yield io.BytesIO(content)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.db", description="Uses PRISM_DATABASE_URL.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="is the database reachable and at the right revision?")
    commands.add_parser("seed", help="import and approve three synthetic works")
    allowing = commands.add_parser("allow", help="record what a source may be used for, once its terms were reviewed")
    denying = commands.add_parser("deny", help="record what a source may not be used for (any more)")
    for command in (allowing, denying):
        command.add_argument("--source", required=True, help="as in an item key, such as wikidata")
        command.add_argument("--use", dest="uses", nargs="+", required=True, choices=USES)
        command.add_argument("--basis", required=True, type=_basis, help="why, for the record")
        command.add_argument("--decided-by", required=True, type=_basis, metavar="ROLE", help="a role, not a name")
        command.add_argument("--terms-url")
        command.add_argument("--terms-dated", type=date.fromisoformat, metavar="YYYY-MM-DD")
    allowing.add_argument("--valid-until", type=date.fromisoformat, metavar="YYYY-MM-DD", help="the last day")
    allowing.add_argument("--max-age-days", type=int, help="how long data may be kept; not supported yet")
    allowing.add_argument("--notice", help="what has to be shown with it; not supported yet")
    commands.add_parser("permissions", help="what each source may be used for, and what is there without permission")
    importing = commands.add_parser("import", help="import catalogue records, which are not served until approved")
    importing.add_argument("file", type=Path, help="JSON Lines: one record per line, UTF-8")
    importing.add_argument("--strict", action="store_true", help="write nothing if any record is rejected")
    importing.add_argument("--approve", metavar="BASIS", type=_basis,
                           help="also approve the records, if they were reviewed: say on what basis")
    approving = commands.add_parser("approve", help="serve the imported records as they are now")
    approving.add_argument("--snapshot", help="only records from this snapshot of the source")
    approving.add_argument("--semantic-fields", nargs="+", default=[], metavar="FIELD", choices=TEXT_FIELDS,
                           help="texts that are cleared for semantic use, by default none")
    approving.add_argument("--allow-export", action="store_true",
                           help="also allow `export-texts` to write these texts to a file")
    withdrawing = commands.add_parser("withdraw", help="stop serving items")
    for command in (approving, withdrawing):
        selection = command.add_mutually_exclusive_group(required=True)
        selection.add_argument("--source", help="everything from this source")
        selection.add_argument("--item", dest="items", nargs="+", metavar="ITEM_KEY")
        if command is approving:
            selection.add_argument("--withdrawn-in", type=int, metavar="REVISION",
                                   help="undo one withdrawal: everything that it stopped serving")
        command.add_argument("--basis", required=True, type=_basis, help="why, for the record")
    commands.add_parser("catalog", help="what is imported and what is served")
    measuring = commands.add_parser("metadata-quality", help="how fit the metadata is for semantic use, in numbers")
    measuring.add_argument("--json", action="store_true", help="the same report for programs")
    showing = commands.add_parser("import-presentations",
                                  help="store what is only shown to people, such as original titles")
    showing.add_argument("file", type=Path, help="JSON Lines, see docs/agent/source-permissions.md")
    showing.add_argument("--strict", action="store_true", help="write nothing if any record is rejected")
    naming = commands.add_parser("import-titles", help="store the Chinese and English names of all approved films")
    naming.add_argument("file", type=Path, help="JSON, see docs/agent/bilingual-titles.md")
    for command in (importing, showing, naming):
        command.add_argument("--sha256", metavar="HEX", help="write nothing unless the file is this one")
    for name in ("remove-presentations", "remove-titles"):
        removing = commands.add_parser(name, help="delete all of it that came from one source")
        removing.add_argument("--source", required=True)
    exporting = commands.add_parser("export-texts", help="write the texts that vectors may be computed from")
    exporting.add_argument("file", type=Path, help="a new file: JSON Lines, see docs/agent/semantic-retrieval.md")
    exporting.add_argument("--domain", choices=get_args(Domain))
    exporting.add_argument("--source")
    embedding = commands.add_parser("import-embeddings", help="store precomputed vectors of approved texts")
    embedding.add_argument("file", type=Path, help="JSON Lines, see docs/agent/semantic-retrieval.md")
    embedding.add_argument("--strict", action="store_true", help="store nothing if any record is rejected")
    embedding.add_argument("--dry-run", action="store_true", help="only report what would happen")
    indexing = commands.add_parser("index-embeddings", help="build the HNSW indexes for approximate search")
    indexing.add_argument("--memory", default="256MB", help="maintenance_work_mem for the build, by default 256MB")
    for command in (embedding, indexing):
        command.add_argument("--model", required=True)
        command.add_argument("--model-version", required=True, help="exact and unchanging, so not 'latest'")
        command.add_argument("--dimension", required=True, type=int)
    commands.add_parser("embeddings", help="how many approved items have a usable vector in each space, "
                                           "and how many vectors are out of date")
    args = parser.parse_args(argv)
    if not (url := os.environ.get("PRISM_DATABASE_URL")):
        raise SystemExit("Set PRISM_DATABASE_URL first. See app/infra/.env.example.")
    engine = make_engine(url)
    try:
        check_ready(engine)
        if args.command == "check":
            print("Database is ready.")
            return 0
        refused = False
        if "embeddings" in args.command and "model" in args:
            space = EmbeddingSpace(args.model, args.model_version, args.dimension)
        if args.command == "catalog":
            report = overview(engine)
        elif args.command == "withdraw":
            report = asdict(withdraw(engine, basis=args.basis, source=args.source, items=args.items))
        elif args.command == "approve":
            items = args.items if args.withdrawn_in is None else withdrawn_in(engine, args.withdrawn_in)
            result = approve(engine, basis=args.basis, source=args.source, snapshot=args.snapshot, items=items,
                             semantic_fields=args.semantic_fields, allow_export=args.allow_export)
            report, refused = asdict(result), bool(result.refused)
        elif args.command in ("allow", "deny"):
            terms = Terms(**{name: getattr(args, name, None) for name in Terms.__dataclass_fields__})
            report = decide(engine, args.source, args.uses, allowed=args.command == "allow", basis=args.basis,
                            decided_by=args.decided_by, terms=terms)
        elif args.command == "permissions":
            report = permissions(engine)
            refused = any(found["not_permitted"] for found in report)
        elif args.command == "import-presentations":
            with _opened(args.file, args.sha256) as lines:
                result = import_presentations(engine, lines, strict=args.strict)
            report, refused = asdict(result), bool(result.rejected)
        elif args.command == "remove-presentations":
            report = {"source": args.source, "removed": remove_presentations(engine, args.source)}
        elif args.command == "import-titles":
            with _opened(args.file, args.sha256) as file:
                report = asdict(import_titles(engine, file.read()))
        elif args.command == "remove-titles":
            report = {"source": args.source, "removed": remove_titles(engine, args.source)}
        elif args.command == "metadata-quality":
            report = quality(engine)
            if not args.json:
                print(render(report))
                return 0
        elif args.command == "export-texts":
            result = export_texts(engine, args.file, domain=args.domain, source=args.source)
            # Texts that nobody cleared are no fault. An approval that no longer holds is one.
            report = asdict(result)
            refused = not result.written or bool({"outdated_approval", "research_only", "source_not_permitted"}
                                                 & result.skipped.keys())
        elif args.command == "import-embeddings":
            report, refused = _import_embeddings(engine, args.file, space, strict=args.strict, dry_run=args.dry_run)
        elif args.command == "index-embeddings":
            report = _index_embeddings(engine, space, args.memory)
        elif args.command == "embeddings":
            report = [asdict(found) for found in coverage(engine)]
        else:
            if args.command == "seed":
                result = seed(engine)
            else:
                with _opened(args.file, args.sha256) as lines:
                    result = import_records(engine, lines, strict=args.strict, approve=args.approve)
            report = asdict(result)
            refused = bool(result.rejected or (result.approval and result.approval.refused))
    except DatabaseNotReady as exc:
        raise SystemExit(str(exc)) from None
    except OSError as exc:
        raise SystemExit(f"Cannot {'write' if args.command == 'export-texts' else 'read'} {args.file}: {exc.strerror}"
                         ) from None
    except NotPermitted as exc:
        raise SystemExit(f"Nothing was written: {exc}. Once somebody has reviewed the terms, record the decision with "
                         "`python -m app.db allow`.") from None
    except ValueError as exc:
        raise SystemExit(f"Nothing was written: {exc}") from None
    except SQLAlchemyError as exc:
        # The first line names the rule that was broken. Later ones would repeat the data.
        reason = str(getattr(exc, "orig", None) or type(exc).__name__).partition("\n")[0]
        partly = args.command == "import-embeddings" and not (args.strict or args.dry_run)
        raise SystemExit(f"Stopped, and earlier batches are stored, so run it again: {reason}" if partly
                         else f"Nothing was written: {reason}") from None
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
