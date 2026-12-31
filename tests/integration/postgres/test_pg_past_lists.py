"""What a session was shown before one of its sources ended: the list, the feedback, and answers that are sent again.

Echo Bay comes from A and Orbit 8 from B. Only A ends, and whatever is B's stays as it was. docs/agent/past-lists-plan.md
"""
import json

import pytest

from app.past import GONE
from tests.integration.evidence import stand_in
from tests.integration.postgres.sources import (
    ANIME, ECHO, ENDS, FILMS, MOVIES, ORBIT, allow, count, deny, echo, erase, events, ids, leaks, name, orbit, places, record, session)

BOTH = {ECHO, ORBIT}


@pytest.fixture
def films(shop):
    shop.publish(echo(), orbit())
    name(shop, FILMS)
    return shop


@pytest.fixture(params=["postgres", "memory"])
def api(films, browser, request):
    return browser(films.boot(storage=request.param, new_id=ids(), settings={"personalization": "structured"}))


def keys(state):
    return {item["item_key"] for item in state["items"]}


def saved(api, *order, locale="en"):
    """A list with both films, and both of them saved."""
    assert keys(api.recommend(MOVIES, locale=locale).json()) == BOTH
    for key in order or (ECHO, ORBIT):
        assert api.feedback("save", key, event_id=f"save-{key.split(':')[1]}").status_code == 200
    return session(api)


# --- The list and the feedback --------------------------------------------------------------------------------------

@pytest.mark.parametrize("end", ENDS)
@pytest.mark.parametrize("order", [(ECHO, ORBIT), (ORBIT, ECHO)], ids=["echo_first", "orbit_first"])
def test_one_source_ends_and_the_other_keeps_its_names(films, api, end, order):
    before = saved(api, *order)
    assert events(before) == {"save-synthetic": "Echo Bay", "save-wikidata": "Orbit 8"} and "103" in json.dumps(before)
    ENDS[end](films)
    for _ in range(3):
        now = session(api)
        assert now == {**before, "items": [], "feedback": {**before["feedback"], "active_events": [
            event | ({"title": ""} if event["item_key"] == ECHO else {}) for event in before["feedback"]["active_events"]]}}
        assert not leaks(now)
    # Only the one of A is taken back, although its name is not said any more.
    undone = api.undo("save-synthetic")
    assert undone.status_code == 200 and not leaks(undone)
    assert events(session(api)) == {"save-wikidata": "Orbit 8"} and session(api)["feedback"]["saved_item_keys"] == [ORBIT]
    assert keys(session(api)) == {ORBIT}  # That was a change, and so there is a new list.


def test_reading_writes_nothing(films, browser):
    api = browser(films.boot(new_id=ids()))
    saved(api)
    before = count(films)
    deny(films)
    for _ in range(3):
        assert session(api)["items"] == []
    assert count(films) == before


def test_a_list_without_the_source_is_left_alone(films, api):
    deny(films)
    api.recommend(MOVIES, locale="en")
    api.feedback("save", ORBIT, event_id="s")
    before = session(api)
    deny(films, "embed")
    assert session(api) == before and keys(before) == {ORBIT} and events(before) == {"s": "Orbit 8"}


@pytest.mark.parametrize("end", ENDS)
def test_allowing_it_again_brings_back_what_is_still_the_same(films, api, end):
    before = saved(api)
    ENDS[end](films)
    assert session(api)["items"] == []
    allow(films)
    assert session(api) == before


