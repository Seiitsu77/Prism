"""What the 6B trial says and what it rests on. All films are invented. docs/agent/phase6b-advisor.md

The lists come from the recommendation module of one commit, except for the one that the task itself gives. Where git
does not have that commit, only the tests with the given list run.
"""
import ast
import json
import re
from dataclasses import replace
from functools import cache
from itertools import product
from pathlib import Path

import pytest

from tests.agent import phase6b_advisor as advisor
from tests.agent.evidence_permissions import digest
from tests.agent.phase6b_advisor import LOCALES, Withheld, lookup, render, render_trial, write
from tests.agent.phase6b_cases import FILMS, ORDERS, STATES, run_trial, s3_ranked, state
from tests.agent.synth_6a import TEXTS
from tests.integration import pinned

S3 = STATES["S3"]
GRID = [state(liked=liked, taste=taste, tonight=tonight, evidence=evidence, max_minutes=cap) for liked, taste, tonight, evidence, cap in
        product((["f2"], [], ["f2", "b1"], ["b2"], ["b1", "b2", "b3"]), (False, True), (False, True), (True, False), (110, 130, 90, None))]
ANSWERS = ("pick", "other", "why", "hush")
SEEDS = (0, 15)  # There are two ways to say a thing, and at most four such things in an answer. So these two say everything in both ways.


@pytest.fixture(scope="module")
def rank(tmp_path_factory):
    parts = pinned.load(tmp_path_factory.mktemp("codex"))
    made = cache(lambda text: json.dumps(run_trial(parts, json.loads(text))))
    return lambda one: json.loads(made(json.dumps(one)))


def refused(state, ranked):
    with pytest.raises(Withheld) as caught:
        render_trial(state, ranked, "zh-CN")
    return caught.value.reason


def everything(said):
    return [said["reply"], said["alternative"] or "", *(one["text"] for one in said["basis"])]


def titles(text):
    return {one.id for one in FILMS.values() if f"《{one.zh}》" in text or f"“{one.en}”" in text}


# --- The agreed cases ------------------------------------------------------------------------------------------------

def test_the_lists_are_the_agreed_ones(rank):
    assert {name: rank(one)["order"] for name, one in STATES.items()} == ORDERS
    assert rank(S3) == s3_ranked()  # The module gives the sample of the task, value for value.


def test_the_case_with_both_confirmed():
    told = render_trial(S3, s3_ranked(), "zh-CN")
    assert told["reply"] == ("今晚我会先挑《失拍一秒》。直播开场就断了一秒，导播马上追查，不用等它慢慢铺开。"
                             "你说喜欢前面的小细节在后面派上用场，这部里，开头的两声杂音就值得留心。98 分钟，刚好在你留的 110 分钟里。")
    assert told["alternative"] == ("那就看《零点急件》。发车铃一响，骑手就去追一辆送错的邮车，今晚看也够快。"
                                   "你喜欢的那种前后呼应，它的资料里没有提到，有没有我说不准，所以排在《失拍一秒》后面。片长也是 98 分钟。")
    told = render_trial(S3, s3_ranked(), "en")
    assert told["reply"] == ("Tonight I'd start with “A Beat Missing”. A live broadcast drops a second as the film opens, and the director looks into it at once. "
                             "You won't have to wait for it to get going. You said you like small early details that matter later, and here the two faint noises at the start "
                             "are worth noticing. It runs 98 minutes, inside the 110 you set aside.")
    assert told["alternative"].startswith("Then there's “Midnight Dispatch”. At the first bell, a rider takes off after a misrouted mail truck.")
    assert "I can't say whether it has any" in told["alternative"]  # Not on record is not the same as not there.


