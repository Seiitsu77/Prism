"""Compares exact vector search with the HNSW index: speed, size, and how much the index misses.

    python -m app.retrieval_benchmark --size 10000 --dimension 1024

Works in a database of its own on PRISM_TEST_DATABASE_URL and drops it afterwards. All works and
vectors are invented by app/synthetic.py. Recall here is the share of the exact nearest neighbours
that the index also finds. It says nothing about whether those are good recommendations.
docs/agent/semantic-retrieval.md explains the method and how to read the numbers.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from sqlalchemy import Engine, func, select, text

from app.benchmark import SCENARIOS, summary, timed
from app.catalog.approval import approve
from app.catalog.embeddings import import_embeddings
from app.catalog.importer import import_records
from app.catalog.semantic import Approximate, SemanticRetrieval, nearest_by_index
from app.catalog.serving import PostgresCatalog, qualifying
from app.db.connection import make_engine
from app.db.embeddings import EmbeddingSpace, build_index, index_name
from app.db.tables import catalog_entries
from app.db.testing import temporary_database
from app.schemas import parse_filters
from app.synthetic import SEMANTIC_FIELDS, embeddings, permit, queries, records

# How many to find, and with which settings. The index never considers fewer than it has to return.
EF_SEARCH = {10: (40, 100, 200), 100: (100, 200, 400)}
WARM_UP = 10
Keys = list[str]


class Watch:
    """Separates the time it takes to invent the data from the time it takes to import it."""
    seconds = 0.0

    def over(self, lines: Iterable[str]) -> Iterator[str]:
        lines, start = iter(lines), time.perf_counter()
        for line in lines:
            self.seconds += time.perf_counter() - start
            yield line
            start = time.perf_counter()


def peak_memory_mb() -> float:
    """The most that this process has needed so far. PostgreSQL's own memory is not included."""
    if sys.platform != "win32":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1e6 if sys.platform == "darwin" else 1e3)
    counters = (ctypes.c_size_t * 10)()  # PROCESS_MEMORY_COUNTERS. The second field is the peak working set.
    process = ctypes.c_void_p(ctypes.windll.kernel32.GetCurrentProcess())
    ctypes.windll.psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), ctypes.sizeof(counters))
    return counters[1] / 1e6


def measure(search: Callable[[list[float]], tuple[Keys, bool]], asked: list[list[float]], rounds: int,
            truth: list[Keys] | None = None, limit: int = 0) -> tuple[dict[str, Any], list[Keys]]:
    """Every query once per round."""
    for query in asked[:WARM_UP]:
        search(query)
    answers: list[tuple[Keys, bool]] = []
    result: dict[str, Any] = summary(
        [timed(lambda: answers.append(search(query))) for _ in range(rounds) for query in asked])
    answers = answers[:len(asked)]
    found = [keys for keys, _ in answers]
    result["returned"] = {"least": min(map(len, found)), "most": max(map(len, found))}
    if truth is not None:
        shares = [len({*keys} & {*right[:limit]}) / len(right[:limit]) for keys, right in zip(found, truth) if right]
        result["recall"] = round(sum(shares) / len(shares), 4) if shares else None
        result["worst_recall"] = round(min(shares), 2) if shares else None
        result["answered_exactly"] = sum(exact for _, exact in answers) / len(answers)
    return result, found


