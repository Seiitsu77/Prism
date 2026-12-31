"""Which earlier replies may still stand on the page, asked for by the ids of their requests. docs/agent/chat-visibility.md

The list that comes with a reply does not say what the reply is about: "how long is Echo Bay" is answered next to a list
that only has Orbit 8. So the page cannot know, and has to ask. The answer is always that of sending the message again,
which is what `Page.replayed` does here, and nothing else happens. Echo Bay comes from A and Orbit 8 from B.
"""
import json
from datetime import timedelta

import pytest
from sqlalchemy import event

from app.agent.intents import intent_adapter
from app.agent.orchestrator import Agent
from app.agent.rules import RuleIntentParser
from app.catalog.approval import withdraw
from app.engine import EngineAdapter
from app.past import GONE
from app.storage import InMemorySessionStore
from app.storage.postgres import PostgreSQLSessionStore
from app.visibility import MOST, PATH, add_to
from tests.integration.postgres.sources import (
    A, ANIME, B, ECHO, ENDS, FILMS, MOVIES, NAMES, ORBIT, allow, deny, echo, erase, events, ids, leaks, name, orbit, places, record, session)

SPACE = {"domain": "movie", "themes": ["科幻"]}  # Only Orbit 8 is on such a list.
STORAGE = pytest.mark.parametrize("storage", ["postgres", "memory"])
STORES = {"postgres": PostgreSQLSessionStore, "memory": InMemorySessionStore}
TABLES = ("sessions", "recommendation_snapshots", "snapshot_items", "interaction_events", "idempotency_records", "searches",
          "search_hits", "impressions", "source_permissions")


class Page:
    """A page with a conversation on it. It keeps every message as it was sent, and what was answered."""

    def __init__(self, api, prefix="turn"):
        self.api, self.prefix, self.sent, self.answers = api, prefix, {}, {}

    def say(self, message, domain="movie", **changes):
        state, turn = self.api.session().json(), f"{self.prefix}-{len(self.sent) + 1}"
        body = {"request_id": turn, "state_version": state["state_version"], "domain": domain, "message": message,
                "snapshot_id": state["snapshot_id"], **changes}
        response = self.api.post("chat", body)
        assert response.status_code == 200, response.text
        self.sent[turn], self.answers[turn] = body, response.json()
        return turn

    def ask(self, turns=None, **more):
        return self.api.http.post(PATH, json={"request_ids": [*(turns or self.sent)], **more})

    def visible(self, turns=None):
        response = self.ask(turns)
        assert response.status_code == 200, response.text
        assert set(response.json()) == {"visible_request_ids"} and not leaks(response)
        assert response.headers["cache-control"] == "no-store" and "set-cookie" not in response.headers
        return response.json()["visible_request_ids"]

    def replayed(self):
        """What it comes to if every message is sent once more."""
        again = {turn: self.api.http.post("/api/v2/chat", json=body) for turn, body in self.sent.items()}
        assert {response.status_code for response in again.values()} <= {200}
        return [turn for turn, response in again.items() if response.json()["reply"] != GONE]

    def reply(self, turn):
        return self.answers[turn]["reply"]


@pytest.fixture
def films(shop):
    shop.publish(echo(), orbit())
    name(shop, FILMS)
    return shop


@pytest.fixture
def open_page(films, browser):
    def open_(storage="postgres", personalization="structured", earlier=None, **overrides):
        app = add_to(films.boot(storage=storage, new_id=ids(), settings={"personalization": personalization}, **overrides))
        return Page(browser(app, earlier))
    return open_


@pytest.fixture(params=["postgres", "memory"])
def page(open_page, request):
    return open_page(request.param)


def contents(shop):
    """Every row, down to when a session was last used."""
    return {table: sorted(map(repr, shop.sql(f"SELECT {table}::text FROM {table}"))) for table in TABLES}


# --- The case that was reported ---------------------------------------------------------------------------------------

@STORAGE
@pytest.mark.parametrize("liked", [True, False], ids=["liked", "no_feedback"])
def test_a_reply_about_a_film_that_no_list_has(films, open_page, storage, liked):
    page = open_page(storage)
    page.api.recommend(MOVIES, locale="en")
    if liked:
        assert page.api.feedback("like", ECHO, event_id="like-echo").status_code == 200
    listed = page.say("推荐科幻电影", locale="en")
    length = page.say("《回声湾》多长", locale="en")
    assert page.reply(length) == "《Echo Bay》片长 103 分钟。" and page.visible() == [listed, length]
    deny(films, "display")
    second = page.say("第一部多长", locale="en")
    assert "Orbit 8" in page.reply(second) and "115" in page.reply(second)

    # All that a page has to go by. There is no trace of Echo Bay next to the reply that is about it.
    assert [[item["item_key"] for item in answer["items"]] for answer in page.answers.values()] == [[ORBIT]] * 3
    now = session(page.api)
    assert [item["item_key"] for item in now["items"]] == [ORBIT] and events(now) == ({"like-echo": ""} if liked else {})

    assert page.visible() == [listed, second] == page.replayed()
    if liked:  # The feedback has nothing to do with the words, and can be taken back as before.
        assert page.api.undo("like-echo", state_version=now["state_version"]).status_code == 200
        assert events(session(page.api)) == {} and page.visible() == [listed, second]


