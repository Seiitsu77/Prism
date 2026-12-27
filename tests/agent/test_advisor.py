"""The agent mode: what a model may choose, and how much of it counts. The model here is a script."""
import json

import pytest

from app.agent import choosing, prompts
from app.agent import questions as q
from app.agent.advisor import AgentIntentParser
from app.agent.asking import WithQuestions
from app.agent.intents import (
    ClarifyIntent,
    CompareIntent,
    ConfirmIntent,
    DetailsIntent,
    ExplainIntent,
    FeedbackIntent,
    IntentContext,
    KnowledgeIntent,
    LookupIntent,
    SearchIntent,
    TalkIntent,
    UndoIntent,
    WorkRef,
)
from app.agent.providers import Unavailable
from app.config import Settings
from app.main import make_composer, make_parser
from app.schemas import make_filters
from tests.agent import dialogues as d
from tests.agent.scripted_streams import Stream

CONTEXT = IntentContext(make_filters("movie", ["科幻"]), ("星门守卫", "雾港来信", "第九码头"), ("恐怖",), ("雾港来信",))


def decide(message, *answers, context=CONTEXT, **options):
    provider = Stream(*answers, **options)
    return AgentIntentParser(provider).decide(message, context), provider


# --- Without the model -------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("message", "kind"), [
    ("第一部多长", DetailsIntent), ("星门守卫最新的电影是哪部", KnowledgeIntent), ("你好", TalkIntent), ("来点悬疑电影", SearchIntent),
    ("第二部看过了", FeedbackIntent), ("撤销", UndoIntent), ("undo", UndoIntent), ("评分八分以上的科幻电影", ClarifyIntent), ("为什么推荐这些", ExplainIntent)])
def test_what_is_certain_never_waits_for_the_model(message, kind):
    advice, provider = decide(message, d.talk("other"))
    assert type(advice.intent) is kind and advice.route in ("rules", "guard") and provider.requests == []


def test_an_endless_message_is_not_read():
    advice, provider = decide("想看" * 2000, d.talk("other"))
    assert advice.intent.question == q.TOO_LONG and provider.requests == []


# --- What it chooses ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("message", "choice", "intent"), [
    ("它主要想表达个啥呀", d.item("plot"), DetailsIntent(work=WorkRef(), topic="plot")),
    ("第一部是个啥来头", d.item("overview", 1), DetailsIntent(work=WorkRef(ordinal=1), topic="overview")),
    ("第九码头那片子咋回事", d.item("plot", None, "第九码头"), DetailsIntent(work=WorkRef(title="第九码头"), topic="plot")),
    ("复仇者联盟是不是又要拍了呀", d.fact("latest", "复仇者联盟"), KnowledgeIntent(topic="latest", subject="复仇者联盟")),
    ("片单里头有月球邮局么亲", d.find("月球邮局"), LookupIntent(query="月球邮局")),
    ("第一部跟第三部挑哪个好呀你说", d.both("better", 1, 3), CompareIntent(works=(WorkRef(ordinal=1), WorkRef(ordinal=3)), topic="better")),
    ("凭啥把第一部搁这儿啊", d.why(1), ExplainIntent(work=WorkRef(ordinal=1))),
    ("心里堵得慌", d.talk("feeling"), TalkIntent(about="feeling")),
    ("想看那种让人后背发凉的", d.want(themes=("replace", {"让人后背发凉": "恐怖"})), SearchIntent(themes=("恐怖",))),
    # The model has written out the work of the last answer.
    ("观看顺序呢，从哪儿看起合适", d.fact("order", "雾港来信"), KnowledgeIntent(topic="order", work=WorkRef(title="雾港来信"))),
])
def test_a_choice_that_the_message_bears_out(message, choice, intent):
    advice, provider = decide(message, choice)
    assert (advice.route, advice.reason) == ("model", "accepted"), advice
    if isinstance(intent, SearchIntent):
        assert advice.intent.themes == intent.themes
    else:
        assert advice.intent == intent
    assert len(provider.requests) == 1


@pytest.mark.parametrize(("message", "choice"), [
    ("随便聊聊吧", d.find("星门守卫")),  # A title that nobody has said.
    ("那个讲星星的片子叫啥来着", d.fact("latest", "复仇者联盟")),
    ("说说第一部的来头", d.item("plot", None, "第九码头")),
    ("这片单也太长了吧我的天", d.want(themes=("replace", {"太长了": "科幻"}), length=("90分钟", "at_most", 90, "minutes"))),
    ("推荐一下深空回声这类的", d.want(themes=("replace", {"深空回声这类的": "科幻"}))),
])
def test_a_choice_that_it_does_not(message, choice):
    advice, _ = decide(message, choice)
    assert type(advice.intent) is not SearchIntent
    # It may be put right by what the message does say, but it is never followed.
    assert advice.route == "rejected" and type(advice.intent) is ClarifyIntent or advice.intent == DetailsIntent(work=WorkRef(ordinal=1), topic="plot"), advice


@pytest.mark.parametrize(("message", "choice"), [
    ("第三部我上礼拜刚跟对象看完", d.mark("watched", "第三部我上礼拜刚跟对象看完", 3)), ("ive already seen the second one", d.mark("watched", "already seen the second one", 2)),
    ("刚那下手滑了不算哈", d.back("刚那下手滑了不算"))])
def test_feedback_that_only_the_model_has_read_is_asked_about(message, choice):
    advice, _ = decide(message, choice)
    assert type(advice.intent) is ConfirmIntent and advice.intent.action in ("watched", "undo")


