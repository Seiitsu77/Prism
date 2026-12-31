"""Whatever somebody does, and in whatever order sources end and come back: no answer has anything of a source that is
not permitted at that moment, and nothing from before an interruption comes back if it is not the same any more.

Every version of a film has a title of its own, so an answer that has one says which version it goes by.
"""
import itertools
import json
import random

import pytest

from app.catalog import rights
from app.past import GONE
from app.visibility import PATH, add_to
from tests.integration.postgres.sources import ANIME, ENDS, MOVIES, allow, erase, ids, name, record

SOURCES = ("synthetic", "wikidata", "other")
FILMS = {"movie:synthetic:1": "synthetic", "movie:synthetic:2": "synthetic", "movie:wikidata:Q3": "wikidata", "movie:wikidata:Q4": "wikidata"}
SHOWS = {"anime:synthetic:5": "synthetic", "anime:wikidata:Q6": "wikidata"}
MESSAGES = ("第一部讲什么", "第二部多长", "比较第一部和第二部", "收藏第一个", "喜欢第二个", "第一个看过了", "为什么推荐第一部", "撤销", "它讲什么",
            "有类似的吗", "好", "那部多长", "换成动漫", "换成电影", "想看悬疑电影", "不限主题", "你好", "收藏它", "120分钟以内")


class World:
    """The catalogue, and what a careful observer knows about it."""

    def __init__(self, shop, seed):
        self.shop, self.random, self.number = shop, random.Random(seed), itertools.count(1)
        self.title, self.names, self.whose = {}, {}, {}  # By item key: its title now, its names now, and whose names those are.
        self.ended, self.dead = set(), set()
        self.old = {source: set() for source in SOURCES}  # All titles there ever were.
        for key in (*FILMS, *SHOWS):
            self.publish(key)
        for key in FILMS:
            self.rename(key)

    def unique(self, what):
        return f"{what}{'甲乙丙丁戊己庚辛壬癸'[self.random.randrange(10)]}{next(self.number)}号"

    def publish(self, key):
        self.title[key] = self.unique("目录")
        self.shop.publish(record(key, self.title[key], genres=[self.random.choice(("悬疑", "科幻"))], themes=["悬疑"], quality_prior=round(self.random.random(), 3)))

    def rename(self, key):
        self.whose[key] = self.random.choice((key.split(":")[1], "other"))
        self.names[key] = self.unique("片名"), f"Name {next(self.number)} of it"
        name(self.shop, {key: self.names[key]}, self.whose[key])

    def end(self, source):
        ENDS[self.random.choice([*ENDS])](self.shop, source=source)
        self.ended.add(source)

    def back(self, source):
        allow(self.shop, source=source)
        if source in self.ended:
            self.ended.discard(source)
            # Of this source, only what there is at this moment can be the same as before.
            self.dead |= self.old[source] - self.now(source)

    def now(self, source):
        return {title for key, title in self.title.items() if key.split(":")[1] == source} | {
            one for key, names in self.names.items() if source in (self.whose[key], key.split(":")[1]) for one in names}

    def note(self):
        for source in SOURCES:
            self.old[source] |= self.now(source)

    def forbidden(self):
        return self.dead.union(*(self.old[source] for source in self.ended))


def replies_that_stay(api, chats, forbidden):
    """What the page may keep, asked for all at once. It has to be what is left if each message is sent once more, and
    none of these replies, as it was given at the time, has anything that must not be seen now."""
    asked = [*chats][-50:]
    if not asked:
        return
    visible = api.http.post(PATH, json={"request_ids": asked}).json()["visible_request_ids"]
    again = {turn: api.http.post("/api/v2/chat", json=chats[turn][0]).json()["reply"] for turn in asked}
    assert visible == [turn for turn in asked if again[turn] != GONE]
    shown = "\n".join(chats[turn][1] for turn in visible)
    assert not [title for title in forbidden if title in shown], shown