# --- What a reply can be about ----------------------------------------------------------------------------------------

class Curt:
    """Words answers without a name, as a model may."""

    def compose(self, facts, lang):
        return "、".join(f"{work.length} 分钟" for work in facts.works) or None

    def advice(self, work, liked, lang):
        return None

    def chat(self, message, lang):
        return None


def after(*first, filters=SPACE):
    """A page with this list, on which these messages have been sent already."""
    def start(open_page, films, storage, **overrides):
        page = open_page(storage, **overrides)
        page.api.recommend(MOVIES, locale="zh-CN")
        if filters is not MOVIES:
            page.api.recommend(filters, locale="zh-CN")
        for message in first:
            page.say(message)
        return page
    return start


CASES = {  # What came before it, the message, what has to be in the reply, and whose films it is about.
    "named_and_not_listed": (after(), "《回声湾》讲什么", "回声湾", {A}),
    "it": (after("《回声湾》讲什么"), "它多长", "103", {A}),
    "listed": (after(), "第一部多长", "115", {B}),
    "both": (after(), "比较《回声湾》和《轨道八号》", "103", {A, B}),
    "by_its_genre_alone": (after("《回声湾》讲什么"), "有类似的吗", "悬疑", {A}),
    "offered_instead_of_an_empty_list": (after(filters=ANIME), "推荐几部悬疑片", "电影里有悬疑的", {A}),
    # The list that comes with these two has both films on it, and the words say nothing about that list.
    "recorded": (after(filters=MOVIES), "收藏《回声湾》", "收藏", {A}),
    "recorded_next_to_it": (after(filters=MOVIES), "收藏《轨道八号》", "收藏", {B}),
    "taken_back": (after("收藏《回声湾》", filters=MOVIES), "撤销", "撤销", set()),
    # Whoever introduces a list speaks about all of it. The page has had neither of the names until then.
    "a_new_list": (after(filters=ANIME), "换成电影", "《", {A, B}),
    "nothing": (after(), "你好", "", set()),
}


@STORAGE
@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("ended", [A, B])
def test_it_goes_by_what_a_reply_is_about(films, open_page, storage, case, ended):
    films.publish(record("anime:wikidata:Q900032", "彗星动画", themes=["科幻"]))
    start, message, said, about = CASES[case]
    page = start(open_page, films, storage)
    turn = page.say(message, domain="anime" if case in ("a_new_list", "offered_instead_of_an_empty_list") else "movie")
    assert said in page.reply(turn) and turn in page.visible()
    deny(films, source=ended)
    assert (turn in page.visible()) == (ended not in about) and page.visible() == page.replayed()


@STORAGE
def test_a_length_without_a_name(films, open_page, storage):
    page = after()(open_page, films, storage, composer=Curt())
    first, second = page.say("《回声湾》多长"), page.say("第一部多长")
    assert (page.reply(first), page.reply(second)) == ("103 分钟", "115 分钟")
    deny(films)
    assert page.visible() == [second] == page.replayed()


@STORAGE
def test_a_question_which_one_is_meant(films, open_page, storage):
    """Both that it offers are part of it. One of them is enough."""
    films.publish(record("movie:wikidata:Q900060", "回声谷"))
    name(films, {"movie:wikidata:Q900060": ("回声谷", None)})
    page = after()(open_page, films, storage)
    turn = page.say("《回声》讲什么")
    assert "《回声湾》" in page.reply(turn) and "《回声谷》" in page.reply(turn) and page.visible() == [turn]
    for source in (A, B):
        deny(films, source=source)
        assert page.visible() == [] == page.replayed()
        allow(films, source=source)
        assert page.visible() == [turn]