@pytest.mark.parametrize(("message", "choice"), [
    ("假设我说收藏第一部，会发生什么", d.mark("save", "收藏第一部", 1)), ("别收藏第一部", d.mark("save", "收藏第一部", 1)), ("我朋友说第二部他看过了", d.mark("watched", "第二部他看过了", 2)),
    ("i haven't seen the second one yet", d.mark("watched", "seen the second one", 2)), ("第二部我还没看过呢", d.mark("watched", "看过", 2)), ("这部怎么样呀到底", d.mark("like", "喜欢", 1)), ("这个按钮是撤销吗", d.back("撤销"))])
def test_no_feedback_from_talk_about_feedback(message, choice):
    advice, _ = decide(message, choice)
    assert type(advice.intent) in (ClarifyIntent, DetailsIntent)


# --- What goes wrong ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("answer", [
    "", "not json", "[]", "null", '{"tool":"recommend"}', '{"tool":"run_sql","query":"DELETE FROM sessions"}', '{"tool":"open_url","url":"http://example.com"}',
    '{"tool":"chat","about":"other","tool":"undo_feedback"}', json.dumps(d.talk("other") | {"item_key": "movie:demo:1"}), json.dumps(d.item("plot", 1) | {"topic": "ending"}),
    json.dumps(d.find("x" * 500)), json.dumps(d.item("plot", 1.5)), "[" * 5000, Unavailable("timeout", sent=True), Unavailable("busy"), Unavailable("unreachable")])
def test_no_answer_and_no_sense(answer):
    advice, _ = decide("第一部主要是个什么来头呀", answer)
    assert (advice.route, type(advice.intent)) == ("fallback", ClarifyIntent) and advice.choice is None


def test_the_table_has_no_place_for_anything_else():
    allowed = {"tool", "channel", "themes", "avoid", "length", "other", "action", "work", "said", "title", "topic", "works", "whole_list", "subject", "about", "missing"}
    for spec in choosing.TOOLS:
        assert set(spec.parameters["properties"]) <= allowed and spec.parameters["additionalProperties"] is False, spec.name
    assert set(choosing.NAMES) == {"recommend", "record_feedback", "undo_feedback", "search_catalog", "get_item_details", "compare_items", "explain_recommendation",
                                   "answer_question", "chat", "ask_user"}
    for _, answer in choosing.EXAMPLES:
        assert choosing.read(answer).tool in choosing.NAMES


def test_what_the_model_gets_to_see():
    _, provider = decide("它主要想表达个啥呀", d.item("plot"))
    [question] = provider.questions
    assert set(question) == {"message", "now", "talking_about"} and question["talking_about"] == ["雾港来信"]
    assert "movie:" not in provider.requests[0].question and provider.requests[0].system == prompts.load(prompts.CHOOSE)
    # Nobody has allowed titles to leave this computer.
    _, provider = decide("它主要想表达个啥呀", d.item("plot"), external=True)
    assert not any(title in provider.requests[0].question for title in ("星门守卫", "雾港来信", "第九码头"))


# --- Settings ----------------------------------------------------------------------------------------------------

GEMINI = {"PRISM_INTENT_MODE": "agent", "PRISM_MODEL_PROVIDER": "gemini", "PRISM_EXTERNAL_MODEL_APPROVED": "1", "PRISM_GEMINI_API_KEY": "not-a-key", "PRISM_GEMINI_MODEL": "gemini-test"}


def test_the_agent_mode_has_to_be_chosen():
    assert type(make_parser(Settings())) is WithQuestions and make_composer(Settings()) is None
    settings = Settings.from_env({"PRISM_INTENT_MODE": "agent"})
    settings.validate()
    parser = make_parser(settings)
    assert type(parser) is AgentIntentParser and (parser._provider.name, parser._provider.external) == ("ollama", False)
    assert make_composer(settings) is not None
    assert make_composer(Settings.from_env({"PRISM_INTENT_MODE": "agent", "PRISM_AGENT_REPLIES": "template"})) is None


def test_gemini_needs_every_one_of_its_settings():
    settings = Settings.from_env(GEMINI)
    settings.validate()
    assert "not-a-key" not in repr(settings) and "not-a-key" not in repr(make_parser(settings)._provider._provider)
    assert make_parser(settings)._provider.external and make_composer(settings) is None  # Records stay here.
    for name in ("PRISM_EXTERNAL_MODEL_APPROVED", "PRISM_GEMINI_API_KEY", "PRISM_GEMINI_MODEL"):
        with pytest.raises(ValueError, match=name):
            Settings.from_env({k: v for k, v in GEMINI.items() if k != name}).validate()
    for mode in ("rules", "hybrid", "llm_first"):
        with pytest.raises(ValueError, match="PRISM_INTENT_MODE=agent"):
            Settings.from_env(GEMINI | {"PRISM_INTENT_MODE": mode}).validate()


@pytest.mark.parametrize(("name", "value"), [
    ("PRISM_MODEL_PROVIDER", "openai"), ("PRISM_AGENT_REPLIES", "yes"), ("PRISM_REPLY_TIMEOUT_SECONDS", "0"), ("PRISM_MODEL_PRICES", "0.3"), ("PRISM_MODEL_PRICES", "-1,2"),
    ("PRISM_MODEL_PRICES", "a,b")])
def test_settings_that_make_no_sense(name, value):
    with pytest.raises(ValueError, match=name):
        Settings.from_env({name: value}).validate()
