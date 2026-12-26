"""Real HTTP requests to a server process of our own, and what its log says about them.

Used by app/personalization_benchmark.py. docs/agent/serving-readiness.md explains how to read the
numbers. The visitors run in this process, on the same machine as the server and the database.
"""
from __future__ import annotations

import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any

import httpx

from app.benchmark import percentile

TARGET_P95_MS = 300  # The proposed engineering target for POST /recommend. Nobody has agreed to it yet.
MOVIES = {"domain": "movie", "themes": []}
LOG_CONFIG = Path(__file__).with_name("logging.json")
SERVER_STEPS = ("queued_ms", "load_ms", "catalog_ms", "profile_ms", "semantic_ms", "turn_ms", "rank_ms", "rerank_ms",
                "save_ms", "total_ms")
# The same time in another way: for a connection, for the database and for this process, and computing.
SERVER_WAITS = ("pool_ms", "db_ms", "commit_ms", "cpu_ms")


@dataclass(frozen=True)
class Sample:
    seconds: float
    problem: str | None = None  # What went wrong, such as "503 SERVICE_UNAVAILABLE" or "ReadTimeout".


def percentiles(values: Sequence[float], shares: Iterable[int] = (50, 95, 99)) -> dict[str, float | None]:
    """In the unit of the values. None if there are too few of them for a value to lie beyond it."""
    return {f"p{share}": round(percentile(list(values), share / 100), 2) if len(values) * (100 - share) >= 100 else None
            for share in shares}


def outcome(samples: Sequence[Sample], elapsed: float) -> dict[str, Any]:
    """Latency of the answers that were fine, and how many were not."""
    fine = [sample.seconds * 1000 for sample in samples if sample.problem is None]
    problems = Counter(sample.problem for sample in samples if sample.problem is not None)
    found = {f"{name}_ms": value for name, value in percentiles(fine).items()}
    p95 = found["p95_ms"]
    return {**found, "max_ms": round(max(fine), 2) if fine else None,
            "requests": len(samples), "requests_per_second": round(len(fine) / elapsed, 1),
            "error_rate": round(sum(problems.values()) / len(samples), 4) if samples else None,
            "errors": dict(problems),
            "within_target": None if p95 is None else p95 <= TARGET_P95_MS and not problems}


