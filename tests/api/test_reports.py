"""What the default mode says about a list, over HTTP. No model has any part in it."""
import json
import logging

import pytest

from app.config import Settings
from app.errors import StorageUnavailable
from app.main import create_app
from tests.agent import world

MOVIES = {"domain": "movie", "themes": []}


@pytest.fixture
def talk(store, helpers):
    settings = Settings()
    assert settings.intent_mode == "rules"
    return helpers.Api(create_app(settings, engine=world.recommend, library=world.library(), clock=world.clock, store=store))


def on_the_list(body):
    return {item["title"]: item for item in body["items"]}


def test_a_list_comes_with_a_place_to_start(talk):
    body = talk.chat("推荐科幻或犯罪电影").json()
    first, crime = body["items"][0], next(item for item in body["items"] if "犯罪" in item["evidence"])
    assert "犯罪" not in first["evidence"]
    for part in (f"《{first['title']}》", "你要的科幻", f"{first['minutes']} 分钟", f"更想看犯罪的话，列表里还有《{crime['title']}》，{crime['minutes']} 分钟"):
        assert part in body["reply"], body["reply"]
    assert "找到" not in body["reply"]


def test_every_title_and_number_is_on_the_list(talk):
    import re
    for message in ("来点电影", "推荐科幻或犯罪电影", "两小时以内", "不要恐怖片", "换成动漫频道", "13 集以内", "想看悬疑动漫", "换成电影频道"):
        body = talk.chat(message).json()
        shown, limits = on_the_list(body), {v for k, v in body["filters"].items() if k.startswith("max_")}
        named = re.findall("《([^》]+)》", body["reply"])
        assert named and {*named} <= {*shown}, body["reply"]
        numbers = {int(n) for n in re.findall(r"\d+", re.sub("《[^》]+》", "", body["reply"]))}
        assert numbers <= {shown[title].get("minutes") or shown[title].get("episodes") for title in named} | limits, body["reply"]


def test_a_copy_of_a_request_gets_the_same_words(talk):
    state = {"state_version": 0, "snapshot_id": None}
    sent = {"request_id": "q1", "domain": "movie", "message": "推荐科幻或犯罪电影", **state}
    first = talk.http.post("/api/v2/chat", json=sent)
    assert [talk.http.post("/api/v2/chat", json=sent).json() for _ in range(3)] == [first.json()] * 3
    assert first.json()["state_version"] == 1


def test_the_default_mode_does_not_ask_for_english_that_it_cannot_read(talk):
    talk.recommend(MOVIES)
    for message in ("sci-fi films under 120 minutes", "I've seen the second one", "undo"):
        body = talk.chat(message).json()
        assert body["state_version"] == 1 and "only take instructions in Chinese" in body["reply"] and "use the filters" in body["reply"]
    # And what it does suggest works.
    assert "minutes" in talk.chat("how long is the second one?").json()["reply"]


def shelf(*records):
    """An engine of its own with only these films, each with a genre and a length."""
    from backend.domains import recommend_from
    from backend.domains.media import Media, Provenance
    items = [Media(item_key=f"movie:demo:{n}", title=title, genres=(genre,), minutes=minutes, provenance=Provenance("synthetic"))
             for n, (title, genre, minutes) in enumerate(records, 1)]
    return lambda *, filters, limit, excluded: recommend_from(catalog=lambda: items, filters=filters, limit=limit, excluded=excluded)


@pytest.fixture
def open_(store, helpers):
    return lambda engine: helpers.Api(create_app(Settings(), engine=engine, store=store))


def test_conditions_that_are_too_strict(open_):
    api = open_(shelf(("甲", "科幻", 88), ("乙", "科幻", 130), ("丙", "喜剧", 50)))
    body = api.chat("推荐60分钟以内的科幻电影").json()
    assert body["items"] == [] and body["filters"] == {"domain": "movie", "themes": ["科幻"], "max_minutes": 60}
    # The smallest step, and not whichever comes first.
    assert body["reply"] == "没有符合条件的电影。说“88 分钟以内”，就有《甲》；说“不限主题”，就有《丙》。想放宽哪一条？"
    # What it says is what happens.
    assert [item["title"] for item in api.chat("88 分钟以内").json()["items"]] == ["甲"]


