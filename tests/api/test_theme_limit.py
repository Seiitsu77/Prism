"""Chat edits are checked against the final theme list, after deduplication and removal."""
import pytest

from app.agent.hybrid import HybridIntentParser
from app.agent.lexicon import THEMES
from app.agent.llm_first import LlmFirstIntentParser
from app.agent.local_model import Unavailable
from app.agent.rules import RuleIntentParser
from tests.agent.scripted import Scripted, reading

FULL = [t for t in THEMES if t != "科幻"] + ["剧情", "纪录", "动作"]
assert len(FULL) == 20


class NoModel:
    def propose(self, message):
        raise Unavailable("unreachable")


def edit(question):
    message = question["message"]
    op = {"再加": "add", "去掉": "remove"}[message[:2]]
    theme = message[2:]
    return reading(themes=(op, {theme: theme}))


@pytest.fixture(params=[RuleIntentParser, lambda: HybridIntentParser(NoModel()), lambda: LlmFirstIntentParser(Scripted(edit))],
                ids=["rules", "hybrid", "llm_first"])
def app(request, make_app):
    return make_app(parser=request.param())


def session(api):
    return api.http.get("/api/v2/session?include=feedback").json()


def start(api, themes):
    initial = api.session().json()
    assert api.recommend({"domain": "movie", "themes": themes}, state_version=initial["state_version"], limit=10).status_code == 200
    return session(api)


def test_twentieth_theme_fits(api):
    before = start(api, FULL[:19])
    response = api.chat("再加科幻")
    assert response.status_code == 200
    after = session(api)
    assert after["filters"]["themes"] == FULL[:19] + ["科幻"]
    assert after["state_version"] == before["state_version"] + 1
    assert after["snapshot_id"] != before["snapshot_id"]
    assert after["feedback"] == before["feedback"]


def test_extra_theme_asks_without_changing_the_session(api):
    before = start(api, FULL)
    response = api.chat("再加科幻", request_id="extra")
    assert response.status_code == 200
    body = response.json()
    assert "20 个主题" in body["reply"] and "？" in body["reply"]
    assert "event_id" not in body
    assert body == {**api.session().json(), "reply": body["reply"]}
    assert api.chat("再加科幻", request_id="extra").json() == body
    assert session(api) == before


def test_duplicate_and_remove_then_add_at_capacity(api):
    before = start(api, FULL)
    duplicate = api.chat("再加恐怖")
    assert duplicate.status_code == 200
    assert duplicate.json()["filters"]["themes"] == FULL
    kept = [t for t in FULL if t != "恐怖"]
    assert api.chat("去掉恐怖").json()["filters"]["themes"] == kept
    assert api.chat("再加科幻").json()["filters"]["themes"] == kept + ["科幻"]
    assert session(api)["feedback"] == before["feedback"]


def test_too_many_themes_in_direct_filters_is_still_invalid(api):
    before = start(api, FULL)
    assert api.recommend({"domain": "movie", "themes": FULL + ["科幻"]}).status_code == 422
    assert session(api) == before


@pytest.mark.parametrize(("parser", "message"), [
    (HybridIntentParser(NoModel()), "add sci-fi"),
    (LlmFirstIntentParser(Scripted(reading(themes=("add", {"sci-fi": "科幻"})))), "add sci-fi"),
    (LlmFirstIntentParser(Scripted(reading("clarify", "unclear"))), "再加科幻"),
    (LlmFirstIntentParser(Scripted(reading(themes=("replace", {"科幻": "科幻"})))), "再加科幻"),
    (LlmFirstIntentParser(Scripted(Unavailable("timeout", sent=True))), "再加科幻"),
], ids=["hybrid-plain", "model-add", "model-asks", "model-replaces", "model-timeout"])
def test_overflow_preserves_existing_feedback(make_app, helpers, parser, message):
    api = helpers.Api(make_app(parser=parser))
    start(api, FULL)
    assert api.feedback("save", "movie:demo:1").status_code == 200
    before = session(api)
    assert before["feedback"]["active_events"]
    response = api.chat(message)
    assert response.status_code == 200
    assert ("up to 20 themes" if message.isascii() else "20 个主题") in response.json()["reply"]
    assert session(api) == before
