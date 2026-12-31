"""The llm_first mode against a real database: which rows a message leaves behind, and which it never does."""
import pytest

from app.agent.llm_first import LlmFirstIntentParser
from app.agent.providers import Unavailable
from tests.agent.scripted import Scripted, agrees, reading

FILMS = "想看心理博弈类电影"


@pytest.fixture
def model():
    return Scripted(agrees)


@pytest.fixture
def app(boot, model):
    return boot(parser=LlmFirstIntentParser(model))


@pytest.fixture
def events(sql, session_id):
    def look(api):
        return [tuple(row) for row in sql("SELECT action, item_key, target_event_id IS NOT NULL FROM interaction_events WHERE session_id = :s ORDER BY state_version",
                                          s=session_id(api))]
    return look


def says(api, model, message, answer, **overrides):
    model.answer = answer
    return api.chat(message, **overrides)


def test_conditions_leave_no_events(app, browser, model, events, sql, session_id):
    api = browser(app)
    says(api, model, "犯罪电影最多 90 分钟，排除恐怖", reading(
        channel=("电影", "movie"), themes=("replace", {"犯罪": "犯罪"}), avoid=("add", {"排除恐怖": "恐怖"}), length=("最多 90 分钟", "at_most", 90, "minutes")))
    says(api, model, "时长不限，其他照旧", reading(length=("时长不限", "clear", None, None)))
    assert events(api) == []
    rows = sql("SELECT filters, avoided FROM recommendation_snapshots WHERE session_id = :s ORDER BY state_version", s=session_id(api))
    assert [(row.filters, list(row.avoided)) for row in rows] == [
        ({"domain": "movie", "themes": ["犯罪"], "max_minutes": 90}, ["恐怖"]), ({"domain": "movie", "themes": ["犯罪"]}, ["恐怖"])]


def test_one_event_for_one_agreed_message(app, browser, model, events):
    api = browser(app)
    api.chat(FILMS)
    body = {"request_id": "again", "state_version": 1, "domain": "movie", "message": "收藏第二部", "snapshot_id": api.state["snapshot_id"]}
    model.answer = reading("feedback", work=("收藏第二部", "save", 2))
    first = api.post("chat", body)
    assert api.post("chat", body).json() == first.json()
    assert events(api) == [("save", "movie:demo:2", False)]
    says(api, model, "撤销", reading("undo"))
    assert events(api) == [("save", "movie:demo:2", False), ("undo", None, True)]


@pytest.mark.parametrize(("message", "answer"), [
    ("再来几部", reading("feedback", work=("再来几部", "save", 1))), ("第二部看过了", reading("feedback", work=("第二部看过了", "watched", 1))),
    ("第九部看过了", reading("feedback", work=("第九部看过了", "watched", 1))), ("如果我说喜欢第二部会怎么样？", reading("feedback", work=("喜欢第二部", "like", 2))),
    ("他说收藏第二部", reading("feedback", work=("收藏第二部", "save", 2))), ("第二部看过了", '{"kind": "feedback"}'), ("第二部看过了", Unavailable("timeout", sent=True)),
    ("再来几部", reading("undo"))])
def test_no_event_without_an_agreed_message(app, browser, model, events, message, answer):
    """There is one real event before, so that a wrong undo would show as well."""
    api = browser(app)
    api.chat(FILMS)
    says(api, model, "收藏第一部", reading("feedback", work=("收藏第一部", "save", 1)))
    before = events(api)
    assert before == [("save", "movie:demo:1", False)]
    assert "event_id" not in says(api, model, message, answer).json()
    assert events(api) == before


def test_out_of_date_and_somebody_elses(app, browser, model, events, helpers):
    one, two = browser(app), browser(app)
    one.chat(FILMS)
    two.chat(FILMS)
    answer = reading("feedback", work=("收藏第二部", "save", 2))
    assert helpers.error_code(says(one, model, "收藏第二部", answer, state_version=0)) == (409, "STALE_STATE")
    assert helpers.error_code(says(one, model, "收藏第二部", answer, snapshot_id=two.state["snapshot_id"])) == (404, "SNAPSHOT_NOT_FOUND")
    assert events(one) == events(two) == []
    says(one, model, "收藏第二部", answer)
    assert events(one) == [("save", "movie:demo:2", False)] and events(two) == []
    says(two, model, "撤销", reading("undo"))
    assert events(two) == [] and len(events(one)) == 1


def test_nothing_is_held_while_the_model_thinks(app, boot, browser, model, events, sql, helpers):
    """No connection and no transaction, and a tap in another process overtakes the answer."""
    slow = browser(app)
    slow.chat(FILMS)
    fast = browser(boot(), slow)
    seen = []

    def meanwhile(_):
        seen.append((app.state.database.pool.checkedout(), sql(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
            "AND backend_type = 'client backend' "  # An automatic vacuum is none of ours.
            "AND pid <> pg_backend_pid() AND (state <> 'idle' OR xact_start IS NOT NULL)")[0][0]))
        assert fast.feedback("watched", "movie:demo:1").status_code == 200
        return reading("feedback", work=("收藏第二部", "save", 2))
    assert helpers.error_code(says(slow, model, "收藏第二部", meanwhile, state_version=1)) == (409, "STALE_STATE")
    assert seen == [(0, 0)] and events(slow) == [("watched", "movie:demo:1", False)]
