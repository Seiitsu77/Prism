"""What the measuring programs say about slow requests and about the computer. The files of Linux are made up."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app import surroundings
from app.load_test import slowest

START = datetime(2027, 1, 1, tzinfo=timezone.utc)


def line(ends, total, pid=1, queued=0.0, **steps):
    return {"time": (START + timedelta(milliseconds=ends)).isoformat(), "total_ms": total, "queued_ms": queued,
            "pid": pid, **steps}


def test_the_slowest_requests_are_described_as_a_whole():
    # Every 100 ms one that takes 10. Then ten at once in one process, and one next to them in another.
    calm = [line(100 * n, 10, load_ms=2, rank_ms=8, cpu_ms=9) for n in range(190)]
    crowd = [line(30_000 + n, 300, queued=50, load_ms=250, rank_ms=8, cpu_ms=9) for n in range(10)]
    found = slowest([*crowd, line(30_000, 11, pid=2, load_ms=2, rank_ms=8, cpu_ms=9), *calm])
    assert found["slowest"] == {"requests": 10, "all_ms": 350, "queued_ms": 50, "load_ms": 250, "rank_ms": 8,
                                "total_ms": 300, "cpu_ms": 9, "at_the_same_time": 10}
    assert found["middle"] == {"requests": 40, "all_ms": 10, "queued_ms": 0, "load_ms": 2, "rank_ms": 8, "total_ms": 10,
                               "cpu_ms": 9, "at_the_same_time": 1}


def test_a_few_requests_have_no_slowest_twentieth():
    assert slowest([line(n, 10) for n in range(99)]) is None and slowest([line(n, 10) for n in range(100)])


@pytest.fixture
def linux(tmp_path, monkeypatch):
    monkeypatch.setattr("os.sysconf", lambda name: {"SC_CLK_TCK": 50}[name], raising=False)

    def write(name, content):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, "ascii")
    write.root = tmp_path
    return write


def test_a_container_knows_its_limit(linux):
    linux("sys/fs/cgroup/cpu.max", "150000 100000\n")
    assert surroundings.processors(linux.root)["allowed"] == 1.5
    linux("sys/fs/cgroup/cpu.max", "max 100000\n")
    assert surroundings.processors(linux.root).keys() == {"processors"}


def test_what_was_in_use_and_what_others_took(linux, monkeypatch):
    now = [10.0]
    monkeypatch.setattr(surroundings.time, "perf_counter", lambda: now[0])
    #                          user nice system idle iowait irq softirq steal guest
    linux("proc/stat", "cpu  1000 0 500 9000 100 0 0 50 7 0\ncpu0 1 1 1 1 1 1 1 1 1 1\n")
    linux("sys/fs/cgroup/cpu.stat", "usage_usec 5000000\nuser_usec 1\nnr_throttled 3\nthrottled_usec 1000000\n")
    usage = surroundings.Usage(linux.root)
    now[0] += 10
    linux("proc/stat", "cpu  1500 0 1000 9500 200 0 100 150 7 0\n")
    linux("sys/fs/cgroup/cpu.stat", "usage_usec 25000000\nthrottled_usec 6000000\n")
    assert usage.so_far() == {"busy": 2.2, "waiting_for_disk": 0.2, "stolen": 0.2, "container": 2, "held_back": 0.5}


def test_without_these_files_nothing_is_claimed(tmp_path):
    assert surroundings.Usage(tmp_path).so_far() == {}
    assert surroundings.processors(tmp_path).keys() == {"processors"}
    took = surroundings.fixed_work(3)
    assert 0 < took["fastest"] <= took["median"] <= took["slowest"] and json.dumps(took)
