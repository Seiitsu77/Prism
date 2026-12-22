"""Compares the PostgreSQL catalogue with the same records held in memory.

    python -m app.benchmark --size 10000

Works in a database of its own on PRISM_TEST_DATABASE_URL and drops it afterwards. All records are
invented, and the same size always produces the same ones. docs/agent/performance.md explains the
method and how to read the numbers. They describe one machine and are not a production forecast.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import random
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx
from backend.domains import recommend_from
from sqlalchemy import Engine, event, text

from app.catalog.approval import approve
from app.catalog.importer import import_records
from app.catalog.serving import PostgresCatalog
from app.db.connection import make_engine
from app.db.testing import temporary_database
from app.engine.adapter import EngineAdapter
from app.engine.catalog import CatalogEngine
from app.schemas import parse_filters

LABELS = [f"标签{n:03}" for n in range(200)]
WEIGHTS = [1 / (n + 1) for n in range(200)]  # A few labels are everywhere and most are rare.
WATCHED = [f"movie:synthetic:{n}" for n in range(0, 100, 2)]
SCENARIOS: dict[str, tuple[dict[str, Any], list[str]]] = {
    "no filter": ({"themes": []}, []),
    "length limit": ({"themes": [], "max_minutes": 100}, []),
    "common label": ({"themes": [LABELS[0]]}, []),
    "rare label": ({"themes": [LABELS[90]]}, []),
    "label, limit, 50 watched": ({"themes": [LABELS[5]], "max_minutes": 100}, WATCHED),
}
WARM_UP = 20
Recommend = Callable[[dict[str, Any], list[str]], Any]


def records(size: int) -> Iterator[str]:
    """Half movies, half anime. A tenth has no known length and another tenth no quality prior."""
    rng = random.Random(size)
    for number in range(size):
        domain, unit, lengths = (("movie", "minutes", (60, 200)), ("anime", "episodes", (1, 60)))[number % 2]
        labels = rng.choices(LABELS, WEIGHTS, k=8)
        yield json.dumps({
            "schema_version": 1, "item_key": f"{domain}:synthetic:{number}", "title": f"合成作品 {number}",
            "description": "自编简介。" * 40, "themes": labels[:2], "genres": labels[2:4], "tags": labels[4:],
            "creators": [{"name": f"作者{rng.randrange(size)}", "role": "导演"}], "studios": ["合成工作室"],
            "release_year": rng.randint(1960, 2026), "quality_prior": rng.random() if rng.random() > 0.1 else None,
            unit: rng.randint(*lengths) if rng.random() > 0.1 else None,
            "provenance": {"snapshot": f"benchmark-{size}", "license": "CC0-1.0"}})


def everything(engine: Engine) -> tuple[Any, ...]:
    """The same approved records, as the bundled catalogue holds its own: one tuple in memory."""
    catalog = PostgresCatalog(engine)
    return tuple(m for domain in ("anime", "movie") for m in catalog.candidates(domain).items)


def in_memory(items: tuple[Any, ...]) -> Callable[..., list[dict[str, Any]]]:
    return lambda **options: recommend_from(catalog=lambda: items, **options)


def percentile(values: list[float], share: float) -> float:
    return sorted(values)[min(len(values) - 1, int(len(values) * share))]


def summary(seconds: list[float]) -> dict[str, float]:
    return {f"p{share}_ms": round(percentile(seconds, share / 100) * 1000, 2) for share in (50, 95, 99)}


def timed(call: Callable[[], Any]) -> float:
    start = time.perf_counter()
    call()
    return time.perf_counter() - start


def one_at_a_time(recommend: Recommend, samples: int) -> tuple[dict[str, Any], list[str]]:
    """Times and answers for every scenario. Only watches the garbage collector, and never controls it."""
    results, answers, pauses, begun = {}, [], [], [0.0]

    def watch(phase: str, info: dict[str, int]) -> None:
        if phase == "start":
            begun[0] = time.perf_counter()
        elif info["generation"] == 2:
            pauses.append(time.perf_counter() - begun[0])

    gc.callbacks.append(watch)
    for name, scenario in SCENARIOS.items():
        answers.append(repr(recommend(*scenario)))
        for _ in range(WARM_UP):
            recommend(*scenario)
        pauses.clear()
        results[name] = summary([timed(lambda: recommend(*scenario)) for _ in range(samples)]) | {
            "full_collections": len(pauses),
            "pause_ms": round(sum(pauses) / len(pauses) * 1000, 1) if pauses else None}
    gc.callbacks.remove(watch)
    return results, answers


def http_load(kind: str, database: str, *, clients: int, duration: float) -> dict[str, Any]:
    """A real server process with sessions in PostgreSQL. Every client keeps asking, in its own session."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "app.benchmark", "--serve", kind, "--port", str(port)],
        env={**os.environ, "PRISM_BENCHMARK_DATABASE": database})
    root, seconds, lock = f"http://127.0.0.1:{port}", [], threading.Lock()
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                httpx.get(root + "/healthz", timeout=5).raise_for_status()
                break
            except httpx.HTTPError:
                if server.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("the server did not start") from None
                time.sleep(0.2)

        def visit(warm_up: bool, until: float) -> None:
            mine, version = [], 0
            with httpx.Client(base_url=root, timeout=30) as http:
                while time.perf_counter() < until:
                    filters, _ = list(SCENARIOS.values())[version % len(SCENARIOS)]
                    body = {"request_id": str(version), "state_version": version, "limit": 10,
                            "filters": {"domain": "movie", **filters}}
                    mine.append(timed(lambda: http.post("/api/v2/recommend", json=body).raise_for_status()))
                    version += 1
            if not warm_up:
                with lock:
                    seconds.extend(mine)

        for warm_up, length in ((True, 2.0), (False, duration)):
            until = time.perf_counter() + length
            threads = [threading.Thread(target=visit, args=(warm_up, until)) for _ in range(clients)]
            start = time.perf_counter()
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            elapsed = time.perf_counter() - start
    finally:
        server.terminate()
        server.wait(10)
    return {**summary(seconds), "requests_per_second": round(len(seconds) / elapsed, 1), "requests": len(seconds)}