@pytest.mark.parametrize("change", ["another_film", "deleted", "deleted_and_back", "taken_down", "renamed", "names_deleted"])
def test_allowing_it_again_revives_nothing_that_has_become_something_else(films, api, change):
    before = saved(api)
    deny(films)
    allow(films)
    assert session(api) == before
    deny(films)
    with_records = {"another_film": lambda: films.publish(echo(title="另一部", minutes=88)),
                    "deleted": lambda: erase(films, ECHO),
                    "deleted_and_back": lambda: (erase(films, ECHO), films.publish(echo()), name(films, {ECHO: FILMS[ECHO]})),
                    "taken_down": lambda: films.sql("SELECT 1"),
                    "renamed": lambda: name(films, {ECHO: ("新名", "Another Name")}),
                    "names_deleted": lambda: films.sql("DELETE FROM localized_titles WHERE source = 'synthetic'", purge=True)}
    if change == "taken_down":
        from app.catalog.approval import withdraw
        withdraw(films.engine, items=[ECHO], basis="invented")
    allow(films)
    with_records[change]()
    now = session(api)
    assert now["items"] == [] and events(now) == {"save-synthetic": "", "save-wikidata": "Orbit 8"} and not leaks(now)
    # Whoever undoes it, and whoever has done so, is not overruled.
    assert api.undo("save-synthetic").status_code == 200
    assert events(session(api)) == {"save-wikidata": "Orbit 8"}


def test_names_that_were_deleted_are_not_shown_from_memory(films, api):
    """Without them nobody can tell whose they were, so nobody can tell that they may be shown either."""
    from app.catalog.titles import remove_titles
    saved(api)
    remove_titles(films.engine, "wikidata")
    now = session(api)
    assert now["items"] == [] and events(now) == {"save-synthetic": "Echo Bay", "save-wikidata": ""}


@pytest.mark.parametrize("change", ["corrected", "renamed", "taken_down"])
def test_without_an_interruption_a_list_stays_as_it_was(films, api, change):
    """What was shown is not rewritten, and taking down a work has nothing to do with a permission."""
    from app.catalog.approval import withdraw
    before = saved(api)
    {"corrected": lambda: films.publish(echo(minutes=104)), "renamed": lambda: name(films, {ECHO: ("新名", "Another Name")}),
     "taken_down": lambda: withdraw(films.engine, items=[ECHO], basis="invented")}[change]()
    allow(films, "store", "display", "embed")  # The same decision again, or one about something else, is no interruption.
    assert session(api) == before


def test_an_undo_from_then_stays_an_undo(films, api):
    saved(api)
    deny(films)
    assert api.undo("save-synthetic").status_code == 200
    allow(films)
    assert events(session(api)) == {"save-wikidata": "Orbit 8"}


@pytest.mark.parametrize("end", ENDS)
def test_a_source_that_only_this_session_still_knows(films, api, end):
    """The catalogue has nothing of A any more, so nobody would find it by looking there."""
    saved(api)
    erase(films, ECHO)
    assert films.sql("SELECT count(*) FROM catalog_entries WHERE item_key LIKE 'movie:synthetic:%'") == [(0,)]
    ENDS[end](films)
    now = session(api)
    assert now["items"] == [] and events(now)["save-synthetic"] == "" and not leaks(now)


def test_it_does_not_take_a_running_process_to_know(films, browser):
    api = browser(films.boot(new_id=ids()))
    saved(api)
    deny(films)
    later = browser(films.boot(new_id=ids()), api)
    assert session(later)["items"] == [] and not leaks(session(later))


# --- What somebody does next -----------------------------------------------------------------------------------------

def test_a_server_without_the_catalogue_knows_as_well(films, browser, helpers):
    """Sessions outlast a change of the settings, and so do the lists in them."""
    from app.config import Settings
    from app.main import create_app
    api = browser(films.boot(new_id=ids()))
    before = saved(api)
    settings = Settings(engine="domains", storage="postgres", database_url=films.url.render_as_string(hide_password=False))
    films.apps.append(create_app(settings, new_id=ids()))
    later = browser(films.apps[-1], api)
    explain = {"snapshot_id": before["snapshot_id"], "item_key": ECHO}
    assert session(later) == before and later.http.post("/api/v2/explanations", json=explain).status_code == 200
    deny(films)
    assert session(later)["items"] == [] and events(session(later)) == {"save-synthetic": "", "save-wikidata": "Orbit 8"}
    assert helpers.error_code(later.http.post("/api/v2/explanations", json=explain)) == (404, "ITEM_UNAVAILABLE")


