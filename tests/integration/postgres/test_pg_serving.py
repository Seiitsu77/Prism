"""Recommendations from the approved catalogue in PostgreSQL, over HTTP. Every record here is invented."""
import gc
import itertools
import json
import logging
import random
import threading
import time
import unicodedata
import weakref
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from app.catalog.approval import approve, withdraw
from app.catalog.media import to_media
from app.catalog.serving import PostgresCatalog
from app.config import Settings
from app.engine.catalog import CatalogEngine
from app.main import create_app
from app.session import Exclusions
from backend.domains import MODEL_VERSION, recommend_from
from backend.domains.media import Media, Provenance

FLOW = json.loads((Path(__file__).parents[3] / "contracts/flow.json").read_text(encoding="utf-8"))
MOVIES, ANIME = {"domain": "movie", "themes": []}, {"domain": "anime", "themes": []}


def work(key, **changes):
    """`m1` is a movie of 90 minutes and `a1` an anime of 12 episodes."""
    domain, length = {"m": ("movie", {"minutes": 90}), "a": ("anime", {"episodes": 12})}[key[0]]
    return {"schema_version": 1, "item_key": f"{domain}:synthetic:{key[1:]}", "title": key, "quality_prior": 0.5,
            "provenance": {"snapshot": "fixture-1"}, **length, **changes}


@pytest.fixture
def open_shop(shop, browser):
    """Publishes records and returns a browser on an application that serves them."""
    def start(*records, **options):
        if records:
            shop.publish(*records)
        return browser(shop.boot(**options))
    return start


def titles(response):
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


# What is served


@pytest.mark.parametrize("storage", ["memory", "postgres"])
def test_the_contract_flow_replays_exactly(shop, sequential_ids, storage):
    from app.db.__main__ import seed
    seed(shop.engine)
    http = TestClient(shop.boot(storage, new_id=sequential_ids))
    for step in FLOW:
        body = step.get("request")
        response = http.post("/api/v2/" + step["path"], json=body) if body else http.get("/api/v2/" + step["path"])
        answer, expected = response.json(), dict(step["response"])
        # The words are an example, everything else is not.
        assert bool(answer.pop("reply", "")) == bool(expected.pop("reply", "")) and answer == expected


@pytest.fixture
def sequential_ids():
    counters = {kind: itertools.count(1) for kind in "se"}
    return lambda kind: f"{kind}{next(counters[kind])}"


def test_approved_records_appear_without_a_restart(shop, open_shop):
    api = open_shop()
    assert titles(api.recommend(MOVIES)) == []  # Empty, and not the bundled works instead.
    shop.load(work("m1", themes=["心理博弈"]), work("a1", themes=["心理博弈"]))
    assert titles(api.recommend(MOVIES)) == []
    approve(shop.engine, source="synthetic", basis="b")
    assert titles(api.recommend(MOVIES)) == ["m1"]
    assert titles(api.chat("想看心理博弈类动漫，最多12集")) == ["a1"]
    shop.publish(work("m2", quality_prior=0.9))
    assert titles(api.recommend(MOVIES)) == ["m2", "m1"]
    shop.publish(work("m1", title="改名", quality_prior=1))
    assert titles(api.recommend(MOVIES)) == ["改名", "m2"]
    withdraw(shop.engine, items=["movie:synthetic:1"], basis="b")
    assert titles(api.recommend(MOVIES)) == ["m2"]


def test_unknown_length_only_matters_when_there_is_a_limit(open_shop):
    api = open_shop(work("m1", minutes=None), work("m2", minutes=120), work("m3", minutes=121),
                    work("a1", episodes=None, minutes=20), work("a2", episodes=12, minutes=None))
    assert titles(api.recommend(MOVIES)) == ["m1", "m2", "m3"]
    assert api.state["items"][0]["minutes"] is None
    assert titles(api.recommend(MOVIES | {"max_minutes": 120})) == ["m2"]
    assert titles(api.recommend(ANIME | {"max_episodes": 12})) == ["a2"]
    assert titles(api.recommend(ANIME)) == ["a1", "a2"]


def test_themes_genres_and_tags_match_alike(open_shop):
    api = open_shop(work("m1", themes=["悬疑"]), work("m2", genres=["悬疑"]), work("m3", tags=["Cafe\u0301  noir"]),
                    work("m4", title="悬疑", description="悬疑", studios=["悬疑"], metadata_json={"tags": ["悬疑"]}),
                    work("m5", tags=["悬疑片", "café noir"]))
    assert titles(api.recommend(MOVIES | {"themes": ["悬疑"]})) == ["m1", "m2"]
    # One label however it is typed: composed or not, and with any amount of space.
    for label in ("Café noir", "Cafe\u0301\u3000 noir"):
        assert titles(api.recommend(MOVIES | {"themes": ["没有", label]})) == ["m3"]
        assert api.state["items"][0]["evidence"] == ["Café noir"]