def walk(shop, browser, storage, seed, steps):
    world = World(shop, seed)
    pick, new_id = world.random, ids()
    settings = {"personalization": pick.choice(("off", "labels", "structured"))}
    boot = lambda: add_to(shop.boot(storage=storage, new_id=new_id, settings=settings))
    api, sent, found, chats = browser(boot()), [], None, {}

    def post(path, body):
        sent.append((path, body))
        response = api.http.post(f"/api/v2/{path}?include=feedback&include=agent", json=body)
        if path == "chat" and response.status_code == 200:
            chats[body["request_id"]] = body, response.json()["reply"]
        return response

    def state():
        return api.http.get("/api/v2/session?include=feedback").json()

    for step in range(steps):
        world.note()
        what, before = pick.random(), state()
        body = {"state_version": before["state_version"]}
        if what < 0.10:
            source = pick.choice(SOURCES)
            world.back(source) if source in world.ended else world.end(source)
            replies_that_stay(api, chats, world.forbidden())
            continue
        if what < 0.16:
            key = pick.choice([*FILMS])
            if key.split(":")[1] not in world.ended:
                pick.choice((world.publish, world.rename))(key) if world.whose[key] not in world.ended else world.rename(key)
            continue
        if what < 0.18 and storage == "postgres":
            api = browser(boot(), api)
            continue
        if what < 0.34:
            answer = post("recommend", body | {"request_id": f"r{step}", "filters": pick.choice((MOVIES, MOVIES, ANIME)), "limit": 10,
                                               **({"locale": locale} if (locale := pick.choice((None, "zh-CN", "en"))) else {})})
        elif what < 0.60:
            answer = post("chat", body | {"request_id": f"c{step}", "message": pick.choice(MESSAGES), "domain": before["filters"]["domain"],
                                          **({"snapshot_id": before["snapshot_id"]} if before["snapshot_id"] else {})})
        elif what < 0.72 and before["snapshot_id"]:
            answer = post("feedback", body | {"event_id": f"f{step}", "action": pick.choice(("like", "save", "watched", "skip")),
                                              "item_key": pick.choice([*FILMS, *SHOWS]), "snapshot_id": before["snapshot_id"]})
        elif what < 0.76 and before["feedback"]["active_events"]:
            answer = post("feedback", body | {"event_id": f"u{step}", "action": "undo", "target_event_id": pick.choice(before["feedback"]["active_events"])["event_id"]})
        elif what < 0.80:
            answer = api.http.post("/api/v2/search", json={"query": pick.choice(("片名", "目录", "Name")), "domain": pick.choice(("movie", "anime")), "locale": "zh-CN", "limit": 10})
            found = answer.json().get("search_id") or found
        elif what < 0.84 and found:
            answer = post("feedback", body | {"event_id": f"l{step}", "action": "like", "item_key": pick.choice([*FILMS, *SHOWS]), "search_id": found})
        elif what < 0.89 and before["items"]:
            answer = api.http.post("/api/v2/explanations?include=prose&include=comparison",
                                   json={"snapshot_id": before["snapshot_id"], "item_key": pick.choice(before["items"])["item_key"]})
        elif sent:
            path, body = pick.choice(sent)
            answer = api.http.post(f"/api/v2/{path}?include=feedback&include=agent", json=body)
        else:
            continue
        assert answer.status_code in (200, 404, 409, 422), (seed, step, answer.text)
        for text in (answer.text, json.dumps(state(), ensure_ascii=False)):
            assert "about" not in text and "rests_on" not in text
            told = [title for title in world.forbidden() if title in text]
            assert not told, (seed, step, told, sorted(world.ended), text)
        assert all(item["title"] for item in state()["items"])
    replies_that_stay(api, chats, world.forbidden())


@pytest.mark.parametrize("storage", ["postgres", "memory"])
@pytest.mark.parametrize("seed", range(6))
def test_any_order_of_things(shop, browser, monkeypatch, storage, seed):
    monkeypatch.setattr(rights, "FRESH", seed % 2)  # With and without a second look at the permissions within a request.
    walk(shop, browser, storage, seed, 60)