@pytest.mark.parametrize("message", ["收藏第二个", "第一个看过了", "喜欢最后一个", "第二部讲什么", "比较第一部和第二部", "为什么推荐第一部", "收藏《Echo Bay》", "它多长"])
def test_places_on_a_hidden_list_mean_nothing(films, api, message):
    before = saved(api)
    deny(films)
    said = api.chat(message, snapshot_id=before["snapshot_id"], domain="movie")
    assert said.status_code == 200 and "event_id" not in said.json()
    assert said.json()["items"] == [] and said.json()["state_version"] == before["state_version"]
    typed = {"Echo Bay"} if "Echo Bay" in message else set()  # Their own words may be repeated to them.
    assert set(leaks(said)) <= typed and GONE not in said.json()["reply"]  # It never came to the point of saying it.
    assert len(session(api)["feedback"]["active_events"]) == 2


def test_a_button_names_the_film_itself(films, api, helpers):
    before = saved(api)
    deny(films)
    refused = api.feedback("like", ECHO)
    assert helpers.error_code(refused) == (404, "ITEM_UNAVAILABLE") and not leaks(refused)
    assert session(api)["state_version"] == before["state_version"]
    done = api.feedback("watched", ORBIT, event_id="seen")
    assert done.status_code == 200 and not leaks(done) and events(session(api))["seen"] == "Orbit 8"


def test_the_other_checks_come_first(films, api, browser, helpers):
    before = saved(api)
    deny(films)
    body = {"event_id": "x", "state_version": before["state_version"], "action": "like", "item_key": ECHO, "snapshot_id": before["snapshot_id"]}

    def post(**changes):
        return helpers.error_code(api.http.post("/api/v2/feedback", json=body | changes))
    assert post(event_id="save-wikidata") == (409, "IDEMPOTENCY_CONFLICT")
    assert post(state_version=0) == (409, "STALE_STATE")
    assert post(snapshot_id="s_none") == (404, "SNAPSHOT_NOT_FOUND")
    assert post(item_key="movie:synthetic:none") == (422, "INVALID_REQUEST")
    assert post() == (404, "ITEM_UNAVAILABLE")
    stranger = browser(api.http.app)
    asked = stranger.http.post("/api/v2/feedback", json=body)
    assert helpers.error_code(asked) == (409, "STALE_STATE")  # Another session, with a version of its own.
    assert helpers.error_code(stranger.http.post("/api/v2/feedback", json=body | {"state_version": 0})) == (404, "SNAPSHOT_NOT_FOUND")


@pytest.mark.parametrize("storage", ["postgres", "memory"])
def test_reasons_go_with_the_film_and_with_the_one_they_refer_to(films, browser, helpers, storage):
    films.publish(orbit(genres=["悬疑", "科幻"]))
    api = browser(films.boot(storage=storage, new_id=ids(), settings={"personalization": "labels"}))
    api.recommend(MOVIES, locale="en")
    assert api.feedback("like", ECHO).status_code == 200

    def explain(key):
        return api.http.post("/api/v2/explanations?include=comparison&include=prose", json={"snapshot_id": api.state["snapshot_id"], "item_key": key})
    assert explain(ORBIT).status_code == 200 and "Echo Bay" in explain(ORBIT).text
    deny(films)
    assert explain(ORBIT).status_code == 200 and not leaks({"kept": explain(ORBIT).text.replace('"悬疑"', "").replace("悬疑、", "")})
    assert all(reason["kind"] == "filters" for reason in explain(ORBIT).json()["reasons"])
    allow(films)
    api.undo(session(api)["feedback"]["active_events"][0]["event_id"])
    assert explain(ECHO).status_code == 200
    deny(films)
    assert helpers.error_code(explain(ECHO)) == (404, "ITEM_UNAVAILABLE") and not leaks(explain(ECHO))