@pytest.mark.parametrize("name", STATES)
@pytest.mark.parametrize("locale", LOCALES)
def test_the_shape(rank, name, locale):
    told = render_trial(STATES[name], rank(STATES[name]), locale)
    assert json.loads(json.dumps(told)) == told and list(told) == ["snapshot", "order", "lead", "reply", "alternative", "basis"]
    assert (told["snapshot"], told["order"], told["lead"]) == ("synthetic-prism-6b-v1", ORDERS[name], (ORDERS[name] or [None])[0]) and told["reply"]
    if not ORDERS[name]:
        assert told["alternative"] is None and told["basis"] == [] and not titles(told["reply"])
        return
    assert titles(told["reply"].split("。" if locale == "zh-CN" else ". ")[0]) == {told["lead"]}  # The title comes first.
    assert ORDERS[name][1] in titles(told["alternative"]) and told["basis"]
    for one in told["basis"]:
        assert list(one) == ["kind", "text", "refs"] and one["kind"] in ("ranking", "filter", "content") and one["text"] and one["refs"]
        assert all(re.fullmatch(r"(b\d|f2)\.(premise|pacing|narrative|minutes|year|genres)|r9\.(taste|tonight)|manual\.max_minutes|like\.f2|v3\.b\d\.ranking", ref) for ref in one["refs"])


def test_without_the_plots_the_viewer_is_asked_and_not_talked_into_anything(rank):
    told = render_trial(STATES["S4"], rank(STATES["S4"]), "zh-CN")
    assert told["reply"] == "你今晚不想看慢热的，可眼下没有哪部能确认节奏够快，我就先不硬推了。如果慢一点也可以，告诉我，我再重新挑。"
    told = render_trial(state(max_minutes=90), rank(state(max_minutes=90)), "zh-CN")
    assert told["reply"] == "90 分钟以内没有符合条件的片子。如果时间能放宽一些，告诉我，我再重新挑。"


def test_only_recorded_fields_are_left_without_the_plots(rank):
    told = render_trial(STATES["S5"], rank(STATES["S5"]), "zh-CN")
    assert told["reply"] == ("可以从《静水索引》看起。它是 2021 年的悬疑惊悚片，和你点过喜欢的《潮汐档案》类型相同。"
                             "这次没有用到剧情资料，所以照顾不到你喜欢的那种写法，情节我也先不讲。98 分钟，刚好在你留的 110 分钟里。")
    assert not any("叙事标注相同" in one["text"] for one in told["basis"])


def test_a_film_without_notes_comes_first(rank):
    """With the like undone the order is one of exploration, and it begins with the film that nothing is known of."""
    told = render_trial(state(liked=[]), rank(state(liked=[])), "zh-CN")
    assert told["lead"] == "b5" and told["reply"] == "可以从《雾站》看起。它是 2021 年的悬疑惊悚片。它的剧情和节奏都还没有记录，我就不猜了。98 分钟，刚好在你留的 110 分钟里。"


# --- In every state, in both languages and with every wording --------------------------------------------------------

def spoken(rank, grid=GRID, seeds=SEEDS):
    for one, locale, answer, seed, quiet in product(grid, LOCALES, ANSWERS, seeds, (False, True)):
        yield one, locale, (answer, seed, quiet), render(one, rank(one), locale, answer, seed=seed, quiet=quiet)


def test_every_sentence_can_be_traced(rank):
    """By its places alone: they can be relied on in this state, and they hold the numbers and the films that it names."""
    free = {"后面怎么走，留给你自己看。", "The rest is for you to find out.", "如果慢一点也可以，告诉我，我再重新挑。", "If a slower one would be fine after all, tell me and I'll choose again.",
            "如果时间能放宽一些，告诉我，我再重新挑。", "If you have a little more time, tell me and I'll choose again.", "眼下没有符合条件的片子。", "Nothing fits right now.",
            "换个条件的话，我再重新挑。", "If you change what you're after, I'll choose again."}
    for one, locale, answer, seed in product(GRID, LOCALES, (*ANSWERS, "alternative"), SEEDS):
        ranked = rank(one)
        for text, claims in write(one, ranked, locale, answer, seed=seed) or ():
            assert claims or text in free, text
            refs = {ref for claim in claims for ref in claim.refs}
            held = json.dumps({ref: lookup(ref, one, ranked) for ref in refs})  # KeyError if one of them may not be relied on.
            about = {part for ref in refs for part in ref.split(".") if part in FILMS}
            assert titles(text) <= about, text
            assert all(re.search(rf"\b{number}\b", held) for number in re.findall(r"\d+", text) if claims), text
            for claim in claims:
                assert claim.kind in advisor.KINDS and titles(claim.text) <= about and claim.refs


