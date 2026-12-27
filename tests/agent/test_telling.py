"""Texts that a model has written: which are shown, which are not, and what is shown instead. The model is a script."""
import hashlib
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agent import grounding, prompts, telling, voice
from app.agent.providers import Unavailable
from app.agent.telling import ModelComposer
from app.config import Settings
from app.library import work_of
from app.main import create_app
from app.schemas import make_filters
from tests.agent import dialogues as d
from tests.agent import world
from tests.agent.scripted_streams import Stream
from tests.api.conftest import Api

FILM, LETTER, BAKERS, ENGLISH = (work_of(world.BY_KEY[f"movie:demo:{n}"]) for n in (1, 5, 10, 15))
BARE = replace(FILM, synopsis=None)


# --- What holds --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "想看点动作和科幻的晚上，这部 128 分钟的《星门守卫》挺合适。", "想看科幻的晚上，放它正合适 🚀", "2019 年的科幻动作片，128 分钟，留出一个晚上刚好。", "周末下午想看点科幻的话，可以试试《星门守卫》。"])
def test_advice_from_what_is_on_record(text):
    assert grounding.trouble(text, (BARE,), "zh") is None


@pytest.mark.parametrize(("text", "kind"), [
    ("《星门守卫》豆瓣评分很高，值得一看。", "unknowable"), ("导演的手法很老练，科幻迷别错过。", "unknowable"), ("这部经典科幻片适合周末看。", "unknowable"),
    ("根据你的口味，这部科幻片很合适。", "about_you"), ("你一直喜欢科幻，这部正好。", "about_you"), ("它排在第一是因为算法觉得合适。", "about_you"), ("适合喜欢科幻的你。", "about_you"),
    ("我去收藏一下，想看科幻时打开就行。", "done"), ("想看科幻的晚上选它，片长 90 分钟。", "number"), ("想看科幻的晚上选它，两个小时刚好。", "number"),
    ("它比之前的片子长，适合想看科幻的晚上。", "before"), ("节奏紧凑的科幻片，适合晚上看。", "tone"), ("画风唯美，适合想看科幻的晚上。", "tone"), ("主角是一位父亲，适合想看科幻的晚上。", "plot"), ("讲述一支小队的故事，适合晚上看。", "plot"),
    ("一部恐怖片，适合晚上看。", "genre"), ("和《复仇者联盟》一样适合想看科幻的晚上。", "title"), ("想看科幻的晚上选它：https://example.com", "form"), ("**想看科幻的晚上**选它。", "form"),
    ("A good pick for a sci-fi evening.", "form"), ("想看科幻的晚上选它。" * 40, "form"), ('{"text": "想看科幻的晚上选它"}', "form"), ("飞船坠毁后全员失散漂流荒岛。", "adds"),
])
def test_what_is_made_up(text, kind):
    assert grounding.trouble(text, (BARE,), "zh") == kind


@pytest.mark.parametrize(("text", "fine"), [
    ("A good one for a sci-fi evening, as long as you have 128 minutes to spare.", True), ("An award-winning sci-fi film for a free evening.", False), ("It runs 90 minutes, so it's fine for an evening.", False),
    ("Since you loved sci-fi before, take this one.", False), ("I've saved it for you.", False), ("A gripping, fast-paced ride for the weekend.", False), ("It stars Tom Baker, good for a sci-fi night.", False)])
def test_the_same_in_english(text, fine):
    assert grounding.holds(text, (BARE,), "en") is fine


def test_only_the_beginning_is_kept_when_the_rest_is_made_up():
    text = "想看点科幻的晚上，这部 128 分钟的《星门守卫》挺合适。节奏紧凑，口碑也很好。想放松的话也可以选它。"
    assert grounding.kept(text, (BARE,), "zh") == "想看点科幻的晚上，这部 128 分钟的《星门守卫》挺合适。"
    assert grounding.kept("口碑很好。想看科幻就选它。", (BARE,), "zh") is None
    assert grounding.kept("*Quiet Harbor* is a drama, fine for a free evening. A masterpiece.", (replace(ENGLISH, synopsis=None),), "en") == "“Quiet Harbor” is a drama, fine for a free evening."