def serve(kind: str, port: int) -> None:
    import uvicorn

    from app.config import Settings
    from app.main import create_app
    url = os.environ["PRISM_BENCHMARK_DATABASE"]
    if kind == "postgres":
        app = create_app(Settings(engine="domains", catalog="postgres", storage="postgres", database_url=url))
    else:
        app = create_app(Settings(storage="postgres", database_url=url), engine=in_memory(everything(make_engine(url))))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="error", access_log=False)


def explain(engine: Engine) -> dict[str, list[str]]:
    """The plans of the statements that the catalogue really sends."""
    plans = {}
    for name, (filters, excluded) in SCENARIOS.items():
        sent: list[tuple[str, Any]] = []

        def listen(_c: Any, _cursor: Any, statement: str, values: Any, *_: Any) -> None:
            sent.append((statement, values))

        event.listen(engine, "before_cursor_execute", listen)
        PostgresCatalog(engine).candidates("movie", themes=filters["themes"], maximum=filters.get("max_minutes"),
                                           excluded=excluded)
        event.remove(engine, "before_cursor_execute", listen)
        with engine.begin() as db:
            for step, (statement, values) in zip(("match", "load"), sent[1:]):
                rows = db.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) " + statement, values)
                # Long lists of keys say nothing about the plan.
                plans[f"{name}: {step}"] = [r[0] if len(r[0]) < 160 else r[0][:150] + " …" for r in rows]
    return plans


