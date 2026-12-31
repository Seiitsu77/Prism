"""Lists in a chosen language: who is on them, what they are called, and that every way of getting one agrees.

A film has a Chinese name only (A), both (B), neither (C) or an English one only (D). All are invented.
"""
import json
import threading

import pytest
from sqlalchemy import event

from app.catalog.approval import withdraw
from app.catalog.permissions import decide
from app.catalog.titles import import_titles, remove_titles

SNAPSHOT = "synthetic-display-1"
FILMS = {"A": ("潮汐轨道", None), "B": ("最后的讯号", "The Last Signal"), "C": (None, None), "D": (None, "Quiet Harbor")}
NUMBERS = {name: 900001 + place for place, name in enumerate(FILMS)}
MOVIES = {"domain": "movie", "themes": []}


def key(name):
    return f"movie:wikidata:Q{NUMBERS.get(name, name)}"


def film(name, **changes):
    return {"schema_version": 1, "item_key": key(name), "title": f"旧名{name}", "minutes": 90, "genres": ["剧情"],
            "provenance": {"snapshot": SNAPSHOT}, **changes}


def bundle(films):
    items = [{"item_key": key(name), "title_zh_cn": zh, "title_en": en} for name, (zh, en) in films.items()]
    return json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": SNAPSHOT, "items": items}).encode()


def shown(response):
    """The list as letters, and as people see it."""
    assert response.status_code == 200, response.text
    letters = {key(name): name for name in FILMS}
    items = response.json()["items"]
    return "".join(sorted(letters.get(i["item_key"], "?") for i in items)), {i["title"] for i in items}


@pytest.fixture
def films(shop):
    shop.publish(*map(film, FILMS))
    import_titles(shop.engine, bundle(FILMS))
    return shop


@pytest.fixture(params=["off", "structured", "structured_mmr", "labels_cold_start"])
def app(films, request):
    return films.boot(settings={"personalization": request.param})


@pytest.fixture(params=["postgres", "memory"])
def api(films, browser, request):
    return browser(films.boot(storage=request.param, settings={"personalization": "structured"}))


ENGLISH, CHINESE = ("BD", {"The Last Signal", "Quiet Harbor"}), ("ABD", {"潮汐轨道", "最后的讯号", "Quiet Harbor"})


@pytest.mark.parametrize("locale, expected", [("en", ENGLISH), ("zh-CN", CHINESE)])
def test_only_films_with_a_name_in_that_language_are_listed(app, browser, locale, expected):
    response = browser(app).recommend(MOVIES, locale=locale)
    assert shown(response) == expected
    assert response.json()["display"] == {"locale": locale, "policy": "movie-title-1"}


def test_the_second_one_is_the_second_one_that_can_be_seen(films, browser):
    """There is no C between B and D, neither for the user nor for the conversation."""
    api = browser(films.boot())  # In the order of the item keys.
    assert [i["item_key"] for i in api.recommend(MOVIES, locale="en").json()["items"]] == [key("B"), key("D")]
    said = api.chat("第二部看过了")
    assert "看过" in said.json()["reply"] and shown(said) == ("B", {"The Last Signal"})
    marked = api.http.get("/api/v2/session?include=feedback").json()["feedback"]["active_events"]
    assert [(e["item_key"], e["title"], e["action"]) for e in marked] == [(key("D"), "Quiet Harbor", "watched")]


def test_films_without_a_name_make_room_before_the_list_is_cut(shop, browser):
    """Of 60 films the first 40 have no English name. Ten are asked for, and ten come."""
    names = {n: ("片", None) if n <= 40 else (None, f"Film {n}") for n in range(1, 61)}
    shop.publish(*map(film, names))
    import_titles(shop.engine, bundle(names))
    api = browser(shop.boot())
    listed = api.recommend(MOVIES, limit=10, locale="en").json()["items"]
    assert [i["title"] for i in listed] == [f"Film {n}" for n in range(41, 51)]
    # Hiding one lets the next one move up.
    after = api.feedback("watched", listed[0]["item_key"]).json()["items"]
    assert [i["title"] for i in after] == [f"Film {n}" for n in range(42, 52)]


