"""Looking for a film by name, and liking what was found. All names are invented."""
import json
import logging
import threading
from datetime import timedelta

import pytest
from sqlalchemy import event

from app.catalog.approval import approve, withdraw
from app.catalog.permissions import decide
from app.catalog.search import TitleSearch
from app.catalog.titles import import_titles, remove_titles
from tests.integration.postgres.test_pg_display import MOVIES, SNAPSHOT, film
from tests.integration.postgres.test_pg_personalization import Clock

NAMES = {
    1: ("回声", "Echo"), 2: ("回声", "Echo"),  # Two films with one name.
    3: ("回声之城", "City of Echoes"), 4: ("无尽回声", "Echoes Forever"), 5: ("潮汐轨道", None), 6: (None, "Quiet Harbor"),
    7: (None, None), 8: ("黑色咖啡馆", "Café Noir"), 9: ("片名待补", "Lost Signal"), 10: ("最后的讯号", "回声 2"),
}
FACTS = {1: {"release_year": 1987, "genres": ["科幻"]}, 2: {"release_year": 2014, "genres": ["喜剧"]},
         3: {"genres": ["科幻"], "minutes": None}, 4: {"genres": ["喜剧"], "release_year": 2001}}
ANIME = {"schema_version": 1, "item_key": "anime:wikidata:Q1", "title": "回声动画", "episodes": 12, "release_year": 2020,
         "provenance": {"snapshot": SNAPSHOT}}


def key(number):
    return f"movie:wikidata:Q{number}"


def names(changed=()):
    items = [{"item_key": key(n), "title_zh_cn": zh, "title_en": en} for n, (zh, en) in (NAMES | dict(changed)).items()]
    return json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": SNAPSHOT, "items": items}).encode()


@pytest.fixture
def films(shop):
    shop.publish(*(film(n, title=f"目录名{n}", **FACTS.get(n, {})) for n in NAMES), ANIME)
    import_titles(shop.engine, names())
    return shop


@pytest.fixture(params=["postgres", "memory"])
def visit(films, browser, request):
    """Several browsers, all in one application."""
    clock = Clock()
    app = films.boot(storage=request.param, settings={"personalization": "structured"}, clock=clock)

    def open_(earlier=None):
        return browser(app, earlier)
    open_.clock, open_.storage = clock, request.param
    return open_


def ask(api, query="回声", locale="zh-CN", **changes):
    return api.http.post("/api/v2/search", json={"query": query, "domain": "movie", "locale": locale, "limit": 10} | changes)


def found(response):
    assert response.status_code == 200, response.text
    return [int(item["item_key"].rpartition("Q")[2]) for item in response.json()["items"]]


def like(api, search_id, number, **changes):
    return api.post("feedback", {"event_id": f"like-{number}", "state_version": api.state["state_version"], "action": "like",
                                 "item_key": key(number), "search_id": search_id} | changes)


def state(api):
    return api.http.get("/api/v2/session?include=feedback").json()


# Searching

def test_whole_names_come_first_and_the_year_tells_two_films_apart(visit):
    response = ask(visit())
    assert found(response) == [1, 2, 10, 3, 4]  # Whole, whole, beginning, beginning, middle.
    body = response.json()
    assert body["items"][:2] == [
        {"item_key": key(1), "title": "回声", "release_year": 1987, "minutes": 90},
        {"item_key": key(2), "title": "回声", "release_year": 2014, "minutes": 90}]
    assert body["items"][3]["minutes"] is None
    assert (body["expires_in"], body["next_cursor"]) == (900, None)
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("query, locale, expected", [
    ("echo", "en", [1, 2, 4, 3]), ("ECHO", "zh-CN", [1, 2, 4, 3]),  # Either name finds a film in either language.
    ("回声之城", "en", [3]), ("潮汐", "zh-CN", [5]), ("潮汐", "en", []),  # It has no English name to be shown under.
    ("cafe noir", "en", [8]), ("ＣＡＦÉ-ＮＯＩＲ", "zh-CN", [8]), ("  quiet   harbor ", "zh-CN", [6]),
    ("待补", "zh-CN", []), ("lost signal", "zh-CN", [9]), ("目录名", "zh-CN", []), ("Q7", "en", []),
    ("%", "zh-CN", []), ("_", "zh-CN", []), ("' OR 1=1 --", "zh-CN", []), ("……", "zh-CN", []),
    ("最后的讯号", "en", []),  # What is in the English field is Chinese.
])
def test_what_is_found(visit, query, locale, expected):
    assert found(ask(visit(), query, locale)) == expected


