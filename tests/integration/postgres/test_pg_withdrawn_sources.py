"""What is still used of a source whose permission has ended: nothing, wherever it is asked for, and from the next
request on. The other source of the same catalogue goes on as before. docs/agent/permission-enforcement-plan.md
"""
import json
import threading
from types import SimpleNamespace

import pytest

from app.agent.advisor import AgentIntentParser
from app.agent.rules import RuleIntentParser
from app.agent.telling import ModelComposer
from app.catalog import rights
from app.catalog.model_use import ModelUses, decide_use
from app.catalog.serving import PostgresCatalog
from app.storage import InMemorySessionStore
from app.storage.postgres import PostgreSQLSessionStore
from tests.agent.scripted_streams import Stream
from tests.integration.postgres.sources import (
    A, ANIME, B, COMET, ECHO, ENDS, FILMS, GLASS, MOVIES, NAMES, ORBIT, TIDE, allow, comet, count, deny, echo, events, forget, ids, leaks,
    name, orbit, record, session, tide)


@pytest.fixture
def films(shop):
    shop.publish(echo(), orbit(), tide(), comet())
    name(shop, FILMS)
    return shop


@pytest.fixture(params=["postgres", "memory"])
def api(films, browser, request):
    return browser(films.boot(storage=request.param, new_id=ids(), settings={"personalization": "structured"}))


def listed(api, filters=MOVIES, **options):
    response = api.recommend(filters, **options)
    assert response.status_code == 200, response.text
    return {item["item_key"] for item in response.json()["items"]}


def looked_up(api):
    """Only Orbit 8 can be asked for there: other sources have no keys that this takes."""
    response = api.http.post("/api/v2/presentations/lookup", json={"item_keys": [ORBIT]})
    assert response.status_code == 200, response.text
    return {item["item_key"] for item in response.json()["items"]}


def searched(api, query, domain, locale="zh-CN"):
    response = api.http.post("/api/v2/search", json={"query": query, "domain": domain, "locale": locale, "limit": 10})
    assert response.status_code == 200, response.text
    return {item["item_key"] for item in response.json()["items"]}


# --- Lists, searches and the assistant -------------------------------------------------------------------------------

@pytest.mark.parametrize("end", ENDS)
@pytest.mark.parametrize("filters, both", [(MOVIES, {ECHO, ORBIT}), (ANIME, {TIDE, COMET})], ids=["movie", "anime"])
@pytest.mark.parametrize("locale", [None, "zh-CN", "en"])
def test_no_list_has_it_any_more(films, browser, end, filters, both, locale):
    app, options = films.boot(), {"locale": locale} if locale else {}
    assert listed(browser(app), filters, **options) == both
    ENDS[end](films)
    kept = {key for key in both if key.split(":")[1] == B}
    assert listed(browser(app), filters, **options) == kept == listed(browser(films.boot()), filters, **options)
    allow(films)
    assert listed(browser(app), filters, **options) == both


def test_somebody_is_told_when_the_server_starts(films, browser, caplog):
    """After an upgrade a source without a decision is simply not there. The log has the number and not the name."""
    with browser(films.boot()).http:
        assert "may not be shown" not in caplog.text
    forget(films)
    with browser(films.boot()).http as http:
        assert "1 of the 2 sources in the catalogue may not be shown" in caplog.text and "synthetic" not in caplog.text
        assert http.get("/healthz").status_code == 200


@pytest.mark.parametrize("use", ["store", "display"])
def test_each_of_the_two_uses_is_needed(films, browser, use):
    deny(films, use)
    assert listed(browser(films.boot())) == {ORBIT} and listed(browser(films.boot()), ANIME) == {COMET}


@pytest.mark.parametrize("end", ENDS)
def test_nobody_finds_it_by_name(films, api, end):
    assert searched(api, "回声", "movie") == {ECHO} and searched(api, "潮汐", "anime") == {TIDE} and looked_up(api) == {ORBIT}
    ENDS[end](films)
    assert searched(api, "回声", "movie") == searched(api, "潮汐", "anime") == set() and looked_up(api) == {ORBIT}
    assert searched(api, "轨道", "movie") == {ORBIT} and searched(api, "彗星", "anime") == {COMET}
    ENDS[end](films, source=B)
    assert searched(api, "轨道", "movie") == looked_up(api) == set()