def test_the_basis_is_that_of_the_sentences_and_of_nothing_else(rank):
    for one, locale in product(GRID, LOCALES):
        ranked = rank(one)
        said = [*write(one, ranked, locale), *(write(one, ranked, locale, "alternative") or ())]
        claims = {(claim.kind, claim.text, claim.refs) for sentence in said for claim in sentence.claims}
        basis = [(part["kind"], part["text"], tuple(part["refs"])) for part in render_trial(one, ranked, locale)["basis"]]
        assert len(basis) == len({*basis}) and {*basis} == (claims if ranked["order"] else set())


PREFERENCE = re.compile("你说喜欢|你喜欢|说过的喜好|前后呼应|小细节|you like(?!d)|early detail")
TONIGHT = re.compile("慢热|慢慢铺开，|不用等|够快|进正题。|也不拖|slow burn|have to wait|keep you waiting|for tonight, too|enough for tonight|gets going")
LIKED = re.compile("点过喜欢的《|, which you liked|you liked[.:,]")


def test_nothing_is_called_a_wish_that_is_not_one_now(rank):
    for one, locale, how, told in spoken(rank):
        said, refs = " ".join(everything(told)), {ref for part in told["basis"] for ref in part["refs"]}
        assert one["taste"] or not PREFERENCE.search(said) and "r9.taste" not in refs, (how, said)
        assert one["tonight"] or not TONIGHT.search(said) and "r9.tonight" not in refs, (how, said)
        assert one["liked"] or not LIKED.search(said), (how, said)
        assert "f2" in one["liked"] or "f2" not in titles(said) and "f2" not in " ".join(refs), (how, said)


def test_what_was_confirmed_is_used(rank):
    for locale, seed in product(LOCALES, SEEDS):
        for name, wanted in (("S1", [TONIGHT]), ("S2", [PREFERENCE]), ("S3", [PREFERENCE, TONIGHT])):
            reply = render(STATES[name], rank(STATES[name]), locale, seed=seed)["reply"]
            assert all(one.search(reply) for one in wanted), reply


def test_no_plot_without_its_permission(rank):
    told = [part for (_, locale), scene in advisor.SCENES.items() for part in (*scene.opening, *((scene.detail,) if scene.detail else ()))]
    told += [*advisor.CREDIT.values(), "节奏", "快", "慢", "追", "quick", "slow,", "takes its time"]
    for one, locale, how, said in spoken(rank, [one for one in GRID if not one["evidence"]]):
        text = " ".join(everything(said))
        if said["order"]:
            assert not any(part.lower() in text.lower() for part in told), (how, text)
        assert not {ref for part in said["basis"] for ref in part["refs"] if ref.endswith(("premise", "pacing", "narrative"))}


def test_no_keys_no_scores_no_guesses(rank):
    inside = re.compile(r"\b[bf]\d\b|\br9\b|\bv3\b|movie:|synthetic|payoff|chase|cosine|locator|trial|editorial-|0\.\d|%|[{}\[\]_]", re.I)
    guesses = re.compile("结局|评分|分数|观众|口碑|好评|匹配|概率|性格|你这种人|一定会|ending|rating|score|audience|critic|review|percent|probab|personality|you'll love", re.I)
    for one, locale, how, told in spoken(rank):
        for text in everything(told):
            assert not inside.search(text) and not re.search("None|null|True", text) and not guesses.search(text), (how, text)
            assert TEXTS["R9"] not in text and not any(film.premise_zh and (film.premise_zh in text or film.premise_en in text) for film in FILMS.values()), text
            if locale == "en":
                assert not re.search("[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]", text), text
            else:
                assert not re.search("[A-Za-z]", text.replace("6B v1", "")), text