def test_it_is_shown_as_a_list_in_that_language_would_show_it(visit):
    assert [i["title"] for i in ask(visit(), "回声之城", "en").json()["items"]] == ["City of Echoes"]
    assert [i["title"] for i in ask(visit(), "quiet", "zh-CN").json()["items"]] == ["Quiet Harbor"]


def test_anime_is_found_by_the_only_title_it_has(visit):
    assert ask(visit(), "回声", domain="anime").json()["items"] == [
        {"item_key": ANIME["item_key"], "title": "回声动画", "release_year": 2020, "episodes": 12}]


def test_pages_have_everything_once(visit, helpers):
    api, pages, cursor = visit(), [], None
    while cursor or not pages:
        body = ask(api, limit=2, **({"cursor": cursor} if cursor else {})).json()
        pages.append([int(i["item_key"].rpartition("Q")[2]) for i in body["items"]])
        cursor = body["next_cursor"]
        first = cursor if len(pages) == 1 else first
    assert pages == [[1, 2], [10, 3], [4]]
    for changes in ({"query": "echo"}, {"locale": "en"}, {"domain": "anime"}, {"cursor": first[:-4]}, {"cursor": "bnVsbA"},
                    {"cursor": "MQ"}, {"cursor": "!"}, {"cursor": "a"}):
        assert helpers.error_code(ask(api, **{"cursor": first} | changes)) == (422, "INVALID_REQUEST"), changes


@pytest.mark.parametrize("change", [{"query": ""}, {"query": "  "}, {"query": "x" * 101}, {"query": 1}, {"query": "a\0"},
                                    {"domain": "tv"}, {"locale": "fr"}, {"locale": None}, {"limit": 0}, {"limit": 21},
                                    {"limit": "5"}, {"user_id": "1"}, {"cursor": ""}])
def test_wrong_requests(visit, helpers, change):
    assert helpers.error_code(ask(visit(), **change)) == (422, "INVALID_REQUEST")


def test_searching_changes_nothing_about_the_session(films, visit):
    api = visit()
    api.recommend({"domain": "movie", "themes": ["喜剧"], "max_minutes": 120}, locale="zh-CN")
    api.feedback("save", key(4))
    before = state(api)
    for query in ("回声", "nothing like it", "echo"):
        ask(api, query)
    assert state(api) == before
    # Whoever finds nothing has nothing to refer to, and gets no session for it.
    other = visit()
    nothing = ask(other, "nothing like it")
    assert nothing.json() == {"search_id": None, "expires_in": None, "items": [], "next_cursor": None}
    assert "set-cookie" not in nothing.headers
    assert "set-cookie" in ask(other).headers and state(other)["state_version"] == 0


def test_the_first_one_is_that_of_the_list_and_not_of_the_search(visit):
    api = visit()
    ask(api)
    asked = api.chat("喜欢第一部", domain="movie").json()
    assert asked["state_version"] == 0 and "event_id" not in asked  # There is no list yet.
    listed = api.recommend({"domain": "movie", "themes": ["喜剧"]}, locale="zh-CN").json()["items"]
    found_first = ask(api, "潮汐").json()["items"][0]["item_key"]
    api.chat("收藏第一个")
    assert state(api)["feedback"]["saved_item_keys"] == [listed[0]["item_key"]] != [found_first]


def test_only_what_can_be_shown_now_is_found(films, visit):
    api = visit()
    withdraw(films.engine, basis="b", items=[key(1)])
    assert found(ask(api)) == [2, 10, 3, 4]
    decide(films.engine, "wikidata", ["display"], allowed=False, basis="b", decided_by="r")
    assert found(ask(api)) == []
    decide(films.engine, "wikidata", ["display"], allowed=True, basis="b", decided_by="r")
    remove_titles(films.engine, "wikidata")
    assert found(ask(api)) == []


def test_if_the_names_cannot_be_read_that_is_no_empty_result(films, visit, helpers, monkeypatch):
    from app.errors import StorageUnavailable
    api = visit()

    def broken(*_):
        raise StorageUnavailable()
    monkeypatch.setattr("app.catalog.display.NameBook._read", broken)
    assert helpers.error_code(ask(api)) == (503, "SERVICE_UNAVAILABLE")
    assert helpers.error_code(api.recommend(MOVIES, locale="en")) == (503, "SERVICE_UNAVAILABLE")
    assert state(api)["state_version"] == 0
    assert api.recommend(MOVIES).status_code == 200  # Whoever names no language does not need them.


# Liking

