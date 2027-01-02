"""What the 6C trial says without a like, and which lists it does not explain. All films are invented. docs/agent/phase6c-advisor.md"""
import ast
import json
import re
from copy import deepcopy
from dataclasses import replace
from functools import cache
from itertools import product
from pathlib import Path

import pytest

from tests.agent import phase6b_advisor as before
from tests.agent import phase6b_cases as base
from tests.agent import phase6c_advisor as advisor
from tests.agent.phase6b_cases import FILMS
from tests.agent.phase6c_advisor import LOCALES, Withheld, lookup, render, render_trial, verify, write
from tests.agent.phase6c_cases import EXPECTED, STATES, VARIANTS, run_trial, state
from tests.agent.synth_6a import TEXTS
from tests.integration import pinned

GRID = [*product(STATES, VARIANTS)]
ANSWERS = ("pick", "alternative", "other", "why", "hush")
SEEDS = (0, 15)  # There are two ways to say a thing, and at most four such things in an answer. So these two say everything in both ways.
MODE = {**{("0111", "direct"): "direct", ("0101", "direct"): "direct"}, **{(digits, variant): "reference" for digits in ("1111", "1101") for variant in VARIANTS}}
ALIKE = re.compile(r"标注相同|same narrative label")  # Said of two films, and only where a like took part.


@pytest.fixture(scope="module")
def parts(tmp_path_factory):
    return pinned.load(tmp_path_factory.mktemp("codex"))


@pytest.fixture(scope="module")
def rank(parts):
    made = cache(lambda digits, variant: json.dumps(run_trial(parts, STATES[digits], variant)))
    return lambda digits, variant="direct": json.loads(made(digits, variant))


def refused(state, ranked, variant="direct"):
    with pytest.raises(Withheld) as caught:
        render_trial(state, ranked, "zh-CN", variant)
    return caught.value.reason


def everything(said):
    return [said["reply"], said["alternative"] or "", *(one["text"] for one in said["basis"])]


def places(said):
    return {ref for one in said["basis"] for ref in one["refs"]}


def titles(text):
    return {one.id for one in FILMS.values() if f"《{one.zh}》" in text or f"“{one.en}”" in text}


def spoken(rank, grid=GRID):
    """Every answer to every question, as the page would get it."""
    for (digits, variant), locale, answer, seed, quiet in product(grid, LOCALES, ("pick", "other", "why", "hush"), SEEDS, (False, True)):
        yield digits, variant, locale, (digits, variant, answer, seed, quiet), render(STATES[digits], rank(digits, variant), locale, variant, answer, seed=seed, quiet=quiet)


# --- The agreed cases ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("digits", STATES)
def test_the_lists_are_the_agreed_ones(rank, parts, digits):
    control, direct, first = rank(digits, "control"), rank(digits, "direct"), base.run_trial(parts, STATES[digits])
    assert control == {"snapshot": "synthetic-prism-6b-v1", "variant": "control", "base": first, "order": first["order"], "matches": []}
    assert direct["base"] == first and sorted(direct["order"]) == sorted(first["order"])
    if digits in EXPECTED:
        assert (control["order"], direct["order"], direct["matches"]) == EXPECTED[digits]
    else:  # The task leaves these out. Nothing was confirmed there, or nothing may be used.
        assert (direct["order"], direct["matches"]) == (first["order"], [])


def test_all_sixty_four(rank):
    seen = 0
    for (digits, variant), locale in product(GRID, LOCALES):
        ranked = rank(digits, variant)
        told = render_trial(STATES[digits], ranked, locale, variant)
        assert json.loads(json.dumps(told)) == told
        assert list(told) == ["snapshot", "order", "lead", "reply", "alternative", "basis", "preference_mode"]
        assert (told["snapshot"], told["order"], told["lead"]) == ("synthetic-prism-6b-v1", ranked["order"], (ranked["order"] or [None])[0]) and told["reply"]
        assert told["preference_mode"] == MODE.get((digits, variant), "none"), digits
        if not told["order"]:
            assert told["alternative"] is None and told["basis"] == [] and not titles(told["reply"])
        else:
            assert told["order"][1] in titles(told["alternative"]) and told["basis"] and titles(told["reply"].split("。" if locale == "zh-CN" else ". ")[0]) == {told["lead"]}
            for one in told["basis"]:
                assert list(one) == ["kind", "text", "refs"] and one["kind"] in ("ranking", "filter", "content") and one["text"] and one["refs"]
                assert all(re.fullmatch(r"(b\d|f2)\.(premise|pacing|narrative|minutes|year|genres)|r9\.(taste|tonight)|manual\.max_minutes|like\.f2|v3\.b\d\.ranking", ref) for ref in one["refs"])
        seen += 1
    assert seen == 64