# Changing the language

def session(api):
    return api.http.get("/api/v2/session?include=feedback").json()


def test_another_language_is_a_new_list_with_everything_else_kept(films, api, helpers):
    first = api.recommend({"domain": "movie", "themes": ["剧情"], "max_minutes": 95}, limit=7, locale="zh-CN").json()
    api.feedback("save", key("B"), event_id="kept")
    api.feedback("watched", key("A"))
    before = session(api)
    changed = api.recommend(before["filters"], limit=7, locale="en")
    assert shown(changed) == ENGLISH
    after = session(api)
    assert after["state_version"] == before["state_version"] + 1 and after["snapshot_id"] != before["snapshot_id"]
    assert (after["filters"], after["feedback"]) == (before["filters"], before["feedback"])
    assert [e["title"] for e in after["feedback"]["active_events"]] == ["最后的讯号", "潮汐轨道"]  # As it was shown.
    # Whoever still looks at the earlier page is told so, and its lists are left as they were.
    stale = api.http.post("/api/v2/feedback", json={
        "event_id": "late", "state_version": before["state_version"], "action": "like", "item_key": key("B"),
        "snapshot_id": before["snapshot_id"]})
    assert helpers.error_code(stale) == (409, "STALE_STATE") and session(api) == after
    replayed = api.http.post("/api/v2/recommend", json={
        "request_id": "rec-1", "state_version": 0, "filters": first["filters"], "limit": 7, "locale": "zh-CN"})
    assert replayed.json() == first


def test_the_session_keeps_the_language_until_another_one_is_named(films, api):
    assert "display" not in api.recommend(MOVIES).json()
    api.recommend(MOVIES, locale="en")
    for response in (api.recommend(MOVIES), api.chat("想看剧情片"), api.feedback("like", key("B"), event_id="b"),
                     api.undo("b"), api.chat("90分钟以内"), api.chat("撤销")):
        body = response.json()
        assert body["display"]["locale"] == "en" and "潮汐轨道" not in response.text
    assert shown(api.chat("不限主题", locale="zh-CN")) == CHINESE
    assert api.recommend(MOVIES).json()["display"]["locale"] == "zh-CN"
    assert session(api)["display"] == {"locale": "zh-CN", "policy": "movie-title-1"}


def test_a_question_does_not_change_the_language(films, api):
    before = api.recommend(MOVIES, locale="en").json()
    asked = api.chat("今天有点累", locale="zh-CN").json()
    assert asked["reply"] and {k: asked[k] for k in before} == before


def test_the_first_message_of_a_conversation_can_name_the_language(films, api):
    assert shown(api.chat("想看剧情电影", locale="en")) == ENGLISH


def test_a_session_from_before_is_left_alone_until_the_page_asks(films, api):
    """Its list shows what it always did. The first request with a language replaces it."""
    old = api.recommend(MOVIES).json()
    assert "display" not in old and {i["title"] for i in old["items"]} == {"旧名A", "旧名B", "旧名C", "旧名D"}
    assert session(api)["items"] == old["items"]
    assert "display" not in api.feedback("save", key("C")).json()
    assert shown(api.recommend(MOVIES, locale="zh-CN")) == CHINESE
    assert session(api)["feedback"]["saved_item_keys"] == [key("C")]  # Not on the list, and still saved.
    stored = films.sql("SELECT display_locale FROM recommendation_snapshots ORDER BY state_version")
    assert stored in ([], [(None,), (None,), ("zh-CN",)])


def test_anime_is_the_same_in_every_language(films, api):
    films.publish({"schema_version": 1, "item_key": "anime:wikidata:Q1", "title": "番", "episodes": 12,
                   "provenance": {"snapshot": SNAPSHOT}})
    for locale in ("en", "zh-CN"):
        body = api.recommend({"domain": "anime", "themes": []}, locale=locale).json()
        assert [i["title"] for i in body["items"]] == ["番"] and body["display"]["locale"] == locale