@pytest.mark.parametrize("strategy", ["labels", "structured", "structured_mmr"])
def test_reasons_are_not_made_up_from_the_likes_that_are_left(films, browser, monkeypatch, strategy):
    """Two likes had ranked the list. With one of them gone, the other one alone would tell another story."""
    stand_in(monkeypatch)
    third = "movie:wikidata:Q900050"
    films.publish(record(third, "第三部", genres=["科幻"], quality_prior=0.7), orbit(genres=["科幻", "悬疑"]))
    name(films, {third: ("第三部", "Third")})
    api = browser(films.boot(new_id=ids(), settings={"personalization": strategy}))
    api.recommend(MOVIES, locale="en")
    api.feedback("like", ECHO), api.feedback("like", third)

    def reasons():
        return api.http.post("/api/v2/explanations", json={"snapshot_id": api.state["snapshot_id"], "item_key": ORBIT}).json()["reasons"]
    before = reasons()
    assert "Third" in json.dumps(before) or "Echo Bay" in json.dumps(before)
    deny(films)
    assert reasons() == []
    allow(films)
    assert reasons() == before


def test_the_other_film_of_a_hidden_list_can_still_be_explained(films, api, helpers):
    """It is named by its key, and why it was listed has nothing to do with the one that is gone."""
    api.recommend({"domain": "movie", "themes": [], "max_minutes": 120}, locale="en")

    def explain(key):
        return api.http.post("/api/v2/explanations", json={"snapshot_id": api.state["snapshot_id"], "item_key": key})
    before = explain(ORBIT).json()
    deny(films)
    assert session(api)["items"] == [] and explain(ORBIT).json() == before and "filters" in [reason["kind"] for reason in before["reasons"]]
    assert helpers.error_code(explain(ECHO)) == (404, "ITEM_UNAVAILABLE")
    # Allowed again as another film. That one can be shown, but it was never on this list.
    allow(films)
    films.publish(echo(title="另一部", minutes=88))
    assert helpers.error_code(explain(ECHO)) == (404, "ITEM_UNAVAILABLE") and not leaks(explain(ECHO))


# --- Answers that are sent again -------------------------------------------------------------------------------------

def sent(api, path, body):
    return api.http.post(f"/api/v2/{path}?include=feedback&include=agent", json=body)


def test_a_repeated_request_is_answered_once_and_shown_as_of_now(films, api, helpers):
    first = {"request_id": "r", "state_version": 0, "filters": MOVIES, "limit": 10, "locale": "en"}
    listed = sent(api, "recommend", first).json()
    like = {"event_id": "l", "state_version": 1, "action": "save", "item_key": ECHO, "snapshot_id": listed["snapshot_id"]}
    done = sent(api, "feedback", like).json()
    rows = count(films)
    deny(films)
    again, answered = sent(api, "recommend", first).json(), sent(api, "feedback", like).json()
    assert again == {**listed, "items": []}
    assert answered == {**done, "items": [], "feedback": {**done["feedback"], "active_events": [{**done["feedback"]["active_events"][0], "title": ""}]}}
    assert (answered["event_id"], answered["state_version"]) == ("l", 2) and count(films) == rows
    assert helpers.error_code(sent(api, "feedback", like | {"action": "like"})) == (409, "IDEMPOTENCY_CONFLICT")
    allow(films)
    assert sent(api, "recommend", first).json() == listed and sent(api, "feedback", like).json() == done


# What each of them says is about Echo Bay.
QUESTIONS = ["{echo}讲什么", "{echo}多长", "比较第一部和第二部", "收藏{echo}", "《回声湾》讲什么", "为什么推荐{echo}"]