def test_without_a_like(rank):
    told = render_trial(STATES["0111"], rank("0111"), "zh-CN", "direct")
    assert told["reply"] == ("那我会先挑《失拍一秒》。你说过喜欢前面留的线索能在后面接上，所以它排在前面。开头的两声杂音就值得留心。"
                             "直播开场就断了一秒，导播马上追查，不用等它慢慢铺开。98 分钟，刚好在你留的 110 分钟里。")
    assert told["alternative"] == ("那就看《零点急件》。发车铃一响，骑手就去追一辆送错的邮车，今晚看也够快。"
                                   "你喜欢的那种前后呼应，它的资料里没有提到，有没有我说不准，所以排在《失拍一秒》后面。片长也是 98 分钟。")
    told = render_trial(STATES["0111"], rank("0111"), "en", "direct")
    assert told["reply"] == ("I'd start with “A Beat Missing”. You've said you like early clues that pay off later, which is why it's up front. "
                             "Here, the two faint noises at the start are worth noticing. A live broadcast drops a second as the film opens, and the director looks into it at once. "
                             "You won't have to wait for it to get going. It runs 98 minutes, inside the 110 you set aside.")
    assert "I can't say whether it has any" in told["alternative"]


def test_with_a_like_nothing_is_different_from_6b(rank):
    for (digits, variant), locale in product(GRID, LOCALES):
        if digits[0] == "1":
            old = before.render_trial(STATES[digits], rank(digits, variant)["base"], locale)
            assert render_trial(STATES[digits], rank(digits, variant), locale, variant) == {**old, "preference_mode": MODE.get((digits, variant), "none")}


def test_the_first_film_stays_and_the_reason_does_not(rank):
    """The like is undone. What puts the film first is now what they said about themselves, and the page has to hear of it."""
    for locale in LOCALES:
        old, new = (render_trial(STATES[digits], rank(digits), locale, "direct") for digits in ("1111", "0111"))
        assert old["order"] == new["order"] and (old["preference_mode"], new["preference_mode"]) == ("reference", "direct") and old["reply"] != new["reply"]
        assert {"like.f2", "f2.narrative"} <= places(old) and not any("f2" in ref for ref in places(new))
        why = [render(STATES[digits], rank(digits), locale, "direct", "why")["reply"] for digits in ("1111", "0111")]
        assert "f2" in titles(why[0]) and "f2" not in titles(why[1])


def test_what_is_taken_back_has_no_effect_any_more(rank):
    lead = {digits: render_trial(STATES[digits], rank(digits), "zh-CN", "direct") for digits in ("0111", "0011", "0110", "0100")}
    assert [(one["lead"], one["preference_mode"]) for one in lead.values()] == [("b3", "direct"), ("b2", "none"), (None, "none"), ("b5", "none")]
    assert lead["0110"]["reply"] == "你今晚不想看慢热的，可眼下没有哪部能确认节奏够快，我就先不硬推了。如果慢一点也可以，告诉我，我再重新挑。"


# --- In every state, in both languages and with every wording --------------------------------------------------------

def test_every_sentence_can_be_traced(rank):
    """By its places alone: they can be relied on in this state, and they hold the numbers and the films that it names."""
    free = {"没有点赞也可以挑。", "It doesn't take a like.", "如果慢一点也可以，告诉我，我再重新挑。", "If a slower one would be fine after all, tell me and I'll choose again."}
    for (digits, variant), locale, answer, seed, quiet in product(GRID, LOCALES, ANSWERS, SEEDS, (False, True)):
        one, ranked = STATES[digits], rank(digits, variant)
        for text, claims in write(one, verify(one, ranked, variant), locale, answer, seed=seed, quiet=quiet):
            assert claims or text in free, text
            refs = {ref for claim in claims for ref in claim.refs}
            held = json.dumps({ref: lookup(ref, one, ranked) for ref in refs})  # KeyError if one of them may not be relied on.
            about = {part for ref in refs for part in ref.split(".") if part in FILMS}
            assert titles(text) <= about, text
            assert all(re.search(rf"\b{number}\b", held) for number in re.findall(r"\d+", text)), text
            for claim in claims:
                assert claim.kind in before.KINDS and titles(claim.text) <= about and claim.refs