def test_both_languages_rest_on_the_same(rank):
    for one, answer, quiet in product(GRID, (*ANSWERS, "alternative"), (False, True)):
        zh, en = ([[(claim.kind, claim.refs) for claim in sentence.claims] for sentence in write(one, rank(one), locale, answer, quiet=quiet) or ()] for locale in LOCALES)
        assert zh == en


def test_ranking_conditions_and_plots_do_not_mix(rank):
    for one, locale, answer in product(GRID, LOCALES, (*ANSWERS, "alternative")):
        ranked = rank(one)
        factors = {code: {factor["channel"] for factor in lookup(f"v3.{code}.ranking", one, ranked)["factors"]} for code in ranked["order"]}
        for sentence in write(one, ranked, locale, answer) or ():
            for claim in sentence.claims:
                places = [ref for ref in claim.refs if ref.startswith("v3.")]
                assert bool(places) == (claim.kind == "ranking"), claim
                if claim.kind == "ranking" and any(ref.endswith("narrative") for ref in claim.refs):
                    assert "semantic" in factors[places[0].split(".")[1]]  # Only where the labels did take part.
                    assert "不代表剧情一样" in claim.text or "not the stories" in claim.text
            for (code, language), scene in advisor.SCENES.items():  # A plot is told from the outline, never from a score.
                if language == locale and any(part.lower() in sentence.text.lower() for part in (*scene.opening, scene.detail or scene.opening[0])):
                    assert f"{code}.premise" in {ref for claim in sentence.claims for ref in claim.refs}


def test_level_films_are_called_level(rank):
    for one, locale in product(GRID, LOCALES):
        ranked = rank(one)
        if len(ranked["order"]) > 1:
            first, second = (row["ranking"] for row in ranked["rows"][:2])
            said = " ".join(sentence.text for sentence in write(one, ranked, locale, "why"))
            assert bool(re.search("排不出高下|come out level", said)) == bool(one["liked"] and first["relevance"] == second["relevance"])
            # Otherwise it is one thing that set them apart, and only where both were held against the same film can that be the length.
            same = one["liked"] and first["factors"][0]["reference_key"] == second["factors"][0]["reference_key"]
            closer = first["relevance"] != second["relevance"] and len(first["factors"]) == len(second["factors"])
            assert bool(re.search("片长更接近|its length is closer", said)) == bool(closer and same) and bool(re.search("片长算|Going by genre", said)) == bool(closer and not same)


def test_no_hints_for_somebody_who_wants_none(rank):
    details = [scene.detail for scene in advisor.SCENES.values() if scene.detail]
    for one, locale, seed in product(GRID, LOCALES, SEEDS):
        for said in (render(one, rank(one), locale, seed=seed, quiet=True), render(one, rank(one), locale, "hush", seed=seed)):
            assert not any(detail.lower() in text.lower() for detail in details for text in everything(said))
            assert not any(ref == "b3.premise" and "r9.taste" in part["refs"] for part in said["basis"] for ref in part["refs"])


def test_wordings_change_and_can_be_repeated():
    for locale in LOCALES:
        said = [render(S3, s3_ranked(), locale, seed=seed)["reply"] for seed in range(32)]
        assert len({*said}) == 16 and said[:16] == said[16:] and said[0] == render_trial(S3, s3_ranked(), locale)["reply"]
        assert len({json.dumps(render_trial(S3, s3_ranked(), locale)) for _ in range(5)}) == 1


# --- A list is only a claim ------------------------------------------------------------------------------------------