@STORAGE
def test_two_films_with_one_name(films, open_page, storage):
    """The words of the two replies cannot be told apart by the name in them."""
    twin = "movie:wikidata:Q900070"
    films.publish(record(twin, "孪生目录", genres=["科幻"], minutes=77, quality_prior=0.95))
    name(films, {twin: FILMS[ECHO]})
    page = open_page(storage, personalization="off")
    place = places(page.api.recommend(MOVIES, locale="zh-CN").json())
    ours, theirs = page.say(f"{place[ECHO]}多长"), page.say(f"{place[twin]}多长")
    assert page.reply(ours).replace("103", "77") == page.reply(theirs)
    deny(films)
    assert page.visible() == [theirs] == page.replayed()
    allow(films), deny(films, source=B)
    assert page.visible() == [ours] == page.replayed()


@STORAGE
def test_words_of_their_own_are_not_searched_for_names(films, open_page, storage):
    """Somebody names a film that is not there any more, and the answer repeats that. It is about nothing, so it stays."""
    page = after()(open_page, films, storage)
    before = page.say("《回声湾》多长")
    deny(films)
    unknown = page.say("收藏《回声湾》")
    assert "《回声湾》" in page.reply(unknown)
    assert page.visible() == [unknown] == page.replayed() and before not in page.visible()


@STORAGE
def test_a_message_about_an_older_list(films, open_page, storage):
    page = open_page(storage)
    old = page.api.recommend(MOVIES, locale="zh-CN").json()
    page.api.recommend(SPACE, locale="en")
    turns = {key: page.say(f"{place}多长", snapshot_id=old["snapshot_id"]) for key, place in places(old).items()}
    assert "103" in page.reply(turns[ECHO]) and "115" in page.reply(turns[ORBIT])
    assert {item["item_key"] for answer in page.answers.values() for item in answer["items"]} == {ORBIT}
    deny(films)
    assert page.visible() == [turns[ORBIT]] == page.replayed()


@STORAGE
@pytest.mark.parametrize("ended, left", [((A, "store"), []), ((A, "display"), []), ((NAMES, "display"), []), ((NAMES, "store"), []),
                                         ((A, "embed"), [0]), ((B, "display"), [0])], ids=str)
def test_a_film_and_its_name_are_two_sources(films, open_page, storage, ended, left):
    name(films, {ECHO: FILMS[ECHO]}, NAMES)
    page = after()(open_page, films, storage)
    turns = [page.say("《回声湾》多长")]
    source, use = ended
    deny(films, use, source=source)
    assert page.visible() == [turns[n] for n in left] == page.replayed()


# --- However it ends, and what comes back ------------------------------------------------------------------------------

@STORAGE
@pytest.mark.parametrize("end", ENDS)
def test_it_is_gone_however_it_ends_and_comes_back_with_the_permission(films, open_page, storage, end):
    page = after()(open_page, films, storage)
    turns = [page.say("《回声湾》多长"), page.say("第一部多长"), page.say("你好")]
    assert page.visible() == turns
    ENDS[end](films)
    assert page.visible() == turns[1:]
    allow(films)
    assert page.visible() == turns == page.replayed()


@STORAGE
@pytest.mark.parametrize("change", ["another_film", "deleted", "deleted_and_back", "taken_down", "renamed", "names_deleted"])
def test_what_has_become_something_else_does_not_come_back(films, open_page, storage, change):
    page = after()(open_page, films, storage)
    turns = [page.say("《回声湾》多长"), page.say("第一部多长")]
    deny(films)
    {"another_film": lambda: (allow(films), films.publish(echo(title="另一部", minutes=88))),
     "deleted": lambda: erase(films, ECHO),
     "deleted_and_back": lambda: (allow(films), erase(films, ECHO), films.publish(echo()), name(films, {ECHO: FILMS[ECHO]})),
     "taken_down": lambda: withdraw(films.engine, items=[ECHO], basis="invented"),
     "renamed": lambda: name(films, {ECHO: ("新名", "Another Name")}),
     "names_deleted": lambda: films.sql("DELETE FROM localized_titles WHERE source = 'synthetic'", purge=True)}[change]()
    allow(films)
    assert page.visible() == turns[1:] == page.replayed()


@STORAGE
@pytest.mark.parametrize("change", ["corrected", "renamed", "taken_down"])
def test_without_an_interruption_a_reply_stays_as_a_repeated_one_does(films, open_page, storage, change):
    page = after()(open_page, films, storage)
    turns = [page.say("《回声湾》多长")]
    {"corrected": lambda: films.publish(echo(minutes=104)), "renamed": lambda: name(films, {ECHO: ("新名", "Another Name")}),
     "taken_down": lambda: withdraw(films.engine, items=[ECHO], basis="invented")}[change]()
    assert page.visible() == turns == page.replayed()