def test_the_basis_is_that_of_the_sentences_and_of_nothing_else(rank):
    for (digits, variant), locale in product(GRID, LOCALES):
        one, ranked = STATES[digits], rank(digits, variant)
        said = [sentence for answer in ("pick", "alternative") for sentence in write(one, verify(one, ranked, variant), locale, answer)]
        basis = [(part["kind"], part["text"], tuple(part["refs"])) for part in render_trial(one, ranked, locale, variant)["basis"]]
        assert len(basis) == len({*basis}) and {*basis} == ({tuple(claim) for sentence in said for claim in sentence.claims} if ranked["order"] else set())


PREFERENCE = re.compile("你说喜欢|你喜欢|你说过|喜好这次|前后呼应|小细节|接上|you like(?!d)|early detail|early clue|taste you told|what you've said you like")
TONIGHT = re.compile("慢热|慢慢铺开，|不用等|够快|进正题。|也不拖|今晚的要求|slow burn|have to wait|keep you waiting|enough for|gets going")
LIKED = re.compile("你点过|, which you liked|you liked[.:,]|潮汐档案|Tide Archive")
AGAIN = re.compile("你刚|刚才说|又说|再次|重复|just (said|told|confirmed)|said again|once more", re.I)


def test_nothing_is_called_a_wish_that_is_not_one_now(rank):
    for digits, variant, locale, how, told in spoken(rank):
        one, said, refs = STATES[digits], " ".join(everything(told)), places(told)
        assert one["taste"] or not PREFERENCE.search(said) and "r9.taste" not in refs, (how, said)
        assert one["tonight"] or not TONIGHT.search(said) and "r9.tonight" not in refs, (how, said)
        assert one["liked"] or not LIKED.search(said) and not any("f2" in ref for ref in refs), (how, said)
        assert not AGAIN.search(said), (how, said)


def test_only_what_did_count_is_called_a_reason(rank):
    """`ranking` with a label of the film is either the taste itself or a like with the same label, and never one in place of the other."""
    for digits, variant, locale, how, told in spoken(rank):
        mode, matches = told["preference_mode"], {*rank(digits, variant)["matches"]}
        for part in told["basis"]:
            labels = {ref.partition(".")[0] for ref in part["refs"] if ref.endswith(".narrative")}
            if part["kind"] != "ranking":
                assert not any(ref.startswith(("v3.", "like.")) for ref in part["refs"]), (how, part)
            elif mode == "direct":
                assert labels <= {*told["order"]} and bool(labels) != any(ref.startswith("v3.") for ref in part["refs"]), (how, part)
                assert not labels or "r9.taste" in part["refs"]
                assert not ALIKE.search(part["text"])
            elif mode == "none":
                assert not labels, (how, part)
            else:
                assert not labels or {"like.f2", "f2.narrative", "r9.taste"} <= {*part["refs"]}
        if matches and how[2] in ("pick", "why", "hush"):
            assert any(part["kind"] == "ranking" and {"r9.taste", f"{told['lead']}.narrative"} <= {*part["refs"]} for part in told["basis"]), how


MOVED = re.compile("所以它?排在前面|它排在前面，是因为你说过|所以排在.*后面|why it's up front|It's up front because|so it (comes after|goes before|comes first)")


def test_the_other_group_is_not_told_that_its_taste_counted(rank):
    for digits, variant, locale, how, told in spoken(rank):
        if told["preference_mode"] == "none":
            assert not MOVED.search(" ".join(everything(told))), how
    for locale, answer in product(LOCALES, ("other", "why")):
        said = render(STATES["0111"], rank("0111", "control"), locale, "control", answer)["reply"]
        assert re.search("喜好，?这次没有用来排先后|wasn't used for the order this time", said)
    assert all(MOVED.search(render(STATES["0111"], rank("0111"), locale, "direct", seed=seed)["reply"]) for locale, seed in product(LOCALES, SEEDS))