@pytest.mark.parametrize("message", ["《回声湾》讲什么", "《潮汐动画》有几集", "比较《回声湾》和《轨道八号》"])
def test_the_assistant_does_not_know_it_either(films, api, message):
    api.recommend(MOVIES, locale="zh-CN")
    deny(films)
    api.recommend(MOVIES, locale="zh-CN")
    said = api.chat(message)
    assert said.status_code == 200 and not [leak for leak in leaks(said) if leak not in message], said.text
    assert "12" not in said.json()["reply"]  # So many episodes the anime has.


@pytest.mark.parametrize("ended, without", [(B, {ECHO}), (NAMES, {ECHO, ORBIT})], ids=["film", "names"])
def test_a_film_and_its_name_are_two_sources(films, browser, ended, without):
    """The names of Orbit 8 may come from somebody else than the film. Whoever wants the name needs both."""
    name(films, {ORBIT: FILMS[ORBIT]}, NAMES)
    app = films.boot()
    assert listed(browser(app), locale="en") == {ECHO, ORBIT} and looked_up(browser(app)) == {ORBIT}
    deny(films, source=ended)
    assert listed(browser(app), locale="en") == {ECHO} and looked_up(browser(app)) == set()
    assert listed(browser(app)) == without  # Without a language the title is that of the film.


def test_old_lists_ask_about_the_source_of_the_names_too(films, api):
    name(films, {ECHO: FILMS[ECHO]}, NAMES)
    api.recommend(MOVIES, locale="en")
    api.feedback("save", ECHO, event_id="e")
    deny(films, source=NAMES)
    now = session(api)
    assert now["items"] == [] and events(now) == {"e": ""} and not leaks(now)
    allow(films, source=NAMES)
    assert events(session(api)) == {"e": "Echo Bay"}


# --- Taste and vectors -----------------------------------------------------------------------------------------------

def test_a_like_says_nothing_once_its_film_may_not_be_used(films, browser):
    films.publish(record(GLASS.replace(A, B).replace(":900099", ":Q900099"), "玻璃目录", genres=["悬疑"], quality_prior=0.7))
    app = films.boot(settings={"personalization": "labels"})
    api = browser(app)
    first = lambda: api.recommend(MOVIES).json()["items"][0]["title"]
    assert first() != "玻璃目录"
    api.feedback("like", ECHO)
    assert first() == "玻璃目录"
    deny(films)
    assert first() == "轨道目录"
    assert session(api)["feedback"]["liked_item_keys"] == [ECHO]
    allow(films)
    assert first() == "玻璃目录"


# m1 to m3 are A's and x1 to x3 are B's. In both, the second is close to the first and the third is not.
VECTORS = {"m1": [1, 0, 0], "m2": [0.9, 0.1, 0], "m3": [0, 1, 0], "x1": [0, 0, 1], "x2": [0, 0.1, 0.9], "x3": [0.1, 1, 0]}


@pytest.fixture
def shelf(library):
    records = {n: library.record("m" + n[1]) | {"item_key": f"movie:{A if n[0] == 'm' else B}:{n}", "tags": ["共同"] if n in ("m1", "m3", "x3") else [n]}
               for n in VECTORS}
    library.publish(*records.values())
    library.embed(*((records[n], vector) for n, vector in VECTORS.items()))
    return library


def nearest(shelf, vector, **options):
    return [match.item.item_key.split(":")[2] for match in shelf.retrieval().search(shelf.space, vector, MOVIES, limit=6, **options).items]


