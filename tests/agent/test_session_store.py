from app import session as session_module
from app.schemas import make_filters
from app.session import Proposal, SessionStore


def test_idle_sessions_expire_and_active_ones_do_not():
    now = [0.0]
    store = SessionStore(ttl_seconds=10, clock=lambda: now[0])
    idle, busy = store.new(), store.new()
    store.add(idle)
    store.add(busy)
    now[0] = 8
    assert store.find(busy.token) is busy
    now[0] = 12
    assert store.find(idle.token) is None
    assert store.find(busy.token) is busy


def test_capacity_drops_the_least_recently_used():
    store = SessionStore(max_sessions=2)
    first, second, third = store.new(), store.new(), store.new()
    store.add(first)
    store.add(second)
    store.find(first.token)
    store.add(third)
    assert store.find(second.token) is None
    assert store.find(first.token) is first and store.find(third.token) is third


def test_history_is_bounded_but_keeps_the_current_snapshot(monkeypatch):
    monkeypatch.setattr(session_module, "HISTORY_LIMIT", 3)
    session = SessionStore.new()
    for number in range(10):
        session.commit(Proposal(make_filters("anime"), 10, ()), f"s{number}")
        session.remember(("request", str(number)), number, {})
    assert session.snapshot("s9") is session.current
    assert len(session._snapshots) == len(session._replays) == 3
