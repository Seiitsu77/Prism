"""Whole conversations in the default mode, over HTTP and on PostgreSQL. No model has any part in them."""
import re

import pytest

from app.config import Settings
from tests.integration.evidence import stand_in
from tests.integration.postgres.replay import CONDITIONS, FILMS, LATEST, application, key, stock

TABLES = ("sessions", "recommendation_snapshots", "snapshot_items", "interaction_events", "impressions", "searches")
MOVIES = {"domain": "movie", "themes": []}
OURS, UNCHECKED = "这只代表我们片库里的情况", "都要联网才能确认"


def test_the_default_mode_is_the_one_without_a_model():
    assert Settings().intent_mode == "rules"


@pytest.fixture(autouse=True)
def winner_is_known(monkeypatch):
    stand_in(monkeypatch)  # The recommendation module of this branch does not name the liked film yet. That of main does.


@pytest.fixture(params=["memory", "postgres"])
def visit(shop, browser, request):
    def open_(**kind):
        return browser(application(stock(shop, **kind), request.param))
    return open_


def state(api):
    return api.http.get("/api/v2/session?include=feedback").json()


def titles(api):
    return [item["title"] for item in api.state["items"]]


def nothing_changes(api, shop, message, **sent):
    """The answer, after checking that it is all that there is. A question is kept for its copies and does nothing else."""
    before, rows = state(api), [shop.sql(f"SELECT * FROM {table} ORDER BY 1, 2") for table in TABLES[1:]]
    body = api.http.post("/api/v2/chat?include=agent", json={
        "request_id": f"ask-{message}-{before['state_version']}", "state_version": before["state_version"], "domain": before["filters"]["domain"],
        "message": message, "snapshot_id": before["snapshot_id"], **sent}).json()
    assert state(api) == before and [shop.sql(f"SELECT * FROM {table} ORDER BY 1, 2") for table in TABLES[1:]] == rows, message
    assert {k: v for k, v in body.items() if k not in ("reply", "agent", "catalog_search")} == {k: v for k, v in before.items() if k != "feedback"}
    return body


@pytest.mark.parametrize("series", [True, False], ids=["hit", "miss"])
def test_the_four_sentences_that_were_reported(visit, shop, series):
    api = visit(series=series)
    first, anime, films = (api.chat(message).json() for message in CONDITIONS)
    assert first["filters"] == films["filters"] == {"domain": "movie", "themes": ["科幻", "犯罪"]}
    assert anime["filters"] == {"domain": "anime", "themes": ["科幻", "犯罪"]} and len(anime["items"]) == 2
    for body in (first, anime, films):
        assert "找到" not in body["reply"] and f"《{body['items'][0]['title']}》" in body["reply"] and "你要的" in body["reply"]
    answer = nothing_changes(api, shop, LATEST)
    if series:
        assert "片库里已经上映的，最新是《复仇者联盟：合成样例乙》（2023）" in answer["reply"] and "合成样例丙》，标的是 2029 年" in answer["reply"] and "还没上映" in answer["reply"]
        assert OURS in answer["reply"] and "全球最新" in answer["reply"] and answer["agent"]["scope"] == ["catalogue", "needs_live_check"]
    else:
        assert "片库里没找到这个系列" in answer["reply"] and UNCHECKED in answer["reply"] and "《" not in answer["reply"]
        assert answer["agent"]["scope"] == ["unknown", "needs_live_check"]
    assert answer["agent"]["tool"] == "answer_question" and "catalog_search" not in answer
    assert nothing_changes(api, shop, LATEST) == answer  # The same question again is the same request.


def test_looking_for_a_film_opens_the_search_with_its_name(visit, shop):
    api = visit()
    api.chat("推荐科幻或犯罪电影")
    answer = nothing_changes(api, shop, "帮我找找回声湾的电影")
    assert answer["catalog_search"] == {"query": "回声湾", "domain": "movie"} and "《回声湾》" in answer["reply"]
    found = api.http.post("/api/v2/search", json={"query": "回声湾", "domain": "movie", "locale": "zh-CN", "limit": 10, "refine": {}}).json()
    assert [item["title"] for item in found["items"]] == ["回声湾"] and found["facets"] == {"themes": ["惊悚"], "years": [2013], "total": 1}
    # A name that nobody has still opens the search, and the answer does not say that the film does not exist.
    missing = nothing_changes(api, shop, "帮我找找青石湾的电影")
    assert missing["catalog_search"] == {"query": "青石湾", "domain": "movie"} and "片库" in missing["reply"]


def test_it_is_the_film_that_was_just_talked_about(visit, shop):
    api = visit()
    api.chat("推荐科幻或犯罪电影")
    nothing_changes(api, shop, "帮我找找回声湾的电影")
    assert "回声湾" not in titles(api)
    assert "94 分钟" in nothing_changes(api, shop, "它多长")["reply"]
    second = next(item for item in state(api)["items"][1:2])
    assert f"{second['minutes']} 分钟" in nothing_changes(api, shop, "那第二部呢")["reply"]
    released = next(year for title, _, year, *_ in FILMS.values() if title == second["title"])
    assert str(released) in nothing_changes(api, shop, "它是哪年的")["reply"]
    # And only what is on the list can get feedback.
    nothing_changes(api, shop, "帮我找找回声湾的电影", request_id="again")
    assert "不在当前列表" in nothing_changes(api, shop, "收藏它")["reply"]


def test_asking_again_after_undoing(visit, shop):
    api = visit()
    api.recommend(MOVIES, locale="zh-CN")
    liked = titles(api)[0]
    api.chat("喜欢第一部")
    why = nothing_changes(api, shop, "为什么推荐第一部")["reply"]
    assert f"《{liked}》" in why
    undone = api.chat("撤销").json()
    assert titles(api)[0] == liked and "撤销" in undone["reply"]
    # What was taken back is no reason any more, and "it" does not mean what was talked about before.
    again = nothing_changes(api, shop, "为什么推荐第一部", request_id="after")["reply"]
    assert again != why and "你喜欢过" not in again
    minutes = state(api)["items"][0]["minutes"]
    assert f"{minutes} 分钟" in nothing_changes(api, shop, "第一部多长")["reply"]
    assert "可以撤销的反馈" in nothing_changes(api, shop, "撤销")["reply"]


def test_undo_does_not_bring_back_an_older_offer(visit, shop):
    """The yes after an undo belongs to nothing that was asked before it."""
    api = visit()
    api.recommend({"domain": "movie", "themes": ["犯罪"], "max_minutes": 100}, locale="zh-CN")
    api.chat("第一部看过了")
    assert "100 分钟" in nothing_changes(api, shop, "放宽片长限制")["reply"]
    api.chat("撤销")
    nothing_changes(api, shop, "好")


def test_a_copy_of_any_of_these_requests_gets_the_same_answer(visit):
    api = visit()
    for number, message in enumerate((*CONDITIONS, LATEST, "帮我找找回声湾的电影", "它多长", "第一部看过了", "撤销")):
        sent = {"request_id": f"r{number}", "state_version": api.state["state_version"], "domain": api.state["filters"]["domain"],
                "message": message, "snapshot_id": api.state["snapshot_id"]}
        first = api.post("chat", sent).json()
        assert api.http.post("/api/v2/chat", json=sent).json() == first, message
        assert re.search(r"\w", first["reply"])
    assert key(6) not in {item["item_key"] for item in api.state["items"]}