@pytest.mark.parametrize("end", ENDS)
@pytest.mark.parametrize("use", ["embed", "display", "store"])
def test_its_vectors_are_neither_found_nor_searched_with(shelf, end, use):
    assert len(nearest(shelf, [1, 0, 0])) == 6
    near = lambda *keys: shelf.retrieval().neighbours(shelf.space, keys, MOVIES, limit=5)
    ENDS[end](shelf.shop, use)
    assert set(nearest(shelf, [1, 0, 0])) == {"x1", "x2", "x3"}
    assert near(f"movie:{A}:m1").interests == 0  # What somebody liked is no query any more.
    both = near(f"movie:{A}:m1", f"movie:{B}:x1")
    assert both.interests == 1 and {key.split(":")[1] for key in both.similarity} == {B}
    allow(shelf.shop, use)
    assert len(nearest(shelf, [1, 0, 0])) == 6


def test_without_vectors_its_films_are_ranked_by_what_they_have_in_common(shelf, browser):
    space = shelf.space
    app = shelf.shop.boot(settings={"personalization": "semantic", "embedding_model": space.model, "embedding_version": space.version,
                                    "embedding_dimension": space.dimension})
    api, all_ = browser(app), {f"movie:{A if n[0] == 'm' else B}:{n}" for n in VECTORS}
    api.recommend(MOVIES)
    api.feedback("like", f"movie:{A}:m1")
    ranked = lambda: shelf.shop.sql("SELECT model_version FROM recommendation_snapshots ORDER BY created_at DESC LIMIT 1")[0][0]
    assert listed(api) == all_ - {f"movie:{A}:m1"} and ranked().endswith("+semantic")
    deny(shelf.shop, "embed")
    # They are on the list as before, and the like of one of them still counts, by its labels.
    assert listed(api) == all_ - {f"movie:{A}:m1"} and "semantic" not in ranked() and "taste" in ranked()
    assert session(api)["feedback"]["active_events"][0]["title"]


def test_nothing_of_it_is_read_from_the_catalogue(films):
    """Not even by its key, for somebody who liked it, or as it was at an earlier time."""
    catalog = films.catalog()
    revision = catalog.candidates("movie").revision

    def read():
        found, known = catalog.candidates("movie", named=[ECHO, ORBIT], revision=revision), catalog.known([ECHO, ORBIT], revision)
        return [{media.item_key for media in found.items}, {media.item_key for media in found.named}, {*known.records}, {*known.shown}]
    assert read() == [{ECHO, ORBIT}] * 4
    deny(films)
    assert read() == [{ORBIT}] * 4


# --- While somebody is waiting ---------------------------------------------------------------------------------------

class Meanwhile(RuleIntentParser):
    """Something happens while the message is read."""

    def __init__(self, *happens):
        self.happens = list(happens)

    def parse(self, message, context):
        if self.happens:
            self.happens.pop(0)()
        return super().parse(message, context)


@pytest.mark.parametrize("storage", ["postgres", "memory"])
@pytest.mark.parametrize("fresh", [60, 0], ids=["quick", "slow"])
@pytest.mark.parametrize("message", ["第一部讲什么", "收藏第一个", "想看悬疑电影", "比较第一部和第二部", "为什么推荐第一部", "第二部多长"])
def test_a_permission_that_ends_while_a_message_is_read(films, browser, monkeypatch, storage, fresh, message):
    """Slow means that the tools do not go by the look at the permissions from before the message was read."""
    monkeypatch.setattr("app.catalog.rights.FRESH", fresh)
    parser = Meanwhile()
    api = browser(films.boot(storage=storage, new_id=ids(), parser=parser))
    before = api.recommend(MOVIES, locale="zh-CN").json()
    parser.happens = [lambda: deny(films)]
    said = api.chat(message)
    assert said.status_code == 200 and not [leak for leak in leaks(said) if leak not in message], said.text
    now = session(api)
    assert not [leak for leak in leaks(now) if leak not in message] and now["feedback"]["active_events"] == [] and now["state_version"] == before["state_version"] + (message == "想看悬疑电影")