def test_a_like_counts_once_and_can_be_undone(films, visit, helpers):
    api = visit()
    listed = api.recommend({"domain": "movie", "themes": [], "max_minutes": 95}, limit=5, locale="zh-CN").json()
    search_id = ask(api).json()["search_id"]
    liked = like(api, search_id, 1)
    assert liked.status_code == 200, liked.text
    now = state(api)
    assert (now["state_version"], now["filters"], now["display"]) == (2, listed["filters"], listed["display"])
    assert now["feedback"]["liked_item_keys"] == [key(1)]
    assert now["feedback"]["active_events"] == [
        {"event_id": "like-1", "action": "like", "item_key": key(1), "title": "回声", "state_version": 2}]
    # The same request again gets the same answer, and any other under this name is refused.
    assert like(api, search_id, 1, state_version=1).json() == liked.json() and state(api) == now
    assert helpers.error_code(like(api, search_id, 2, event_id="like-1", state_version=1)) == (409, "IDEMPOTENCY_CONFLICT")
    assert api.undo("like-1").status_code == 200
    after = state(api)
    assert after["feedback"] == {"saved_item_keys": [], "liked_item_keys": [], "active_events": []}
    assert after["items"] == listed["items"]


def test_two_people_get_different_lists_for_different_likes(visit):
    """Of what is left for both, each one's own genre comes first."""
    firsts = []
    for number, genre in ((1, {3}), (2, {4})):
        api = visit()
        body = like(api, ask(api).json()["search_id"], number)
        assert body.status_code == 200
        common = [i for i in found(body) if i in (3, 4)]
        firsts.append(common[0])
        assert {common[0]} == genre
    assert firsts == [3, 4]


def test_without_any_list_it_starts_one_in_the_language_of_the_search(visit):
    api = visit()
    body = like(api, ask(api, "echo", "en").json()["search_id"], 1).json()
    assert (body["state_version"], body["filters"], body["display"]["locale"]) == (1, MOVIES, "en")
    assert {i["title"] for i in body["items"]} == {"Echo", "City of Echoes", "Echoes Forever", "Quiet Harbor", "Café Noir",
                                                   "Lost Signal"}


def refused(api, response, code, helpers, before):
    assert helpers.error_code(response) == code
    assert state(api) == before


def test_what_was_not_found_in_this_session_cannot_be_liked(visit, helpers):
    api, other = visit(), visit()
    api.recommend(MOVIES, locale="zh-CN")
    mine, theirs, before = ask(api).json()["search_id"], ask(other).json()["search_id"], state(api)
    for search_id in ("q-invented", theirs, api.state["snapshot_id"]):
        refused(api, like(api, search_id, 1), (404, "SEARCH_NOT_FOUND"), helpers, before)
    for number in (5, 7, 99):  # In the catalogue or not: none of them was found.
        refused(api, like(api, mine, number), (422, "INVALID_REQUEST"), helpers, before)
    refused(api, like(api, mine, 1, state_version=0), (409, "STALE_STATE"), helpers, before)
    assert helpers.error_code(like(visit(), mine, 1)) == (404, "SEARCH_NOT_FOUND")  # Without a cookie.


@pytest.mark.parametrize("change", [
    {"snapshot_id": "s"}, {"action": "save"}, {"action": "watched"}, {"action": "skip"}, {"action": "undo"},
    {"search_id": None}, {"search_id": ""}, {"title": "回声"}, {"action": "undo", "target_event_id": "like-1"}])
def test_only_a_like_and_only_from_one_place(visit, helpers, change):
    api = visit()
    search_id, before = ask(api).json()["search_id"], state(api)
    refused(api, like(api, **{"search_id": search_id, "number": 1} | change), (422, "INVALID_REQUEST"), helpers, before)


def test_a_search_is_over_after_a_quarter_of_an_hour(visit, helpers):
    api = visit()
    search_id, before = ask(api).json()["search_id"], state(api)
    visit.clock.now += timedelta(minutes=14, seconds=59)
    assert like(api, search_id, 1).status_code == 200
    now = state(api)
    visit.clock.now += timedelta(seconds=1)
    refused(api, like(api, search_id, 2), (404, "SEARCH_NOT_FOUND"), helpers, now)
    # What did succeed is still answered as before, however late somebody asks again.
    assert like(api, search_id, 1, state_version=0).status_code == 200 and state(api) == now != before


GONE = {
    "withdrawn": lambda shop: withdraw(shop.engine, basis="b", items=[key(1)]),
    "denied": lambda shop: decide(shop.engine, "wikidata", ["display"], allowed=False, basis="b", decided_by="r"),
    "removed": lambda shop: remove_titles(shop.engine, "wikidata"),
    "renamed": lambda shop: import_titles(shop.engine, names({1: (None, None)})),
}