def server_side(lines: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The same requests as the server saw them. `total_ms` leaves out `queued_ms`, the time in the queue before it."""
    steps = {step: percentiles([line[step] for line in lines if step in line], (50, 95))
             for step in SERVER_STEPS + SERVER_WAITS if any(step in line for line in lines)}
    asked = [line for line in lines if "strategy" in line]  # Only with personalisation.
    reasons = Counter(line["fallback"] for line in asked if line["fallback"])
    rate = round(sum(reasons.values()) / len(asked), 4) if asked else None
    reused = {"reused": sum(line["reused"] for line in lines if "reused" in line)} if any(
        "reused" in line for line in lines) else {}  # Lists that were not computed again.
    return {"requests": len(lines), **steps, **reused, "fallback_rate": rate, "fallbacks": dict(reasons)}


def slowest(lines: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The slowest twentieth next to the fifth in the middle: the mean of every step, and how many requests the same
    process had to work on in that time. Unlike the percentiles of single steps, these belong to the same requests.
    """
    if len(lines) < 100:
        return None
    ends = [datetime.fromisoformat(line["time"]).timestamp() * 1000 for line in lines]
    took = [line["total_ms"] + line.get("queued_ms", 0) for line in lines]
    spans = [(line.get("pid"), end - ms, end) for line, end, ms in zip(lines, ends, took)]

    def describe(chosen: Sequence[int]) -> dict[str, float]:
        def mean(values: Iterable[float]) -> float:
            return round(sum(values) / len(chosen), 1)
        found = {step: mean(lines[n].get(step, 0) for n in chosen) for step in SERVER_STEPS + SERVER_WAITS
                 if any(step in lines[n] for n in chosen)}
        together = mean(sum(pid == other and start < until and end > begin for other, begin, until in spans)
                        for pid, start, end in (spans[n] for n in chosen))
        return {"requests": len(chosen), "all_ms": mean(took[n] for n in chosen), **found, "at_the_same_time": together}

    order = sorted(range(len(lines)), key=took.__getitem__)
    return {"middle": describe(order[len(order) * 2 // 5:len(order) * 3 // 5]),
            "slowest": describe(order[-(len(order) // 20):])}


class _Family:
    """A process and all that it starts, on Windows. Ending a process there leaves its children running: the server is a
    child of the launcher of the virtual environment, and its workers are children of the server.

    `taskkill /T` looks for children by the number of their parent. Numbers are used again, so now and then it ends a
    program that has nothing to do with this one.
    """

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        import ctypes
        from ctypes import wintypes
        self._windows = ctypes.WinDLL("kernel32", use_last_error=True)
        self._windows.CreateJobObjectW.restype = wintypes.HANDLE
        self._job = wintypes.HANDLE(self._windows.CreateJobObjectW(None, None))
        if not self._windows.AssignProcessToJobObject(self._job, wintypes.HANDLE(int(process._handle))):
            process.kill()
            raise ctypes.WinError(ctypes.get_last_error())

    def end(self) -> None:
        self._windows.TerminateJobObject(self._job, 1)
        self._windows.CloseHandle(self._job)


class Server:
    """A real uvicorn, and its log. Every worker is a process with a catalogue of its own in memory."""

    def __init__(self, database: str, settings: Mapping[str, str], workers: int = 1) -> None:
        self._workers = workers
        # Settings of whoever runs this must not get into the measurement.
        own = {name: value for name, value in os.environ.items() if not name.upper().startswith("PRISM_")}
        self._environment = {**own, "PRISM_ENGINE": "domains", "PRISM_CATALOG": "postgres",
                             "PRISM_STORAGE": "postgres", "PRISM_DATABASE_URL": database, **settings}

    def __enter__(self) -> Server:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self._folder = tempfile.TemporaryDirectory(prefix="prism-load-test-")
        self._log = Path(self._folder.name) / "server.log"
        start = time.perf_counter()
        command = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--no-access-log",
                   "--workers", str(self._workers), "--log-config", str(LOG_CONFIG)]
        with self._log.open("wb") as log:
            self._process = subprocess.Popen(command, env=self._environment, stdout=subprocess.DEVNULL, stderr=log)
        self._family = _Family(self._process) if sys.platform == "win32" else None
        try:
            with httpx.Client(base_url=self.url, timeout=5) as http:
                # All of them: as long as one is still reading the catalogue, it keeps a processor from the others.
                while not (self._answers(http) and self._started() == self._workers):
                    if self._process.poll() is not None or time.perf_counter() - start > 60:
                        raise RuntimeError("the server did not start")
                    time.sleep(0.02)
        except BaseException:
            self.__exit__()
            raise
        self.ready_ms = round((time.perf_counter() - start) * 1000)
        return self

    def _started(self) -> int:
        return self._log.read_bytes().count(b"Application startup complete")

    @staticmethod
    def _answers(http: httpx.Client) -> bool:
        try:
            return http.get("/healthz").is_success
        except httpx.HTTPError:
            return False

    def __exit__(self, *_: object) -> None:
        if self._family:
            self._family.end()
        else:
            self._process.terminate()
        self._process.wait(10)
        for _ in range(100):  # The log cannot be deleted before the last of them is gone.
            try:
                self._folder.cleanup()
                return
            except PermissionError:
                time.sleep(0.05)
        raise RuntimeError("the server did not stop")

    def lines(self, since: datetime = datetime.min.replace(tzinfo=timezone.utc)) -> list[dict[str, Any]]:
        """What it logged about recommendations that it finished after this moment, or about all of them."""
        written = self._log.read_text(encoding="utf-8", errors="replace").splitlines()
        found = [json.loads(line) for line in written if line.startswith('{"time"')]
        return [line for line in found
                if line["event"] == "recommendation" and datetime.fromisoformat(line["time"]) >= since]


class Visitor:
    """One person with a session. Asks for one thing at a time, as the site does."""

    def __init__(self, http: httpx.Client, version: int = 0) -> None:
        self.http, self.version = http, version
        self.likes: list[float] = []  # How long each took, in seconds.

    def ask(self, path: str, **body: Any) -> dict[str, Any]:
        response = self.http.post(f"/api/v2/{path}", json={**body, "state_version": self.version})
        response.raise_for_status()
        self.version = response.json()["state_version"]
        return response.json()

    def arrive(self, likes: int = 0, seed: int = 0) -> None:
        """Opens the site and likes that many of the first 50 films."""
        first = self.ask("recommend", request_id="first", limit=50, filters=MOVIES)
        for turn, item in enumerate(random.Random(seed).sample(first["items"], likes)):
            start = time.perf_counter()
            self.ask("feedback", event_id=f"like-{turn}", action="like", item_key=item["item_key"],
                     snapshot_id=first["snapshot_id"])
            self.likes.append(time.perf_counter() - start)

    def like(self, item_key: str, theme: str) -> None:
        """Looks for a theme and likes one of the first 50 films that have it."""
        shown = self.ask("recommend", request_id=f"look-{self.version}", limit=50,
                         filters={**MOVIES, "themes": [theme]})
        self.ask("feedback", event_id=f"like-{item_key}", action="like", item_key=item_key,
                 snapshot_id=shown["snapshot_id"])

    def recommend(self) -> Sample:
        """After a failure the same request is sent again, as the contract asks of clients."""
        start, problem = time.perf_counter(), None
        try:
            self.ask("recommend", request_id=f"again-{self.version}", limit=10, filters=MOVIES)
        except httpx.HTTPStatusError as failed:
            problem = f"{failed.response.status_code} {_code(failed.response)}"
        except httpx.HTTPError as failed:
            problem = type(failed).__name__
        return Sample(time.perf_counter() - start, problem)


def _code(response: httpx.Response) -> str:
    try:
        return response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return "UNKNOWN"


def cold_start(database: str, settings: Mapping[str, str], *, restarts: int = 3) -> dict[str, Any]:
    """The first requests to a new process, by somebody whose session and like are already stored.

    PostgreSQL keeps running, so its own memory stays warm.
    """
    with Server(database, settings) as server, httpx.Client(base_url=server.url, timeout=60) as http:
        visitor = Visitor(http)
        visitor.arrive(likes=1)
        cookies, version = dict(http.cookies), visitor.version
    ready, asked, seen = [], [], []
    for _ in range(restarts):
        with Server(database, settings) as server, httpx.Client(
                base_url=server.url, timeout=60, cookies=cookies) as http:
            http.get("/healthz")  # So that opening the connection is not part of the first request.
            visitor = Visitor(http, version)
            samples = [visitor.recommend() for _ in range(12)]
            if problems := [sample.problem for sample in samples if sample.problem]:
                raise RuntimeError(f"a cold server answered with {problems[0]}")
            version = visitor.version
            seen += server.lines()
        ready.append(server.ready_ms)
        asked.append([sample.seconds * 1000 for sample in samples])
    return {"restarts": restarts, "ready_ms": round(median(ready)),
            "first_ms": round(median(times[0] for times in asked), 1),
            "slowest_first_ms": round(max(times[0] for times in asked), 1),
            "second_ms": round(median(times[1] for times in asked), 1),
            "warm_ms": round(median(median(times[2:]) for times in asked), 1), "server": server_side(seen)}


def under_load(database: str, settings: Mapping[str, str], *, visitors: int, seconds: float, pause: float = 0,
               warm_up: float = 1, likes: Sequence[int] = (1, 0, 5), workers: int = 1) -> dict[str, Any]:
    """Every visitor keeps asking for recommendations. Only what they ask for after the warm-up counts.

    Without a `pause` each sends the next request as soon as the last one is answered, which shows
    what the server can do at most. With one they wait that many seconds on average in between.
    The visitors take turns with the numbers of `likes`, so a single one has the first number.
    """
    samples: list[Sample] = []
    liking: list[float] = []
    failures: list[Exception] = []
    lock = threading.Lock()
    # Counting begins by the time of day, like the server's log. Between two clocks, or between two looks
    # at them on a busy machine, there would be room for requests that only one side counts.
    counts_from: list[datetime] = []
    ends_at: list[float] = []

    def begin() -> None:
        counts_from.append(datetime.now(timezone.utc) + timedelta(seconds=warm_up))
        ends_at.append(time.perf_counter() + warm_up + seconds)

    everybody = threading.Barrier(visitors, action=begin)

    def visit(number: int, url: str) -> None:
        rng, mine = random.Random(number), []
        try:
            with httpx.Client(base_url=url, timeout=60) as http:
                visitor = Visitor(http)
                visitor.arrive(likes[number % len(likes)], seed=number)
                everybody.wait(300)
                time.sleep(rng.uniform(0, pause))
                while time.perf_counter() < ends_at[0]:
                    counts = datetime.now(timezone.utc) >= counts_from[0]
                    sample = visitor.recommend()
                    if counts:
                        mine.append(sample)
                    time.sleep(rng.uniform(0.5, 1.5) * pause)
        except Exception as problem:
            failures.append(problem)
            everybody.abort()
            return
        with lock:
            samples.extend(mine)
            liking.extend(visitor.likes)

    with Server(database, settings, workers) as server:
        threads = [threading.Thread(target=visit, args=(number, server.url)) for number in range(visitors)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        if failures:
            # The others only noticed that somebody did not come.
            raise next((f for f in failures if not isinstance(f, threading.BrokenBarrierError)), failures[0])
        seen = server.lines(counts_from[0])
    return {"visitors": visitors, "pause_seconds": pause, "workers": workers, **outcome(samples, seconds),
            "like_p50_ms": round(median(liking) * 1000, 2) if liking else None, "server": server_side(seen)}
