"""python -m app.catalog verify-converted. Needs no database. docs/agent/wikidata-import-plan.md explains it."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.catalog.converted import verify


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.catalog", description="Checks files before they are imported.")
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("verify-converted", help="are these the complete works and presentations of the films "
                                                            "that were acquired, made with the signed vocabulary?")
    checking.add_argument("folder", type=Path, help="where `ml.catalog_5000 convert` wrote its two files")
    checking.add_argument("--acquired", type=Path, required=True, metavar="FILE",
                          help="the file that was converted, with its manifest next to it")
    checking.add_argument("--vocabulary", type=Path, required=True, metavar="FILE", help="the signed one")
    checking.add_argument("--catalog-sha256", required=True, metavar="HEX", help="as reported with the files")
    checking.add_argument("--presentations-sha256", required=True, metavar="HEX")
    args = parser.parse_args(argv)
    try:
        report = verify(args.folder, acquired=args.acquired, vocabulary=args.vocabulary,
                        sha256=(args.catalog_sha256, args.presentations_sha256))
    except OSError as exc:
        raise SystemExit(f"Cannot read {exc.filename}: {exc.strerror}") from None
    except ValueError as exc:
        raise SystemExit(f"Not usable: {exc}") from None
    sys.stdout.reconfigure(errors="backslashreplace")  # The genres are Chinese, and a redirected output may not be.
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["usable"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
