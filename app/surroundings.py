"""What a measurement ran on, because the same program is slow where there is little to run on.

Only for measuring programs. Names no computer, user or path.
"""
from __future__ import annotations

import os
import platform
import time
from pathlib import Path
from statistics import median
from typing import Any

from sqlalchemy import Engine, text

_SETTINGS = ("server_version", "fsync", "synchronous_commit", "shared_buffers", "max_connections")


def processors(root: Path = Path("/")) -> dict[str, float | int]:
    """How many this process may use, and on Linux also what a container is allowed to use at most."""
    known = getattr(os, "sched_getaffinity", None)
    found: dict[str, float | int] = {"processors": len(known(0)) if known else os.cpu_count() or 1}
    quota, _, period = _read(root / "sys/fs/cgroup/cpu.max").partition(" ")
    if quota.isdigit() and period.strip().isdigit():
        found["allowed"] = round(int(quota) / int(period), 2)
    return found


def fixed_work(times: int = 15) -> dict[str, float]:
    """The same computation again and again, in ms. If it does not always take equally long, somebody else is busy."""
    took = []
    for _ in range(times):
        start = time.perf_counter()
        sum(n * n % 7 for n in range(100_000))
        took.append((time.perf_counter() - start) * 1000)
    return {"fastest": round(min(took), 1), "median": round(median(took), 1), "slowest": round(max(took), 1)}


def database(engine: Engine) -> dict[str, Any]:
    """Its settings, and how long the smallest question and the smallest write take. Leaves nothing behind."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        settings = {name: db.scalar(text(f"SHOW {name}")) for name in _SETTINGS}
        asked = [_took(lambda: db.execute(text("SELECT 1"))) for _ in range(50)]
        db.execute(text("CREATE TABLE measured_writes (n int)"))
        try:
            wrote = [_took(lambda: db.execute(text("INSERT INTO measured_writes VALUES (1)"))) for _ in range(30)]
        finally:
            db.execute(text("DROP TABLE measured_writes"))
    return {**settings, "question_ms": round(median(asked), 2), "write_ms": round(median(wrote), 2),
            "slowest_write_ms": round(max(wrote), 2)}


class Usage:
    """Processors in use from `Usage()` until `so_far()`, of the whole computer and of the container. Only on Linux."""

    def __init__(self, root: Path = Path("/")) -> None:
        self._root = root
        self._start, self._before = time.perf_counter(), self._now()

    def so_far(self) -> dict[str, float]:
        seconds, now = time.perf_counter() - self._start, self._now()
        used = {name: (now[name] - value) / seconds for name, value in self._before.items() if name in now}
        return {name: round(value, 2) for name, value in used.items()}

    def _now(self) -> dict[str, float]:
        """Seconds so far. `stolen` went to other computers on the same machine. `held_back` is how long this container
        was stopped, because it had used up what it is allowed to."""
        found = {}
        if (first := _read(self._root / "proc/stat").split("\n")[0].split())[:1] == ["cpu"] and len(first) > 8:
            each = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
            ticks = [int(value) / each for value in first[1:9]]
            found = {"busy": sum(ticks) - ticks[3] - ticks[4] - ticks[7], "waiting_for_disk": ticks[4],
                     "stolen": ticks[7]}
        lines = (line.split() for line in _read(self._root / "sys/fs/cgroup/cpu.stat").splitlines())
        group = {line[0]: int(line[1]) for line in lines if len(line) == 2 and line[1].isdigit()}
        for name, key in (("container", "usage_usec"), ("held_back", "throttled_usec")):
            if key in group:
                found[name] = group[key] / 1e6
        return found


def describe(engine: Engine) -> dict[str, Any]:
    return {"system": platform.system(), "python": platform.python_version(), **processors(),
            "fixed_work_ms": fixed_work(), "database": database(engine)}


def _took(work: Any) -> float:
    start = time.perf_counter()
    work()
    return (time.perf_counter() - start) * 1000


def _read(path: Path) -> str:
    try:
        return path.read_text("ascii", "replace")
    except OSError:  # Not Linux, or not a container.
        return ""