def test_no_plot_without_its_permission(rank):
    told = [part for scene in before.SCENES.values() for part in (*scene.opening, *((scene.detail,) if scene.detail else ()))]
    told += [*before.CREDIT.values(), "节奏", "快", "慢", "追", "quick", "slow,", "takes its time"]
    for digits, variant, locale, how, said in spoken(rank, [one for one in GRID if one[0][3] == "0"]):
        if said["order"]:
            assert not any(part.lower() in " ".join(everything(said)).lower() for part in told), how
        assert not any(ref.endswith(("premise", "pacing", "narrative")) for ref in places(said))


def test_after_no_spoilers_only_pace_length_and_taste_are_left(rank):
    parts = {locale: [part.lower() for (_, language), scene in before.SCENES.items() if language == locale for part in (*scene.opening, *((scene.detail,) if scene.detail else ()))] for locale in LOCALES}
    for digits, variant, locale, how, told in spoken(rank):
        if how[4] or how[2] == "hush":
            said = " ".join(everything(told)).lower()
            assert not any(part in said for part in parts[locale]) and not any(ref.endswith((".premise", ".year", ".genres")) for ref in places(told)), (how, said)
            assert how[2] == "why" or not re.search("悬疑惊悚片|mystery thriller", told["reply"] + (told["alternative"] or "")), how
    told = render(STATES["0111"], rank("0111"), "zh-CN", "direct", "hush")["reply"]
    assert told == "好，《失拍一秒》的情节我不说。它节奏够快，今晚不用等它慢慢铺开。你说过喜欢前面留的线索能在后面接上，它的资料里写着有，所以排在前面。具体是哪一处我先不说。98 分钟，刚好在你留的 110 分钟里。"


def test_no_keys_no_scores_no_guesses(rank):
    inside = re.compile(r"\b[bf]\d\b|\br9\b|\bv3\b|movie:|synthetic|payoff|chase|cosine|locator|trial|editorial-|control|direct|matches|0\.\d|%|[{}\[\]_]", re.I)
    guesses = re.compile("结局|评分|分数|观众|口碑|好评|匹配|概率|性格|你这种人|一定会|ending|rating|score|audience|critic|review|percent|probab|personality|you'll love", re.I)
    for digits, variant, locale, how, told in spoken(rank):
        for text in everything(told):
            assert not inside.search(re.sub("the director\\b", "", text)) and not re.search("None|null|True", text) and not guesses.search(text), (how, text)
            assert TEXTS["R9"] not in text and not any(film.premise_zh and (film.premise_zh in text or film.premise_en in text) for film in FILMS.values()), text
            if locale == "en":
                assert not re.search("[　-〿㐀-鿿＀-￯]", text), text
            else:
                assert not re.search("[A-Za-z]", text.replace("6B v1", "")), text


def test_that_it_is_not_on_record_does_not_mean_that_it_is_not_there(rank):
    for digits, variant, locale, how, told in spoken(rank, [one for one in GRID if one[0][1] == one[0][3] == "1"]):
        for text in everything(told):
            assert not re.search("(它|》)没有(前后呼应|伏笔|线索)|has no (early|clues)|without (early|clues)", text), (how, text)
    for locale in LOCALES:  # The film without any notes comes first in the other group.
        told = render_trial(STATES["0101"], rank("0101", "control"), locale, "control")
        assert told["lead"] == "b5" and re.search("有没有我说不准|can't say whether it has any", told["reply"])
        assert any(re.search("还不知道|not known", part["text"]) and part["refs"] == ["b5.narrative", "r9.taste"] for part in told["basis"])


def test_both_languages_rest_on_the_same(rank):
    for (digits, variant), answer, quiet in product(GRID, ANSWERS, (False, True)):
        checked = verify(STATES[digits], rank(digits, variant), variant)
        zh, en = ([[(claim.kind, claim.refs) for claim in sentence.claims] for sentence in write(STATES[digits], checked, locale, answer, quiet=quiet)] for locale in LOCALES)
        assert zh == en


def test_two_films_with_the_same_reason_are_level(rank):
    """Without a like the first is never the better one, unless only it has what they like on record."""
    for digits, variant, locale in product([one for one in STATES if one[0] == "0" and one[2:] != "10"], VARIANTS, LOCALES):
        told = render_trial(STATES[digits], rank(digits, variant), locale, variant)
        apart = (digits, variant) == ("0111", "direct")
        assert bool(re.match("那我会先挑|I'd start with", told["reply"])) == apart and bool(re.match("可以从|You could start with", told["reply"])) != apart
        assert bool(re.search("先后不代表高下|neither is ahead", told["alternative"])) != apart