@pytest.mark.parametrize("gone", GONE)
def test_what_is_gone_meanwhile_cannot_be_liked(films, visit, helpers, gone):
    api = visit()
    search_id, before = ask(api).json()["search_id"], state(api)
    GONE[gone](films)
    refused(api, like(api, search_id, 1), (404, "ITEM_UNAVAILABLE"), helpers, before)


@pytest.mark.parametrize("gone", GONE)
def test_nor_what_is_gone_while_the_list_is_made(films, visit, helpers, monkeypatch, gone):
    api = visit()
    search_id, before, real, calls = ask(api).json()["search_id"], state(api), TitleSearch.confirm, []

    def confirm(self, *args, **options):
        calls.append(args)
        real(self, *args, **options)
        if len(calls) == 1:
            GONE[gone](films)
    monkeypatch.setattr(TitleSearch, "confirm", confirm)
    refused(api, like(api, search_id, 1), (404, "ITEM_UNAVAILABLE"), helpers, before)
    # If a permission has ended, the request starts over, and with sessions in memory only that finds it out.
    assert len(calls) == 2 + (gone == "denied" and visit.storage == "memory")


@pytest.mark.parametrize("gone", GONE)
def test_a_withdrawal_waits_for_a_like_that_is_being_written(films, gone):
    search, done = TitleSearch(films.engine, films.catalog()), threading.Event()
    with films.engine.begin() as db:
        search.confirm(key(1), "zh-CN", db)
        thread = threading.Thread(target=lambda: (GONE[gone](films), done.set()))
        thread.start()
        assert not done.wait(0.3)
    thread.join(10)
    assert done.is_set()


def test_the_same_like_sent_many_times_at_once_counts_once(visit):
    api = visit()
    api.recommend(MOVIES, locale="zh-CN")
    search_id, answers = ask(api).json()["search_id"], []
    browsers = [visit(api) for _ in range(6)]
    threads = [threading.Thread(target=lambda b=b: answers.append(like(b, search_id, 1))) for b in browsers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert [a.status_code for a in answers] == [200] * 6 and len({a.text for a in answers}) == 1
    assert (state(api)["state_version"], len(state(api)["feedback"]["active_events"])) == (2, 1)


def test_it_survives_a_restart(films, browser):
    api = browser(films.boot(settings={"personalization": "structured"}))
    search_id = ask(api).json()["search_id"]
    again = browser(films.boot(settings={"personalization": "structured"}), api)
    liked = like(again, search_id, 1)
    assert liked.status_code == 200
    third = browser(films.boot(settings={"personalization": "structured"}), again)
    assert state(third)["feedback"]["liked_item_keys"] == [key(1)] and state(third)["items"] == liked.json()["items"]
    assert third.undo("like-1").status_code == 200
    assert films.sql("SELECT event_id, search_id IS NOT NULL, snapshot_id FROM interaction_events ORDER BY state_version") == [
        ("like-1", True, None), (films.sql("SELECT max(event_id) FROM interaction_events WHERE action = 'undo'")[0][0], False, None)]


# What is kept

def test_old_searches_are_forgotten_unless_a_like_refers_to_them(films, browser):
    clock = Clock()
    api = browser(films.boot(clock=clock))
    kept = ask(api).json()["search_id"]
    assert like(api, kept, 1).status_code == 200
    for _ in range(3):
        ask(api, "echo")
    clock.now += timedelta(minutes=74)
    ask(api, "city")
    assert films.sql("SELECT count(*) FROM searches") == [(5,)]  # Too old to use, but not yet to be thrown away.
    clock.now += timedelta(minutes=2)
    latest = ask(api, "quiet").json()["search_id"]
    left = films.sql("SELECT search_id FROM searches ORDER BY expires_at")
    assert len(left) == 3 and left[0] == (kept,) and left[-1] == (latest,)
    assert films.sql("SELECT count(DISTINCT search_id) FROM search_hits") == [(3,)]


def test_neither_the_log_nor_the_database_knows_what_was_searched(films, visit, caplog):
    caplog.set_level(logging.DEBUG)
    api = visit()
    body = ask(api, "city of").json()
    like(api, body["search_id"], 3)
    ask(api, "city of", locale="fr")
    ask(api, "city of", cursor="MQ")
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
    searches = [line for line in lines if line["event"] == "search"]
    assert [{k: v for k, v in line.items() if k not in ("time", "total_ms", "queued_ms")} for line in searches] == [
        {"event": "search", "outcome": "OK", "domain": "movie", "locale": "zh-CN", "returned": 1, "more": False},
        {"event": "search", "outcome": "INVALID_REQUEST"}]
    assert searches[0]["total_ms"] > 0
    written = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("prism"))
    for secret in ("city", "City", "回声", "Q3", body["search_id"], api.http.cookies["prism_session"]):
        assert secret not in written
    for (table,) in films.sql("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"):
        assert films.sql(f"SELECT count(*) FROM {table} t WHERE t::text LIKE '%city of%'") == [(0,)], table