@pytest.mark.parametrize("message", QUESTIONS)
def test_an_old_reply_is_replaced_by_a_neutral_one(films, api, message):
    place = places(api.recommend(MOVIES, locale="zh-CN").json())
    message = message.format(echo=place[ECHO], orbit=place[ORBIT])
    body = {"request_id": "c", "state_version": 1, "domain": "movie", "message": message, "snapshot_id": api.state["snapshot_id"]}
    first = sent(api, "chat", body)
    assert first.status_code == 200 and leaks(first), first.text
    rows = count(films)
    deny(films)
    again = sent(api, "chat", body)
    assert again.status_code == 200 and again.json()["items"] == [] and count(films) == rows
    assert not [leak for leak in leaks(again) if leak not in message]
    reply = again.json()["reply"]
    assert reply != first.json()["reply"] and "请重新提问" in reply and "ask again" in reply
    for field in ("state_version", "snapshot_id", "event_id"):
        assert again.json().get(field) == first.json().get(field)


@pytest.mark.parametrize("message", ["{orbit}看过了", "收藏{orbit}", "喜欢{orbit}"])
def test_what_was_said_about_the_other_film_stays(films, api, message):
    """Echo Bay is only on the list that comes with the answer. The list goes, and the words are not about it."""
    place = places(api.recommend(MOVIES, locale="zh-CN").json())
    body = {"request_id": "c", "state_version": 1, "domain": "movie", "message": message.format(orbit=place[ORBIT]), "snapshot_id": api.state["snapshot_id"]}
    first = sent(api, "chat", body).json()
    assert ECHO in keys(first) and first["event_id"]
    deny(films)
    again = sent(api, "chat", body)
    assert again.json()["reply"] == first["reply"] and again.json()["items"] == [] and not leaks(again)
    deny(films, source="wikidata")
    assert sent(api, "chat", body).json()["reply"] == GONE


def asked(api, message):
    """Sends it, and gives back how to send the very same thing again."""
    state = api.session().json()
    body = {"request_id": "c", "state_version": state["state_version"], "domain": state["filters"]["domain"], "message": message, "snapshot_id": state["snapshot_id"]}
    return sent(api, "chat", body).json()["reply"], lambda: sent(api, "chat", body).json()["reply"]


@pytest.mark.parametrize("message", ["{echo}讲什么", "有类似的吗"])
def test_a_reply_that_uses_a_newer_name_than_the_page_is_replaced_too(films, api, message):
    """The name on the page does not help to find out what such a reply is about. Only what it looked up does."""
    place = places(api.recommend(MOVIES, locale="zh-CN").json())
    api.chat(f"{place[ECHO]}讲什么")
    name(films, {ECHO: ("改名湾", "Renamed Bay")})
    reply, again = asked(api, message.format(echo=place[ECHO]))
    assert "改名湾" in reply and again() == reply
    deny(films)
    assert again() == GONE


def test_a_question_which_one_is_meant_is_replaced_too(films, api):
    films.publish(record("movie:wikidata:Q900060", "回声谷"))
    name(films, {"movie:wikidata:Q900060": ("回声谷", None)})
    api.recommend({"domain": "movie", "themes": ["科幻"]}, locale="zh-CN")  # Neither of them is on the page.
    reply, again = asked(api, "《回声》讲什么")
    assert "《回声湾》" in reply and "《回声谷》" in reply and again() == reply
    deny(films)
    assert again() == GONE


def test_a_reply_that_only_says_what_it_is_like_is_replaced_too(films, api):
    """There are films of mystery: that is Echo Bay. And whoever says yes to an offer hears what was offered."""
    api.recommend(ANIME, locale="zh-CN")
    reply, again = asked(api, "推荐几部悬疑片")
    assert "电影里有悬疑的" in reply and again() == reply
    deny(films)
    assert again() == GONE


