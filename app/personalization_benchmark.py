"""What personalised recommendations cost, step by step, compared with the default ranking.

    python -m app.personalization_benchmark --size 10000 --dimension 64

Works in a database of its own on PRISM_TEST_DATABASE_URL and drops it afterwards. Everything in it is
invented by app/synthetic.py. The numbers come from the same measurements that the server writes to
its log. docs/agent/serving-readiness.md explains them. They describe one machine and no real users.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import random
from collections import Counter
from collections.abc import Sequence
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import telemetry
from app.benchmark import count_queries, timed
from app.catalog.approval import approve
from app.catalog.embeddings import import_embeddings
from app.catalog.importer import import_records
from app.catalog.semantic import SemanticRetrieval
from app.catalog.serving import PostgresCatalog
from app.config import Settings
from app.db.connection import make_engine
from app.db.embeddings import EmbeddingSpace, build_index
from app.db.testing import temporary_database
from app.engine.adapter import EngineAdapter
from app.engine.catalog import CatalogEngine
from app.load_test import MOVIES, TARGET_P95_MS, Visitor, cold_start, percentiles, under_load
from app.main import create_app
from app.personalization.engine import PersonalizedEngine
from app.schemas import parse_filters
from app.session import Signals
from app.synthetic import SEMANTIC_FIELDS, embeddings, permit, records

LIKES = (0, 1, 5, 50)
STEPS = ("catalog_ms", "profile_ms", "semantic_ms", "rank_ms", "rerank_ms", "engine_ms")
WARM_UP = 10
PAUSE = 2.0


class Lines(logging.Handler):
    """What the server would have written to its log."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.found.append(json.loads(record.getMessage()))