def test_wordings_change_and_can_be_repeated(rank):
    for locale in LOCALES:
        said = [render(STATES["0111"], rank("0111"), locale, "direct", seed=seed)["reply"] for seed in range(32)]
        assert len({*said}) == 16 and said[:16] == said[16:] and said[0] == render_trial(STATES["0111"], rank("0111"), locale, "direct")["reply"]


# --- It goes by the records and not by names ---------------------------------------------------------------------------

def test_another_film_with_the_label_is_the_one_in_front(parts, monkeypatch):
    monkeypatch.setitem(FILMS, "b2", replace(FILMS["b2"], narrative="payoff"))
    monkeypatch.setitem(FILMS, "b3", replace(FILMS["b3"], narrative="chase"))
    ranked = run_trial(parts, STATES["0101"], "direct")
    told = render_trial(STATES["0101"], ranked, "zh-CN", "direct")
    assert ranked["matches"] == ["b2", "b1"] and told["order"] == ["b2", "b1", "b5", "b3"]
    assert told["reply"].startswith("可以从《零点急件》看起。你说过喜欢前面留的线索能在后面接上，它的资料里写着有，所以排在前面。发车铃")  # No scene was written for it, so no detail is made up.


def test_nobody_has_it_on_record(parts, monkeypatch):
    for code in ("b1", "b3", "b4"):
        monkeypatch.setitem(FILMS, code, replace(FILMS[code], narrative=None))
    ranked = run_trial(parts, STATES["0111"], "direct")
    told = render_trial(STATES["0111"], ranked, "zh-CN", "direct")
    assert (ranked["matches"], told["order"], told["preference_mode"]) == ([], ["b2", "b3"], "none") and not MOVED.search(" ".join(everything(told)))


def test_a_label_that_may_be_shown_may_still_not_rank(rank, monkeypatch):
    made = before._film
    monkeypatch.setattr(before, "_film", lambda *args: replace(film := made(*args), cleared=film.cleared - {("narrative", "ranking")}))
    assert refused(STATES["0111"], rank("0111")) == "facts"
    assert render_trial(STATES["0111"], {**rank("0111", "control"), "variant": "direct"}, "en", "direct")["preference_mode"] == "none"


# --- A list is only a claim ------------------------------------------------------------------------------------------

def test_the_order_without_a_like_is_made_again(parts):
    """By the module of this branch, and it comes to the same as the one that ranked. Also where another film fits in."""
    for cap, digits in product((110, 130, 98, 60), ("0111", "0101", "0100", "0011", "0110")):
        one = {**STATES[digits], "max_minutes": cap}
        assert advisor.explored(one) == base.run_trial(parts, one)["order"], (cap, digits)
    assert len(advisor.explored({**STATES["0100"], "max_minutes": 130})) == 5


def test_a_list_from_another_state_or_group_is_not_explained(rank):
    """Each of them with each. What is the same for both is no older one."""
    taken = 0
    for (now, group), (then, other) in product(GRID, GRID):
        old = rank(then, other)
        if old == rank(now, group):
            taken += 1
            render_trial(STATES[now], old, "en", group)
        else:
            assert refused(STATES[now], old, group) in ("likes", "list", "facts", "form"), (now, group, then, other)
    assert taken < len(GRID) * 5
    assert refused(STATES["0101"], rank("0001")) == refused(STATES["0001"], rank("0101")) == "facts"  # Their lists of 6B are the same. Only the second look tells them apart.


def turned(ranked):
    """The list of 6B the other way round, with all that follows from it. Nothing in its rows speaks against that."""
    one = ranked["base"]
    one["rows"].reverse()
    one["order"].reverse()
    for place, row in enumerate(one["rows"], 1):
        row["selection"]["rank"] = place
    matches = [code for code in one["order"] if code in ranked["matches"]]
    ranked.update(matches=matches, order=[*matches, *(code for code in one["order"] if code not in matches)])


def put(**changes):
    return lambda ranked: ranked.update(changes)


def in_base(path, value):
    def edit(ranked):
        *steps, last = [int(step) if step.isdigit() else step for step in path.split(".")]
        target = ranked["base"]
        for step in steps:
            target = target[step]
        target[last] = value
    return edit