LABELS = ["悬疑", "科幻", "Café  noir", "Cafe\u0301 noir", "ｆｕｌｌ", "full", "A", "a", "a b", "a\u00a0b", "Å", "\u212b", "x" * 200]


def test_a_genre_that_is_ruled_out_is_in_no_list(shop, open_shop, browser):
    labelled = [work("m1", genres=["恐怖"]), work("m2", themes=["恐怖"]), work("m3", tags=["恐怖"]),
                work("m4", genres=["喜剧", "恐怖"]), work("m5", genres=["喜剧"]), work("m6", genres=["剧情"]), work("m7"),
                work("a1", genres=["恐怖"])]
    api = open_shop(*labelled)
    assert titles(api.recommend(MOVIES)) == [f"m{n}" for n in range(1, 8)]
    # Nothing is known about m7, so it may be a horror film. An unknown length does not qualify either.
    assert titles(api.chat("不要恐怖片")) == ["m5", "m6"]
    assert titles(api.chat("想看喜剧")) == ["m5"]
    assert titles(api.recommend(ANIME)) == ["a1"]
    # It is kept with the session, so another process knows it too.
    api = browser(shop.boot(), api)
    assert titles(api.recommend(MOVIES)) == ["m5", "m6"]
    assert titles(api.chat("取消排除")) == [f"m{n}" for n in range(1, 8)]
    assert [row.avoided for row in snapshots(shop)] == [[], *[["恐怖"]] * 4, []]


def random_record(rng, number):
    domain = rng.choice(["anime", "movie"])
    return {
        "item_key": f"{domain}:{rng.choice(['synthetic', 'test', 'demo'])}:{number}", "title": f" 作品  {number}",
        "genres": rng.sample(LABELS, rng.randint(0, 2)), "themes": rng.sample(LABELS, rng.randint(0, 2)),
        "tags": rng.sample(LABELS, rng.randint(0, 3)), "minutes": rng.choice([None, 1, 60, 90, 120, 121]),
        "episodes": rng.choice([None, 1, 12, 13]) if domain == "anime" else None,
        "quality_prior": rng.choice([None, 0, 0.1, 0.1 + 0.2, 1 / 3, 0.5, 1]), "family_id": rng.choice([None, "f"]),
    }


def test_the_same_catalogue_ranks_the_same_in_memory_and_in_the_database(shop):
    rng = random.Random(22)
    records = [random_record(rng, number) for number in range(400)]
    in_memory = [Media(**{k: tuple(v) if isinstance(v, list) else v for k, v in r.items()},
                       provenance=Provenance("fixture-1")) for r in records]
    shop.publish(*({"schema_version": 1, "provenance": {"snapshot": "fixture-1"}, **r} for r in records))
    engine, lengths = CatalogEngine(shop.catalog()), set()
    for _ in range(300):
        domain, length = rng.choice([("anime", "max_episodes"), ("movie", "max_minutes")])
        filters = {"domain": domain, "themes": rng.sample([*LABELS, "没有", " A "], rng.choice([0, 1, 1, 3]))}
        if rng.random() < 0.5:
            filters[length] = rng.choice([1, 12, 60, 90, 120, 500])
        options = {"filters": filters, "limit": rng.choice([1, 10, 50]),
                   "excluded": [m.item_key for m in rng.sample(in_memory, rng.choice([0, 0, 5, 200]))]}
        expected = recommend_from(catalog=lambda: in_memory, **options)
        assert engine(**options).items == expected, options
        lengths.add(len(expected))
    assert {0, 1, 50} <= lengths  # The comparison covered empty, short and full lists.


# Feedback