def count_queries(engine: Engine, call: Callable[[], Any]) -> int:
    sent: list[str] = []

    def listen(*args: Any) -> None:
        sent.append(args[2])

    event.listen(engine, "before_cursor_execute", listen)
    call()
    event.remove(engine, "before_cursor_execute", listen)
    return len(sent)


def run(size: int, samples: int, duration: float) -> dict[str, Any]:
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url:
        engine = make_engine(url)
        lines = list(records(size))
        result: dict[str, Any] = {"size": size, "samples": samples}
        result["import_seconds"] = round(timed(lambda: import_records(engine, lines, strict=True)), 2)
        result["approve_seconds"] = round(timed(lambda: approve(engine, source="synthetic", basis="benchmark")), 2)
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            db.execute(text("VACUUM ANALYZE"))
            result["postgresql"] = db.scalar(text("SHOW server_version"))
            result["shared_buffers"] = db.scalar(text("SHOW shared_buffers"))

        catalog = PostgresCatalog(engine)

        def through(recommend: Any) -> Recommend:
            adapter = EngineAdapter(recommend)
            return lambda filters, excluded: adapter.recommend(
                parse_filters({"domain": "movie", **filters}), 10, excluded).items

        database = through(CatalogEngine(catalog))
        first = SCENARIOS["no filter"]
        result["first_request"] = {
            "queries": count_queries(engine, lambda: result.update(cold_ms=round(timed(lambda: database(*first)) * 1000))),
            "ms": result.pop("cold_ms")}
        result["queries_afterwards"] = {
            name: count_queries(engine, lambda: database(*scenario)) for name, scenario in SCENARIOS.items()}
        result["candidates"] = {
            name: len(catalog.candidates("movie", themes=filters["themes"], maximum=filters.get("max_minutes"),
                                         excluded=excluded).items) for name, (filters, excluded) in SCENARIOS.items()}
        result["reading_only"] = {name: summary([timed(lambda: catalog.candidates(
            "movie", themes=filters["themes"], maximum=filters.get("max_minutes"), excluded=excluded))
            for _ in range(WARM_UP + samples)][WARM_UP:]) for name, (filters, excluded) in SCENARIOS.items()}
        # One after the other, each without the other's records in the process.
        from_database, answers = one_at_a_time(database, samples)
        half = PostgresCatalog(engine, max_kept=result["candidates"]["no filter"] // 2)
        crowded = through(CatalogEngine(half))
        crowded(*first)
        result["twice_the_capacity"] = summary([timed(lambda: crowded(*first)) for _ in range(20)])
        del catalog, database, half, crowded
        from_memory, expected = one_at_a_time(through(in_memory(everything(engine))), samples)
        if answers != expected:
            raise AssertionError("the backends disagree")
        result["one_at_a_time"] = {name: {"memory": from_memory[name], "postgres": from_database[name]}
                                   for name in SCENARIOS}
        address = url.render_as_string(hide_password=False)
        result["http"] = {
            f"{clients} client{'s' * (clients > 1)}": {
                kind: http_load(kind, address, clients=clients, duration=duration) for kind in ("memory", "postgres")}
            for clients in (1, 8)}
        result["plans"] = explain(engine)
        engine.dispose()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--size", type=int, default=1000, help="number of records, half of them movies")
    parser.add_argument("--samples", type=int, default=200, help="measured requests per scenario")
    parser.add_argument("--seconds", type=float, default=5, help="length of each HTTP run, at least 15 for 50000 records")
    parser.add_argument("--serve", choices=("memory", "postgres"), help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.serve:
        return serve(args.serve, args.port)
    if not os.environ.get("PRISM_TEST_DATABASE_URL"):
        raise SystemExit("Set PRISM_TEST_DATABASE_URL first. See app/infra/.env.example.")
    machine = {"python": platform.python_version(), "system": platform.platform(), "processor": platform.processor(),
               "logical_processors": os.cpu_count()}
    print(json.dumps({"machine": machine, **run(args.size, args.samples, args.seconds)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