def test_a_list_from_another_state_is_not_explained(rank):
    """Each of them with each state. Where two states do not differ for the ranking, neither do the lists."""
    grid = [one for one in GRID if one["max_minutes"] in (110, 130)]
    taken = 0
    for now, before in product(grid, grid):
        old = rank(before)
        if old == rank(now):
            taken += 1
            render_trial(now, old, "en")
        else:
            assert refused(now, old) in ("likes", "list", "facts", "form")
    assert taken < len(grid) * 4
    agreed = [*STATES.values()]
    assert all((rank(one) == rank(other)) == (one is other) for one, other in product(agreed, agreed))


def swap(ranked):
    """The other one first, with ranks and scores that fit each other."""
    first, second = ranked["rows"]
    first["selection"]["rank"], second["selection"]["rank"] = 2, 1
    parts = second["ranking"]["factors"][0]["contributions"]
    parts["genres"] = 0.9
    second["ranking"]["relevance"] = sum(parts.values())
    ranked["rows"], ranked["order"] = [second, first], ["b2", "b3"]


def change(path, value):
    def edit(ranked):
        *steps, last = [int(step) if step.isdigit() else step for step in path.split(".")]
        target = ranked
        for step in steps:
            target = target[step]
        target[last] = value
    return edit


def invent_a_likeness(ranked):
    row = ranked["rows"][1]
    row["ranking"]["factors"].append(json.loads(json.dumps(ranked["rows"][0]["ranking"]["factors"][1])))
    row["ranking"]["relevance"] += 0.5


def relabel(ranked):
    """The label of the other film and all that follows from it, as if it had been found out."""
    invent_a_likeness(ranked)
    comparison = ranked["rows"][1]["comparisons"][0]
    comparison["candidate"]["value"], comparison["relation"] = "payoff", "shared"


def more_for_one(ranked):
    """Without a change in the order, but not what the same record got elsewhere."""
    ranking = ranked["rows"][0]["ranking"]
    ranking["factors"][0]["contributions"]["genres"] += 0.1
    ranking["relevance"] += 0.1


def test_a_length_that_is_closer_cannot_have_got_less(rank):
    """With more time, one film is longer and closer to the liked one. So it is not enough to look at films that are alike."""
    wide = state(max_minutes=130)
    assert render_trial(wide, rank(wide), "en")["lead"] == "b4"
    for part, value in (("minutes", 0.001), ("genres", 0.2)):
        ranked = rank(wide)
        ranking = ranked["rows"][0]["ranking"]
        ranking["factors"][0]["contributions"][part] = value
        ranking["relevance"] = sum(ranking["factors"][0]["contributions"].values())
        assert refused(wide, ranked) == "facts"