@pytest.mark.parametrize(("text", "fine"), [
    ("想看科幻选《星门守卫》，128 分钟；想看悬疑选《雾港来信》，104 分钟。", True), ("想看科幻选《星门守卫》，104 分钟；想看悬疑选《雾港来信》，128 分钟。", False),
    ("想看悬疑就选《雾港来信》，它比《星门守卫》短了 24 分钟。", True), ("想看科幻就选《星门守卫》，它比《雾港来信》短了 24 分钟。", False), ("想看悬疑就选《雾港来信》，它更长。", False),
    ("想看科幻就选《星门守卫》，它更新一点。", True), ("想看悬疑就选《雾港来信》，它更新一点。", False), ("《星门守卫》多一集，适合晚上看。", False)])
def test_numbers_stay_with_their_work(text, fine):
    assert grounding.holds(text, (BARE, replace(LETTER, synopsis=None)), "zh") is fine


def test_a_comparison_names_every_work():
    pair = (BARE, replace(LETTER, synopsis=None))
    assert grounding.kept("想看科幻选《星门守卫》，128 分钟。", pair, "zh", all_of_them=True) is None


@pytest.mark.parametrize(("text", "lang", "fine"), [
    ("听着就累，先歇一会儿吧。想看点轻松的随时喊我。", "zh", True), ("真为你高兴！🎉 要不要挑部片子庆祝一下？", "zh", True), ("That sounds rough. Get some rest, and shout when you want something light.", "en", True),
    ("天气预报说可能会下雨。", "zh", False), ("推荐你看《星门守卫》。", "zh", False), ("我已经帮你记录了心情。", "zh", False), ("地球到月球有 384400 公里。", "zh", False), ("You always like comedies.", "en", False),
    ("我不会真的记住你刚才说了什么，毕竟我只是个程序嘛。", "zh", False), ("你的隐私很安全。", "zh", False), ("I don't actually store your messages.", "en", False),
    ("Hello! 你好", "zh", False), ("Try Quiet Harbor tonight.", "en", False), ("嗯" * 200, "zh", False)])
def test_small_talk(text, lang, fine):
    assert grounding.is_small_talk(text, lang) is fine


# --- What the model gets, and what is shown ----------------------------------------------------------------------

def test_the_plot_never_goes_to_the_model():
    provider = Stream("想看点科幻的晚上，放它正合适。")
    assert ModelComposer(provider).advice(FILM, LETTER, "zh") == "想看点科幻的晚上，放它正合适。"
    [request] = provider.requests
    assert FILM.synopsis not in request.question and "synopsis" not in provider.questions[0]["facts"]["work"] and "movie:demo" not in request.question
    assert request.varied and request.system.startswith(prompts.load(prompts.PERSONA)) and not request.tools


def test_records_never_go_to_an_external_model():
    with pytest.raises(ValueError, match="on this computer"):
        ModelComposer(Stream(external=True))


@pytest.mark.parametrize("answer", [Unavailable("timeout"), "口碑极佳的神作。", "", "跟《末班车有风》不是一路，想看科幻的晚上选它。"])
def test_without_a_good_text_there_is_none(answer):
    assert ModelComposer(Stream(answer)).advice(FILM, None, "zh") is None


def talk(*answers, words=()):
    """The agent mode with a script for the choices and another one for the words."""
    from app.agent.advisor import AgentIntentParser
    app = create_app(Settings(intent_mode="agent"), engine=world.recommend, library=world.library(), clock=world.clock, parser=AgentIntentParser(Stream(*answers)),
                     composer=ModelComposer(Stream(*words)))
    api = Api(app)
    api.chat("来点电影")
    return lambda message: api.post("chat?include=agent", {"request_id": f"t-{message}", "state_version": api.state["state_version"], "domain": "movie", "message": message,
                                                           "snapshot_id": api.state["snapshot_id"]}).json()


def test_the_synopsis_is_quoted_and_the_advice_comes_after_it():
    answer = talk(words=["想看点科幻的晚上，放它正合适 🚀"])("介绍一下第一部")
    assert answer["reply"] == voice.tell(_facts(FILM), "zh", "") + "想看点科幻的晚上，放它正合适 🚀" and FILM.synopsis in answer["reply"]
    assert (answer["agent"]["source"], answer["agent"]["tool"]) == ("model", "get_item_details")
    answer = talk(words=["一部口碑很好的片子。"])("介绍一下第一部")
    assert answer["reply"] == voice.tell(_facts(FILM), "zh", "") and answer["agent"]["source"] == "template"


def _facts(work):
    from app import knowledge
    return knowledge.details("get_item_details", "overview", work, world.TODAY.date())


