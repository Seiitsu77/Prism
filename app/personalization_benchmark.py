"""What personalised recommendations cost, step by step, compared with the default ranking.

    python -m app.personalization_benchmark --size 10000 --dimension 64

Works in a database of its own on PRISM_TEST_DATABASE_URL and drops it afterwards. Everything in it is
invented by app/synthetic.py. The numbers come from the same measurements that the server writes to
its log. docs/agent/personalization.md explains them. They describe one machine and no real users.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import random
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from typing import Any

import httpx
from sqlalchemy import Engine, text

from app import telemetry
from app.benchmark import count_queries, percentile, summary, timed
from app.catalog.approval import approve
from app.catalog.embeddings import import_embeddings
from app.catalog.importer import import_records
from app.catalog.semantic import SemanticRetrieval
from app.catalog.serving import PostgresCatalog
from app.db.connection import make_engine
from app.db.embeddings import EmbeddingSpace, build_index
from app.db.testing import temporary_database
from app.engine.adapter import EngineAdapter
from app.engine.catalog import CatalogEngine
from app.personalization.engine import PersonalizedEngine
from app.schemas import parse_filters
from app.session import Signals
from app.synthetic import SEMANTIC_FIELDS, embeddings, records

LIKES = (0, 1, 5, 50)
STEPS = ("catalog_ms", "profile_ms", "semantic_ms", "rank_ms", "engine_ms")
MOVIES = {"domain": "movie", "themes": []}
WARM_UP = 10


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
    return {step: {f"p{share}": percentile([line[step] for line in measured], share / 100) for share in (50, 95)}
            for step in STEPS if step in measured[0]} | {
        "strategies": dict(Counter(line.get("strategy", "default") for line in measured)),
        "queries": count_queries(engine, lambda: adapter.recommend(filters, 10, people[-1].liked, people[-1]))}


def over_http(database: str, settings: dict[str, str], *, clients: int, duration: float) -> dict[str, Any]:
    """A real server with sessions in PostgreSQL. A third of the visitors like nothing, a third one film,
    and a third five. After that they only ask for recommendations."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "error"],
        env={**os.environ, "PRISM_ENGINE": "domains", "PRISM_CATALOG": "postgres", "PRISM_STORAGE": "postgres",
             "PRISM_DATABASE_URL": database, **settings}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    seconds, likes, lock, problems = [], [], threading.Lock(), []
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=5).raise_for_status()
                break
            except httpx.HTTPError:
                if server.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("the server did not start") from None
                time.sleep(0.2)

        def visit(number: int) -> None:
            mine, rng = [], random.Random(number)
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v2/", timeout=60) as http:
                    def ask(path: str, **body: Any) -> dict[str, Any]:
                        response = http.post(path, json=body)
                        response.raise_for_status()
                        return response.json()

                    first = state = ask("recommend", request_id="first", state_version=0, limit=50, filters=MOVIES)
                    for turn, item in enumerate(rng.sample(first["items"], (0, 1, 5)[number % 3])):
                        start = time.perf_counter()
                        state = ask("feedback", event_id=f"like-{turn}", state_version=state["state_version"],
                                    action="like", item_key=item["item_key"], snapshot_id=first["snapshot_id"])
                        with lock:
                            likes.append(time.perf_counter() - start)
                    until = time.perf_counter() + duration
                    while time.perf_counter() < until:
                        version = state["state_version"]
                        start = time.perf_counter()
                        state = ask("recommend", request_id=str(version), state_version=version, limit=10, filters=MOVIES)
                        mine.append(time.perf_counter() - start)
            except Exception as problem:
                problems.append(problem)
            with lock:
                seconds.extend(mine[2:])  # The first ones may have to wait for the others' warm-up.

        threads = [threading.Thread(target=visit, args=(number,)) for number in range(clients)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        server.terminate()
        server.wait(10)
    if problems:
        raise problems[0]
    return {**summary(seconds), "requests": len(seconds), "requests_per_second": round(len(seconds) / duration, 1),
            "like_p50_ms": round(percentile(likes, 0.5) * 1000, 2) if likes else None}


def prepare(engine: Engine, size: int, space: EmbeddingSpace) -> dict[str, Any]:
    lines = list(records(size))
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


def run(size: int, dimension: int, samples: int, duration: float) -> dict[str, Any]:
    space = EmbeddingSpace("synthetic", "1", dimension)
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url:
        engine = make_engine(url)
        result: dict[str, Any] = {"size": size, "dimension": dimension, "samples": samples}
        result["prepared_in_seconds"] = round(timed(lambda: result.update(prepare(engine, size, space))), 1)

        catalog = PostgresCatalog(engine)
        steps = result["step_by_step"] = {
            "default": step_by_step(engine, EngineAdapter(CatalogEngine(catalog)), size, 1, samples)}
        kinds = {"labels": EngineAdapter(PersonalizedEngine(catalog), personal=True)}
        semantic = EngineAdapter(PersonalizedEngine(catalog, SemanticRetrieval(engine, catalog), space), personal=True)
        if dimension:
            kinds["semantic, exact"] = semantic
        for name, adapter in kinds.items():
            for likes in LIKES:
                steps[f"{name}, {likes} likes"] = step_by_step(engine, adapter, size, likes, samples)
        if dimension:
            result["index_seconds"] = round(timed(lambda: build_index(engine, space, "movie")), 1)
            for likes in LIKES[1:]:
                steps[f"semantic, with index, {likes} likes"] = step_by_step(engine, semantic, size, likes, samples)

        address = url.render_as_string(hide_password=False)
        settings = {"default": {}, "labels": {"PRISM_PERSONALIZATION": "labels"}}
        if dimension:
            settings["semantic"] = {
                "PRISM_PERSONALIZATION": "semantic", "PRISM_EMBEDDING_MODEL": space.model,
                "PRISM_EMBEDDING_VERSION": space.version, "PRISM_EMBEDDING_DIMENSION": str(dimension)}
        result["http"] = {f"{name}, {clients} clients": over_http(address, chosen, clients=clients, duration=duration)
                          for name, chosen in settings.items() for clients in (3, 9)}
        engine.dispose()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--size", type=int, default=1000, help="number of works, half of them movies")
    parser.add_argument("--dimension", type=int, default=64, help="of the vectors, or 0 to leave them out")
    parser.add_argument("--samples", type=int, default=100, help="measured requests per line")
    parser.add_argument("--seconds", type=float, default=4, help="length of each HTTP run")
    args = parser.parse_args()
    if not os.environ.get("PRISM_TEST_DATABASE_URL"):
        raise SystemExit("Set PRISM_TEST_DATABASE_URL first. See app/infra/.env.example.")
    machine = {"python": platform.python_version(), "system": platform.platform(), "logical_processors": os.cpu_count()}
    print(json.dumps({"machine": machine, **run(args.size, args.dimension, args.samples, args.seconds)},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