@STORAGE
def test_the_last_look_at_the_register_counts(films, open_page, monkeypatch, storage):
    """It ends after the replies have been looked up, and before anybody is told."""
    page, real = after()(open_page, films, storage), STORES[storage].told
    turns = [page.say("《回声湾》多长"), page.say("第一部多长")]

    def late(self, *args):
        found = real(self, *args)
        deny(films)
        return found
    monkeypatch.setattr(STORES[storage], "told", late)
    assert page.visible() == turns[1:]


# --- What is left out --------------------------------------------------------------------------------------------------

def test_a_note_that_nobody_can_read(films, open_page):
    """From an earlier version, or damaged. One such reply says nothing about the ones next to it."""
    page = after()(open_page, films, "postgres")
    turns = [page.say("你好") for _ in range(8)]
    for turn, note in zip(turns[1:], ["null", "{}", '"x"', "7", '[["movie:synthetic:900023"]]', "[null]", '[["movie:synthetic:900023", 1, 1, "yesterday"]]']):
        films.sql("UPDATE idempotency_records SET response = jsonb_set(response::jsonb, '{agent,about}', CAST(:note AS jsonb))::json WHERE key = :key",
                  note=note, key=turn)
    assert page.visible() == turns[:1] == page.replayed()
    films.sql("UPDATE idempotency_records SET response = (response::jsonb #- '{agent,about}')::json WHERE key = :key", key=turns[0])
    assert page.visible() == []
    films.sql("UPDATE idempotency_records SET response = (response::jsonb - 'agent')::json WHERE key = :key", key=turns[0])
    assert page.visible() == []


def test_only_replies_of_this_session(films, open_page, browser):
    page = after()(open_page, films, "postgres")
    listed = page.api.recommend(SPACE, request_id="a-list").json()
    page.api.feedback("save", listed["items"][0]["item_key"], event_id="a-button")
    turns = [page.say("第一部多长"), page.say("《回声湾》多长")]
    other = Page(browser(page.api.http.app))
    other.api.recommend(SPACE, locale="zh-CN")
    theirs = [other.say("《回声湾》多长"), other.say("第一部多长"), other.say("你好")]
    assert turns == theirs[:2]  # The same ids, and each session has something else under them.
    asked = [*theirs, "a-list", "a-button", "made-up", "TURN-1", "turn-1%", "' OR true --"]
    assert page.visible(asked) == turns and other.visible(asked) == theirs
    deny(films)
    assert page.visible(asked) == turns[:1] and other.visible(asked) == theirs[1:]


@STORAGE
def test_a_session_that_is_over(films, open_page, storage):
    now = [0.0]
    page = after()(open_page, films, storage, **({"store": InMemorySessionStore(ttl_seconds=60, clock=lambda: now[0])} if storage == "memory" else {}))
    turns = [page.say("你好")]
    assert page.visible() == turns
    now[0] = 61
    films.sql("UPDATE sessions SET last_seen_at = now() - CAST(:ttl AS interval)", ttl=timedelta(days=31))
    before = contents(films)
    assert page.visible() == [] and contents(films) == before


@pytest.mark.parametrize("token", [None, "", "made-up"])
def test_without_a_session_there_is_nothing_and_none_begins(films, open_page, token):
    page = open_page()
    if token is not None:
        page.api.http.cookies.set("prism_session", token, path="/api/v2")
    assert page.visible(["turn-1"]) == [] and films.sql("SELECT count(*) FROM sessions") == [(0,)]


def test_after_a_restart(films, open_page):
    page = after()(open_page, films, "postgres")
    page.say("《回声湾》多长"), page.say("第一部多长")
    later = open_page(earlier=page.api)
    assert later.visible([*page.sent]) == [*page.sent]
    deny(films)
    assert later.visible([*page.sent]) == [*page.sent][1:]
    assert open_page("memory", earlier=page.api).visible([*page.sent]) == []  # That one has never heard of the session.


# --- Nothing else happens ------------------------------------------------------------------------------------------------

@STORAGE
@pytest.mark.parametrize("ended", [False, True])
def test_it_only_reads(films, open_page, monkeypatch, storage, ended):
    """No list, no model, no message once more, and not a single row, also for a session that was last used long ago."""
    store = STORES[storage](films.engine) if storage == "postgres" else STORES[storage]()
    page = after("第二部多长", "收藏第一部", filters=MOVIES)(open_page, films, storage, store=store)
    page.say("《回声湾》多长"), page.say("第一部多长")
    films.sql("UPDATE sessions SET last_seen_at = last_seen_at - interval '1 hour'")
    if ended:
        deny(films)

    def never(*_, **__):
        raise AssertionError("nobody asked for that")
    sessions = lambda: repr([(token, vars(record)) for token, record in store._sessions.items()]) if storage == "memory" else None
    before, kept = contents(films), sessions()
    with monkeypatch.context() as patch:
        for owner, method in ((Agent, "respond"), (EngineAdapter, "recommend"), (RuleIntentParser, "parse"), (intent_adapter, "validate_python"),
                              *((STORES[storage], method) for method in ("create", "load", "commit", "remember"))):
            patch.setattr(owner, method, never)
        first = page.visible()
        assert [page.visible() for _ in range(3)] == [first] * 3
    assert contents(films) == before and sessions() == kept
    assert first == page.replayed() and (first == [*page.sent]) == (not ended)