def test_why_it_is_listed_and_what_to_expect_are_told_apart():
    answer = talk(words=["想看点科幻的晚上，放它正合适。"])("为什么推荐第一部")
    ranking, viewing = answer["reply"].split("\n")
    assert "科幻的晚上" not in ranking and "没有参与排序" in viewing and viewing.endswith(f"{FILM.synopsis}想看点科幻的晚上，放它正合适。")
    # The same without a model, which has less to say.
    ranking, viewing = talk(words=[Unavailable("timeout")])("为什么推荐第一部")["reply"].split("\n")
    assert "没有参与排序" in viewing and FILM.synopsis in viewing


def test_feelings_are_taken_up():
    ask = talk(d.talk("feeling"), words=["抱抱你，今晚先好好歇着。"])
    assert ask("唉，今天被领导骂了一顿")["reply"] == "抱抱你，今晚先好好歇着。"
    reply = talk(d.talk("feeling"), words=["推荐你看《星门守卫》。"])("唉，今天被领导骂了一顿")
    assert "《" not in reply["reply"] and reply["agent"]["source"] == "template"


def test_what_changes_the_list_is_never_worded_by_a_model():
    ask = talk(words=["随便写点什么。"])
    assert ask("来点喜剧电影")["agent"] | {"route": 0} == {"tool": "recommend", "source": "template", "scope": [], "route": 0}
    assert ask("第一部看过了")["agent"]["source"] == "template"


def test_the_answer_about_the_latest_keeps_its_limits():
    reply = talk(words=["它就是全球最新的一部。"])("星门守卫最新的电影是哪部")
    assert "不能保证它就是全球最新" in reply["reply"] and reply["agent"]["source"] == "template"


# --- The persona -------------------------------------------------------------------------------------------------

DIGESTS = {"answer-1": "427d5555d7425dbc", "chat-1": "95f5f2beda48a98a", "choose-1": "4344c608e1b9eba7", "persona-1": "390801fe02f5781c"}


def test_every_version_of_the_prompts_stays_as_it_is():
    """New words need a new version, because the logs and the evaluations name it. Then add its digest here."""
    files = sorted(Path(prompts.__file__).parent.glob("*.md"))
    assert {path.stem: hashlib.sha256(path.read_text(encoding="utf-8").strip().encode()).hexdigest()[:16] for path in files} == DIGESTS
    assert {prompts.PERSONA, prompts.CHOOSE, prompts.ANSWER, prompts.CHAT} <= {*DIGESTS}


def test_the_templates_do_not_always_open_the_same_way():
    manner = voice.WarmVoice()
    items = (SimpleNamespace(title="星门守卫"), SimpleNamespace(title="雾港来信"))
    for lang in ("zh", "en"):
        said = {manner.found(make_filters("movie", ["科幻"]), items, (), lang, str(seed)) for seed in range(30)}
        assert len(said) >= 3 and len({text[:3] for text in said}) >= 2, said
        assert all(text.isprintable() for text in said)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_every_template_of_small_talk_keeps_the_rules_of_the_model(lang):
    for about in ("greeting", "thanks", "ack", "identity", "abilities", "praise", "bye", "feeling", "other"):
        for seed in range(20):
            text = voice.talk(about, lang, str(seed))
            assert 0 < len(text) < 260 and "《" not in text and (about == "abilities" or not grounding._DONE.search(text)), text


def test_the_examples_for_the_model_pass_the_checks_themselves():
    from app.library import Work

    def work(known):
        names = {english: name for name, english in voice.ENGLISH_LABELS.items()}
        return Work("movie:x:1", known["title"], "movie", known["year"], known["minutes"], genres=tuple(names.get(tag, tag) for tag in known["tags"]))
    import json
    for lang, examples in telling.EXAMPLES.items():
        for question, answer in examples:
            facts = json.loads(question)["facts"]
            works = tuple(map(work, facts.get("works") or facts.values()))
            assert grounding.trouble(answer, works, lang) is None, (answer, grounding.trouble(answer, works, lang))


def test_a_prompt_that_was_not_deployed_stops_the_start(monkeypatch, tmp_path):
    # Otherwise the first person to say something would find out.
    for name in (prompts.PERSONA, prompts.CHOOSE, prompts.ANSWER):
        (tmp_path / f"{name}.md").write_text("words", encoding="utf-8")
    monkeypatch.setattr(prompts, "__file__", str(tmp_path / "__init__.py"))
    prompts.load.cache_clear()
    try:
        create_app(Settings())  # Without the agent nobody needs them.
        with pytest.raises(FileNotFoundError, match=prompts.CHAT):
            create_app(Settings(intent_mode="agent"))
    finally:
        prompts.load.cache_clear()