TAMPERED = {
    "one is left out": ("0111", put(matches=[], order=["b2", "b3"]), "facts"), "one of two is left out": ("0101", put(matches=["b3"], order=["b3", "b5", "b2", "b1"]), "facts"),
    "moved without saying so": ("0111", put(matches=[]), "facts"), "one is made up": ("0111", put(matches=["b3", "b2"]), "facts"), "another is made up": ("0111", put(matches=["b2"], order=["b2", "b3"]), "facts"),
    "the one without notes": ("0101", put(matches=["b5", "b3", "b1"], order=["b5", "b3", "b1", "b2"]), "facts"), "one that is too long": ("0111", put(matches=["b3", "b4"], order=["b3", "b4", "b2"]), "facts"),
    "one twice": ("0111", put(matches=["b3", "b3"]), "facts"), "the liked one": ("0111", put(matches=["b3", "f2"]), "facts"),
    "turned around in front": ("0101", put(matches=["b1", "b3"], order=["b1", "b3", "b5", "b2"]), "facts"), "turned around without saying so": ("0101", put(order=["b1", "b3", "b5", "b2"]), "list"),
    "turned around behind": ("0101", put(order=["b3", "b1", "b2", "b5"]), "list"), "said and not done": ("0111", put(order=["b2", "b3"]), "list"),
    "one is missing": ("0101", put(order=["b3", "b1", "b5"]), "list"), "one more": ("0111", put(order=["b3", "b2", "b4"]), "list"), "a slow one": ("0111", put(order=["b3", "b2", "b1"]), "list"),
    "nothing left": ("0111", put(order=[], matches=[]), "facts"), "nothing left in the order": ("0111", put(order=[]), "list"),
    "6b turned around": ("0111", turned, "list"), "6b turned around, with more films": ("0101", turned, "list"), "6b turned around, and no taste": ("0001", turned, "list"),
    "a like that is none": ("0111", in_base("likes", ["movie:synthetic:f2"]), "likes"), "a likeness that is none": ("0111", in_base("rows.1.ranking.factors", [{"channel": "semantic"}]), "form"),
    "a score that is none": ("0111", in_base("rows.1.ranking.relevance", 0.5), "facts"), "a limit that is another": ("0111", in_base("rows.0.filters.max_minutes", 130), "list"),
    "a like, and both reasons": ("1111", put(matches=["b3"]), "facts"), "a like, and the other one": ("1101", put(matches=["b1", "b3"]), "facts"), "no permission": ("0100", put(matches=["b3", "b1"], order=["b3", "b1", "b5", "b2"]), "facts"),
    "no taste": ("0001", put(matches=["b3", "b1"], order=["b3", "b1", "b5", "b2"]), "facts"), "films for an empty list": ("0110", put(order=["b3"], matches=["b3"]), "facts"),
    "the other group": ("0111", put(variant="control"), "list"), "no such group": ("0111", put(variant="both"), "list"), "another snapshot": ("0111", put(snapshot="synthetic-prism-6b-v2"), "list"),
    "another snapshot inside": ("0111", in_base("snapshot", "synthetic-prism-6b-v2"), "list"), "a word of its own": ("0111", put(session="x"), "form"), "a word of its own inside": ("0111", in_base("matches", ["b3"]), "form"),
    "no list inside": ("0111", put(base=None), "form"), "only a word": ("0111", put(matches="b3"), "form"), "a list in a list": ("0111", put(matches=[["b3"]]), "form"), "numbers": ("0111", put(order=[3, 2]), "form"),
}


@pytest.mark.parametrize("name", TAMPERED)
def test_one_thing_that_does_not_fit_withholds_all(rank, name):
    digits, edit, reason = TAMPERED[name]
    ranked = rank(digits)
    edit(ranked)
    assert refused(STATES[digits], ranked) == reason


def test_the_other_group_has_no_matches(rank):
    assert refused(STATES["0111"], {**rank("0111"), "variant": "control"}, "control") == "facts"
    assert refused(STATES["0111"], {**rank("0111"), "variant": "control", "matches": []}, "control") == "list"
    assert refused(STATES["0111"], rank("0111"), "control") == refused(STATES["0111"], rank("0111", "control")) == "list"