def test_an_answer_to_an_offer_goes_with_what_the_offer_was_about(films, api):
    films.publish(orbit(genres=["悬疑"]))
    api.recommend(MOVIES, locale="zh-CN")
    api.feedback("watched", ECHO)  # So the list that comes with the answer has nothing of it.
    api.chat("《回声湾》讲什么"), api.chat("有类似的吗")
    reply, again = asked(api, "好")
    assert keys(session(api)) == {ORBIT} and "悬疑" in reply and again() == reply
    deny(films)
    assert again() == GONE and keys(session(api)) == {ORBIT}


def test_a_question_that_repeats_a_title_from_the_feedback_is_replaced_too(films, browser):
    class Reads:
        def parse(self, message, context):
            return {"kind": "confirm", "action": "undo"}
    api = browser(films.boot(new_id=ids(), parser=Reads()))
    api.recommend(MOVIES, locale="en")
    api.feedback("save", ECHO)
    api.recommend({"domain": "movie", "themes": ["科幻"]}, locale="en")  # It is not on the page any more.
    state = api.session().json()
    body = {"request_id": "c", "state_version": state["state_version"], "domain": "movie", "message": "take it back", "snapshot_id": state["snapshot_id"]}
    assert "Echo Bay" in sent(api, "chat", body).json()["reply"]
    deny(films)
    again = sent(api, "chat", body).json()
    assert again["reply"] == GONE and [item["item_key"] for item in again["items"]] == [ORBIT]


def test_what_was_hidden_when_it_was_answered_is_back_as_well(films, api):
    """The answer is kept with everything, and not as somebody happened to see it."""
    saved(api)
    deny(films)
    body = {"request_id": "again", "state_version": api.session().json()["state_version"], "filters": MOVIES, "limit": 10, "locale": "en"}
    assert events(sent(api, "recommend", body).json()) == {"save-synthetic": "", "save-wikidata": "Orbit 8"}
    allow(films)
    assert events(sent(api, "recommend", body).json()) == {"save-synthetic": "Echo Bay", "save-wikidata": "Orbit 8"}


def test_a_reply_about_something_else_stays(films, api):
    place = places(api.recommend(MOVIES, locale="en").json())
    hello = {"request_id": "h", "state_version": 1, "domain": "movie", "message": "你好", "snapshot_id": api.state["snapshot_id"]}
    second = {**hello, "request_id": "o", "message": place[ORBIT] + "多长"}
    said, told = sent(api, "chat", hello).json(), sent(api, "chat", second).json()
    assert "115" in told["reply"]
    deny(films)
    assert sent(api, "chat", hello).json() == {**said, "items": []}
    assert sent(api, "chat", second).json() == {**told, "items": []}


def test_no_answer_says_what_it_was_about_in_keys(films, api):
    api.recommend(MOVIES, locale="en")
    body = {"request_id": "c", "state_version": 1, "domain": "movie", "message": "第一部讲什么", "snapshot_id": api.state["snapshot_id"]}
    for _ in range(2):
        assert set(sent(api, "chat", body).json()["agent"]) <= {"tool", "source", "scope", "route"}


def test_a_reply_from_before_anything_was_noted_is_not_repeated(films, browser):
    """Nobody can tell what such a one was about, so it is not shown, whatever is allowed now."""
    from app.schemas import ChatRequest
    from app.storage import RequestKey
    api = browser(films.boot(new_id=ids()))
    api.recommend(MOVIES, locale="en")
    body = {"request_id": "old", "state_version": 1, "domain": "movie", "message": "第一部讲什么", "snapshot_id": api.state["snapshot_id"]}
    fingerprint = RequestKey.of("request", "old", ChatRequest(**body)).fingerprint
    films.sql("INSERT INTO idempotency_records (session_id, kind, key, fingerprint, state_version, response) "
              "SELECT id, 'request', 'old', :f, 1, CAST(:r AS json) FROM sessions", f=fingerprint,
              r=json.dumps({**{k: v for k, v in api.state.items()}, "reply": "《Echo Bay》片长 103 分钟。", "agent": {"tool": "get_item_details"}}))
    again = sent(api, "chat", body).json()
    assert keys(again) == BOTH and "请重新提问" in again["reply"] and "ask again" in again["reply"] and "《" not in again["reply"]


