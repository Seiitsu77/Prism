"""The in-memory store's own rules. Shared behaviour is tested over HTTP for both stores."""
import subprocess
import sys
from datetime import timedelta

import pytest

from app.config import Settings
from app.schemas import make_filters
from app.session import SessionState, Snapshot
from app.storage import InMemorySessionStore, RequestKey, Write, make_store, memory


def test_idle_sessions_expire_and_active_ones_do_not():
    now = [0.0]
    store = InMemorySessionStore(ttl_seconds=10, clock=lambda: now[0])
    idle, busy = store.create(), store.create()
    now[0] = 8
    assert store.load(busy)
    now[0] = 12
    assert store.load(idle) is None
    assert store.load(busy)


def test_capacity_drops_the_least_recently_used():
    store = InMemorySessionStore(max_sessions=2)
    first, second = store.create(), store.create()
    store.load(first)
    third = store.create()
    assert store.load(second) is None
    assert store.load(first) and store.load(third)


def test_history_is_bounded_but_keeps_the_current_snapshot(monkeypatch):
    monkeypatch.setattr(memory, "HISTORY_LIMIT", 3)
    store, state = InMemorySessionStore(), SessionState()
    token = store.create()
    for number in range(10):
        after, _ = state.advance(Snapshot(f"s{number}", make_filters("anime"), ()), None)
        key = RequestKey("request", str(number), "content")
        store.commit(token, Write(key, state.version, after, None, after.answer()))
        state = after
    assert store.load(token, snapshot_id="s9").seen is state.current
    assert store.load(token, RequestKey("request", "9", "content")).original
    assert store.load(token, snapshot_id="s6").seen is None
    assert store.load(token, RequestKey("request", "6", "content")).original is None


@pytest.mark.parametrize("settings, reason", [
    (Settings(storage="postgres"), "PRISM_DATABASE_URL"),
    (Settings(storage="postgres", database_url="sqlite:///x"), "postgresql://"),
    (Settings(storage="redis"), "redis"),
])
def test_wrong_storage_settings_stop_startup(settings, reason):
    with pytest.raises((RuntimeError, ValueError), match=reason):
        make_store(settings)


def test_database_password_stays_out_of_the_settings_repr():
    settings = Settings.from_env({"PRISM_STORAGE": "postgres", "PRISM_DATABASE_URL": "postgresql://u:hunter2@h/d"})
    assert settings.database_url and "hunter2" not in repr(settings)


def test_memory_mode_needs_no_database_packages():
    code = ("import sys; sys.modules.update(dict.fromkeys(['sqlalchemy', 'alembic', 'psycopg', 'pgvector']));"
            "from app.config import Settings; from app.main import create_app; create_app(Settings())")
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)


def skip_ttl(value):
    return Settings.from_env({"PRISM_SKIP_TTL_HOURS": value}).skip_ttl


def test_skip_duration_defaults_to_a_day():
    assert Settings().skip_ttl == Settings.from_env({}).skip_ttl == timedelta(hours=24)


@pytest.mark.parametrize("value, hours", [
    ("1", 1), ("2", 2), ("8759", 8759), ("8760", 8760),
    ("01", 1), ("024", 24), ("0000008760", 8760), ("0" * 5000 + "24", 24),
])
def test_skip_duration_is_read_as_a_whole_number(value, hours):
    assert skip_ttl(value) == timedelta(hours=hours)


@pytest.mark.parametrize("value", [
    "0", "8761", "9999", "10000",
    # The size counts, not how many digits come first.
    "00", "0" * 5000, "0000008761", "000000001999999", "0" * 5000 + "8761",
    # Longer than Python is willing to convert, or than a duration can hold.
    "9" * 20, "9" * 5000, "000000001" + "0" * 5000,
    "", " ", "-1", "+1", "1.5", "1e3", "1_0", "0x18", " 24", "24 ", "24\n", "24h", "forever", "\u0664", "\u00b2",
], ids=lambda value: ascii(value[:16]) + f"-{len(value)}")
def test_skip_duration_must_be_from_an_hour_to_a_year(value):
    with pytest.raises(ValueError, match="^PRISM_SKIP_TTL_HOURS must be a whole number of hours from 1 to 8760$"):
        skip_ttl(value)
