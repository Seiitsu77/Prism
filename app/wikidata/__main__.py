"""python -m app.wikidata acquire | verify. docs/agent/wikidata-acquisition.md explains the options."""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from app.wikidata import pipeline
from app.wikidata.client import Client, Stopped
from app.wikidata.selection import CHINESE, FILM, NOT_A_FEATURE, Selection, candidates_query

COUNT = 500
FIRST_YEAR = 1950


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.wikidata", description="Fetch movies from Wikidata.")
    commands = parser.add_subparsers(dest="command", required=True)
    fetching = commands.add_parser("acquire", help="write a file of films, or go on with one that was interrupted")
    fetching.add_argument("output", type=Path, help="such as data/entities.jsonl. It must not exist yet")
    fetching.add_argument("--dry-run", action="store_true", help="only show what would be asked for. Uses no network")
    fetching.add_argument("--contact", default=os.environ.get("PRISM_WIKIDATA_CONTACT"),
                          help="web or email address of the project, sent with every request "
                               "(default: PRISM_WIKIDATA_CONTACT)")
    fetching.add_argument("--user-agent", default="PrismCatalogBot/1.0", help="name and version (default: %(default)s)")
    choosing = fetching.add_argument_group("which films")
    choosing.add_argument("--count", type=int, help=f"films in the file (default: {COUNT})")
    choosing.add_argument("--years", type=_years, action="append", metavar="FIRST-LAST",
                          help=f"years of first release, repeatable, equal shares (default: decades from {FIRST_YEAR})")
    choosing.add_argument("--seed", default="1", help="another one gives another sample (default: %(default)s)")
    choosing.add_argument("--include-class", nargs="+", default=FILM, metavar="QID", help="default: " + " ".join(FILM))
    choosing.add_argument("--exclude-class", nargs="*", default=NOT_A_FEATURE, metavar="QID",
                          help="with everything below them, default: " + " ".join(NOT_A_FEATURE))
    choosing.add_argument("--min-minutes", type=int, default=40, help="if the length is known (default: %(default)s)")
    choosing.add_argument("--require-chinese-label", action="store_true", help="only films with a Chinese title")
    choosing.add_argument("--require-property", nargs="+", default=(), metavar="PID", help="such as P136 for a genre")
    choosing.add_argument("--previous", type=Path, metavar="FILE", help="an earlier file. Its films come first and keep "
                          "their ids. Without --count, there are no others")
    fetching.add_argument("--snapshot", help="default: wikidata-<today>")
    fetching.add_argument("--extra-language", nargs="+", default=(), metavar="CODE",
                          help="labels to keep besides Chinese, mul and en")
    fetching.add_argument("--page-size", type=int, default=5000, help="ids per query (default: %(default)s)")
    fetching.add_argument("--interval", type=float, default=1.0, help="seconds between requests (default: %(default)s)")
    fetching.add_argument("--attempts", type=int, default=5, help="per request (default: %(default)s)")
    fetching.add_argument("--timeout", type=float, default=90.0, help="seconds per request (default: %(default)s)")
    commands.add_parser("verify", help="is this file complete and unchanged?").add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        report = pipeline.verify(args.output) if args.command == "verify" else _acquire(args)
    except Stopped as exc:
        kept = pipeline.Paths(args.output).checkpoint
        print(f"Stopped: {exc}.", file=sys.stderr)
        if kept.exists():
            print(f"Nothing is finished. The answers so far are in {kept}. The same command goes on from there.",
                  file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. The same command goes on from there.", file=sys.stderr)
        return 130
    except OSError as exc:
        raise SystemExit(f"Failed: {exc}") from None
    except ValueError as exc:
        raise SystemExit(f"{'Not usable' if args.command == 'verify' else 'Nothing was fetched'}: {exc}") from None
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def _acquire(args: argparse.Namespace) -> dict[str, Any]:
    paths = pipeline.Paths(args.output)
    paths.check()
    if not (args.interval >= 0.5 and args.attempts >= 1 and args.timeout > 0):
        raise ValueError("expected --interval of at least 0.5, --attempts of at least 1 and --timeout above 0")
    # Resumed on a later day, a run still belongs to the day on which it began.
    resumed = pipeline.started(paths.checkpoint)
    selection = _selection(args, resumed or datetime.now(timezone.utc).date())
    agent = _user_agent(args.user_agent, args.contact)
    if args.dry_run:
        return _plan(selection, paths, agent, resumed)
    if agent is None:
        raise ValueError("Wikimedia asks for a way to contact whoever sends the requests. "
                         "Set --contact to an address of the project, not of a person")
    client = Client(agent, interval=args.interval, attempts=args.attempts, timeout=args.timeout, log=_log)
    manifest = pipeline.acquire(selection, args.output, client, log=_log)
    return {"written": str(args.output), "manifest": str(paths.manifest), "requests": client.requests,
            **{name: manifest[name] for name in ("films", "bytes", "sha256", "snapshot", "classes", "report")}}


def _selection(args: argparse.Namespace, as_of: date) -> Selection:
    previous = _ids(args.previous) if args.previous else ()
    count = args.count if args.count is not None else 0 if previous else COUNT
    if args.count is not None and args.count < 1:
        raise ValueError("count: expected at least 1")
    decades = tuple((year, min(year + 9, as_of.year)) for year in range(FIRST_YEAR, as_of.year + 1, 10))
    return Selection(
        snapshot=args.snapshot or f"wikidata-{as_of}", as_of=as_of, count=count,
        years=(tuple(sorted(args.years)) if args.years else decades) if count else (), seed=args.seed,
        include=tuple(args.include_class), exclude=tuple(args.exclude_class), min_minutes=args.min_minutes,
        require_chinese=args.require_chinese_label, require_properties=tuple(args.require_property),
        languages=tuple(dict.fromkeys((*CHINESE, "mul", "en", *args.extra_language))), page_size=args.page_size,
        previous=previous)


def _plan(selection: Selection, paths: pipeline.Paths, agent: str | None, resumed: date | None) -> dict[str, Any]:
    """What a real run would do. The number of requests is the least it can take."""
    years = sum(last - first + 1 for first, last in selection.years)
    films = max(selection.count, len(selection.previous))
    return {
        "dry_run": True, "output": str(paths.output), "manifest": str(paths.manifest),
        "checkpoint": str(paths.checkpoint), "resumes_run_of": resumed and resumed.isoformat(),
        "user_agent": agent or "not possible yet: --contact is missing",
        "selection": {**selection.as_json(), "previous": len(selection.previous)},
        "at_least_requests": {"query.wikidata.org": years + bool(selection.count and selection.exclude),
                              "www.wikidata.org": bool(selection.count) + -(-films // pipeline.BATCH),
                              "names": "about one per 50 people, genres and other entries that the films refer to"},
        "first_query": candidates_query(selection, selection.years[0][0], 0) if selection.years else None}


def _user_agent(name: str, contact: str | None) -> str | None:
    """https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy"""
    if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", name):
        raise ValueError("--user-agent: expected a name and a version, like PrismCatalogBot/1.0")
    if not contact:
        return None
    if not re.fullmatch(r"https?://[!-'*-:=?-~]+|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", contact):
        raise ValueError("--contact: expected a web address or an email address")
    return f"{name} ({contact}) Python-urllib/{platform.python_version()}"


def _years(value: str) -> tuple[int, int]:
    found = re.fullmatch(r"([0-9]{4})(?:-([0-9]{4}))?", value)
    if not found:
        raise argparse.ArgumentTypeError("expected years like 1990-1999, or a single one")
    return int(found[1]), int(found[2] or found[1])


def _ids(path: Path) -> tuple[str, ...]:
    try:
        pipeline.verify(path)  # With a part of the file missing, films would disappear unnoticed.
    except ValueError as exc:
        raise ValueError(f"{path} is not usable: {exc}") from None
    with path.open("rb") as lines:
        return tuple(json.loads(line)["item_id"] for line in lines)


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