@pytest.mark.parametrize("locale", ["fr", "", "EN", "zh", 1, ["en"]])
def test_other_languages_are_refused(films, api, helpers, locale):
    assert helpers.error_code(api.recommend(MOVIES, locale=locale)) == (422, "INVALID_REQUEST")
    assert helpers.error_code(api.chat("想看剧情电影", locale=locale)) == (422, "INVALID_REQUEST")


# Names that are none, and names that change

@pytest.mark.parametrize("zh, en, chinese, english", [
    ("片名待补", "Title unavailable", None, None), ("—", "N/A", None, None), ("暂无片名", "Echo", "Echo", "Echo"),
    ("片", "TBA", "片", None), ("片", "回声", "片", None), (None, "The 回声", "The 回声", None), ("Q900001", "Q900001", None, None),
    ("Untitled", "Untitled", "Untitled", "Untitled"), ("$", "$", "$", "$"), ("1917", "1917", "1917", "1917"),
    ("Null", "Null Island", "Null Island", "Null Island"), ("Amélie", "Amélie", "Amélie", "Amélie"),
])
def test_what_counts_as_a_name(shop, browser, zh, en, chinese, english):
    shop.publish(film("A"))
    import_titles(shop.engine, bundle({"A": (zh, en)}))
    api = browser(shop.boot())
    for locale, expected in (("zh-CN", chinese), ("en", english)):
        items = api.recommend(MOVIES, locale=locale).json()["items"]
        assert [i["title"] for i in items] == ([expected] if expected else [])


def test_corrected_removed_and_withdrawn_names_count_from_the_next_list(films, api):
    api.recommend(MOVIES, locale="en")
    old = session(api)
    import_titles(films.engine, bundle({**FILMS, "A": ("潮汐轨道", "Tidal Orbit"), "B": ("最后的讯号", None)}))
    assert session(api) == old  # What was shown is not rewritten.
    assert shown(api.recommend(MOVIES)) == ("AD", {"Tidal Orbit", "Quiet Harbor"})
    withdraw(films.engine, basis="b", items=[key("A")])
    assert shown(api.recommend(MOVIES)) == ("D", {"Quiet Harbor"})
    decide(films.engine, "wikidata", ["display"], allowed=False, basis="b", decided_by="r")
    assert shown(api.recommend(MOVIES)) == ("", set())
    decide(films.engine, "wikidata", ["display"], allowed=True, basis="b", decided_by="r")
    remove_titles(films.engine, "wikidata")
    assert shown(api.recommend(MOVIES)) == ("", set())
    assert films.sql("SELECT count(*) FROM catalog_entries WHERE to_revision IS NULL") == [(3,)]  # The films stay.


def test_a_film_nobody_has_looked_up_is_not_listed_and_somebody_is_told(films, browser, caplog):
    from fastapi.testclient import TestClient
    films.publish(film("E1", item_key="movie:wikidata:Q5"))
    app = films.boot()
    with TestClient(app):
        assert "1 of 5 approved films have no names" in caplog.text and "旧名" not in caplog.text
    assert shown(browser(app).recommend(MOVIES, locale="zh-CN")) == CHINESE
    assert len(browser(app).recommend(MOVIES).json()["items"]) == 5


def test_if_the_names_cannot_be_read_nothing_is_written(films, api, helpers, monkeypatch):
    """That is a failure to say so, and not the same as films without names."""
    from app.errors import StorageUnavailable
    before = api.recommend(MOVIES).json()

    def broken(*_):
        raise StorageUnavailable()
    with monkeypatch.context() as patch:
        patch.setattr("app.catalog.display.NameBook._read", broken)
        body = {"state_version": 1, "filters": MOVIES, "limit": 10, "locale": "en", "request_id": "again"}
        failed = api.http.post("/api/v2/recommend", json=body)
        assert helpers.error_code(failed) == (503, "SERVICE_UNAVAILABLE")
        assert {k: session(api)[k] for k in before} == before
    assert shown(api.http.post("/api/v2/recommend", json=body)) == ENGLISH  # The same request, once it works again.