def test_nothing_of_it_is_left_for_the_next_message(films, api):
    """"It" was Echo Bay, which was never on the page."""
    api.recommend({"domain": "movie", "themes": ["科幻"]}, locale="zh-CN")
    assert "回声湾" in api.chat("《回声湾》讲什么").json()["reply"]
    deny(films)
    for message in ("它多长", "那部呢", "有类似的吗", "收藏它"):
        said = api.chat(message)
        assert said.status_code == 200 and not leaks(said) and GONE not in said.json()["reply"], said.text


def test_undoing_it_in_the_conversation_does_not_name_it(films, browser):
    """Asking first is what happens if only a model has read it."""
    class Reads:
        def parse(self, message, context):
            return {"kind": "confirm", "action": "undo"}
    for locale, said in (("zh-CN", "undo"), ("en", "undo")):
        api = browser(films.boot(new_id=ids(), parser=Reads()))
        api.recommend(MOVIES, locale=locale)
        api.feedback("save", ECHO)
        deny(films)
        reply = api.chat("撤掉" if locale == "zh-CN" else "take it back").json()["reply"]
        assert reply == {"zh-CN": "要撤销最近一次反馈吗？", "en": "Shall I undo your last feedback?"}[locale]
        assert "event_id" in api.chat("好" if locale == "zh-CN" else "yes").json()
        allow(films)


def test_a_search_from_before_cannot_be_used(films, api, helpers):
    found = api.http.post("/api/v2/search", json={"query": "echo", "domain": "movie", "locale": "en", "limit": 5}).json()
    assert [item["title"] for item in found["items"]] == ["Echo Bay"]
    deny(films)
    like = {"event_id": "l", "state_version": 0, "action": "like", "item_key": ECHO, "search_id": found["search_id"]}
    assert helpers.error_code(api.http.post("/api/v2/feedback", json=like)) == (404, "ITEM_UNAVAILABLE")
    # Nor after it has become another film meanwhile.
    films_now = echo(title="另一部", minutes=88)
    allow(films)
    films.publish(films_now)
    assert helpers.error_code(api.http.post("/api/v2/feedback", json=like)) == (404, "ITEM_UNAVAILABLE")


# --- Not knowing -----------------------------------------------------------------------------------------------------

def test_a_register_that_cannot_be_read_allows_nothing(films, api, helpers):
    before = saved(api)
    body = {"request_id": "again", "state_version": before["state_version"], "domain": "movie", "message": "第二部多长", "snapshot_id": before["snapshot_id"]}
    first = api.http.post("/api/v2/chat", json=body)
    rows = count(films)
    films.sql("ALTER TABLE source_permissions RENAME TO elsewhere")
    try:
        for answer in (api.http.get("/api/v2/session"), api.http.post("/api/v2/chat", json=body), api.chat("第二部讲什么"),
                       api.recommend(MOVIES), api.feedback("like", ORBIT), api.undo("save-wikidata"),
                       api.http.post("/api/v2/search", json={"query": "orbit", "domain": "movie", "locale": "en", "limit": 5}),
                       api.http.post("/api/v2/explanations", json={"snapshot_id": before["snapshot_id"], "item_key": ORBIT}),
                       api.http.post("/api/v2/presentations/lookup", json={"item_keys": [ORBIT]})):
            assert helpers.error_code(answer) == (503, "SERVICE_UNAVAILABLE"), answer.text
            assert "Orbit" not in answer.text and "permission" not in answer.text
        assert count(films) == rows
    finally:
        films.sql("ALTER TABLE elsewhere RENAME TO source_permissions")
    assert session(api) == before and api.http.post("/api/v2/chat", json=body).json() == first.json()
