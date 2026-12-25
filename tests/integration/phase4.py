"""Measures the interfaces of phase 4 with 5,000 invented films, and walks through all of them with two processes.

    python -m tests.integration.phase4 load --personalization structured --workers 2 --seconds 20
    python -m tests.integration.phase4 load --mixed ...   Explanations, searches and likes in between
    python -m tests.integration.phase4 cold ...           The first request after a start
    python -m tests.integration.phase4 flow ...           Likes, explanations, undo and restarts, over real HTTP

`flow` needs a recommendation module that names the film a score rests on, so on a branch with an older one it fails.

Needs PRISM_TEST_DATABASE_URL. Works in a database of its own there, and deletes that one at the end.
"""
import argparse
import json
import os
import random
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text

from app import synthetic
from app.catalog.approval import approve, withdraw
from app.catalog.importer import import_records
from app.catalog.titles import import_titles
from app.db.connection import make_engine
from app.db.testing import temporary_database
from app.load_test import Server, Visitor, cold_start, percentiles, server_side, slowest
from app.surroundings import Usage, describe, fixed_work

FILMS, PEOPLE, PAUSE = 5000, 30, 2
MOVIES = {"domain": "movie", "themes": []}
CHINESE = "回声 潮汐 雾港 讯号 群山 长夜 归途 星河 旧城 纸鸢 灯塔 荒原".split()
ENGLISH = "Echo Tide Harbor Signal Hills Night Return River City Kite Lantern Plain".split()


# Two films with one name, from different years, and some that have a genre in common with the later one only.
CALLED = {"zh-CN": "回声湾", "en": "Echo Bay"}
EARLIER, LATER, WESTERNS = "movie:wikidata:Q900001", "movie:wikidata:Q900002", [
    f"movie:wikidata:Q{n}" for n in range(900003, 900007)]


def add_editions(url):
    engine, snapshot = make_engine(url), "phase4-editions"
    facts = {EARLIER: (2001, "歌舞"), LATER: (2002, "西部"), **{key: (1950, "西部") for key in WESTERNS}}
    records = [json.dumps({"schema_version": 1, "item_key": key, "title": "自编", "release_year": year, "minutes": 90,
                           "genres": [genre], "provenance": {"snapshot": snapshot}}) for key, (year, genre) in facts.items()]
    import_records(engine, records, strict=True, approve="invented")
    names = [{"item_key": key, "title_zh_cn": CALLED["zh-CN"] if key in (EARLIER, LATER) else f"荒野 {n}",
              "title_en": CALLED["en"] if key in (EARLIER, LATER) else f"Wilds {n}"} for n, key in enumerate(facts)]
    import_titles(engine, json.dumps(
        {"schema_version": 1, "source": "wikidata", "snapshot": snapshot, "items": names}).encode())
    engine.dispose()


def fill(url):
    """About 85 in 100 films have a Chinese name, and 95 an English one."""
    engine, rng, records, names = make_engine(url), random.Random(4), [], []
    synthetic.permit(engine, "wikidata")
    for n, line in enumerate(synthetic.films(FILMS), 1):
        key, (a, b) = f"movie:wikidata:Q{n}", (rng.randrange(12), rng.randrange(12))
        records.append(json.dumps(json.loads(line) | {"item_key": key, "provenance": {"snapshot": "phase4"}}))
        names.append({"item_key": key, "title_zh_cn": f"{CHINESE[a]}{CHINESE[b]} {n}" if rng.random() < 0.85 else None,
                      "title_en": f"{ENGLISH[a]} {ENGLISH[b]} {n}" if rng.random() < 0.95 else None})
    import_records(engine, records, strict=True)
    approve(engine, source="wikidata", snapshot="phase4", basis="invented")
    import_titles(engine, json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": "phase4",
                                      "items": names}).encode())
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        db.execute(text("VACUUM ANALYZE"))
    engine.dispose()