@STORAGE
def test_a_register_that_cannot_be_read(films, open_page, helpers, storage):
    page = after()(open_page, films, storage)
    turns, before = [page.say("《回声湾》多长"), page.say("你好")], contents(films)
    films.sql("ALTER TABLE source_permissions RENAME TO elsewhere")
    try:
        failed = page.ask()
        assert helpers.error_code(failed) == (503, "SERVICE_UNAVAILABLE") and not leaks(failed) and "set-cookie" not in failed.headers
        assert page.visible(turns[1:]) == turns[1:]  # This one is about nothing, so nobody has to permit it.
    finally:
        films.sql("ALTER TABLE elsewhere RENAME TO source_permissions")
    assert contents(films) == before and page.visible() == turns


def test_sessions_that_cannot_be_read(films, open_page, helpers, monkeypatch):
    from app.db import connection
    monkeypatch.setitem(connection._LIMITS, "lock_timeout", "200ms")
    page = after()(open_page, films, "postgres")
    turns = [page.say("你好")]
    with films.engine.begin() as db:
        db.exec_driver_sql("LOCK TABLE idempotency_records IN ACCESS EXCLUSIVE MODE")
        assert helpers.error_code(page.ask()) == (503, "SERVICE_UNAVAILABLE")
    assert page.visible() == turns


def test_the_log_has_numbers_only(films, open_page, caplog):
    page = after()(open_page, films, "postgres")
    page.say("《回声湾》多长"), page.say("你好")
    deny(films)
    caplog.clear()
    with caplog.at_level("INFO"):
        page.visible()
    [line] = [json.loads(entry.message) for entry in caplog.records if entry.name == "prism.metrics"]
    assert {key: line[key] for key in ("event", "outcome", "asked", "visible")} == {"event": "visibility", "outcome": "OK", "asked": 2, "visible": 1}
    assert "turn-" not in caplog.text and not leaks({"log": caplog.text})


# --- Many at once ----------------------------------------------------------------------------------------------------------

@STORAGE
@pytest.mark.parametrize("happened, most", [("nothing", 1), ("renamed", 2), ("interrupted", 2), ("renamed_and_interrupted", 3)])
def test_fifty_take_no_more_questions_than_one(films, open_page, storage, happened, most):
    page = after()(open_page, films, storage)
    for number in range(MOST):
        page.say(("《回声湾》多长", "第一部多长", "你好")[number % 3])
    if happened.startswith("renamed"):
        name(films, {ORBIT: ("轨道九号", "Orbit 9")})
    if happened.endswith("interrupted"):
        deny(films), allow(films)
    log = []
    event.listen(page.api.http.app.state.database, "before_cursor_execute", lambda c, cur, statement, *_: log.append(statement))
    turns = [*page.sent]
    asked = [*reversed(turns)]
    assert page.visible(asked) == asked  # In the order of the request.
    many = [*log]
    log.clear()
    assert page.visible(turns[:1]) == turns[:1]
    assert len(many) == len(log) == most + (storage == "postgres")
    assert all(statement.split()[0] in ("SELECT", "WITH") for statement in many)
    assert sum("source_permissions" in statement for statement in many) == 1


@pytest.mark.parametrize("body", [
    {}, {"request_ids": []}, {"request_ids": None}, {"request_ids": "turn-1"}, {"request_ids": ["turn-1", "turn-1"]}, {"request_ids": ["turn-1", " turn-1 "]},
    {"request_ids": [f"secret-{n}" for n in range(MOST + 1)]}, {"request_ids": [""]}, {"request_ids": ["x" * 129]}, {"request_ids": [7]},
    {"request_ids": ["turn-1"], "session": "secret"}], ids=lambda body: str(body)[:40])
def test_requests_that_are_refused(open_page, helpers, body):
    page = open_page()
    refused = page.api.http.post(PATH, json=body)
    assert helpers.error_code(refused) == (422, "INVALID_REQUEST") and "secret" not in refused.text and "turn-1" not in refused.text
    assert "set-cookie" not in refused.headers
