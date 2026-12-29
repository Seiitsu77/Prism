"""An offer in the conversation: nothing happens until somebody says yes, and only to the latest answer."""
import pytest

QUESTION = "那今晚咱们看点轻松的吧。想看 90 分钟以内的喜剧吗？"
TIRED = "今天有点累"


def page(api):
    return api.http.get("/api/v2/session?include=feedback").json()


@pytest.fixture
def asked(movies):
    movies.before = page(movies)
    movies.answer = movies.chat(TIRED)
    assert movies.answer.json()["reply"] == QUESTION
    return movies


def test_the_question_changes_nothing(asked):
    assert page(asked) == asked.before
    assert {k: v for k, v in asked.answer.json().items() if k != "reply"} == {
        k: v for k, v in asked.before.items() if k != "feedback"}
    assert "event_id" not in asked.answer.json()


def test_a_yes_carries_it_out_once(asked):
    body = asked.chat("好的").json()
    assert body["filters"] == {"domain": "movie", "themes": ["喜剧"], "max_minutes": 90}
    assert body["state_version"] == asked.before["state_version"] + 1
    before = page(asked)
    asked.chat("好的")  # There is nothing left to agree to.
    assert page(asked) == before


def test_the_same_yes_again_gets_the_same_answer(asked):
    body = {"request_id": "yes", "state_version": asked.before["state_version"], "domain": "movie", "message": "好",
            "snapshot_id": asked.before["snapshot_id"]}
    first = asked.http.post("/api/v2/chat", json=body)
    assert first.json()["filters"]["themes"] == ["喜剧"]
    assert asked.http.post("/api/v2/chat", json=body).json() == first.json()


def test_a_no_leaves_everything_as_it_was(asked):
    reply = asked.chat("不用了").json()["reply"]
    assert "先不换" in reply and page(asked) == asked.before
    asked.chat("好的")
    assert page(asked) == asked.before


@pytest.mark.parametrize("between", ["今天天气怎么样", "只看最多100分钟的", "收藏第一个"])
def test_anything_in_between_ends_the_offer(asked, between):
    asked.chat(between)
    before = page(asked)
    asked.chat("好的")
    assert page(asked) == before


def test_a_button_in_between_ends_it_too(asked):
    asked.feedback("save", asked.state["items"][0]["item_key"])
    before = page(asked)
    asked.chat("好的")
    assert page(asked) == before


def test_a_condition_instead_of_a_yes_is_taken_as_such(asked):
    assert asked.chat("好，但是要科幻电影").json()["filters"]["themes"] == ["科幻"]


def test_nobody_else_can_agree(asked, app):
    from tests.api.conftest import Api
    other = Api(app)
    other.chat("好的")
    assert page(other)["state_version"] == 0 and page(asked) == asked.before


def test_it_can_be_the_very_first_message(api):
    api.state["filters"] = {"domain": "movie"}
    assert api.chat(TIRED).json() == {
        "state_version": 0, "snapshot_id": None, "filters": {"domain": "anime", "themes": []}, "items": [], "reply": QUESTION}
    assert api.chat("好呀").json()["filters"] == {"domain": "movie", "themes": ["喜剧"], "max_minutes": 90}


@pytest.mark.parametrize("message", ["如果我今天很累呢？", "我朋友今天有点累", "我不累"])
def test_what_is_no_feeling_of_the_user_is_no_offer(movies, message):
    before = page(movies)
    assert "想看 90 分钟" not in movies.chat(message).json()["reply"]
    movies.chat("好的")
    assert page(movies) == before


def test_no_answer_claims_what_did_not_happen(asked):
    for message in (TIRED, "不用了", "如果第二部我看过呢？", "你看过吗", "记住我喜欢科幻"):
        reply = asked.chat(message).json()["reply"]
        assert reply.count("？") <= 1, reply
        assert not any(claim in reply for claim in ("已标记", "已记", "已收藏", "标记成", "记下", "记住啦", "收藏好了", "收藏啦", "我看过", "我会记住", "亲", "宝"))