def test_a_search_is_a_few_short_reads(films, browser):
    app = films.boot()
    api, statements = browser(app), []
    ask(api)
    event.listen(app.state.database, "before_cursor_execute", lambda c, cur, statement, *_: statements.append(statement))
    ask(api, "echo")
    assert len(statements) <= 9, statements
    assert not any("media_items" in s or "record" in s.split("FROM")[0] for s in statements if s.startswith("SELECT")), statements


def test_approving_it_again_makes_it_findable(films, visit):
    api = visit()
    withdraw(films.engine, basis="b", items=[key(5)])
    assert found(ask(api, "潮汐")) == []
    approve(films.engine, basis="b", items=[key(5)])
    assert found(ask(api, "潮汐")) == [5]


# Narrowing down, and finding by name in the conversation. The page of the 4.1 trial uses both.

def test_what_the_name_has_found_can_be_narrowed_down(visit):
    api = visit()
    before = state(api)
    first = ask(api, limit=1, refine={})
    everything = {"themes": ["剧情", "喜剧", "科幻"], "years": [2014, 2001, 1987], "total": 5}
    assert first.json()["facets"] == everything and found(first) == [1]
    assert found(ask(api, limit=1, refine={"theme": "喜剧", "year": 2014})) == [2]  # Before paging, not after.
    # Number 3 is science fiction, too, but nobody knows how long it is.
    assert found(ask(api, refine={"theme": "科幻", "max_length": 90})) == [1]
    narrowed = ask(api, refine={"theme": "喜剧"}).json()
    assert narrowed["facets"] == everything | {"total": 2}  # The other choices stay.
    nothing = ask(api, refine={"year": 1900}).json()
    assert (nothing["items"], nothing["search_id"], nothing["facets"]["total"]) == ([], None, 0)
    assert state(api) == before


def test_without_it_nothing_is_different(visit):
    assert "facets" not in ask(visit()).json()


def test_a_cursor_fits_only_the_same_narrowing(visit):
    api, pages, cursor = visit(), [], None
    while True:
        page = ask(api, limit=1, refine={"theme": "喜剧"}, **({"cursor": cursor} if cursor else {}))
        pages += found(page)
        first, cursor = cursor or page.json()["next_cursor"], page.json()["next_cursor"]
        if not cursor:
            break
    assert sorted(pages) == [2, 4]
    for other in ({"year": 2014}, {}, None):
        assert ask(api, limit=1, cursor=first, **({} if other is None else {"refine": other})).status_code == 422


@pytest.mark.parametrize("refine", [{"max_length": 0}, {"year": "2014"}, {"theme": ""}, {"title": "回声"}, [], "喜剧"])
def test_a_strange_narrowing_is_refused(visit, refine):
    assert ask(visit(), refine=refine).status_code == 422


def test_asking_for_a_name_in_the_conversation_ignores_the_conditions_and_keeps_the_list(visit):
    api = visit()
    api.recommend({"domain": "movie", "themes": ["喜剧"]}, locale="zh-CN")
    before = state(api)
    answer = api.chat("帮我找找回声的电影", request_id="lookup").json()
    assert answer["catalog_search"] == {"query": "回声", "domain": "movie"}
    assert api.chat("帮我找找回声的电影", request_id="lookup").json() == answer
    assert state(api) == before
    assert found(ask(api, **{"query": answer["catalog_search"]["query"]})) == [1, 2, 10, 3, 4]
    assert "catalog_search" not in api.chat("帮我找找科幻电影").json()


@pytest.mark.parametrize("limited", [False, True])
def test_loosening_a_limit_asks_first(visit, limited):
    api = visit()
    filters = {"domain": "movie", "themes": ["喜剧"]} | ({"max_minutes": 200} if limited else {})
    before = api.recommend(filters, locale="zh-CN").json()
    answer = api.chat("放宽片长限制").json()
    assert answer["state_version"] == before["state_version"] and answer["filters"] == before["filters"]
    assert ("200" if limited else "喜剧") in answer["reply"]
    assert api.chat("好").json()["filters"] == {"domain": "movie", "themes": ["喜剧"] if limited else []}