def test_a_request_goes_by_one_look_for_a_second(films, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(rights, "time", SimpleNamespace(monotonic=lambda: now[0]))
    with rights.request():
        first = rights.current(films.engine)
        deny(films)
        now[0] += 0.9
        assert rights.current(films.engine) is first and not first.problem(A, "display")
        now[0] += 0.2
        assert rights.current(films.engine).problem(A, "display") and rights.began() == first.at
    allow(films)
    with rights.request():
        assert rights.began() is None and not rights.current(films.engine).problem(A, "display")  # Nothing is kept for the next one.


@pytest.mark.parametrize("storage, store", [("postgres", PostgreSQLSessionStore), ("memory", InMemorySessionStore)])
@pytest.mark.parametrize("end", ENDS)
def test_a_permission_that_ends_just_before_the_list_is_written(films, browser, monkeypatch, storage, store, end):
    api, real, ended = browser(films.boot(storage=storage, new_id=ids())), store.commit, []

    def late(self, *args):
        if not ended:
            ended.append(ENDS[end](films))
        return real(self, *args)
    monkeypatch.setattr(store, "commit", late)
    first = api.recommend(MOVIES, locale="en")
    assert first.status_code == 200 and {item["item_key"] for item in first.json()["items"]} == {ORBIT} and not leaks(first)
    assert session(api)["state_version"] == 1 and (storage == "memory" or count(films)["recommendation_snapshots"] == 1)


@pytest.mark.parametrize("storage, store", [("postgres", PostgreSQLSessionStore), ("memory", InMemorySessionStore)])
def test_the_answer_of_a_copy_that_was_faster_is_looked_at_as_well(films, browser, monkeypatch, storage, store):
    """The same request twice at the same time. The second one gets what the first one was told, but not as of then."""
    app = films.boot(storage=storage, new_id=ids())
    api, real, faster = browser(app), store.commit, []
    api.recommend(ANIME)
    body = {"request_id": "twice", "state_version": 1, "filters": MOVIES, "limit": 10, "locale": "en"}

    def late(self, *args):
        if not faster:
            faster.append(None)
            faster[0] = browser(app, api).http.post("/api/v2/recommend", json=body).json()
            deny(films)
        return real(self, *args)
    monkeypatch.setattr(store, "commit", late)
    slower = api.http.post("/api/v2/recommend", json=body)
    assert leaks(faster[0]) and slower.status_code == 200 and slower.json() == {**faster[0], "items": []}
    assert session(api)["state_version"] == 2


@pytest.mark.parametrize("storage, store", [("postgres", PostgreSQLSessionStore), ("memory", InMemorySessionStore)])
def test_if_nobody_can_tell_at_the_end_nothing_is_written(films, browser, helpers, monkeypatch, storage, store):
    api, real = browser(films.boot(storage=storage, new_id=ids())), store.commit
    before, rows = api.recommend(MOVIES, locale="en").json(), count(films)
    body = {"request_id": "again", "state_version": 1, "message": "收藏第二个", "domain": "movie", "snapshot_id": before["snapshot_id"]}

    def late(self, *args):
        films.sql("ALTER TABLE source_permissions RENAME TO elsewhere")
        try:
            return real(self, *args)
        finally:
            films.sql("ALTER TABLE elsewhere RENAME TO source_permissions")
    with monkeypatch.context() as patch:
        patch.setattr(store, "commit", late)
        assert helpers.error_code(api.http.post("/api/v2/chat", json=body)) == (503, "SERVICE_UNAVAILABLE")
    assert count(films) == rows and {k: v for k, v in session(api).items() if k != "feedback"} == before
    assert api.http.post("/api/v2/chat", json=body).json()["event_id"] and events(session(api))


@pytest.mark.parametrize("storage", ["postgres", "memory"])
def test_if_it_changes_every_time_nothing_is_written(films, browser, helpers, storage):
    parser = Meanwhile()
    api = browser(films.boot(storage=storage, new_id=ids(), parser=parser))
    before, rows = api.recommend(MOVIES, locale="en").json(), count(films)
    # First one of them ends and then the other one, each time after the list was chosen.
    parser.happens = [lambda: deny(films), lambda: deny(films, source=B)]
    assert helpers.error_code(api.chat("换成电影")) == (503, "SERVICE_UNAVAILABLE") and count(films) == rows
    assert parser.happens == [] and session(api)["items"] == []
    allow(films), allow(films, source=B)
    assert {k: v for k, v in session(api).items() if k != "feedback"} == before


@pytest.mark.parametrize("storage", ["postgres", "memory"])
def test_what_has_become_another_film_meanwhile_is_not_written_as_the_old_one(films, browser, storage):
    """Denied, replaced and allowed again while a message was read: at both ends the source is allowed."""
    parser = Meanwhile()
    api = browser(films.boot(storage=storage, new_id=ids(), parser=parser))
    api.recommend(MOVIES, locale="en")

    def swapped():
        deny(films)
        allow(films)
        films.publish(echo(title="另一部", minutes=88))
        name(films, {ECHO: ("另一部", "Something Else")})
    parser.happens = [swapped]
    said = api.chat("收藏第一个")
    assert said.status_code == 200 and not leaks(said) and "event_id" not in said.json() and events(session(api)) == {}


def test_reasons_in_words_are_checked_again_after_the_words(films, browser, helpers):
    class Slow:
        happens = [lambda: deny(films)]

        def compose(self, facts, lang): return None
        def chat(self, message, lang): return None

        def advice(self, work, liked, lang):
            if self.happens:
                self.happens.pop()()
            return "适合安静的晚上。"
    api = browser(films.boot(composer=Slow()))
    api.recommend(MOVIES, locale="en")
    answer = api.http.post("/api/v2/explanations?include=prose", json={"snapshot_id": api.state["snapshot_id"], "item_key": ECHO})
    assert helpers.error_code(answer) == (404, "ITEM_UNAVAILABLE") and not leaks(answer)


def test_nothing_is_held_open_while_a_model_thinks(films, browser):
    observed = []

    class Watching(RuleIntentParser):
        def parse(self, message, context):
            observed.append(app.state.database.pool.checkedout())
            return super().parse(message, context)
    app = films.boot(parser=Watching())
    api = browser(app)
    api.recommend(MOVIES, locale="en")
    api.chat("第一部讲什么")
    api.chat("收藏第二个")
    assert observed == [0, 0]


def test_many_at_once_while_it_ends(films, browser):
    """Whoever asks after the denial has been recorded gets nothing of it, and nobody gets half of anything."""
    app, ended, wrong = films.boot(new_id=ids()), threading.Event(), []

    def visit():
        api = browser(app)
        for _ in range(12):
            late = ended.is_set()
            for answer in (api.recommend(MOVIES, locale="en"), api.session(), api.chat("第一部讲什么"), api.recommend(ANIME)):
                if answer.status_code != 200 or late and leaks(answer):
                    wrong.append(answer.text)
    threads = [threading.Thread(target=visit) for _ in range(6)]
    for thread in threads:
        thread.start()
    deny(films)
    ended.set()
    for thread in threads:
        thread.join(60)
    assert wrong == []


# --- Models ----------------------------------------------------------------------------------------------------------

class Local(Stream):
    """A stand-in with the name of the model on this computer. Nothing runs."""
    name, model = "ollama", "test"


ASK = {"tool": "ask_user", "missing": "none"}


def test_being_shown_is_no_leave_for_a_model(films, browser):
    model, words = Local(ASK), Local("适合安静的晚上。")
    api = browser(films.boot(parser=AgentIntentParser(model), composer=ModelComposer(words)))
    api.recommend(MOVIES, locale="zh-CN")
    assert api.chat("想要那种看完睡不着又停不下来的").status_code == 200
    assert api.chat("第一部讲什么").status_code == 200 and api.chat("比较第一部和第二部").status_code == 200
    prose = api.http.post("/api/v2/explanations?include=prose", json={"snapshot_id": api.state["snapshot_id"], "item_key": ECHO}).json()["prose"]
    assert prose["viewing"] is None or prose["viewing"]["source"] == "template"
    assert model.questions and words.questions == []
    assert not leaks({"asked": [request.question for request in model.requests]}) and "轨道" not in model.requests[0].question


@pytest.mark.parametrize("cleared, given", [((A,), {"1": "回声湾"}), ((B,), {"2": "轨道八号"}), ((A, B), {"1": "回声湾", "2": "轨道八号"}), ((), {})])
def test_a_model_gets_the_titles_that_are_cleared_for_it(films, browser, tmp_path, cleared, given):
    for source in cleared:
        decide_use(tmp_path / "uses.jsonl", source=source, snapshot=f"invented-{source}", provider="ollama", use="local_inference", allowed=True,
                   basis="invented", decided_by="reviewer")
    model = Local(ASK)
    api = browser(films.boot(parser=AgentIntentParser(model), model_uses=lambda: ModelUses(tmp_path / "uses.jsonl")))
    api.recommend(MOVIES, locale="zh-CN")
    api.chat("想要那种看完睡不着又停不下来的")
    assert model.questions[0]["now"].get("titles", {}) == given
    # Leave for this model is none for another one, or for another snapshot.
    for other in (type("Other", (Local,), {"model": "test-cloud"})(ASK), type("Other", (Local,), {"name": "gemini"})(ASK)):
        api = browser(films.boot(parser=AgentIntentParser(other), model_uses=lambda: ModelUses(tmp_path / "uses.jsonl")))
        api.recommend(MOVIES, locale="zh-CN")
        api.chat("想要那种看完睡不着又停不下来的")
        assert not other.questions[0]["now"].get("titles")


@pytest.mark.parametrize("problem", [FileNotFoundError("回声湾"), PermissionError("x"), ValueError("回声湾")])
def test_if_the_decisions_about_models_cannot_be_read_it_gets_no_title(films, browser, caplog, problem):
    def broken():
        raise problem
    model = Local(ASK)
    api = browser(films.boot(parser=AgentIntentParser(model), model_uses=broken))
    api.recommend(MOVIES, locale="zh-CN")
    assert api.chat("想要那种看完睡不着又停不下来的").status_code == 200 and not model.questions[0]["now"].get("titles")
    assert type(problem).__name__ in caplog.text and "回声湾" not in caplog.text


# --- What is on record -----------------------------------------------------------------------------------------------

def test_past_lists_are_not_computed_with_what_is_not_permitted(films, browser):
    from app.personalization.replay import replay, summary
    for setting in ("off", "structured"):
        browser(films.boot(settings={"personalization": setting})).recommend(MOVIES, locale="en")
    fine = {"off": {"same": 1}, "structured": {"same": 1}}
    assert summary(replay(films.engine)) == fine
    deny(films)
    assert summary(replay(films.engine)) == {name: {"not_permitted": 1} for name in fine}
    allow(films)
    assert summary(replay(films.engine)) == fine


def test_the_catalogue_is_asked_for_its_sources_once_for_each_state_of_it(films):
    """Not for each item, and not each time."""
    from sqlalchemy import event
    catalog, asked = PostgresCatalog(films.engine), []
    event.listen(films.engine, "before_cursor_execute", lambda c, cur, statement, *_: asked.append(statement))
    for _ in range(3):
        catalog.candidates("movie", locale="en")
    assert sum("split_part" in statement for statement in asked) == 1
    assert sum("source_permissions" in statement for statement in asked) == 3
    films.publish(record(GLASS, "玻璃目录"))
    catalog.candidates("movie")
    assert sum("split_part" in statement for statement in asked) == 2


def test_the_log_names_neither_source_nor_work(films, browser, caplog, helpers):
    api = browser(films.boot(new_id=ids()))
    api.recommend(MOVIES, locale="en")
    api.feedback("save", ECHO)
    deny(films)
    caplog.clear()
    caplog.set_level("DEBUG", "prism")
    session(api), api.chat("第一部讲什么"), api.recommend(MOVIES, locale="en")
    refused = api.http.post("/api/v2/feedback", json={"event_id": "x", "state_version": 0, "action": "like", "item_key": ECHO, "snapshot_id": "s_1"})
    films.sql("ALTER TABLE source_permissions RENAME TO elsewhere")
    try:
        assert api.session().status_code == 503
    finally:
        films.sql("ALTER TABLE elsewhere RENAME TO source_permissions")
    assert caplog.text and not [word for word in ("Echo", "回声", ECHO, "synthetic", "denied", "source_permissions") if word in caplog.text + refused.text]
