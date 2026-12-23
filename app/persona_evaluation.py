"""Do recommendations follow what somebody likes? Asked of the application itself, with invented people.

    python -m app.persona_evaluation

Works in a database of its own on PRISM_TEST_DATABASE_URL and drops it afterwards. Every person has
interests, likes a few works that fit them, and asks for recommendations. Then the same person gets
the likes of somebody else. If the likes are what makes the difference, only the first list fits.

The works of a genre share labels because app/synthetic.py invented them that way. So this shows that
the application reacts to feedback and in the right direction. It says nothing about how good
recommendations of real works are. docs/agent/serving-readiness.md has the results.
"""
from __future__ import annotations

import argparse
import json
import os
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from statistics import mean
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.catalog.approval import approve
from app.catalog.embeddings import import_embeddings
from app.catalog.importer import import_records
from app.config import Settings
from app.db.connection import make_engine
from app.db.embeddings import EmbeddingSpace
from app.db.testing import temporary_database
from app.load_test import MOVIES, Visitor
from app.main import create_app
from app.synthetic import SEMANTIC_FIELDS, demonstration, embeddings, permit

SPACE, NOWHERE = EmbeddingSpace("synthetic", "1", 64), EmbeddingSpace("synthetic", "never imported", 64)
# No two of them share a genre. Each gets the likes of the next one, and the last one those of the first.
PERSONAS = {"science fiction": ("科幻",), "romance": ("爱情",), "mystery": ("悬疑",),
            "mixed": ("喜剧", "战争")}
NOBODY = "no history"
SHOWN = 10


def _semantic(space: EmbeddingSpace) -> dict[str, Any]:
    return {"personalization": "semantic", "embedding_model": space.model, "embedding_version": space.version,
            "embedding_dimension": space.dimension}


MODES: dict[str, dict[str, Any]] = {"labels": {"personalization": "labels"}, "semantic": _semantic(SPACE),
                                    "semantic without vectors": _semantic(NOWHERE)}


@dataclass
class Found:
    """The lists of one mode: for every person and round, with nothing personal, their own and other likes."""

    likes: dict[tuple[str, int], list[str]] = field(default_factory=dict)
    off: dict[tuple[str, int], list[str]] = field(default_factory=dict)
    own: dict[tuple[str, int], list[str]] = field(default_factory=dict)
    reassigned: dict[tuple[str, int], list[str]] = field(default_factory=dict)


def prepare(engine: Engine) -> dict[str, dict[str, Any]]:
    lines = list(demonstration())
    permit(engine, "taste")
    import_records(engine, lines, strict=True)
    approve(engine, source="taste", basis="invented", semantic_fields=SEMANTIC_FIELDS)
    import_embeddings(engine, embeddings(SPACE, lines), SPACE)
    return {work["item_key"]: work for work in map(json.loads, lines)}


def evaluate(database: str, works: Mapping[str, Mapping[str, Any]], likes_each: int = 3,
             rounds: int = 5) -> dict[str, Found]:
    """Everybody is a session of their own, over the public API and on one server for each mode.

    They like `likes_each` works for every interest, and other ones in every round.
    """
    films = {genre: sorted(key for key, work in works.items() if key.startswith("movie:") and genre in work["genres"])
             for genres in PERSONAS.values() for genre in genres}
    names = list(PERSONAS)
    found = {}
    for mode in ("off", *MODES):
        lists = found[mode] = Found()
        app = create_app(Settings(engine="domains", catalog="postgres", storage="postgres", database_url=database,
                                  **MODES.get(mode, {})))
        with TestClient(app) as server:
            def ask(likes: Sequence[tuple[str, str]], own: Sequence[tuple[str, str]]) -> list[str]:
                """What somebody new sees after these likes, without the works that the person already knows."""
                server.cookies.clear()
                visitor = Visitor(server)
                for genre, key in likes:
                    visitor.like(key, genre)
                items = visitor.ask("recommend", request_id="last", limit=50, filters=MOVIES)["items"]
                known = {key for _, key in own}
                return [item["item_key"] for item in items if item["item_key"] not in known][:SHOWN]

            for turn in range(rounds):
                rng = random.Random(turn)
                likes = {name: [(genre, key) for genre in genres
                                for key in rng.sample(films[genre], likes_each)]
                         for name, genres in PERSONAS.items()}
                for name, other in zip(names, names[1:] + names[:1]):
                    lists.likes[name, turn] = [key for _, key in likes[name]]
                    lists.own[name, turn] = ask(likes[name], likes[name])
                    if mode != "off":
                        lists.reassigned[name, turn] = ask(likes[other], likes[name])
                lists.own[NOBODY, turn] = ask([], [])
        app.state.database.dispose()
    for lists in found.values():
        lists.off = found["off"].own
    return found


def report(found: Mapping[str, Found], works: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Which share of a list fits the interests of the person who sees it, and what else changes."""
    def fits(keys: Sequence[str], genres: Sequence[str]) -> float:
        return sum(works[key]["genres"][0] in genres for key in keys) / SHOWN

    def prior(keys: Sequence[str]) -> float:
        return mean(works[key]["quality_prior"] or 0 for key in keys)

    def variety(keys: Sequence[str]) -> int:
        return len({works[key]["genres"][0] for key in keys})

    films = [work for key, work in works.items() if key.startswith("movie:")]
    result: dict[str, Any] = {}
    for mode in MODES:
        lists, rows = found[mode], {}
        for name, genres in PERSONAS.items():
            turns = [turn for person, turn in lists.own if person == name]
            before, own, other = ([fits(kind[name, turn], genres) for turn in turns]
                                  for kind in (lists.off, lists.own, lists.reassigned))
            rows[name] = {
                "by_chance": sum(work["genres"][0] in genres for work in films) / len(films),
                "off": round(mean(before), 2), "own": round(mean(own), 2), "reassigned": round(mean(other), 2),
                "rounds_in_which_own_fits_best": sum(a > max(b, c) for a, b, c in zip(own, before, other)),
                "each_interest": {genre: round(mean(fits(lists.own[name, turn], [genre]) for turn in turns), 2)
                                  for genre in genres},
                **{measured: {kind: round(mean(measure(a[name, turn]) for turn in turns), 2)
                              for kind, a in (("off", lists.off), ("own", lists.own))}
                   for measured, measure in (("average_prior", prior), ("different_genres", variety))}}
        rows[NOBODY] = {"same_as_off": all(lists.own[key] == lists.off[key] for key in lists.own if key[0] == NOBODY)}
        result[mode] = {"people": rows, "in_common_between_two_people": {
            kind: round(mean(len({*a[one, turn]} & {*a[two, turn]}) for one, turn in a for two in PERSONAS
                             if one in PERSONAS and one < two), 1)
            for kind, a in (("off", lists.off), ("own", lists.own))}}
    result["semantic without vectors"]["same_as_labels"] = found["semantic without vectors"].own == found["labels"].own
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--rounds", type=int, default=5, help="how often everybody starts again with other likes")
    parser.add_argument("--likes", type=int, nargs="+", default=[1, 3], help="liked works for every interest")
    args = parser.parse_args()
    if not os.environ.get("PRISM_TEST_DATABASE_URL"):
        raise SystemExit("Set PRISM_TEST_DATABASE_URL first. See app/infra/.env.example.")
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url:
        engine = make_engine(url)
        works = prepare(engine)
        engine.dispose()
        address = url.render_as_string(hide_password=False)
        found = {f"{likes} likes for every interest": report(evaluate(address, works, likes, args.rounds), works)
                 for likes in args.likes}
    print(json.dumps({"rounds": args.rounds, "shown": SHOWN, **found}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