# What the sessions of the database were doing whenever somebody looked. "Client" is that it waits for the application.
DOING = text("""
    SELECT CASE WHEN wait_event_type IS NULL THEN 'computing' ELSE wait_event_type || ':' || wait_event END, count(*)
    FROM pg_stat_activity
    WHERE datname = current_database() AND backend_type = 'client backend' AND state <> 'idle' AND pid <> pg_backend_pid()
    GROUP BY 1""")


def watch(engine, stop, seen):
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        while not stop.wait(0.05):
            seen.update({doing: count for doing, count in db.execute(DOING)})
            seen["looked"] += 1


def load(url, settings, workers, seconds, mixed, people):
    """Everybody waits two seconds after every answer. Half of them see Chinese names, and they have 0, 1 or 5 likes."""
    engine, stop, doing, usage = make_engine(url), threading.Event(), Counter(), []
    surroundings = describe(engine)
    steps = ["recommend", "explain", "search"] if mixed else ["recommend"]
    taken, problems, start, counts_from = defaultdict(list), [], [0.0], []

    def begin():
        start[0] = time.perf_counter()
        usage.append(Usage())
        watcher.start()
        counts_from.append(datetime.now(timezone.utc) + timedelta(seconds=1))
    ready = threading.Barrier(people, action=begin)

    def visit(base, number):
        rng, locale, state = random.Random(number), ("zh-CN", "en")[number % 2], {"state_version": 0}

        def ask(http, name, path, **body):
            nonlocal state
            began = time.perf_counter()
            try:
                answer = http.post(f"/api/v2/{path}", json=body)
                answer.raise_for_status()
            except httpx.HTTPError as problem:
                problems.append(f"{name}: {type(problem).__name__}")
                return None
            if start[0] and began > start[0] + 1:
                taken[name].append((time.perf_counter() - began) * 1000)
            if "state_version" in answer.json():
                state = answer.json()
            return answer.json()

        def recommend(http):
            ask(http, "recommend", "recommend", request_id=f"r{state['state_version']}", filters=MOVIES, limit=10,
                state_version=state["state_version"], locale=locale)

        def like(http, name, event, item, **source):
            ask(http, name, "feedback", event_id=event, action="like", item_key=item["item_key"],
                state_version=state["state_version"], **source)

        with httpx.Client(base_url=base, timeout=60) as http:
            recommend(http)
            for n in range((1, 0, 5)[number % 3]):
                like(http, "like", f"l{n}", rng.choice(state["items"]), snapshot_id=state["snapshot_id"])
            cookies = http.cookies
        # A new connection: the server closes the old one after five seconds without a request. This opens it with the
        # first request. Everything else happens before the clock starts: every client reads all root certificates, and
        # 30 times that would keep a processor busy for seconds, which the server is then measured without.
        with httpx.Client(base_url=base, timeout=60, cookies=cookies) as http:
            ready.wait(120)
            time.sleep(rng.uniform(0, PAUSE))
            turn = 0
            while time.perf_counter() < start[0] + seconds + 1:
                step, turn = steps[turn % len(steps)], turn + 1
                if step == "recommend":
                    recommend(http)
                elif step == "explain":
                    ask(http, "explain", "explanations", snapshot_id=state["snapshot_id"],
                        item_key=rng.choice(state["items"])["item_key"])
                else:
                    found = ask(http, "search", "search", query=rng.choice(CHINESE + ENGLISH), domain="movie",
                                locale=locale, limit=10)
                    if found and found["items"]:
                        time.sleep(PAUSE)
                        like(http, "like from a search", f"s{turn}", rng.choice(found["items"]),
                             search_id=found["search_id"])
                time.sleep(PAUSE)

    watcher = threading.Thread(target=watch, args=(engine, stop, doing), daemon=True)
    with Server(url, settings, workers) as server:
        try:
            together(people, lambda number: visit(server.url, number), ready)
            surroundings["processors_in_use"] = usage[0].so_far()
        finally:
            stop.set()
        lines = server.lines(counts_from[0])
    watcher.join()
    surroundings |= {"fixed_work_after_ms": fixed_work(), "database_sessions": dict(doing.most_common())}
    engine.dispose()
    inside = server_side(lines) | {"compared": slowest([line for line in lines if line["route"].endswith("/recommend")])}
    total = sum(map(len, taken.values()))
    return {"people": people, "requests": total, "errors": len(problems), "kinds of errors": dict(Counter(problems)),
            **{name: {"n": len(values), **percentiles(values)} for name, values in taken.items()}, "server": inside,
            "surroundings": surroundings}


