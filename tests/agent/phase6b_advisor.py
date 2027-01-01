"""The 6B trial: a recommendation in a few sentences, each of which can be traced. docs/agent/phase6b-advisor.md

`state` is what the server of the trial knows at this moment. `ranked` is only a claim, whoever sends it: its likes, its
order and its labels are compared with the state and with the approved records, and the first thing that does not fit
withholds all of it. Then the caller has to have the list made again. Nothing is repaired here, and nothing is ranked.

The sentences are put together from written parts, and no model takes any part. A sentence is only made together with
its claims, so there is none without a basis. What ranked a film, what it was filtered by and what is merely worth
knowing about it are claims of different kinds, and a cosine never says anything about a plot.

Only for tests. Nothing in app/ knows about it, and it stores, sends and logs nothing.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from math import isclose
from typing import Any, NamedTuple

from app import evidence_v3 as v3
from app.evidence_v3 import Withheld
from tests.agent.evidence_permissions import digest
from tests.agent.phase6b_cases import FILMS, GENRES, INITIAL, METHOD, REFERENCE, SHARE, SNAPSHOT, SPACE, Record, key

LOCALES = ("zh-CN", "en")
KINDS = ("ranking", "filter", "content")
STRUCTURED = "structured-movie-2"
LABELS = ("pacing", "narrative")
PARTS = ("genres", "repetition", "year", "minutes")  # What counts where a record has genres, a year and a length, as all of these have.
_RECORDED = ("genres", "creators", "studios", "family_id", "release_year", "minutes")


# --- What may be relied on -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Pick:
    film: Record
    row: v3.Evidence
    near: Record | None  # The liked film whose narrative label is the same, if that took part in the ranking.
    liked: Record | None  # The liked film that the recorded fields were compared with.

    @property
    def score(self) -> float:
        """Never told. What differs by less than this is level, because the sum is only checked as closely."""
        return round(self.row.ranking.relevance, 9)

    @property
    def parts(self) -> Mapping[str, float]:
        return next((one.contributions for one in self.row.ranking.factors if one.channel == "structured"), {})


def _must(holds: Any, reason: str) -> None:
    if not holds:
        raise Withheld(reason)


def check_state(state: Mapping[str, Any]) -> None:
    """It comes from the server of the trial. So anything odd is a mistake in the trial, and no case for an answer."""
    cap = state.get("max_minutes")
    if not (state.keys() == INITIAL.keys() and all(type(state[name]) is bool for name in ("taste", "tonight", "evidence")) and isinstance(state["liked"], list)
            and len({*state["liked"]}) == len(state["liked"]) and {*state["liked"]} <= FILMS.keys() and (cap is None or type(cap) is int and cap > 0)):
        raise ValueError("no state of this trial")


def eligible(state: Mapping[str, Any]) -> set[str]:
    """Which films the list has to have, no more and no fewer. An unknown pace is not a slow one, but it is not a fast one either."""
    cap = state["max_minutes"]
    return {one.id for one in FILMS.values() if one.id != REFERENCE and one.id not in state["liked"] and (cap is None or one.minutes <= cap)
            and (not state["tonight"] or state["evidence"] and one.pacing == "fast")}


def verify(state: Mapping[str, Any], ranked: Mapping[str, Any]) -> list[Pick]:
    """The films of the list with their rows, or Withheld. Without replaying the ranking, see the document for what that leaves open."""
    check_state(state)
    _must(isinstance(ranked, Mapping) and ranked.keys() == {"snapshot", "order", "likes", "rows"}, "form")
    order, rows = ranked["order"], ranked["rows"]
    _must(isinstance(order, list) and all(isinstance(code, str) for code in order) and isinstance(rows, list), "form")
    _must(ranked["likes"] == sorted(map(key, state["liked"])), "likes")
    _must(ranked["snapshot"] == SNAPSHOT and len(order) == len(rows) == len({*order}) and {*order} == eligible(state), "list")
    told = state["evidence"]
    channel = state["taste"] and told and REFERENCE in state["liked"]
    near = {code: [ref for ref in sorted(state["liked"]) if channel and FILMS[code].narrative and FILMS[ref].narrative == FILMS[code].narrative] for code in order}
    weight = SHARE if any(near.values()) else 0
    now = v3.Now("trial", SNAPSHOT, STRUCTURED + "+semantic" * channel, SPACE if channel else None, tuple(map(key, order)), (), state["max_minutes"], (),
                 frozenset(map(key, state["liked"])), {one.key: _film(one, told) for one in FILMS.values()})
    picks, scores = [], {}
    for code in order:
        place, row = v3._parse(rows, now, key(code))
        v3._check(row, now, place)
        film, ranking, factors = FILMS[code], row.ranking, {one.channel: one for one in row.ranking.factors}
        recorded, computed = factors.get("structured"), factors.get("semantic")
        _must((ranking.requested_share, ranking.effective_share) == (SHARE if channel else 0, weight) and (recorded is not None) == bool(state["liked"]), "facts")
        # In this trial a cosine is nothing but two labels that are the same. So it has to follow from the approved ones.
        _must(factors.keys() <= {"structured", "semantic"} and (computed.reference_key if computed else None) == (key(near[code][0]) if near[code] else None)
              and (computed is None or isclose(computed.cosine, 1)), "facts")
        if recorded:
            liked, near_by = FILMS[_code(recorded.reference_key)], recorded.shared
            _must(recorded.contributions.keys() == {*PARTS} and all((getattr(near_by, name) is not None) == (_gap(part, film, liked) <= v3.NEAR[name])
                                                                    for name, part in (("release_year", "year"), ("minutes", "minutes"))), "facts")
            # The same record cannot have got one film more than another, whatever the sums say.
            for part, value in recorded.contributions.items():
                _must(scores.setdefault((part, liked.id), {}).setdefault(_gap(part, film, liked), value) == value, "facts")
        used = {one.reference_key for one in factors.values()}
        _must({(one.reference.item_key, one.dimension) for one in row.comparisons}
              == {(ref, name) for ref in used for name in now.films[film.key].marks.keys() & now.films[ref].marks.keys()}, "facts")
        _must(row.selection.method == ("families" if state["liked"] else "cold-start-1") and not row.selection.mmr_penalty, "list")
        picks.append(Pick(film, row, FILMS[_code(computed.reference_key)] if computed else None, FILMS[_code(recorded.reference_key)] if recorded else None))
    for by_gap in scores.values():  # And what is closer got more.
        values = [by_gap[gap] for gap in sorted(by_gap)]
        _must(values == sorted({*values}, reverse=True), "facts")
    if state["liked"]:  # Without any, the order is one of exploration, and there is nothing that it could be held against.
        _must(picks == sorted(picks, key=lambda one: (-one.score, one.film.key)), "list")
    return picks


def _gap(part: str, film: Record, liked: Record) -> int:
    return {"year": abs(film.year - liked.year), "minutes": abs(film.minutes - liked.minutes)}.get(part, 0)  # All genres are the same here.


def _code(item_key: str) -> str:
    return item_key.rpartition(":")[2]


def _film(one: Record, told: bool) -> v3.Film:
    facts = {"genres": GENRES, "creators": (), "studios": (), "family_id": None, "release_year": one.year, "minutes": one.minutes, "labels": GENRES}
    marks = {name: v3.Mark(item_key=one.key, snapshot=SNAPSHOT, dimension=name, value=value, origin="fact", locator=f"{one.id}.{name}", method_version=METHOD)
             for name in LABELS if told and (value := getattr(one, name))}
    return v3.Film(one.en, facts, marks, frozenset((name, use) for name in (*_RECORDED, *(("vectors", *LABELS) if told else ())) for use in ("ranking", "display")))


def lookup(ref: str, state: Mapping[str, Any], ranked: Mapping[str, Any]) -> Any:
    """What a place holds, for somebody who checks a sentence. KeyError for a place that may not be relied on in this state."""
    match ref.split("."):
        case ["like", code] if code in state["liked"]:
            return True
        case ["r9", "taste" | "tonight" as name] if state[name]:
            return True
        case ["manual", "max_minutes"] if state["max_minutes"] is not None:
            return state["max_minutes"]
        case ["v3", code, "ranking"] if code in ranked["order"]:
            return ranked["rows"][ranked["order"].index(code)]["ranking"]
        case [code, "year" | "minutes" as name] if code in FILMS:
            return getattr(FILMS[code], name)
        case [code, "genres"] if code in FILMS:
            return GENRES
        case [code, "pacing" | "narrative" as name] if code in FILMS and state["evidence"]:
            return getattr(FILMS[code], name)
        case [code, "premise"] if code in FILMS and state["evidence"]:
            return FILMS[code].premise_zh, FILMS[code].premise_en
    raise KeyError(ref)


# --- What is said --------------------------------------------------------------------------------------------------

class Claim(NamedTuple):
    kind: str
    text: str
    refs: tuple[str, ...]


class Sentence(NamedTuple):
    text: str
    claims: tuple[Claim, ...]  # None only where nothing is stated, as in "the rest is for you to find out".


class Scene(NamedTuple):
    """Written by hand from one premise and for no other: once that reads differently, this is not used any more."""

    written_from: str
    opening: tuple[str, ...]  # Only the situation at the start.
    detail: str | None  # What of the start comes back later. Somebody who wants no hints is not told.


CREDIT = {"zh-CN": "虚构编辑部 · 6B v1", "en": "Fictional Editorial Desk · 6B v1"}
SCENES = {
    ("b1", "zh-CN"): Scene("d5f7282df931", ("一位编目员逐周整理渡口来信", "渡口来信由一位编目员按周整理"), "那些错位的页码"),
    ("b2", "zh-CN"): Scene("23f6e7f41458", ("发车铃一响，骑手就去追一辆送错的邮车", "骑手一听见发车铃，就去追送错的邮车"), None),
    ("b3", "zh-CN"): Scene("a2e61e1cf253", ("直播开场就断了一秒，导播马上追查", "开场的直播断了一秒，导播立刻去查"), "开头的两声杂音"),
    ("b4", "zh-CN"): Scene("ea2124b9bbf3", ("开场电话就被切断，接线员马上追查", "开场的电话一断，接线员立刻去查"), "先前的那次停顿"),
    ("b1", "en"): Scene("7736b66f8dc0", ("a clerk sorts ferry letters, week by week", "week after week, a clerk sorts ferry letters"), "the misplaced page numbers are"),
    ("b2", "en"): Scene("54b3bbd66a07", ("at the first bell, a rider takes off after a misrouted mail truck", "a rider hears the first bell and races after a misrouted mail truck"), None),
    ("b3", "en"): Scene("8b4c5dee0db5", ("a live broadcast drops a second as the film opens, and the director looks into it at once",
                               "the film opens with a live broadcast losing a second, and the director investigates right away"), "the two faint noises at the start are"),
    ("b4", "en"): Scene("3c509e1f2d0c", ("the first call cuts out, and an operator investigates right away", "the film opens with a call cutting out, and an operator looks into it at once"),
                        "the early pause is"),
}


class _Writer:
    """One answer. The seed chooses among the wordings, and seeds from 0 up reach every combination of them."""

    def __init__(self, state: Mapping[str, Any], picks: Sequence[Pick], locale: str, seed: int, quiet: bool) -> None:
        self.state, self.picks, self.locale, self.zh, self.left, self.quiet = state, picks, locale, locale == "zh-CN", seed, quiet
        self.cap, self.taste, self.tonight, self.told = state["max_minutes"], state["taste"], state["tonight"], state["evidence"]

    def say(self, zh: str | Sequence[str], en: str | Sequence[str], *claims: Claim) -> Sentence:
        options = zh if self.zh else en
        if not isinstance(options, str):
            self.left, chosen = divmod(self.left, len(options))
            options = options[chosen]
        return Sentence(options[0].upper() + options[1:], claims)

    def claim(self, kind: str, zh: str, en: str, *refs: str) -> Claim:
        return Claim(kind, zh if self.zh else en, refs)

    def title(self, film: Record) -> str:
        return f"《{film.zh}》" if self.zh else f"“{film.en}”"

    def scene(self, film: Record) -> Scene | None:
        scene, premise = SCENES.get((film.id, self.locale)), film.premise_zh if self.zh else film.premise_en
        return scene if scene and self.told and premise and digest(premise).startswith(scene.written_from) else None

    def detail(self, film: Record) -> str | None:
        return None if self.quiet or (scene := self.scene(film)) is None else scene.detail

    # The claims, in the words of the basis

    def ranked(self, pick: Pick) -> tuple[Claim, ...]:
        name, place = self.title(pick.film), f"v3.{pick.film.id}.ranking"
        found = []
        if pick.near:
            ref = self.title(pick.near)
            found.append(self.claim("ranking", f"{name}和你点过喜欢的{ref}叙事标注相同，这计入了排序。这只说明标注相同，不代表剧情一样。",
                                    f"{name} has the same narrative label as {ref}, which you liked, and that counted in the ranking. It only means that the labels match, not the stories.",
                                    place, f"like.{pick.near.id}", "r9.taste", f"{pick.film.id}.narrative", f"{pick.near.id}.narrative"))
        if pick.liked:
            ref, years = self.title(pick.liked), next(one.shared.release_year for one in pick.row.ranking.factors if one.channel == "structured")
            found.append(self.claim("ranking", f"{name}和你点过喜欢的{ref}同是悬疑惊悚片{'，年份也接近' if years else ''}，这也计入了排序。",
                                    f"{name} is a mystery thriller like {ref}, which you liked{', and from about the same time' if years else ''}. That counted too.",
                                    place, f"like.{pick.liked.id}"))
        return tuple(found) or (self.claim("ranking", f"{name}排在这里，不是因为你的喜欢。眼下没有可以参考的喜欢，先后不代表高下。",
                                           f"{name} is not placed here because of a like. There is none to go by now, so the order does not say which is better.", place),)

    def length(self, film: Record) -> Claim:
        name, at = self.title(film), f"{film.id}.minutes"
        if self.cap is None:
            return self.claim("content", f"{name}片长 {film.minutes} 分钟。", f"{name} runs {film.minutes} minutes.", at)
        return self.claim("filter", f"{name}片长 {film.minutes} 分钟，在你设的 {self.cap} 分钟以内。", f"{name} runs {film.minutes} minutes, within the {self.cap} you set.",
                          at, "manual.max_minutes")

    def pace(self, film: Record) -> Claim:
        name, at, fast = self.title(film), f"{film.id}.pacing", film.pacing == "fast"
        if self.tonight:
            return self.claim("filter", f"{name}的节奏标注是快，符合你今晚不想慢热的要求（{CREDIT[self.locale]}）。",
                              f"{name} is labelled fast, which fits your wish for no slow burn tonight ({CREDIT[self.locale]}).", at, "r9.tonight")
        return self.claim("content", f"{name}的节奏标注是{'快' if fast else '慢'}（{CREDIT[self.locale]}）。", f"{name} is labelled {'fast' if fast else 'slow'} ({CREDIT[self.locale]}).", at)

    def plot(self, film: Record) -> Claim:
        return self.claim("content", f"{self.title(film)}的开场取自不含剧透的梗概（{CREDIT[self.locale]}）。",
                          f"The opening of {self.title(film)} is from a spoiler-free outline ({CREDIT[self.locale]}).", f"{film.id}.premise")

    def echoes(self, film: Record) -> Claim:
        return self.claim("content", f"{self.title(film)}的叙事标注是前后呼应，对得上你说过的喜好（{CREDIT[self.locale]}）。",
                          f"{self.title(film)} is labelled as a film where early details matter later, which is what you said you like ({CREDIT[self.locale]}).",
                          f"{film.id}.narrative", "r9.taste", *((f"{film.id}.premise",) if self.detail(film) else ()))

    def silent(self, film: Record) -> Claim:
        """That something is not on record says nothing about the film."""
        return self.claim("content", f"{self.title(film)}的叙事标注没有提到前后呼应，这不等于没有（{CREDIT[self.locale]}）。",
                          f"The narrative label of {self.title(film)} does not mention early details that matter later, which does not mean that there are none ({CREDIT[self.locale]}).",
                          f"{film.id}.narrative", "r9.taste")

    def missing(self, film: Record) -> Claim:
        return self.claim("content", f"{self.title(film)}没有剧情梗概和节奏标注。", f"{self.title(film)} has no outline and no label for its pace.", f"{film.id}.premise", f"{film.id}.pacing")

    def recorded(self, film: Record) -> Claim:
        return self.claim("content", f"{self.title(film)}是 {film.year} 年的悬疑惊悚片。", f"{self.title(film)} is a mystery thriller from {film.year}.", f"{film.id}.year", f"{film.id}.genres")

    def bare(self, pick: Pick) -> Claim:
        return self.claim("ranking", f"{self.title(pick.film)}这次的排序没有用到叙事标注。", f"No narrative label took part in ranking {self.title(pick.film)} this time.",
                          f"v3.{pick.film.id}.ranking", *(("r9.taste",) if self.taste else ()))

    # The sentences

    def story(self, pick: Pick, *, other: bool = False) -> list[Sentence]:
        """How it begins and how fast it goes, or what is on record if there is nothing to tell."""
        film, scene, also = pick.film, self.scene(pick.film), "同样" if other else ""
        if scene is None:
            liked = self.title(pick.liked) if pick.liked and not other else None
            lines = [self.say(f"它{also}是 {film.year} 年的悬疑惊悚片{f'，和你点过喜欢的{liked}类型相同' if liked else ''}。",
                              f"It's {'also ' if other else ''}a mystery thriller from {film.year}{f', like {liked}, which you liked' if liked else ''}.",
                              self.recorded(film), *(self.ranked(pick) if liked else ()))]
            if self.told and film.pacing:
                lines.append(self.say(f"节奏偏{'快' if film.pacing == 'fast' else '慢'}。", f"The pace is {'quick' if film.pacing == 'fast' else 'slow'}.", self.pace(film)))
            elif self.told and film.premise_zh is None:
                lines.append(self.say("它的剧情和节奏都还没有记录，我就不猜了。", "Nothing is on record yet about its story or its pace, so I won't guess.", self.missing(film)))
            return lines
        (first, second), plot = scene.opening, self.plot(film)
        if self.tonight and other:
            return [self.say((f"{first}，今晚看也够快。", f"{second}，开场也不拖。"), (f"{first}. That's quick enough for tonight, too.", f"{second}. It doesn't keep you waiting either."),
                             plot, self.pace(film))]
        if self.tonight:
            plain = (f"{first}，正合你今晚不想慢热的要求。", f"{second}，今晚不想慢热，看它正好。"), (f"{first}. That suits a night when you don't want a slow burn.",
                                                                               f"{second}. You didn't want a slow burn tonight, and this isn't one.")
            brief = (f"{first}，不用等它慢慢铺开。", f"{second}，很快就进正题。"), (f"{first}. You won't have to wait for it to get going.", f"{second}. It gets going quickly.")
            return [self.say(*(brief if self.taste else plain), plot, self.pace(film))]
        if film.pacing == "fast":
            return [self.say((f"{first}，节奏偏快。", f"{second}，走得比较快。"), (f"{first}. It moves quickly.", f"{second}. The pace is quick."), plot, self.pace(film))]
        return [self.say((f"{first}，故事慢慢铺开。", f"{second}，节奏偏慢。"), (f"{first}. It takes its time.", f"{second}. The pace is slow."), plot, self.pace(film))]

    def link(self, pick: Pick, *, other: bool = False) -> list[Sentence]:
        """What it has to do with what this person confirmed. Without that, only what they liked."""
        film, detail = pick.film, self.detail(pick.film)
        if self.taste and not self.told:
            return [] if other else [self.say("这次没有用到剧情资料，所以照顾不到你喜欢的那种写法，情节我也先不讲。",
                                              "No notes about the stories were used this time, so I can't go by the kind of storytelling you like, and I'll leave the plot out.", self.bare(pick))]
        if not self.told:
            return [] if other else [self.say("这次没有用到剧情资料，情节我先不讲。", "No notes about the stories were used this time, so I'll leave the plot out.", self.bare(pick))]
        if self.taste and film.narrative == "payoff":
            if self.quiet:
                return [self.say("你喜欢的那种前后呼应它也有，具体是哪一处我先不说。", "It does have the kind of early detail you like, but I won't say which one.", self.echoes(film))]
            if detail is None:
                return [self.say("你喜欢的那种前后呼应，它的资料里有。", "Its notes do mention the kind of early detail you like.", self.echoes(film))]
            if other:
                return [self.say(f"{detail}也值得留心，正是你喜欢的那种小细节。", f"{detail} worth noticing too, just the kind of small detail you like.", self.echoes(film))]
            return [self.say((f"你说喜欢前面的小细节在后面派上用场，这部里，{detail}就值得留心。", f"你喜欢前面的小细节后来派上用场，那就留意{detail}。"),
                             (f"You said you like small early details that matter later, and here {detail} worth noticing.",
                              f"You like it when small early details turn out to matter. Here, {detail} worth keeping in mind."), self.echoes(film))]
        if self.taste:
            return [] if other else [self.say("你喜欢的那种前后呼应，它的资料里没有提到，有没有我说不准。",
                                              "Its notes don't mention the kind of early detail you like, so I can't say whether it has any.", self.silent(film))]
        if not self.tonight and not other and self.scene(film) and pick.liked:
            return [self.say(f"它和你点过喜欢的{self.title(pick.liked)}同是悬疑惊悚片。", f"Like {self.title(pick.liked)}, which you liked, it's a mystery thriller.", *self.ranked(pick))]
        return []

    def time(self, film: Record, *, same: bool = False) -> Sentence:
        claim, m, cap = self.length(film), film.minutes, self.cap
        if same:
            return self.say(f"片长也是 {m} 分钟。", f"It runs {m} minutes as well.", claim)
        if cap is None:
            return self.say(f"片长 {m} 分钟。", f"It runs {m} minutes.", claim)
        return self.say((f"{m} 分钟，{'刚好' if cap - m <= 15 else '也'}在你留的 {cap} 分钟里。", f"片长 {m} 分钟，没有超过你留的 {cap} 分钟。"),
                        (f"It runs {m} minutes, inside the {cap} you set aside.", f"At {m} minutes, it fits into the {cap} you have."), claim)

    def standing(self, lead: Pick, other: Pick) -> list[Sentence]:
        """Why one comes before the other, and only by what was really different in the ranking."""
        first, second = self.title(lead.film), self.title(other.film)
        if lead.near and not other.near:
            return [self.say(f"你喜欢的那种前后呼应，它的资料里没有提到，有没有我说不准，所以排在{first}后面。",
                             f"Its notes don't mention the kind of early detail you like. I can't say whether it has any, so it comes after {first}.",
                             self.silent(other.film), *self.ranked(lead), *self.ranked(other))]
        both = f"v3.{lead.film.id}.ranking", f"v3.{other.film.id}.ranking"
        apart = [name for name in {**lead.parts, **other.parts} if lead.parts.get(name) != other.parts.get(name)]
        if not lead.liked:
            said = self.say("眼下没有可以参考的喜欢，先后不代表高下。", "There's no like to go by right now, so neither is ahead of the other.", *self.ranked(lead), *self.ranked(other))
        elif lead.score == other.score:
            said = self.say("按现有资料，这两部排不出高下。", "On what I have, the two come out level.",
                            self.claim("ranking", f"{first}和{second}的排序结果相同，先后不代表高下。", f"{first} and {second} came out level, so the order does not say which is better.", *both))
        elif apart == ["minutes"] and lead.liked == other.liked:
            ref = self.title(lead.liked)
            said = self.say(f"{first}排在前面，只因为片长更接近你点过喜欢的{ref}。", f"{first} is ahead only because its length is closer to that of {ref}, which you liked.",
                            self.claim("ranking", f"{first}的片长比{second}更接近你点过喜欢的{ref}，排序只差在这里。",
                                       f"The length of {first} is closer to that of {ref}, which you liked, than that of {second}. Nothing else set them apart.", *both, f"like.{lead.liked.id}"))
        else:
            said = self.say(f"按类型、年份和片长算，{first}离你点过喜欢的作品更近，所以排在前面。", f"Going by genre, year and length, {first} is closer to what you liked, so it comes first.",
                            self.claim("ranking", f"{first}和你点过喜欢的作品在类型、年份、片长上更接近。", f"{first} is closer to what you liked in genre, year and length.", *both,
                                       *(f"like.{code}" for code in sorted({lead.liked.id, other.liked.id}))))
        paces = {one.film.pacing: self.title(one.film) for one in (lead, other)} if self.told else {}
        if {"slow", "fast"} != paces.keys():
            return [said]
        return [said, self.say(f"想慢慢看就选{paces['slow']}，想快点进正题就选{paces['fast']}。",
                               f"Go for {paces['slow']} if you feel like taking it slow, or {paces['fast']} if you'd rather get going.", self.pace(lead.film), self.pace(other.film))]

    # The answers

    def reply(self) -> list[Sentence]:
        if not self.picks:
            return self.nothing()
        lead = self.picks[0]
        name, level = self.title(lead.film), len(self.picks) > 1 and lead.score == self.picks[1].score
        opener = self.say(*(((f"可以从{name}看起。", f"不妨先看{name}。"), (f"You could start with {name}.", f"{name} would be one to begin with.")) if level else
                            ((f"今晚我会先挑{name}。", f"今晚我推荐{name}。"), (f"Tonight I'd start with {name}.", f"My pick for tonight is {name}."))), *self.ranked(lead))
        return [opener, *self.story(lead), *self.link(lead), self.time(lead.film)]

    def alternative(self) -> list[Sentence] | None:
        if len(self.picks) < 2:
            return None
        lead, other = self.picks[:2]
        name = self.title(other.film)
        return [self.say((f"那就看{name}。", f"另一部是{name}。"), (f"Then there's {name}.", f"The other one is {name}."), *self.ranked(other)),
                *self.story(other, other=True), *self.link(other, other=True), *self.standing(lead, other), self.time(other.film, same=other.film.minutes == lead.film.minutes)]

    def why(self) -> list[Sentence]:
        """To "why not the other one?"."""
        if not self.picks:
            return self.nothing()
        if len(self.picks) == 1:
            return [self.say("符合条件的只有这一部。", "It's the only one that fits what you asked for.", *self.ranked(self.picks[0]))]
        lead, other = self.picks[:2]
        first, second = self.title(lead.film), self.title(other.film)
        if not lead.near or other.near:
            return self.standing(lead, other)
        both = []
        if self.tonight:
            both = [self.say(f"今晚{first}和{second}都够快。", f"Both {first} and {second} are quick enough for tonight.", self.pace(lead.film), self.pace(other.film))]
        return [*both, self.say(f"差别在你喜欢的那种前后呼应：{first}的资料里有，{second}的资料里没有提到，有没有我说不准。",
                                f"The difference is the kind of early detail you like. The notes on {first} have it. Those on {second} don't mention it, so I can't say.",
                                self.echoes(lead.film), self.silent(other.film)),
                self.say(f"在这一点上，{first}也和你点过喜欢的{self.title(lead.near)}标注相同，所以排在前面。",
                         f"On that point {first} also has the same label as {self.title(lead.near)}, which you liked, so it comes first.", *self.ranked(lead))]

    def hush(self) -> list[Sentence]:
        """To "no spoilers". The writer is a quiet one by then."""
        if not self.picks:
            return self.nothing()
        lead = self.picks[0]
        scene = self.scene(lead.film)
        if scene is None:
            return [self.say("好。情节我手上没有能用的资料，本来也不会乱说。", "Sure. I have no notes on the story that I could use, and I wouldn't make any up.",
                             self.missing(lead.film) if self.told else self.bare(lead))]
        opening = scene.opening[0]
        return [self.say(f"好，{self.title(lead.film)}我只说开场：{opening}。", f"Sure. This is all I'll say about {self.title(lead.film)}: {opening}.", self.plot(lead.film)),
                *(self.link(lead) if self.taste else ()), self.say("后面怎么走，留给你自己看。", "The rest is for you to find out.")]

    def nothing(self) -> list[Sentence]:
        """Which condition stands in the way is said, and it is for the user to drop it. No film is named."""
        pace = self.tonight and eligible({**self.state, "tonight": False})
        length = self.cap is not None and eligible({**self.state, "max_minutes": None})
        if pace:
            return [self.say("你今晚不想看慢热的，可眼下没有哪部能确认节奏够快，我就先不硬推了。", "You don't want a slow burn tonight, but right now I can't confirm the pace of any film, so I'd rather not push one on you.",
                             self.claim("filter", "", "", "r9.tonight")),
                    self.say("如果慢一点也可以，告诉我，我再重新挑。", "If a slower one would be fine after all, tell me and I'll choose again.")]
        if length:
            return [self.say(f"{self.cap} 分钟以内没有符合条件的片子。", f"Nothing that fits runs within {self.cap} minutes.", self.claim("filter", "", "", "manual.max_minutes")),
                    self.say("如果时间能放宽一些，告诉我，我再重新挑。", "If you have a little more time, tell me and I'll choose again.")]
        return [self.say("眼下没有符合条件的片子。", "Nothing fits right now."), self.say("换个条件的话，我再重新挑。", "If you change what you're after, I'll choose again.")]


ANSWERS: Mapping[str, Callable[[_Writer], list[Sentence] | None]] = {
    "pick": _Writer.reply, "alternative": _Writer.alternative, "other": lambda writer: writer.alternative() or writer.why(), "why": _Writer.why, "hush": _Writer.hush}


def write(state: Mapping[str, Any], ranked: Mapping[str, Any], locale: str, answer: str = "pick", *, seed: int = 0, quiet: bool = False) -> list[Sentence] | None:
    """One answer as sentences with their claims, for checks and for the table in the document."""
    if locale not in LOCALES or type(seed) is not int or seed < 0:
        raise ValueError("no such language or wording")
    return ANSWERS[answer](_Writer(state, verify(state, ranked), locale, seed, quiet or answer == "hush"))


def render(state: Mapping[str, Any], ranked: Mapping[str, Any], locale: str, answer: str = "pick", *, seed: int = 0, quiet: bool = False) -> dict[str, Any]:
    """An answer in the shape that the page gets. `alternative` always goes with `pick`, and to any other question `reply` is the answer."""
    said = write(state, ranked, locale, answer, seed=seed, quiet=quiet) or []
    other = (write(state, ranked, locale, "alternative", seed=seed, quiet=quiet) if answer == "pick" else None) or []
    order, glue = list(ranked["order"]), "" if locale == "zh-CN" else " "
    claims = dict.fromkeys(claim for sentence in (*said, *other) for claim in sentence.claims) if order else ()
    return {"snapshot": SNAPSHOT, "order": order, "lead": order[0] if order else None, "reply": glue.join(one.text for one in said),
            "alternative": glue.join(one.text for one in other) or None,
            "basis": [{"kind": one.kind, "text": one.text, "refs": list(one.refs)} for one in sorted(claims, key=lambda one: KINDS.index(one.kind))]}


def render_trial(state: Mapping[str, Any], ranked: Mapping[str, Any], locale: str) -> dict[str, Any]:
    """The agreed interface. Raises Withheld where the list does not belong to this state, and then it has to be made again."""
    return render(state, ranked, locale)


def waiting(locale: str) -> dict[str, Any]:
    """In the same shape, what a page can show while the list is made again. It tells nothing of the old one."""
    said = {"zh-CN": "刚才的结果已经不能用了，我需要重新挑一遍。", "en": "The last result no longer holds, so I need to choose again."}[locale]
    return {"snapshot": SNAPSHOT, "order": [], "lead": None, "reply": said, "alternative": None, "basis": []}