class Clock:
    now = datetime(2026, 3, 28, 12, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


def test_feedback_hides_and_undo_restores(open_shop):
    clock = Clock()
    api = open_shop(work("m1"), work("m2"), work("m3"), work("a1"), clock=clock)
    api.recommend(MOVIES)
    first = api.state["snapshot_id"]
    assert titles(api.feedback("watched", "movie:synthetic:1", event_id="w")) == ["m2", "m3"]
    assert titles(api.feedback("skip", "movie:synthetic:2", event_id="s")) == ["m3"]
    assert titles(api.feedback("save", "movie:synthetic:3")) == ["m3"]
    clock.now += timedelta(hours=24)
    assert titles(api.recommend(MOVIES)) == ["m2", "m3"]  # The skip is over, the film stays watched.
    assert titles(api.undo("w")) == ["m1", "m2", "m3"]

    # Feedback about a list from another page still counts, and only in its own domain.
    assert titles(api.recommend(ANIME)) == ["a1"]
    assert titles(api.feedback("watched", "movie:synthetic:3", snapshot_id=first)) == ["a1"]
    assert titles(api.recommend(MOVIES)) == ["m1", "m2"]


def test_the_skip_duration_can_be_configured(shop, browser):
    shop.publish(work("m1"), work("m2"))
    clock = Clock()
    app = create_app(Settings(
        engine="domains", catalog="postgres", storage="postgres", skip_ttl=timedelta(hours=2),
        database_url=shop.url.render_as_string(hide_password=False)), clock=clock)
    shop.apps.append(app)
    api = browser(app)
    api.recommend(MOVIES)
    api.feedback("skip", "movie:synthetic:1")
    for elapsed, expected in ((timedelta(hours=2, microseconds=-1), ["m2"]), (timedelta(hours=2), ["m1", "m2"])):
        clock.now = Clock.now + elapsed
        assert titles(api.recommend(MOVIES)) == expected
    assert shop.sql("SELECT DISTINCT config_revision FROM recommendation_snapshots") == [("skip_ttl_seconds=7200",)]


# Snapshots and versions


@pytest.mark.parametrize("storage", ["memory", "postgres"])
def test_a_catalogue_update_changes_no_answer_that_was_given(shop, open_shop, storage, helpers):
    api = open_shop(work("m1"), work("m2"), storage=storage)
    body = {"request_id": "r", "state_version": 0, "filters": MOVIES, "limit": 10}
    first = api.http.post("/api/v2/recommend", json=body)
    session = api.session()
    shop.publish(work("m1", title="改名", quality_prior=0.1), work("m3", quality_prior=1))
    withdraw(shop.engine, items=["movie:synthetic:2"], basis="b")

    assert api.session().content == session.content
    assert api.http.post("/api/v2/recommend", json=body).content == first.content
    # The old list still explains itself: what was second is second, even though it is gone by now.
    api.state = first.json()
    marked = api.chat("第二个看过了")
    assert (titles(marked), "event_id" in marked.json()) == (["m3", "改名"], True)
    assert api.http.get("/api/v2/session?include=feedback").json()["feedback"]["active_events"][0]["title"] == "m2"
    assert api.http.post("/api/v2/recommend", json=body).content == first.content
    # But what is no longer in a current list cannot be picked from it.
    assert helpers.error_code(api.feedback("save", "movie:synthetic:2")) == (422, "INVALID_REQUEST")


def snapshots(shop):
    return shop.sql("""
        SELECT r.*, ARRAY(SELECT jsonb_build_object('item_key', item_key, 'title', title, 'score', score,
                                                    'evidence', evidence) || details
                            FROM snapshot_items i WHERE (i.session_id, i.snapshot_id) = (r.session_id, r.snapshot_id)
                           ORDER BY position) AS items
          FROM recommendation_snapshots r ORDER BY state_version""")


def test_what_is_recorded_is_enough_to_compute_every_list_again(shop, open_shop):
    from app.storage.postgres import active_feedback
    clock = Clock()
    api = open_shop(work("m1", tags=["悬疑"]), work("m2", tags=["悬疑"]), work("m3", tags=["恐怖"]), work("a1"),
                    clock=clock)
    steps = [
        lambda: api.recommend(MOVIES), lambda: api.feedback("skip", "movie:synthetic:1", event_id="s"),
        lambda: shop.publish(work("m2", title="改名", tags=["悬疑"], quality_prior=1), work("m4", tags=["悬疑"])),
        lambda: api.chat("想看悬疑类电影"), lambda: api.feedback("watched", "movie:synthetic:4", event_id="w"),
        lambda: withdraw(shop.engine, items=["movie:synthetic:2"], basis="b"),
        lambda: api.recommend(MOVIES, limit=1), lambda: api.undo("w"), lambda: api.recommend(ANIME),
        lambda: api.recommend(MOVIES), lambda: api.chat("不要恐怖片"),
    ]
    for step in steps:
        clock.now += timedelta(hours=5)  # The skip runs out in the middle.
        step()
    shop.publish(*(work(f"m{n}", quality_prior=1) for n in (1, 3, 5, 6, 7)), work("a1", title="改名"))

    recorded = snapshots(shop)
    assert [r.catalog_revision for r in recorded] == [1, 1, 2, 2, 3, 3, 3, 3, 3]
    assert {(r.engine, r.model_version, r.config_revision) for r in recorded} == {
        ("domains", MODEL_VERSION, "skip_ttl_seconds=86400")}
    engine = CatalogEngine(shop.catalog())
    for row in recorded:
        ttl = timedelta(seconds=int(row.config_revision.rpartition("=")[2]))
        with shop.engine.begin() as db:
            active = active_feedback(db, row.session_id, row.state_version)
        excluded = Exclusions(ttl).keys(row.filters["domain"], active, row.ranked_at)
        again = engine(filters=row.filters, limit=row.item_limit, excluded=excluded,
                       avoided=tuple(row.avoided), revision=row.catalog_revision)
        assert again.items == row.items and again.catalog_revision == row.catalog_revision
    assert len({json.dumps(r.items) for r in recorded}) >= 6  # The lists did differ from step to step.


def test_the_bundled_catalogue_has_no_revision_of_its_own(boot, browser, sql):
    api = browser(boot(engine=None))
    api.recommend(MOVIES)
    [row] = sql("SELECT engine, model_version, catalog_revision, config_revision, ranked_at FROM "
                "recommendation_snapshots WHERE snapshot_id = :s", s=api.state["snapshot_id"])
    assert row[:4] == ("fake", "fake-1", None, "skip_ttl_seconds=86400") and row.ranked_at


def test_a_list_cannot_name_a_revision_that_never_existed(shop, open_shop):
    open_shop(work("m1")).recommend(MOVIES)
    with pytest.raises(IntegrityError, match="catalog_revisions"):
        shop.sql("INSERT INTO recommendation_snapshots (session_id, snapshot_id, state_version, filters, item_limit, "
                 "engine, catalog_revision) SELECT session_id, 'x', 9, '{}', 1, 'domains', 99 "
                 "FROM recommendation_snapshots")


def test_none_of_this_reaches_the_client(shop, open_shop):
    api = open_shop(work("m1", description="自编简介", creators=["甲"]))
    api.recommend(MOVIES)
    body = api.http.get("/api/v2/session?include=feedback").json()
    assert set(body) == {"state_version", "snapshot_id", "filters", "items", "feedback"}
    assert set(body["items"][0]) == {"item_key", "title", "score", "evidence", "minutes"}


# Consistency and efficiency


def test_lists_never_mix_two_revisions(shop, open_shop):
    """Every revision renames and reorders all items at once, while several people ask for lists."""
    def edition(number):
        return [work(f"m{n}", title=f"第{number}版", quality_prior=((n * 7 + number) % 40) / 40) for n in range(40)]

    app = open_shop(*edition(1)).http.app
    done, seen, problems = threading.Event(), set(), []

    def update():
        for number in range(2, 26):
            shop.publish(*edition(number))
        done.set()

    def ask():
        http = TestClient(app)
        for version in itertools.count():
            if done.is_set() and version:
                return
            response = http.post("/api/v2/recommend", json={
                "request_id": str(version), "state_version": version, "filters": MOVIES, "limit": 40})
            found = titles(response)
            if len(found) != 40 or len(set(found)) != 1:
                problems.append(found)
            seen.update(found)

    threads = [threading.Thread(target=f) for f in (update, ask, ask, ask, ask)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert problems == [] and len(seen) > 5
    # The recorded revision is the one the titles came from.
    assert shop.sql("SELECT count(*) FROM recommendation_snapshots r JOIN snapshot_items i "
                    "USING (session_id, snapshot_id) WHERE i.title <> '第' || r.catalog_revision || '版'") == [(0,)]


@pytest.fixture
def statements(shop):
    seen = []
    event.listen(shop.engine, "before_cursor_execute", lambda *args: seen.append(args[2]))
    return seen


def test_the_number_of_queries_does_not_depend_on_the_number_of_items(shop, statements):
    shop.publish(*(work(f"m{n}") for n in range(300)), work("a1"))
    counts = []
    for domain in ("anime", "movie"):
        catalog = shop.catalog()
        for _ in range(2):
            statements.clear()
            catalog.candidates(domain)
            counts.append(len(statements))
    # The revision, what is permitted, and the matching keys. For the first time also which sources there are, and the
    # records that are not in memory yet. What is permitted came with the decision that nothing is shown without.
    assert counts == [5, 3, 5, 3]
    statements.clear()
    shop.publish(work("m7", title="改名"))
    statements.clear()
    assert "改名" in {m.title for m in catalog.candidates("movie").items}
    assert len(statements) == 5


def test_only_what_qualifies_is_loaded(shop):
    shop.publish(work("m1", tags=["悬疑"]), work("m2", tags=["悬疑"], minutes=200), work("m3"), work("a1", tags=["悬疑"]),
                 work("m4", tags=["悬疑"]), work("m5", tags=["悬疑"], minutes=None))
    catalog = shop.catalog()
    found = catalog.candidates("movie", themes=["悬疑"], maximum=120, excluded=["movie:synthetic:4"])
    assert [m.title for m in found.items] == ["m1"] and set(catalog._kept) == {"1 movie:synthetic:1"}


class Kept(dict):
    """Stands in for the kept records and remembers the most there ever were."""
    most = 0

    def update(self, records):
        super().update(records)
        self.most = max(self.most, len(self))

    def __setitem__(self, version, media):
        self.update([(version, media)])


@pytest.fixture
def watched(shop):
    def start(**options):
        catalog = shop.catalog(**options)
        catalog._kept = Kept()
        return catalog
    return start


@pytest.fixture
def loads(shop):
    """How many records each query for records asked for."""
    sizes = []

    def listen(_connection, _cursor, statement, values, *_):
        if "AS asked" in statement:
            sizes.append(len(next(v for v in values.values() if isinstance(v, list))))

    event.listen(shop.engine, "before_cursor_execute", listen)
    return sizes


def in_everyones_memory(shop):
    """The approved records as a list, read without the catalogue under test."""
    return [to_media(record) for (record,) in shop.sql("SELECT record FROM catalog_entries WHERE to_revision IS NULL")]


def test_an_oversized_batch_is_ranked_whole_and_kept_in_part(shop, watched, loads):
    rng = random.Random(7)
    shop.publish(*(work(f"m{n}", quality_prior=rng.random(), tags=rng.sample(["甲", "乙", "丙"], 1),
                        minutes=rng.choice([None, 60, 120])) for n in range(1000)))
    everything, catalog = in_everyones_memory(shop), watched(max_kept=100)
    engine = CatalogEngine(catalog)
    for themes, limits in (([], {}), ([], {}), (["甲"], {}), (["乙", "丙"], {"max_minutes": 60}), ([], {})):
        options = {"filters": {"domain": "movie", "themes": themes, **limits}, "limit": 50,
                   "excluded": [everything[3].item_key]}
        assert engine(**options).items == recommend_from(catalog=lambda: everything, **options)
        assert len(catalog.candidates("movie").items) == 1000
        assert len(catalog._kept) == 100
    assert catalog._kept.most == 100
    assert loads[0] == 999 and max(loads[1:]) == 900  # What was kept stays useful, instead of being pushed out by the rest.


@pytest.mark.parametrize("capacity", [0, 1, 99, 100, 101])
def test_the_capacity_is_exact(shop, watched, loads, capacity):
    shop.publish(*(work(f"m{n}") for n in range(100)))
    catalog = watched(max_kept=capacity)
    for _ in range(3):
        assert len({m.item_key for m in catalog.candidates("movie").items}) == 100
        assert len(catalog._kept) == catalog._kept.most == min(capacity, 100)
    assert loads == ([100] if capacity >= 100 else [100, 100 - capacity, 100 - capacity])


def test_a_capacity_must_make_sense(shop):
    with pytest.raises(ValueError, match="max_kept"):
        shop.catalog(max_kept=-1)


def test_records_that_the_request_does_not_need_make_room(shop, watched, loads):
    shop.publish(*(work(f"m{n}", tags=["早" if n < 20 else "晚"]) for n in range(40)), *(work(f"a{n}") for n in range(30)))
    catalog = watched(max_kept=50)
    catalog.candidates("movie", themes=["早"])
    catalog.candidates("movie", themes=["晚"])
    assert len(catalog.candidates("anime").items) == 30
    assert len(catalog._kept) == 50
    loads.clear()
    assert len(catalog.candidates("anime").items) == 30
    assert len(catalog.candidates("movie", themes=["晚"]).items) == 20
    assert loads == []  # Only the oldest were dropped.
    assert len(catalog.candidates("movie", themes=["早"]).items) == 20
    assert loads == [20]

    # Now the anime are the oldest, and still in use. The movies make room for the new ones.
    shop.publish(*(work(f"a{n}") for n in range(30, 40)))
    for _ in range(2):
        assert len(catalog.candidates("anime").items) == 40
    assert loads == [20, 10] and catalog._kept.most == 50


def test_kept_records_never_decide_what_is_served(shop, watched):
    shop.publish(*(work(f"m{n}") for n in range(30)))
    catalog = watched(max_kept=10)
    assert len(catalog.candidates("movie").items) == 30
    # A record that is only in memory is not served, and neither is an outdated one.
    shop.publish(*(work(f"m{n}", title=f"改名{n}") for n in range(2, 30)))
    withdraw(shop.engine, items=["movie:synthetic:1"], basis="b")
    now = {m.title for m in catalog.candidates("movie").items}
    assert now == {"m0", *(f"改名{n}" for n in range(2, 30))}
    # Looking at the past does not leave the past behind for the next request.
    assert {m.title for m in catalog.candidates("movie", revision=1).items} == {f"m{n}" for n in range(30)}
    assert {m.title for m in catalog.candidates("movie").items} == now
    assert catalog._kept.most == 10


def test_replaced_versions_are_not_kept(shop, watched):
    catalog = watched()
    for edition in range(5):
        shop.publish(*(work(f"m{n}", title=f"第{edition}版") for n in range(20)))
        assert {m.title for m in catalog.candidates("movie").items} == {f"第{edition}版"}
        assert len(catalog._kept) == 20


def test_the_capacity_holds_while_many_read_and_the_catalogue_changes(shop, watched):
    def edition(number):
        return [work(f"{'ma'[n % 2]}{n}", title=f"第{number}版", tags=[str(n % 3)]) for n in range(120)]

    shop.publish(*edition(1))
    catalog, done, problems, answers = watched(max_kept=50), threading.Event(), [], itertools.count()
    keys = {(domain, tag): {f"{domain}:synthetic:{n}" for n in range(120)
                            if n % 2 == (domain == "anime") and tag in (None, str(n % 3))}
            for domain in ("movie", "anime") for tag in (None, "0", "1", "2")}

    def read(seed):
        rng = random.Random(seed)
        while not done.is_set():
            domain, tag = rng.choice(list(keys))
            found = catalog.candidates(domain, themes=[tag] if tag else [])
            # Complete, without duplicates, and all from the revision that was reported.
            if (sorted(m.item_key for m in found.items) != sorted(keys[domain, tag])
                    or {m.title for m in found.items} != {f"第{found.revision}版"}):
                problems.append((domain, tag, found.revision))
            next(answers)

    threads = [threading.Thread(target=read, args=(seed,)) for seed in range(8)]
    for thread in threads:
        thread.start()
    for number in range(2, 16):
        shop.publish(*edition(number))
    done.set()
    for thread in threads:
        thread.join()
    assert problems == [] and next(answers) > 50
    assert len(catalog._kept) <= catalog._kept.most <= 50


@pytest.mark.parametrize("options", [{}, {"max_kept": 100}])
def test_garbage_collection_is_left_to_the_process(shop, open_shop, monkeypatch, options):
    """Freezing the loaded records froze everything else in the process too, garbage included."""
    class Node:
        pass

    shop.publish(*(work(f"m{n}") for n in range(1500)))
    policy, frozen, calls = (gc.isenabled(), gc.get_threshold()), gc.get_freeze_count(), []
    collect = gc.collect
    for name in ("freeze", "unfreeze", "collect", "enable", "disable", "set_threshold", "set_debug"):
        monkeypatch.setattr(gc, name, lambda *_, name=name: calls.append(name))
    node = Node()
    node.itself, alive = node, weakref.ref(node)

    catalog, sizes = shop.catalog(**options), []
    readers = [threading.Thread(target=lambda: sizes.extend(len(catalog.candidates("movie").items) for _ in range(3)))
               for _ in range(4)]
    for reader in readers:
        reader.start()
    for reader in readers:
        reader.join()
    assert sizes == [1500] * 12
    assert len(titles(open_shop().recommend(MOVIES, limit=50))) == 50

    assert calls == [] and (gc.isenabled(), gc.get_threshold(), gc.get_freeze_count()) == (*policy, frozen)
    del node
    collect()
    assert alive() is None


def test_a_crowd_loads_new_records_once(shop, loads):
    shop.publish(*(work(f"m{n}") for n in range(500)))
    catalog, results = shop.catalog(), []
    load = catalog._load

    def slowly(wanted):
        time.sleep(0.5)  # Long enough for everybody to find out that they need the records.
        return load(wanted)

    catalog._load = slowly
    threads = [threading.Thread(target=lambda: results.append(len(catalog.candidates("movie").items)))
               for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [500] * 8 and loads == [500]


@pytest.mark.parametrize("filters, index", [
    ({}, "ix_catalog_entries_domain_episodes_minutes"), ({"maximum": 60}, "ix_catalog_entries_domain_episodes_minutes"),
    ({"themes": ["稀有"]}, "ix_catalog_entries_labels"),
])
def test_the_indexes_can_answer_the_query(shop, statements, filters, index):
    shop.publish(*(work(f"{'am'[n % 10 == 0]}{n}", tags=["稀有"] if n % 100 == 0 else ["常见"]) for n in range(2000)))
    shop.sql("ANALYZE catalog_entries")
    captured = []
    event.listen(shop.engine, "before_cursor_execute", lambda *args: captured.append((args[2], args[3])))
    shop.catalog().candidates("movie", **filters)
    statement, values = next(c for c in captured if "labels" in c[0] or "catalog_entries.domain" in c[0])
    with shop.engine.begin() as db:
        db.exec_driver_sql("SET LOCAL enable_seqscan = off")  # The table is too small to need an index.
        plan = "\n".join(row[0] for row in db.exec_driver_sql("EXPLAIN " + statement, values))
    assert index in plan, plan


# Failure


BUNDLED = ["demo", "纸上迷宫", "倒数第七步", "弈局尽头"]


def failing(response, helpers):
    assert helpers.error_code(response) == (503, "SERVICE_UNAVAILABLE")
    assert not any(word in response.text for word in BUNDLED)


def test_an_unreachable_database_is_an_error_and_never_other_works(helpers, browser):
    settings = Settings(engine="domains", catalog="postgres", database_url="postgresql://u:hunter2@127.0.0.1:1/d")
    app = create_app(settings)
    api = browser(app)
    failing(api.chat("想看心理博弈类动漫"), helpers)
    assert api.http.get("/healthz").status_code == 503
    assert api.session().json()["state_version"] == 0
    with pytest.raises(RuntimeError, match="unreachable"), TestClient(app):
        pass


@pytest.mark.parametrize("storage", ["memory", "postgres"])
def test_a_catalogue_that_breaks_while_running(shop, open_shop, helpers, storage, caplog, monkeypatch):
    from app import telemetry
    from app.db import connection
    monkeypatch.setitem(connection._LIMITS, "lock_timeout", "200ms")
    api = open_shop(work("m1", tags=["私密"]), storage=storage)
    api.recommend(MOVIES)
    api.feedback("watched", "movie:synthetic:1")
    before, failures = api.session().content, telemetry.totals()["database_failures"]
    caplog.set_level(logging.INFO)
    blocker = shop.engine.connect()
    blocker.exec_driver_sql("LOCK TABLE catalog_entries")  # Every reader now runs into a timeout.
    try:
        failing(api.recommend(MOVIES | {"themes": ["私密"]}, request_id="retry"), helpers)
    finally:
        blocker.close()
    assert api.session().content == before  # Nothing was written, so the same request can be sent again.
    assert telemetry.totals()["database_failures"] == failures + 1
    assert titles(api.recommend(MOVIES | {"themes": ["私密"]}, request_id="retry")) == []
    for private in ("私密", "movie:synthetic", api.http.cookies["prism_session"], "hunter2"):
        assert private not in caplog.text


def test_a_broken_schema_is_an_error_without_private_details(shop, open_shop, helpers, caplog):
    api = open_shop(work("m1"), work("m2"))
    api.recommend(MOVIES)
    api.feedback("watched", "movie:synthetic:1")
    shop.sql("ALTER TABLE catalog_entries RENAME TO gone")
    try:
        failing(api.recommend(MOVIES), helpers)
    finally:
        shop.sql("ALTER TABLE gone RENAME TO catalog_entries")
    assert "UndefinedTable" in caplog.text and "movie:synthetic:1" not in caplog.text
    assert titles(api.recommend(MOVIES)) == ["m2"]


def test_measurements_of_the_database_catalogue(shop, open_shop, caplog):
    api = open_shop(work("m1", tags=["悬疑"]), work("m2", tags=["悬疑"]), work("m3"), work("a1", tags=["悬疑"]),
                    work("m4", tags=["悬疑"], minutes=121))
    caplog.set_level(logging.INFO, "prism.metrics")
    api.recommend(MOVIES | {"themes": ["悬疑"], "max_minutes": 120}, limit=1)
    [line] = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
    assert (line["candidates"], line["returned"], line["catalog_revision"], line["engine"]) == (2, 1, 1, "domains")
    assert 0 < line["catalog_ms"] + line["rank_ms"] <= line["engine_ms"] <= line["total_ms"]


def test_startup_says_so_if_nothing_is_approved(shop, caplog):
    with TestClient(shop.boot()):
        assert "No approved records" in caplog.text
    caplog.clear()
    shop.publish(work("m1"))
    with TestClient(shop.boot("memory")) as http:
        assert "No approved records" not in caplog.text and http.get("/healthz").status_code == 200


# Reading the catalogue at the start. TestClient only starts an application that is used as a context manager.


@pytest.fixture
def reads(monkeypatch):
    """How many records of which domain were read, by any catalogue."""
    seen, load = [], PostgresCatalog._load

    def listen(self, wanted):
        seen.append(({version.split(" ")[1].split(":")[0] for version in wanted}, len(wanted)))
        return load(self, wanted)

    monkeypatch.setattr(PostgresCatalog, "_load", listen)
    return seen


@pytest.mark.parametrize("personalization", ["off", "labels", "structured_mmr"])
def test_the_first_request_after_the_start_reads_no_records(shop, browser, reads, personalization):
    rng = random.Random(5)
    shop.publish(*(work(f"{kind}{n}", genres=rng.sample(["喜剧", "悬疑", "科幻"], 2), quality_prior=rng.random(),
                        release_year=rng.randint(1950, 2020)) for kind, count in (("m", 60), ("a", 25)) for n in range(count)))
    settings = {"personalization": personalization}

    def visit(api):
        lists = [api.recommend(MOVIES | {"themes": ["喜剧"], "max_minutes": 90}), api.recommend(MOVIES, limit=50)]
        lists += [api.feedback("like", api.state["items"][0]["item_key"]), api.recommend(ANIME)]
        assert all(titles(response) for response in lists)
        return [response.json()["items"] for response in lists]

    without = visit(browser(shop.boot(settings=settings)))
    assert len(reads) > 1  # As it was before: each of them has to wait for what it is the first to need.
    reads.clear()

    api = browser(shop.boot(settings=settings))
    with api.http:
        assert reads == [({"anime"}, 25), ({"movie"}, 60)]
        reads.clear()
        assert visit(api) == without
        assert reads == []


def test_what_changes_after_the_start_is_served_as_ever(shop, browser, reads):
    shop.publish(work("m1"), work("m2"), work("a1"))
    api = browser(shop.boot())
    with api.http:
        reads.clear()
        withdraw(shop.engine, items=["movie:synthetic:1"], basis="b")
        assert titles(api.recommend(MOVIES)) == ["m2"] and reads == []
        shop.publish(work("m2", title="改名"), work("m3"))
        assert titles(api.recommend(MOVIES)) == ["改名", "m3"] and reads == [({"movie"}, 2)]


def test_a_catalogue_that_is_empty_at_the_start_can_be_filled_later(shop, browser, reads, caplog):
    api = browser(shop.boot())
    with api.http:
        assert "No approved records" in caplog.text and "in advance" not in caplog.text and reads == []
        assert titles(api.recommend(MOVIES)) == []
        shop.publish(work("m1"))
        assert titles(api.recommend(MOVIES)) == ["m1"]


def test_records_that_cannot_be_read_do_not_stop_the_start(shop, browser, helpers, monkeypatch, caplog):
    """One channel being broken is no reason to take the other one away as well."""
    shop.publish(work("m1"), work("a1"))
    load = PostgresCatalog._load

    def broken(self, wanted):
        if "anime:" in wanted[0]:
            raise ValueError("私密")
        return load(self, wanted)

    monkeypatch.setattr(PostgresCatalog, "_load", broken)
    api = browser(shop.boot())
    with api.http:
        assert "Could not read the anime catalogue in advance (ValueError)" in caplog.text
        assert "movie catalogue" not in caplog.text and "私密" not in caplog.text
        assert api.http.get("/healthz").status_code == 200
        assert titles(api.recommend(MOVIES)) == ["m1"]
        failing(api.recommend(ANIME), helpers)
        monkeypatch.setattr(PostgresCatalog, "_load", load)
        assert titles(api.recommend(ANIME)) == ["a1"]


def test_the_collector_leaves_the_catalogue_alone_while_the_server_runs(shop, browser):
    shop.publish(work("m1"))
    assert gc.get_freeze_count() == 0
    with TestClient(shop.boot()):
        assert gc.get_freeze_count() > 0
    assert gc.get_freeze_count() == 0


def test_labels_are_normalised_like_the_module_does(shop):
    shop.publish(work("m1", tags=LABELS))
    [(labels,)] = shop.sql("SELECT labels FROM catalog_entries")
    assert labels == sorted({unicodedata.normalize("NFC", " ".join(label.split())) for label in LABELS})