def together(count, work, barrier=None):
    failures = []

    def guarded(number):
        try:
            work(number)
        except BaseException as problem:
            failures.append(problem)
            if barrier:
                barrier.abort()

    threads = [threading.Thread(target=guarded, args=(number,)) for number in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if failures:
        raise failures[0]


def cold(url, settings):
    class Chinese(Visitor):
        def ask(self, path, **body):
            return super().ask(path, **body | ({"locale": "zh-CN"} if path == "recommend" else {}))

    import app.load_test
    app.load_test.Visitor = Chinese
    found = cold_start(url, settings, restarts=5)
    return {name: value for name, value in found.items() if name != "server"}


class Person:
    """Opens a new connection for every request, so that any of the processes may answer."""

    def __init__(self, url, cookies=()):
        self.url, self.cookies = url, dict(cookies)

    def send(self, method, path, **body):
        with httpx.Client(base_url=self.url, cookies=self.cookies, timeout=30) as http:
            answer = http.request(method, f"/api/v2/{path}", json=body or None)
            self.cookies.update(http.cookies)
        return answer

    def post(self, path, **body):
        answer = self.send("POST", path, **body)
        assert answer.status_code == 200, (path, answer.status_code, answer.text)
        return answer.json()

    def session(self):
        return self.send("GET", "session?include=feedback").json()


def keys(state):
    return [item["item_key"] for item in state["items"]]


def why(me, state):
    return me.post("explanations", snapshot_id=state["snapshot_id"], item_key=state["items"][0]["item_key"])


def explained(me, state, locale):
    """The known match: a film of the same genre comes first, because of the edition that was chosen, and says so."""
    assert state["items"][0]["item_key"] in WESTERNS
    found = why(me, state)
    assert found["category"] == "preference", found
    [reason] = [one for one in found["reasons"] if one["kind"] == "preference"]
    assert reason["reference"] == {"item_key": LATER, "title": CALLED[locale]}
    assert {"field": "genres", "values": ["西部"]} in reason["evidence"]
    return found["reasons"]


def flow(url, settings, workers):
    """Half of the people take their like back before the first restart, and the others after the second."""
    done, waiting = [], []
    chinese = {"filters": MOVIES, "limit": 10, "locale": "zh-CN"}

    def walk(base, number):
        me = Person(base)
        first = me.post("recommend", request_id="a", state_version=0, **chinese)
        assert why(me, first)["category"] == "exploration"
        found = me.post("search", query=("回声湾", "Echo Bay")[number % 2], domain="movie", locale="zh-CN", limit=20)
        now = me.session()
        assert (now["items"], now["state_version"], now["feedback"]["active_events"]) == (first["items"], 1, [])

        assert sorted(item["release_year"] for item in found["items"]) == [2001, 2002]
        [pick] = [item["item_key"] for item in found["items"] if item["release_year"] == 2002]
        assert pick == LATER and pick not in keys(first)
        like, answers = {"event_id": "like", "state_version": 1, "action": "like", "item_key": pick}, []
        together(4, lambda _: answers.append(me.send("POST", "feedback", **like, search_id=found["search_id"])))
        assert [answer.status_code for answer in answers] == [200] * 4 and len({answer.text for answer in answers}) == 1
        liked = me.session()
        assert len(liked["feedback"]["active_events"]) == 1 and keys(liked) != keys(first)
        explained(me, liked, "zh-CN")

        english = me.post("recommend", request_id="b", state_version=2, **chinese | {"locale": "en"})
        assert not any("\u4e00" <= sign <= "\u9fff" for item in english["items"] for sign in item["title"])
        explained(me, english, "en")
        old = me.send("POST", "explanations", snapshot_id=liked["snapshot_id"], item_key=keys(liked)[0])
        assert (old.status_code, old.json()["error"]["code"]) == (409, "STALE_STATE")
        late = me.send("POST", "feedback", event_id="late", state_version=2, action="save", item_key=keys(liked)[0],
                       snapshot_id=liked["snapshot_id"])
        assert (late.status_code, late.json()["error"]["code"]) == (409, "STALE_STATE")

        again = me.post("recommend", request_id="c", state_version=3, **chinese)
        reasons = explained(me, again, "zh-CN")
        if number % 2:
            waiting.append((me, first["items"], reasons))
        else:
            take_back(me, first["items"])
            done.append((me, first["items"]))

    def take_back(me, items):
        undone = me.post("feedback", event_id="undo", state_version=4, action="undo", target_event_id="like")
        assert undone["items"] == items and me.session()["feedback"]["liked_item_keys"] == []
        assert why(me, undone)["category"] == "exploration"

    def everybody(work, people):
        together(len(people), lambda number: work(*people[number]))

    def resume(base, me):
        me.url = base
        return me, me.session()

    engine = make_engine(url)
    with Server(url, settings, workers) as server:
        together(12, lambda number: walk(server.url, number))
    with Server(url, settings, workers) as server:
        def still_the_same(me, _, reasons):
            assert explained(*resume(server.url, me), "zh-CN") == reasons

        def not_any_more(me, *_):
            me, now = resume(server.url, me)
            found = why(me, now)
            assert (found["category"], found["reasons"]) == ("none", [])  # And not the other film of that name.

        everybody(still_the_same, waiting)
        withdraw(engine, basis="invented", items=[LATER])
        everybody(not_any_more, waiting)
        approve(engine, basis="invented", items=[LATER])
        everybody(still_the_same, waiting)
    with Server(url, settings, workers) as server:
        everybody(lambda me, items, _: take_back(resume(server.url, me)[0], items), waiting)
        for me, items in [*done, *((me, items) for me, items, _ in waiting)]:
            _, now = resume(server.url, me)
            assert (now["items"], now["state_version"]) == (items, 5)
    engine.dispose()
    return {"people": len(done) + len(waiting), "explained": True, "passed": True}


def main():
    parser = argparse.ArgumentParser(prog="python -m tests.integration.phase4")
    parser.add_argument("what", choices=["load", "cold", "flow"])
    parser.add_argument("--personalization", default="structured")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--mixed", action="store_true")
    parser.add_argument("--people", type=int, default=PEOPLE, help="more of them stand for a slower computer")
    chosen = parser.parse_args()
    if not (server := os.environ.get("PRISM_TEST_DATABASE_URL")):
        parser.error("PRISM_TEST_DATABASE_URL is not set")
    settings = {"PRISM_PERSONALIZATION": chosen.personalization}
    if chosen.what == "flow" and not chosen.personalization.startswith("structured"):
        parser.error("flow checks what the structured ranking says about itself")
    with temporary_database(server) as database:
        fill(database)
        url = database.render_as_string(hide_password=False)  # For the environment of the server, nothing prints it.
        if chosen.what == "load":
            found = load(url, settings, chosen.workers, chosen.seconds, chosen.mixed, chosen.people)
        elif chosen.what == "cold":
            found = cold(url, settings)
        else:
            add_editions(url)
            found = flow(url, settings, chosen.workers)
    print(json.dumps({"what": chosen.what, **settings, "workers": chosen.workers, **found}, indent=2))


if __name__ == "__main__":
    main()