def step_by_step(engine: Engine, adapter: EngineAdapter, size: int, likes: int, samples: int) -> dict[str, Any]:
    """Every request is from somebody else, with other likes."""
    rng, lines, filters = random.Random(likes), Lines(), parse_filters(MOVIES)
    people = [Signals(tuple(f"movie:synthetic:{2 * n}" for n in rng.sample(range(size // 2), likes)))
              for _ in range(WARM_UP + samples)]
    logger = logging.getLogger("prism.metrics")
    logger.addHandler(lines)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for person in people:
        with telemetry.request("benchmark"):
            adapter.recommend(filters, 10, person.liked, person)
    logger.removeHandler(lines)
    measured = lines.found[WARM_UP:]
    return {step: percentiles([line[step] for line in measured]) for step in STEPS if step in measured[0]} | {
        "fallbacks": dict(Counter(line["fallback"] for line in measured if line.get("fallback"))),
        "strategies": dict(Counter(line.get("strategy", "default") for line in measured)),
        "queries": count_queries(engine, lambda: adapter.recommend(filters, 10, people[-1].liked, people[-1]))}


def queries_per_request(database: str, settings: dict[str, str]) -> dict[str, int]:
    """Statements for a whole POST /recommend, with the session and the new list, in a warm process."""
    counts = {}
    environment = {"PRISM_ENGINE": "domains", "PRISM_CATALOG": "postgres", "PRISM_STORAGE": "postgres",
                   "PRISM_DATABASE_URL": database, **settings}
    for likes in (0, 1, 5):
        app = create_app(Settings.from_env(environment))
        with TestClient(app) as http:
            visitor = Visitor(http)
            visitor.arrive(likes)  # Which also reads the catalogue into memory.
            counts[f"{likes} likes"] = count_queries(app.state.database, visitor.recommend)
    return counts


def prepare(engine: Engine, size: int, space: EmbeddingSpace) -> dict[str, Any]:
    lines = list(records(size))
    permit(engine)
    import_records(engine, lines, strict=True)
    approve(engine, source="synthetic", basis="benchmark", semantic_fields=SEMANTIC_FIELDS)
    if space.dimension:
        films = [line for line in lines if '"movie:synthetic:' in line]
        report = import_embeddings(engine, embeddings(space, films), space)
        if report.rejected:
            raise AssertionError(report.rejected[0])
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        db.execute(text("SET statement_timeout = 0"))
        db.execute(text("VACUUM ANALYZE"))
        return {name: db.scalar(text(f"SHOW {name}")) for name in ("server_version", "shared_buffers")}


def in_the_engine(engine: Engine, size: int, space: EmbeddingSpace, samples: int) -> dict[str, Any]:
    catalog = PostgresCatalog(engine)
    steps = {"default": step_by_step(engine, EngineAdapter(CatalogEngine(catalog)), size, 1, samples)}
    kinds = {"labels": EngineAdapter(PersonalizedEngine(catalog), personal=True)}
    semantic = EngineAdapter(PersonalizedEngine(catalog, SemanticRetrieval(engine, catalog), space), personal=True)
    if space.dimension:
        kinds["semantic, exact"] = semantic
    for name, adapter in kinds.items():
        for likes in LIKES:
            steps[f"{name}, {likes} likes"] = step_by_step(engine, adapter, size, likes, samples)
    if space.dimension:
        build_index(engine, space, "movie")
        for likes in LIKES[1:]:
            steps[f"semantic, with index, {likes} likes"] = step_by_step(engine, semantic, size, likes, samples)
    return steps


def over_http(database: str, space: EmbeddingSpace, duration: float, clients: Sequence[int],
              readers: Sequence[int], workers: int) -> dict[str, Any]:
    kinds = {"default": {}, "labels": {"PRISM_PERSONALIZATION": "labels"}}
    if space.dimension:
        kinds["semantic"] = {
            "PRISM_PERSONALIZATION": "semantic", "PRISM_EMBEDDING_MODEL": space.model,
            "PRISM_EMBEDDING_VERSION": space.version, "PRISM_EMBEDDING_DIMENSION": str(space.dimension)}
    loads = [(f"{count} without a pause", {"visitors": count}) for count in clients]
    loads += [(f"{count} pausing {PAUSE:g} s", {"visitors": count, "pause": PAUSE}) for count in readers]
    return {
        "queries_per_request": {kind: queries_per_request(database, chosen) for kind, chosen in kinds.items()},
        "cold_start": {kind: cold_start(database, chosen) for kind, chosen in kinds.items()},
        # The kinds take turns, so that a slow minute of the machine does not count against one of them.
        "http": {f"{kind}, {load}": under_load(database, chosen, seconds=duration, workers=workers, **options)
                 for load, options in loads for kind, chosen in kinds.items()}}


def run(size: int, dimension: int, samples: int, duration: float, clients: Sequence[int],
        readers: Sequence[int], workers: int) -> dict[str, Any]:
    space = EmbeddingSpace("synthetic", "1", dimension)
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url:
        engine = make_engine(url)
        result: dict[str, Any] = {"size": size, "dimension": dimension, "samples": samples, "seconds": duration,
                                  "target_p95_ms": TARGET_P95_MS}
        result["prepared_in_seconds"] = round(timed(lambda: result.update(prepare(engine, size, space))), 1)
        if samples:  # In a function of its own, so that its catalogue is gone when the visitors start.
            result["step_by_step"] = in_the_engine(engine, size, space, samples)
        elif dimension:
            build_index(engine, space, "movie")
        result |= over_http(url.render_as_string(hide_password=False), space, duration, clients, readers, workers)
        engine.dispose()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--size", type=int, default=1000, help="number of works, half of them movies")
    parser.add_argument("--dimension", type=int, default=64, help="of the vectors, or 0 to leave them out")
    parser.add_argument("--samples", type=int, default=100, help="measured requests per line, or 0 for HTTP only")
    parser.add_argument("--seconds", type=float, default=4, help="length of each HTTP run")
    parser.add_argument("--clients", type=int, nargs="*", default=[1, 9],
                        help="HTTP runs with so many visitors who send one request right after the other")
    parser.add_argument("--workers", type=int, default=1, help="server processes in the HTTP runs")
    parser.add_argument("--readers", type=int, nargs="*", default=[30],
                        help=f"HTTP runs with so many visitors who wait {PAUSE:g} seconds on average in between")
    args = parser.parse_args()
    if not os.environ.get("PRISM_TEST_DATABASE_URL"):
        raise SystemExit("Set PRISM_TEST_DATABASE_URL first. See app/infra/.env.example.")
    machine = {"python": platform.python_version(), "system": platform.platform(), "logical_processors": os.cpu_count()}
    print(json.dumps({"machine": machine, **run(
        args.size, args.dimension, args.samples, args.seconds, args.clients, args.readers, args.workers)},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
