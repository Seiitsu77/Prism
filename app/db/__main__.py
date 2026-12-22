"""python -m app.db check | seed, using PRISM_DATABASE_URL."""
from __future__ import annotations

import argparse
import os

from sqlalchemy.dialects.postgresql import insert

from app.db.connection import DatabaseNotReady, check_ready, make_engine
from app.db.tables import media_items
from app.engine.fake import CATALOG


def seed(engine) -> int:
    """Adds the three invented works from contracts/flow.json. Existing rows are left alone."""
    rows = []
    for work in CATALOG:
        domain, source, external_id = work["item_key"].split(":", 2)
        rows.append({
            "item_key": work["item_key"], "domain": domain, "source": source, "external_id": external_id,
            "title": work["title"], "themes": work["themes"], "quality_prior": work["score"],
            "episodes": work.get("episodes"), "minutes": work.get("minutes"),
            "provenance": {"dataset": "synthetic", "origin": "contracts/flow.json"}, "schema_version": 1,
        })
    with engine.begin() as db:
        added = db.execute(insert(media_items).on_conflict_do_nothing().returning(media_items.c.item_key), rows)
        return len(added.all())


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.db", description=__doc__)
    parser.add_argument("command", choices=["check", "seed"])
    command = parser.parse_args().command
    if not (url := os.environ.get("PRISM_DATABASE_URL")):
        raise SystemExit("Set PRISM_DATABASE_URL first. See app/infra/.env.example.")
    engine = make_engine(url)
    try:
        check_ready(engine)
    except DatabaseNotReady as exc:
        raise SystemExit(str(exc)) from None
    if command == "check":
        print("Database is ready.")
    else:
        print(f"Added {seed(engine)} synthetic works.")


if __name__ == "__main__":
    main()
