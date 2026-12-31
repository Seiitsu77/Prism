"""The in-memory store's own rules. Shared behaviour is tested over HTTP for both stores."""
import subprocess
import sys
from datetime import timedelta

import pytest

from app.config import Settings
from app.main import create_app
from app.schemas import make_filters
from app.session import SessionState, Snapshot
from app.storage import InMemorySessionStore, RequestKey, Write, memory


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


def test_what_replies_were_about_is_read_without_a_trace(monkeypatch):
    """Not even the order in which sessions are forgotten changes. Buttons have ids of their own, and lists have no note."""
    monkeypatch.setattr(memory, "HISTORY_LIMIT", 3)
    now = [0.0]
    store = InMemorySessionStore(ttl_seconds=10, max_sessions=2, clock=lambda: now[0])
    first, second, empty = store.create(), store.create(), SessionState()

    def answer(token, kind, name, **extra):
        store.commit(token, Write(RequestKey(kind, name, "content"), 0, empty, None, empty.answer(**extra)))
    answer(first, "request", "old", reply="x", agent={"about": []})
    answer(first, "request", "list")
    answer(first, "request", "noted", reply="x", agent={"about": [["movie:a:1", 1, None, None]]})
    answer(first, "event", "button")
    answer(second, "request", "noted", reply="x", agent={"tool": "chat"})
    names = ["noted", "button", "list", "old", "none"]
    now[0] = 9
    assert store.told(first, names) == {"noted": [["movie:a:1", 1, None, None]], "list": None} and store.told(second, names) == {"noted": None}
    assert store.told(None, names) == store.told("made-up", names) == {}
    now[0] = 10.5
    assert store.told(first, names) == {} and len(store._sessions) == 2  # It is over, and to look does not make it last.
    assert store.load(second) is None and not store._sessions


@pytest.mark.parametrize("settings, reason", [
    (Settings(storage="postgres"), "^PRISM_STORAGE=postgres requires PRISM_DATABASE_URL$"),
    (Settings(storage="postgres", database_url=""), "^PRISM_STORAGE=postgres requires PRISM_DATABASE_URL$"),
    (Settings(storage="postgres", database_url="sqlite:///x"), "postgresql://"),
    (Settings(storage="redis"), "^Unknown PRISM_STORAGE: 'redis'. Use memory or postgres$"),
    (Settings(engine="typo"), "^Unknown PRISM_ENGINE: 'typo'. Use fake or domains$"),
    (Settings(catalog="synthetic"), "^Unknown PRISM_CATALOG: 'synthetic'. Use bundled or postgres$"),
    (Settings(catalog=""), "^Unknown PRISM_CATALOG"),
    # The fake engine cannot rank anything else, and must not look as if it did.
    (Settings(catalog="postgres", database_url="postgresql://h/d"), "^PRISM_CATALOG=postgres requires PRISM_ENGINE=domains"),
    (Settings(catalog="postgres", engine="domains"), "^PRISM_CATALOG=postgres requires PRISM_DATABASE_URL$"),
])
def test_wrong_settings_stop_startup(settings, reason):
    with pytest.raises(ValueError, match=reason):
        create_app(settings)


@pytest.mark.parametrize("engine, catalog, storage", [
    ("fake", "bundled", "memory"), ("fake", "bundled", "postgres"),
    ("domains", "bundled", "memory"), ("domains", "bundled", "postgres"),
    ("domains", "postgres", "memory"), ("domains", "postgres", "postgres"),
])
def test_every_documented_combination_can_be_configured(engine, catalog, storage):
    settings = Settings.from_env({"PRISM_ENGINE": engine, "PRISM_CATALOG": catalog, "PRISM_STORAGE": storage,
                                  "PRISM_DATABASE_URL": "postgresql://nobody@127.0.0.1:1/none"})
    app = create_app(settings)  # Connects on startup, not here.
    assert (app.state.database is not None) == ("postgres" in (catalog, storage))


def test_settings_from_before_there_was_a_catalogue_choice_mean_the_same():
    assert Settings.from_env({"PRISM_ENGINE": "domains"}).catalog == Settings().catalog == "bundled"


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