@pytest.mark.parametrize("name", ["snapshot", "variant", "base", "order", "matches"])
def test_a_part_is_missing(rank, name):
    ranked = rank("0111")
    del ranked[name]
    assert refused(STATES["0111"], ranked) == "form"


def test_what_is_no_list(rank):
    for odd in (None, [], "x", {}, rank("0111")["base"]):  # The last one is what 6B took.
        assert refused(STATES["0111"], odd) == "form"


def test_a_refusal_names_neither_films_nor_wishes(rank):
    with pytest.raises(Withheld) as caught:
        render_trial(STATES["0011"], rank("0111"), "zh-CN", "direct")
    assert str(caught.value) == "facts" and caught.value.__cause__ is None
    for locale in LOCALES:
        told = advisor.waiting(locale)
        assert list(told) == list(render_trial(STATES["0111"], rank("0111"), locale, "direct")) and not titles(told["reply"])
        assert (told["order"], told["lead"], told["alternative"], told["basis"], told["preference_mode"]) == ([], None, None, [], "none")


def test_what_it_is_given_stays_as_it_was(rank):
    one, ranked = deepcopy(STATES["0101"]), rank("0101")
    render_trial(one, ranked, "en", "direct")["order"].append("b9")
    assert one == STATES["0101"] and ranked == rank("0101")


@pytest.mark.parametrize("odd", [{"liked": ["b1"]}, {"liked": ["f2", "b1"]}, {"liked": None}, {"max_minutes": 130}, {"max_minutes": None}, {"max_minutes": 110.0}, {"taste": 1}, {"session": "x"}])
def test_what_is_no_state(rank, odd):
    for ranked in (rank("0111"), {}):  # Our own mistake, and not put down to the list.
        with pytest.raises(ValueError):
            render_trial({**STATES["0111"], **odd}, ranked, "zh-CN", "direct")


def test_other_groups_languages_and_wordings(rank):
    for locale, variant, seed in (("zh", "direct", 0), ("en", "both", 0), ("en", None, 0), ("en", "direct", -1), ("en", "direct", 0.5)):
        with pytest.raises(ValueError):
            render(STATES["0111"], rank("0111"), locale, variant, seed=seed)


def test_places_that_may_not_be_relied_on(rank):
    for digits, refs in (("0111", ("like.f2", "r9.text", "b9.narrative")), ("0011", ("r9.taste",)), ("0100", ("b3.narrative", "b3.premise", "r9.tonight", "v3.b4.ranking"))):
        for ref in refs:
            with pytest.raises(KeyError):
                lookup(ref, STATES[digits], rank(digits))
    assert lookup("r9.taste", STATES["0111"], rank("0111")) is True and lookup("b3.narrative", STATES["0111"], rank("0111")) == "payoff"
    assert lookup("v3.b3.ranking", STATES["0111"], rank("0111"))["factors"] == []  # So nothing can be told of it as a likeness.


# --- Apart from the service --------------------------------------------------------------------------------------------

def test_it_stays_in_the_tests(rank, caplog, capsys):
    root = Path(__file__).parents[2]
    for file in (root / "app").rglob("*.py"):
        if ".venv" not in file.parts:
            assert "phase6c" not in file.read_text(encoding="utf-8"), file.name
    allowed = {"__future__", "collections.abc", "itertools", "json", "typing", "backend.domains.cold_start", "backend.domains.media", "backend.domains.ranking"}
    for name in ("advisor", "session", "cases"):
        tree = ast.parse((root / f"tests/agent/phase6c_{name}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                module = node.module if isinstance(node, ast.ImportFrom) else node.names[0].name
                assert module in allowed or module.startswith("tests.agent"), module
        if name == "advisor":  # It neither ranks with the stand-in nor looks at what is expected.
            assert not {"run_trial", "EXPECTED", "STATES", "ORDERS"} & {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
            assert not {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)} & {*FILMS, *STATES, *(film.zh for film in FILMS.values())}
    caplog.set_level(0)
    render_trial(STATES["0111"], rank("0111"), "zh-CN", "direct")
    assert not caplog.records and capsys.readouterr() == ("", "")


def test_the_digits():
    assert state("0111") == {"liked": [], "max_minutes": 110, "taste": True, "tonight": True, "evidence": True}
    assert len(STATES) == 16 and STATES["1000"] == {"liked": ["f2"], "max_minutes": 110, "taste": False, "tonight": False, "evidence": False}
