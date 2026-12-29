"""Ruling out a genre of movies in the conversation. Nothing about it is in the contract, so the reply has to say it."""
import pytest

from tests.agent.test_genres import Shelf

WORKS = [
    ("movie:test:1", 0.9, ("恐怖", "喜剧")), ("movie:test:2", 0.8, ("喜剧",)), ("movie:test:3", 0.7, ("恐怖",)),
    ("movie:test:4", 0.6, ("恋爱",)), ("movie:test:5", 0.5, ("喜剧", "恋爱")),
]


class Mixed(Shelf):
    """Also has one anime, a horror one."""

    def __call__(self, *, filters, limit, excluded):
        if filters["domain"] == "movie":
            return super().__call__(filters=filters, limit=limit, excluded=excluded)
        return [{"item_key": "anime:test:1", "title": "动漫", "score": 0.9, "evidence": [], "episodes": 12}][:limit]


@pytest.fixture
def api(make_app, helpers):
    api = helpers.Api(make_app(engine=Mixed(WORKS)))
    assert len(api.chat("换成电影").json()["items"]) == 5
    return api


def numbers(response):
    assert response.status_code == 200, response.text
    return [int(item["item_key"].rpartition(":")[2]) for item in response.json()["items"]]


def test_it_holds_until_it_is_taken_back(api):
    found = api.chat("不要恐怖片")
    assert numbers(found) == [2, 4, 5] and found.json()["reply"].startswith("恐怖已经避开了。")
    found = api.chat("想看搞笑的")
    assert numbers(found) == [2, 5] and found.json()["reply"].startswith("恐怖已经避开了。")
    assert numbers(api.chat("也不要爱情片")) == [2]
    assert numbers(api.chat("爱情片也行")) == [2, 5]
    assert numbers(api.chat("不限主题")) == [2, 4, 5]
    found = api.chat("取消排除")
    assert numbers(found) == [1, 2, 3, 4, 5] and "避开" not in found.json()["reply"]


def test_the_contract_does_not_change(api):
    before = api.state
    after = api.chat("不要恐怖片").json()
    assert after.keys() == before.keys()
    assert after["filters"] == {"domain": "movie", "themes": []} == before["filters"]
    assert "avoided" not in api.session().text and "恐怖" not in api.session().text
    refused = api.recommend({"domain": "movie", "themes": [], "avoided": ["恐怖"]})
    assert refused.status_code == 422


def test_buttons_keep_it_too(api):
    api.chat("不要恐怖片")
    assert numbers(api.recommend({"domain": "movie", "themes": ["喜剧"]})) == [2, 5]
    watched = api.feedback("watched", "movie:test:2")
    assert numbers(watched) == [5]
    assert numbers(api.undo(watched.json()["event_id"])) == [2, 5]
    # Choosing the genre itself is asking for it.
    assert numbers(api.recommend({"domain": "movie", "themes": ["恐怖"]})) == [1, 3]
    assert numbers(api.recommend({"domain": "movie", "themes": []})) == [1, 2, 3, 4, 5]


def test_anime_never_loses_anything_to_it(api):
    api.chat("不要恐怖片")
    found = api.chat("换成动漫")
    assert numbers(found) == [1] and "《动漫》" in found.json()["reply"] and "避开" not in found.json()["reply"]
    assert numbers(api.chat("换成电影")) == [2, 4, 5]


def test_nothing_left_offers_to_take_it_back(api):
    api.chat("想看恋爱片，不要喜剧")
    reply = api.chat("不要恋爱")
    assert numbers(reply) == [3]
    reply = api.chat("也不要恐怖片").json()["reply"]
    assert reply == "没有符合条件的电影。说“取消排除”，就有《movie:test:1》。"
    assert numbers(api.chat("取消排除")) == [1, 2, 3, 4, 5]


def test_a_question_changes_nothing(api):
    api.chat("不要恐怖片")
    version = api.state["state_version"]
    for message in ("少来点爱情片", "不要悬疑", "不要爱情喜剧"):
        assert api.chat(message).json()["state_version"] == version
    assert numbers(api.chat("随便来几部")) == [2, 4, 5]