# On record

def test_every_list_can_be_computed_again_after_names_changed(films, browser):
    from app.personalization.replay import replay, summary
    for name in ("off", "structured", "labels_cold_start"):
        api = browser(films.boot(settings={"personalization": name}))
        for locale in ("en", "zh-CN"):
            api.recommend(MOVIES, locale=locale)
        api.feedback("like", key("B"))
    import_titles(films.engine, bundle({**FILMS, "A": ("另一个名字", "Tidal Orbit"), "B": (None, None)}))
    api.recommend(MOVIES)
    assert films.sql("SELECT DISTINCT title_revision FROM recommendation_snapshots ORDER BY 1") == [(1,), (2,)]
    assert summary(replay(films.engine)) == {
        "off": {"same": 3}, "structured": {"same": 3}, "labels_cold_start": {"same": 4}}
    remove_titles(films.engine, "wikidata")
    assert {outcome for counts in summary(replay(films.engine)).values() for outcome in counts} == {"names_removed"}


def test_names_are_read_once_and_each_list_asks_only_whether_they_changed(films, browser):
    app = films.boot()
    api, statements = browser(app), []
    api.recommend(MOVIES, locale="en")
    event.listen(app.state.database, "before_cursor_execute", lambda c, cur, statement, *_: statements.append(statement))
    api.recommend(MOVIES, locale="zh-CN")
    assert not any("FROM localized_titles" in s for s in statements)
    # Once with the candidates, and then twice with the permissions: at the start and when the list is written.
    assert sum("title_revisions" in s for s in statements) == 3
    assert sum("source_permissions" in s for s in statements) == 2
    import_titles(films.engine, bundle({**FILMS, "C": ("新名", None)}))
    statements.clear()
    assert "新名" in api.recommend(MOVIES).text
    assert sum("FROM localized_titles" in s for s in statements) == 1


def test_the_first_list_after_a_start_does_not_have_to_wait_for_the_names(films, browser):
    api, statements = browser(films.boot()), []
    with api.http:
        event.listen(api.http.app.state.database, "before_cursor_execute",
                     lambda c, cur, statement, *_: statements.append(statement))
        assert shown(api.recommend(MOVIES, locale="en")) == ENGLISH
    assert statements and not any("FROM localized_titles" in s for s in statements)


def test_names_that_cannot_be_read_do_not_stop_the_start(films, browser, monkeypatch, caplog):
    with monkeypatch.context() as patch:
        def broken(*_):
            raise ValueError("潮汐轨道")
        patch.setattr("app.catalog.display.NameBook._read", broken)
        api = browser(films.boot())
        api.http.__enter__()
        assert "Could not read the names of films in advance (ValueError)" in caplog.text and "潮汐" not in caplog.text
    try:
        assert shown(api.recommend(MOVIES, locale="en")) == ENGLISH
    finally:
        api.http.__exit__(None, None, None)


def test_a_list_and_its_names_are_from_the_same_moment(films, browser):
    """Names are corrected all the time while lists are made. Each list has one state of them."""
    apps = [films.boot(settings={"personalization": "structured"}) for _ in range(2)]
    pages, done = [], threading.Event()

    def look(app):
        api = browser(app)
        while not done.is_set():
            pages.append(shown(api.recommend(MOVIES, locale="en")))
    threads = [threading.Thread(target=look, args=(app,)) for app in apps for _ in range(2)]
    for thread in threads:
        thread.start()
    for n in range(200):
        if len(pages) > 30:
            break
        import_titles(films.engine, bundle({**FILMS, "B": ("片", f"Left {n}"), "D": (None, f"Right {n}")}))
    done.set()
    for thread in threads:
        thread.join(20)
    assert len(pages) > 30
    for letters, titles in pages:
        assert letters == "BD" and (titles == ENGLISH[1] or len({t.split()[-1] for t in titles}) == 1), titles
