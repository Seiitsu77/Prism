"""Skipping hides an item for a while. Every test sets the time itself, so none depends on the clock."""
from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings
from app.main import create_app
from app.session import FeedbackEvent

START = datetime(2026, 3, 28, 12, tzinfo=timezone.utc)
DAY, TICK = timedelta(hours=24), timedelta(microseconds=1)
BOTH = ["movie:demo:1", "movie:demo:2"]


class Clock:
    now = START

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def movies(make_app, helpers, clock):
    api = helpers.Api(make_app(clock=clock))
    api.recommend({"domain": "movie", "themes": []})
    api.first_list = api.state["snapshot_id"]
    return api


@pytest.fixture
def visible(movies, helpers, clock):
    """What a fresh recommendation contains at a given time after the start."""
    def at(elapsed, domain="movie"):
        clock.now = START + elapsed
        return helpers.keys(movies.recommend({"domain": domain, "themes": []}))
    return at


def skip(api, item_key, event_id):
    response = api.feedback("skip", item_key, event_id=event_id, snapshot_id=api.first_list)
    assert response.status_code == 200, response.text
    return response


def active(api):
    events = api.http.get("/api/v2/session?include=feedback").json()["feedback"]["active_events"]
    return [e["event_id"] for e in events]


def test_a_skip_ends_exactly_when_its_time_is_up(movies, visible):
    skip(movies, "movie:demo:1", "s")
    assert visible(timedelta(0)) == ["movie:demo:2"]
    assert visible(DAY - TICK) == ["movie:demo:2"]
    assert visible(DAY) == BOTH
    assert visible(DAY + TICK) == BOTH


def test_the_event_outlives_its_effect(movies, visible, store):
    skip(movies, "movie:demo:1", "s")
    recorded = store.history(movies.http.cookies["prism_session"])
    assert visible(DAY * 10) == BOTH
    assert active(movies) == ["s"]
    assert store.history(movies.http.cookies["prism_session"]) == recorded
    assert (recorded[0].action, recorded[0].created_at) == ("skip", START)


def test_undo_lifts_a_skip_at_once_and_is_harmless_after_it_expired(movies, visible, helpers, clock):
    skip(movies, "movie:demo:1", "a")
    assert helpers.keys(movies.undo("a")) == BOTH
    skip(movies, "movie:demo:1", "b")
    clock.now = START + DAY
    assert helpers.keys(movies.undo("b")) == BOTH
    assert active(movies) == []


def test_each_skip_runs_on_its_own_clock(movies, visible, clock):
    skip(movies, "movie:demo:1", "a")
    clock.now = START + timedelta(hours=10)
    skip(movies, "movie:demo:2", "b")
    assert visible(DAY - TICK) == []
    assert visible(DAY) == ["movie:demo:1"]
    assert visible(DAY + timedelta(hours=10) - TICK) == ["movie:demo:1"]
    assert visible(DAY + timedelta(hours=10)) == BOTH
    assert active(movies) == ["a", "b"]


def test_skipping_again_extends_the_time_and_undoing_that_restores_the_first(movies, visible, clock):
    skip(movies, "movie:demo:1", "a")
    clock.now = START + timedelta(hours=10)
    skip(movies, "movie:demo:1", "b")
    assert visible(DAY) == ["movie:demo:2"]  # The first has ended, the second has not.
    clock.now = START + timedelta(hours=11)
    movies.undo("b")
    assert visible(DAY - TICK) == ["movie:demo:2"]
    assert visible(DAY) == BOTH


def test_an_item_can_be_skipped_again_after_coming_back(movies, visible, clock):
    skip(movies, "movie:demo:1", "a")
    assert visible(DAY) == BOTH
    skip(movies, "movie:demo:1", "b")
    assert visible(DAY * 2 - TICK) == ["movie:demo:2"]
    assert visible(DAY * 2) == BOTH


def test_watching_does_not_expire_even_if_the_item_was_also_skipped(movies, visible):
    skip(movies, "movie:demo:1", "s")
    movies.feedback("watched", "movie:demo:1", event_id="w", snapshot_id=movies.first_list)
    assert visible(DAY * 365) == ["movie:demo:2"]
    movies.undo("w")
    assert visible(DAY * 365) == BOTH


def test_a_skip_is_not_a_dislike(movies, visible):
    before = movies.state["items"]
    skip(movies, "movie:demo:1", "s")
    visible(DAY)
    assert movies.state["items"] == before  # Same place, same score, as if it had never been skipped.
    assert visible(timedelta(0), domain="anime") == ["anime:demo:2"]


def test_chat_follows_the_same_rule(movies, helpers, clock):
    assert helpers.keys(movies.chat("第一部跳过")) == ["movie:demo:2"]
    clock.now = START + DAY
    assert helpers.keys(movies.chat("想看心理博弈类电影")) == BOTH


def test_the_duration_is_configurable(store, helpers, clock):
    settings = Settings.from_env({"PRISM_SKIP_TTL_HOURS": "2"})
    api = helpers.Api(create_app(settings, store=store, clock=clock))
    api.recommend({"domain": "movie", "themes": []})
    skip_from = api.state["snapshot_id"]
    api.feedback("skip", "movie:demo:1", snapshot_id=skip_from)
    for elapsed, expected in ((timedelta(hours=2) - TICK, ["movie:demo:2"]), (timedelta(hours=2), BOTH)):
        clock.now = START + elapsed
        assert helpers.keys(api.recommend({"domain": "movie", "themes": []})) == expected


@pytest.mark.parametrize("zone", [timezone(timedelta(hours=8)), timezone(timedelta(hours=-5))])
def test_only_the_instant_counts_not_the_zone(movies, visible, clock, store, zone):
    clock.now = START.astimezone(zone)
    skip(movies, "movie:demo:1", "s")
    assert visible(DAY - TICK) == ["movie:demo:2"]
    assert visible(DAY) == BOTH
    stored = store.history(movies.http.cookies["prism_session"])[0].created_at
    assert stored == START and stored.utcoffset() == timedelta(0)


def test_a_time_without_a_zone_is_refused():
    with pytest.raises(ValueError, match="time zone"):
        FeedbackEvent("e", "skip", datetime(2026, 3, 28, 12))