TAMPERED = {
    "swapped": (swap, "facts"), "only turned around": (lambda r: (r["rows"].reverse(), r["order"].reverse()), "list"), "another order than the rows": (lambda r: r["order"].reverse(), "list"),
    "an invented likeness": (invent_a_likeness, "facts"), "another label": (relabel, "facts"), "more for one": (more_for_one, "facts"),
    "too long": (lambda r: (r["order"].append("b4"), r["rows"].append({**r["rows"][1], "item_key": "movie:synthetic:b4"})), "list"),
    "one is missing": (lambda r: (r["order"].pop(), r["rows"].pop()), "list"), "one twice": (lambda r: (r["order"].append("b3"), r["rows"].append(r["rows"][0])), "list"),
    "nothing left": (lambda r: r.update(order=[], rows=[]), "list"), "a row too many": (lambda r: r["rows"].append(r["rows"][0]), "list"),
    "no likes": (change("likes", []), "likes"), "more likes": (change("likes", ["movie:synthetic:b1", "movie:synthetic:f2"]), "likes"), "likes as a word": (change("likes", "movie:synthetic:f2"), "likes"),
    "another snapshot": (change("snapshot", "synthetic-prism-6b-v2"), "list"), "another snapshot inside": (change("rows.0.snapshot", "synthetic-prism-6b-v2"), "list"),
    "a word of its own": (change("plot", "x"), "form"), "a plot in the row": (change("rows.0.premise", "x"), "form"), "no rows": (change("rows", None), "form"), "numbers as names": (change("order", [3, 2]), "form"),
    "another version": (change("rows.0.version", "recommendation-evidence-4"), "form"), "no number": (change("rows.0.ranking.relevance", float("nan")), "form"),
    "another limit": (change("rows.0.filters.max_minutes", 120), "list"), "another length": (change("rows.0.filters.minutes", 90), "facts"),
    "another place": (change("rows.0.comparisons.0.candidate.locator", "b2.narrative"), "facts"), "another method": (change("rows.0.comparisons.0.candidate.method_version", "editorial-6b-v2"), "facts"),
    "a guess": (change("rows.0.comparisons.0.candidate.origin", "inferred"), "facts"), "a label for ranking": (change("rows.0.comparisons.0.use", "ranking"), "form"),
    "labels left out": (change("rows.0.comparisons", []), "facts"), "a smaller likeness": (lambda r: (change("rows.0.ranking.factors.1.cosine", 0.8)(r), change("rows.0.ranking.factors.1.contributions.cosine", 0.4)(r),
                                                                                                     change("rows.0.ranking.relevance", r["rows"][0]["ranking"]["relevance"] - 0.1)(r)), "facts"),
    "another share": (change("rows.1.ranking.effective_share", 0), "facts"), "another strategy": (change("rows.0.ranking.strategy", "structured-movie-2"), "list"),
    "another way to choose": (change("rows.0.selection.method", "mmr-1"), "list"), "a penalty": (change("rows.0.selection.mmr_penalty", 0.1), "list"),
    "no reference": (lambda r: (r["rows"][1]["ranking"].update(factors=[], relevance=0), r["rows"][1].update(comparisons=[])), "facts"),
}


@pytest.mark.parametrize("name", TAMPERED)
def test_one_thing_that_does_not_fit_withholds_all(name):
    edit, reason = TAMPERED[name]
    ranked = s3_ranked()
    edit(ranked)
    assert refused(S3, ranked) == reason


def test_level_films_cannot_be_told_apart_by_a_hair(rank):
    """Or by leaving out a part of what one of them got."""
    one = STATES["S0"]
    for edit, reason in ((lambda ranking: ranking.update(relevance=ranking["relevance"] + 1e-12), "list"),
                         (lambda ranking: (ranking["factors"][0]["contributions"].pop("minutes"), ranking.update(relevance=sum(ranking["factors"][0]["contributions"].values()))), "facts")):
        ranked = rank(one)
        edit(ranked["rows"][1]["ranking"])
        ranked["rows"][:2], ranked["order"][:2] = ranked["rows"][1::-1], ranked["order"][1::-1]
        for place, row in enumerate(ranked["rows"], 1):
            row["selection"]["rank"] = place
        assert refused(one, ranked) == reason


def test_what_is_close_is_named(rank):
    ranked = s3_ranked()
    del ranked["rows"][0]["ranking"]["factors"][0]["shared"]["release_year"]
    assert refused(S3, ranked) == "facts"


@pytest.mark.parametrize("ranked", [None, [], "x", {}, {"snapshot": "synthetic-prism-6b-v1", "order": ["b3", "b2"], "likes": ["movie:synthetic:f2"]}])
def test_what_is_no_list(ranked):
    assert refused(S3, ranked) == "form"


def test_a_refusal_names_neither_films_nor_wishes():
    with pytest.raises(Withheld) as caught:
        render_trial(STATES["S0"], s3_ranked(), "zh-CN")
    assert str(caught.value) == "list" and caught.value.__cause__ is None
    for locale in LOCALES:
        told = advisor.waiting(locale)
        assert list(told) == list(render_trial(S3, s3_ranked(), locale)) and not titles(told["reply"]) and (told["order"], told["lead"], told["basis"]) == ([], None, [])