def test_a_channel_without_any_works(open_):
    api = open_(shelf(("甲", "科幻", 88)))
    body = api.chat("推荐心理博弈动漫").json()
    assert body["items"] == [] and "动漫频道现在没有可以展示的作品" in body["reply"] and "放宽" not in body["reply"]


def test_works_that_were_all_seen(open_):
    api = open_(shelf(("甲", "科幻", 88), ("乙", "科幻", 90)))
    api.chat("推荐科幻电影")
    api.chat("第一部看过了")
    last = api.chat("第一部看过了").json()
    assert last["items"] == [] and "符合条件的电影，你都看过、跳过或标过喜欢了" in last["reply"] and "频道现在没有" not in last["reply"]
    assert api.chat("撤销").json()["items"]


def test_the_others_were_all_seen(open_):
    api = open_(shelf(("甲", "喜剧", 88)))
    api.chat("来点电影")
    api.chat("第一部看过了")
    body = api.chat("推荐科幻电影").json()
    assert body["items"] == [] and body["reply"].endswith("其他的你都看过、跳过或标过喜欢了。说“撤销”可以拿回最近的一部。")
    assert [item["title"] for item in api.chat("撤销").json()["items"]] == []  # Still only science fiction.
    assert "说“不限主题”，就有《甲》" in api.chat("推荐科幻电影").json()["reply"]


def test_a_catalogue_that_cannot_be_read_is_not_an_empty_one(open_, caplog):
    working, state = shelf(("甲", "科幻", 88)), {"down": False}

    def engine(**asked):
        if state["down"]:
            raise StorageUnavailable()
        return working(**asked)
    api = open_(engine)
    before = api.chat("推荐科幻电影").json()
    state["down"] = True
    failed = api.chat("换成喜剧")
    assert failed.status_code == 503 and failed.json()["error"] == {
        "code": "SERVICE_UNAVAILABLE", "message": "片库暂时读不出来，列表和条件都没有改动，请稍后重试"}
    after = api.session().json()
    assert after == {key: value for key, value in before.items() if key != "reply"}


def test_an_engine_that_breaks_is_not_blamed_on_the_catalogue(open_):
    def engine(**asked):
        raise RuntimeError("broken")
    failed = open_(engine).chat("推荐科幻电影")
    assert failed.status_code == 503 and failed.json()["error"]["message"] == "服务暂时不可用，请稍后重试"


def test_no_reason_is_given_if_the_reasons_cannot_be_tried(open_):
    working, calls = shelf(("甲", "科幻", 88)), []

    def engine(**asked):
        calls.append(asked)
        if len(calls) > 2:  # The list itself and the look at the other channel still worked.
            raise StorageUnavailable()
        return working(**asked)
    body = open_(engine).chat("推荐60分钟以内的科幻电影").json()
    assert len(calls) == 3 and body["reply"] == "没有符合条件的电影。要放宽片长上限（最多 60 分钟，可以说“不限片长”），还是主题（科幻，可以说“不限主题”）？"


def test_trying_does_not_get_into_the_measurements_of_the_list(open_, caplog):
    api = open_(shelf(("甲", "科幻", 88)))
    with caplog.at_level(logging.INFO, "prism.metrics"):
        api.chat("推荐60分钟以内的科幻电影")
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
    [line] = [line for line in lines if line["event"] == "recommendation"]
    assert line["returned"] == 0 and line["empty"] is True and line["domain"] == "movie" and line["why_empty_ms"] >= 0
    assert [line["tool"] for line in lines if line["event"] == "tool_call"] == ["recommend", "why_empty"]
    assert not any(word in r.getMessage() for r in caplog.records if r.name == "prism.metrics" for word in ("甲", "科幻", "minutes", "themes"))
