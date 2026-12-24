"""python -m app.catalog COMMAND. Works on local files only: no database, no network, no model.

Commands: verify-converted | allow-model | deny-model | check-model
          list-titles | approve-title | reject-title | export-titles

docs/agent/wikidata-import-plan.md explains the first one, docs/agent/title-review.md the others.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, get_args

from app.catalog.converted import verify
from app.catalog.model_use import PROVIDERS, ModelUses, Use, decide_use
from app.catalog.permissions import NotPermitted
from app.catalog.title_review import USES_LOG, CandidateFile, Entry, Status, TitleReview

FOLDER = Path("data/title-review")  # Git ignores it.


def main(argv: list[str] | None = None, *, synthetic: bool = False) -> int:
    """`synthetic` is how tests let invented data in. There is no option for it."""
    args = _parser().parse_args(argv)
    sys.stdout.reconfigure(errors="backslashreplace")  # Genres and titles are Chinese, and a redirected output may not be.
    try:
        report, good = _run(args, synthetic)
    except OSError as exc:
        raise SystemExit(f"Cannot read or write {exc.filename}: {exc.strerror}") from None
    except NotPermitted as exc:
        raise SystemExit(f"Refused: {exc}. A person has to decide it first, and record it with "
                         "`python -m app.catalog allow-model`.") from None
    except ValueError as exc:
        raise SystemExit(f"{'Not usable' if args.command == 'verify-converted' else 'Refused'}: {exc}") from None
    print(report if isinstance(report, str) else json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if good else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.catalog", description="Checks and reviews local files.")
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("verify-converted", help="are these the complete works and presentations of the films "
                                                            "that were acquired, made with the signed vocabulary?")
    checking.add_argument("folder", type=Path, help="where `ml.catalog_5000 convert` wrote its two files")
    checking.add_argument("--acquired", type=Path, required=True, metavar="FILE",
                          help="the file that was converted, with its manifest next to it")
    checking.add_argument("--vocabulary", type=Path, required=True, metavar="FILE", help="the signed one")
    checking.add_argument("--catalog-sha256", required=True, metavar="HEX", help="as reported with the files")
    checking.add_argument("--presentations-sha256", required=True, metavar="HEX")

    allowing = commands.add_parser("allow-model", help="record that titles may be given to a language model")
    allowing.add_argument("--valid-until", type=date.fromisoformat, metavar="YYYY-MM-DD", help="the last day")
    denying = commands.add_parser("deny-model", help="record that they may not (any more)")
    asking = commands.add_parser("check-model", help="may this model have the titles? Ask before running it")
    asking.add_argument("--model", required=True)
    for command in (allowing, denying, asking):
        command.add_argument("--source", required=True, help="of the films, such as wikidata")
        command.add_argument("--snapshot", required=True, help="the decision holds for this one only")
        command.add_argument("--provider", required=True, choices=PROVIDERS)

    listing = commands.add_parser("list-titles", help="show suggested Chinese titles and what was decided about them")
    listing.add_argument("--status", choices=get_args(Status), help="only these")
    approving = commands.add_parser("approve-title", help="accept a title for one film")
    approving.add_argument("--title", required=True, help="in full, also if it is the suggested one")
    rejecting = commands.add_parser("reject-title", help="turn down the suggestion for one film")
    for command in (approving, rejecting):
        command.add_argument("--item", required=True, metavar="ITEM_KEY")
        command.add_argument("--revise", action="store_true", help="change an earlier decision")
    exporting = commands.add_parser("export-titles", help="write the approved titles to a new corrections file")
    exporting.add_argument("output", type=Path, help="a new .json file that Git ignores")
    known = exporting.add_mutually_exclusive_group(required=True)
    known.add_argument("--corrections", type=Path, metavar="FILE", help="the ones in use now, which are kept")
    known.add_argument("--no-corrections", action="store_true", help="there are none yet")

    for command in (listing, approving, rejecting):
        command.add_argument("candidates", type=Path, help="JSON, see docs/agent/title-review.md")
    for command in (listing, approving, rejecting, exporting):
        command.add_argument("--titles", type=Path, required=True, metavar="FILE",
                             help="the names of all approved films, as given to `app.db import-titles`")
    for command in (allowing, denying, approving, rejecting):
        command.add_argument("--basis", required=True, help="why, for the record")
        command.add_argument("--decided-by", required=True, metavar="ROLE", help="a role, not a name")
    for command in (allowing, denying):
        command.add_argument("--use", required=True, choices=get_args(Use), help="has to fit the provider")
    for command in (allowing, denying, asking, listing, approving, rejecting, exporting):
        command.add_argument("--folder", type=Path, default=FOLDER, help=f"with the decisions, {FOLDER.as_posix()} by default")
    return parser


def _run(args: argparse.Namespace, synthetic: bool) -> tuple[dict[str, Any] | str, bool]:
    if args.command == "verify-converted":
        report = verify(args.folder, acquired=args.acquired, vocabulary=args.vocabulary,
                        sha256=(args.catalog_sha256, args.presentations_sha256))
        return report, report["usable"]
    if args.command in ("allow-model", "deny-model"):
        about = {name: getattr(args, name) for name in ("source", "snapshot", "provider", "use", "basis", "decided_by")}
        allowed = args.command == "allow-model"
        recorded = decide_use(args.folder / USES_LOG, allowed=allowed,
                              valid_until=args.valid_until if allowed else None, **about)
        return {"recorded": recorded, "allowed": allowed, **about}, True
    if args.command == "check-model":
        problem = ModelUses(args.folder / USES_LOG).problem(args.source, args.snapshot, args.provider, args.model)
        return {"allowed": problem is None, "use": PROVIDERS[args.provider],
                **({"reason": problem} if problem else {})}, problem is None

    review = TitleReview(args.folder, args.titles.read_bytes(), synthetic=synthetic)
    if args.command == "export-titles":
        if args.output.suffix != ".json":
            raise ValueError("the output has to be a .json file")
        report = review.export(args.output, earlier=args.corrections.read_bytes() if args.corrections else None)
        return report, not report["not_in_catalogue"]
    file = review.candidates(args.candidates.read_bytes())
    if args.command == "list-titles":
        return _render(file, list(review.entries(file)), args.status), True
    title = args.title if args.command == "approve-title" else None
    found, recorded = review.decide(file, args.item, title=title, basis=args.basis, decided_by=args.decided_by,
                                    revise=args.revise)
    return {"recorded": recorded, **found.model_dump(mode="json", exclude={"schema_version"})}, True


def _render(file: CandidateFile, entries: list[Entry], status: str | None) -> str:
    lines = [f"{file.candidate_provider} {file.model} ({file.model_version}), prompt {file.prompt_version}, "
             f"{file.source} {file.snapshot}", ""]
    for entry in entries:
        if status not in (None, entry.status):
            continue
        key = entry.item.item_key
        about = [("English", entry.name.title_en), ("In the catalogue", entry.name.title_zh_cn),
                 ("Suggested", entry.item.candidate), ("Also approved", ", ".join(entry.others))]
        if entry.review:
            about += [("Approved", entry.review.title_zh_cn), ("Basis", entry.review.basis)]
        about.append(("Look it up", f"https://www.wikidata.org/wiki/{key.rpartition(':')[2]}"))
        lines += [f"{key}  {entry.status}", *(f"  {name + ':':<18}{value}" for name, value in about if value), ""]
    counts = Counter(entry.status for entry in entries)
    return "\n".join([*lines, f"{len(entries)} films: " + ", ".join(f"{counts[s]} {s}" for s in get_args(Status))])


if __name__ == "__main__":
    raise SystemExit(main())