@pytest.mark.parametrize("odd", [{"evidence": "yes"}, {"taste": 1}, {"liked": "f2"}, {"liked": ["f2", "f2"]}, {"liked": ["x1"]}, {"max_minutes": 0}, {"max_minutes": "110"}, {"max_minutes": True}, {"admin": True}])
def test_what_is_no_state(odd):
    with pytest.raises(ValueError):
        render_trial(state(**odd), s3_ranked(), "zh-CN")


def test_other_languages_and_wordings():
    for locale, seed in (("zh", 0), ("fr", 0), ("en", -1), ("en", 0.5)):
        with pytest.raises(ValueError):
            render(S3, s3_ranked(), locale, seed=seed)


def test_places_that_may_not_be_relied_on(rank):
    ranked = rank(STATES["S5"])
    for ref in ("b1.premise", "b1.pacing", "f2.narrative", "r9.tonight", "like.b1", "v3.b4.ranking", "b9.year", "b1.zh", "manual", "r9.text", ""):
        with pytest.raises(KeyError):
            lookup(ref, STATES["S5"], ranked)
    assert lookup("r9.taste", STATES["S5"], ranked) is True and lookup("b1.minutes", STATES["S5"], ranked) == 98


# --- Words that were written from one record ---------------------------------------------------------------------------

def test_each_scene_belongs_to_the_outline_that_it_was_written_from():
    for (code, locale), scene in advisor.SCENES.items():
        assert len(scene.written_from) == 12 and digest(FILMS[code].premise_zh if locale == "zh-CN" else FILMS[code].premise_en).startswith(scene.written_from)
        assert (scene.detail is not None) == (FILMS[code].narrative == "payoff")
    assert {code for code, _ in advisor.SCENES} == {code for code, film in FILMS.items() if film.premise_zh} - {"f2"}


def test_a_changed_outline_is_not_told_in_the_old_words(monkeypatch):
    monkeypatch.setitem(FILMS, "b3", replace(FILMS["b3"], premise_zh="开场一切正常。", premise_en="All is well at first."))
    for locale, seed in product(LOCALES, SEEDS):
        said = render(S3, s3_ranked(), locale, seed=seed)
        scene = advisor.SCENES["b3", locale]
        assert not any(part.lower() in said["reply"].lower() for part in (*scene.opening, scene.detail)) and "b3.premise" not in json.dumps(said["basis"])
    assert render_trial(S3, s3_ranked(), "zh-CN")["reply"].startswith("今晚我会先挑《失拍一秒》。它是 2021 年的悬疑惊悚片，和你点过喜欢的《潮汐档案》类型相同。节奏偏快。你喜欢的那种前后呼应，它的资料里有。")


# --- Apart from the service --------------------------------------------------------------------------------------------

def test_it_stays_in_the_tests(caplog, capsys):
    root = Path(__file__).parents[2]
    for file in (root / "app").rglob("*.py"):
        if ".venv" not in file.parts:
            assert "phase6b" not in file.read_text(encoding="utf-8"), file.name
    allowed = {"__future__", "collections", "concurrent", "dataclasses", "datetime", "json", "math", "pathlib", "secrets", "typing", "app", "tests"}
    for name in ("advisor", "session", "cases"):
        for node in ast.walk(ast.parse((root / f"tests/agent/phase6b_{name}.py").read_text(encoding="utf-8"))):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                module = node.module if isinstance(node, ast.ImportFrom) else node.names[0].name
                assert module.partition(".")[0] in allowed and (not module.startswith("app") or module in ("app", "app.evidence_v3")), module
    caplog.set_level(0)
    render_trial(S3, s3_ranked(), "zh-CN")
    assert not caplog.records and capsys.readouterr() == ("", "")