def compare(engine: Engine, space: EmbeddingSpace, asked: list[list[float]], rounds: int) -> dict[str, Any]:
    retrieval = SemanticRetrieval(engine, PostgresCatalog(engine))
    results = {}
    for name, (chosen, excluded) in SCENARIOS.items():
        filters = {"domain": "movie", **chosen}
        parsed = parse_filters(filters)
        conditions = qualifying("movie", themes=parsed.themes, maximum=parsed.length_limit, excluded=excluded)

        def service(limit: int, approximate: Approximate | None) -> Callable[[list[float]], tuple[Keys, bool]]:
            def search(query: list[float]) -> tuple[Keys, bool]:
                found = retrieval.search(space, query, filters, limit=limit, excluded=excluded, approximate=approximate)
                return [match.item.item_key for match in found.items], found.exact
            return search

        def index_only(limit: int, settings: Approximate) -> Callable[[list[float]], tuple[Keys, bool]]:
            """Without looking further and without the exact search as a safety net."""
            def search(query: list[float]) -> tuple[Keys, bool]:
                with engine.begin() as db:
                    rows = nearest_by_index(db, space, "movie", query, conditions, limit, settings, iterative=False)
                return [row.item_key for row in rows], False
            return search

        with engine.begin() as db:
            candidates = db.scalar(select(func.count()).select_from(catalog_entries).where(*conditions))
        exact, truth = measure(service(max(EF_SEARCH), None), asked, rounds)
        results[name] = {"candidates": candidates, "exact": exact, "index": {}}
        for limit, settings in EF_SEARCH.items():
            cell = results[name]["index"][f"top {limit}"] = {}
            cell["default settings"], _ = measure(service(limit, Approximate()), asked, rounds, truth, limit)
            for ef_search in settings:
                always = Approximate(ef_search=ef_search, few=0)
                cell[f"ef_search {ef_search}"], _ = measure(service(limit, always), asked, rounds, truth, limit)
                cell[f"ef_search {ef_search}, index only"], _ = measure(
                    index_only(limit, always), asked, 1, truth, limit)
    return results


def run(size: int, dimension: int, query_count: int, rounds: int) -> dict[str, Any]:
    space = EmbeddingSpace("synthetic", "1", dimension)
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url:
        engine = make_engine(url)
        result: dict[str, Any] = {"size": size, "dimension": dimension, "queries": query_count, "rounds": rounds}
        permit(engine)
        import_records(engine, records(size), strict=True)
        approve(engine, source="synthetic", basis="benchmark", semantic_fields=SEMANTIC_FIELDS)
        for name in ("first_import", "repeated_import"):
            watch = Watch()
            seconds = timed(lambda: result.update(report=import_embeddings(
                engine, watch.over(embeddings(space, records(size))), space)))
            report = result.pop("report")
            result[name] = {"seconds": round(seconds - watch.seconds, 1), "inserted": report.inserted,
                            "unchanged": report.unchanged, "rejected": len(report.rejected)}
        result["peak_memory_after_import_mb"] = round(peak_memory_mb())
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            db.execute(text("SET statement_timeout = 0"))
            db.execute(text("VACUUM ANALYZE"))
            for setting in ("server_version", "shared_buffers", "work_mem"):
                result[setting] = db.scalar(text(f"SHOW {setting}"))
            result["pgvector"] = db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
            result["vectors_mb"] = round(db.scalar(text("SELECT pg_total_relation_size('media_embeddings')")) / 1e6, 1)
        result["index_build_seconds"] = round(timed(lambda: build_index(engine, space, "movie")), 1)
        with engine.begin() as db:
            result["index_mb"] = round(db.scalar(text("SELECT pg_relation_size(CAST(:name AS regclass))"),
                                                 {"name": index_name(space, "movie")}) / 1e6, 1)
        result["scenarios"] = compare(engine, space, queries(space, query_count), rounds)
        result["peak_memory_mb"] = round(peak_memory_mb())
        engine.dispose()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--size", type=int, default=1000, help="number of works, half of them movies")
    parser.add_argument("--dimension", type=int, default=1024)
    parser.add_argument("--queries", type=int, default=100)
    parser.add_argument("--rounds", type=int, default=2, help="how often each query is timed")
    args = parser.parse_args()
    if not os.environ.get("PRISM_TEST_DATABASE_URL"):
        raise SystemExit("Set PRISM_TEST_DATABASE_URL first. See app/infra/.env.example.")
    machine = {"python": platform.python_version(), "system": platform.platform(), "logical_processors": os.cpu_count()}
    print(json.dumps({"machine": machine, **run(args.size, args.dimension, args.queries, args.rounds)}, indent=2))


if __name__ == "__main__":
    main()
