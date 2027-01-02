"""The 6C trial: somebody who has liked no film has still said what they like. docs/agent/phase6c-advisor.md

`ranked` is a claim as it was in 6B, and now a claim about two things: the list of 6B, which 6B checks, and a second look
at it that puts films with a confirmed taste on record first. Which films those are and where they go is worked out here
from the state and the approved records, and then compared. What does not fit withholds all of it, and nothing is repaired.

Without a like, 6B could not say whether its order was right. Here that order is made again by the module that the
service has for it. That is no second ranking: what comes of it is only held against the one that was given.

The reason "you said you like this, and it is on record for that film" is no likeness to another film and never told as
one. Only for tests. Nothing in app/ knows about it, no model takes any part, and it stores, sends and logs nothing.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any, NamedTuple

from backend.domains.cold_start import ColdStart
from backend.domains.media import Media, Provenance
from backend.domains.ranking import Hit

from tests.agent import phase6b_advisor as before
from tests.agent.phase6b_advisor import CREDIT, KINDS, LOCALES, Claim, Pick, Sentence, Withheld, _must
from tests.agent.phase6b_cases import FILMS, GENRES, INITIAL, REFERENCE, SNAPSHOT, Record
from tests.agent.phase6c_cases import VARIANTS

MODES = ("direct", "reference", "none")
WANTED = "payoff"  # What `taste` stands for in this trial.


# --- What may be relied on -----------------------------------------------------------------------------------------

class Checked(NamedTuple):
    picks: list[Pick]  # In the order that is shown.
    matches: frozenset[str]  # Which of them are in front because of what this person confirmed, and for no other reason.

    @property
    def mode(self) -> str:
        """How the confirmed taste took effect. It does not say what else the order rests on."""
        return "direct" if self.matches else "reference" if any(one.near for one in self.picks) else "none"


def check_state(state: Mapping[str, Any]) -> None:
    before.check_state(state)
    if state["liked"] not in ([], [REFERENCE]) or state["max_minutes"] != INITIAL["max_minutes"]:
        raise ValueError("no state of this trial")


def explored(state: Mapping[str, Any]) -> list[str]:
    """The order without any like, made again from the state alone."""
    filters = {"domain": "movie", "themes": [], "max_minutes": state["max_minutes"]}
    cold = ColdStart(salt=json.dumps(filters, sort_keys=True))
    films = [Media(item_key=one.key, title=one.en, provenance=Provenance(SNAPSHOT), genres=GENRES, release_year=one.year) for one in map(FILMS.get, before.eligible(state))]
    hits = sorted((Hit(film, cold.score(film)) for film in films), key=lambda hit: (-hit.score.value, hit.item.item_key))
    return [hit.item.external_id for hit in cold.rerank(hits)]


def _wanted(film: Record, state: Mapping[str, Any]) -> bool:
    """On record and permitted for ranking. That it is not on record does not mean that the film is without it."""
    known = before._film(film, state["evidence"])
    mark = known.marks.get("narrative")
    return mark is not None and mark.value == WANTED and ("narrative", "ranking") in known.cleared


def verify(state: Mapping[str, Any], ranked: Mapping[str, Any], variant: str) -> Checked:
    """`state` and `variant` are what the server knows. ValueError if they are odd, and Withheld if the list is."""
    check_state(state)
    if variant not in VARIANTS:
        raise ValueError("no such group")
    _must(isinstance(ranked, Mapping) and ranked.keys() == {"snapshot", "variant", "base", "order", "matches"}, "form")
    _must(all(isinstance(ranked[name], list) and all(isinstance(code, str) for code in ranked[name]) for name in ("order", "matches")), "form")
    _must((ranked["snapshot"], ranked["variant"]) == (SNAPSHOT, variant), "list")
    picks = before.verify(state, ranked["base"])
    _must(state["liked"] or [one.film.id for one in picks] == explored(state), "list")
    applies = variant == "direct" and not state["liked"] and state["taste"]
    first = [one for one in picks if applies and _wanted(one.film, state)]
    _must(ranked["matches"] == [one.film.id for one in first], "facts")
    picks = [*first, *(one for one in picks if one not in first)]
    _must(ranked["order"] == [one.film.id for one in picks], "list")
    return Checked(picks, frozenset(ranked["matches"]))


def lookup(ref: str, state: Mapping[str, Any], ranked: Mapping[str, Any]) -> Any:
    """The same places as in 6B. Those that begin with "v3." are in its list, which knows nothing of the second look."""
    return before.lookup(ref, state, ranked["base"])


# --- What is said --------------------------------------------------------------------------------------------------

class _Writer(before._Writer):
    """With a like it speaks as in 6B. What is new is why a film is where it is without one, and how little is said after "no spoilers"."""

    def __init__(self, state: Mapping[str, Any], checked: Checked, locale: str, seed: int, quiet: bool) -> None:
        super().__init__(state, checked.picks, locale, seed, quiet)
        self.matches = checked.matches

    def scene(self, film: Record) -> before.Scene | None:
        return None if self.quiet else super().scene(film)

    def _first(self, pick: Pick) -> bool:
        return pick.film.id in self.matches

    # The claims, in the words of the basis

    def ranked(self, pick: Pick) -> tuple[Claim, ...]:
        if pick.liked:
            return super().ranked(pick)
        name, mark = self.title(pick.film), f"{pick.film.id}.narrative"
        if self._first(pick):
            return (self.claim("ranking", f"你确认过喜欢前后呼应，{name}的叙事标注正是这一项，所以排在没有这项标注的影片前面。这是按你的喜好和它自己的标注排的，没有拿它和别的影片比较（{CREDIT[self.locale]}）。",
                               f"You confirmed that you like early details that matter later, and {name} is labelled as such, so it goes before films without that label. "
                               f"It rests on your taste and on its own label, not on a likeness to another film ({CREDIT[self.locale]}).", "r9.taste", mark),)
        if self.matches:
            return (self.claim("ranking", f"{name}没有这项标注，所以排在有标注的影片后面。", f"{name} does not have that label, so it comes after those that do.", "r9.taste", mark),)
        place = f"v3.{pick.film.id}.ranking"
        if self.taste:
            return (self.claim("ranking", f"{name}排在这里，不是因为点赞，也没有用到你说过的喜好。先后不代表高下。",
                               f"{name} is not placed here because of a like, and the taste you told me about was not used for the order either. So the order does not say which is better.", place, "r9.taste"),)
        return (self.claim("ranking", f"{name}排在这里，不是因为点赞。眼下没有可以参考的点赞，先后不代表高下。",
                           f"{name} is not placed here because of a like. There is none to go by now, so the order does not say which is better.", place),)

    def silent(self, film: Record) -> Claim:
        if film.narrative:
            return super().silent(film)
        return self.claim("content", f"{self.title(film)}没有叙事标注，有没有前后呼应还不知道。", f"{self.title(film)} has no narrative label, so it is not known whether early details matter later.",
                          f"{film.id}.narrative", "r9.taste")

    def level(self, lead: Pick, other: Pick) -> tuple[Claim, ...]:
        """Two films with the same reason to be in front."""
        first, second = self.title(lead.film), self.title(other.film)
        return (self.claim("ranking", f"{first}和{second}都有你喜欢的这项标注，在这一点上没有差别。", f"{first} and {second} both have the label for what you like, so that does not set them apart.",
                           "r9.taste", f"{lead.film.id}.narrative", f"{other.film.id}.narrative"),
                self.claim("ranking", f"{first}和{second}之间沿用原来的次序，这个次序不代表高下。", f"Between them, {first} and {second} keep the order that they had, which does not say which is better.",
                           f"v3.{lead.film.id}.ranking", f"v3.{other.film.id}.ranking"))

    # The sentences

    def story(self, pick: Pick, *, other: bool = False) -> list[Sentence]:
        """After "no spoilers" only how fast it goes, and nothing of how it begins."""
        if not self.quiet:
            return super().story(pick, other=other)
        film = pick.film
        if not self.told:
            return []
        if film.pacing is None:
            return [self.say("它的节奏还没有记录，我就不猜了。", "Its pace isn't on record yet, so I won't guess.",
                             self.claim("content", f"{self.title(film)}没有节奏标注。", f"{self.title(film)} has no label for its pace.", f"{film.id}.pacing"))]
        if self.tonight:
            return [self.say("它节奏够快，今晚不用等它慢慢铺开。", "It moves quickly, so you won't have to wait for it to get going tonight.", self.pace(film))]
        return [self.say(f"它的节奏偏{'快' if film.pacing == 'fast' else '慢'}。", f"Its pace is {'quick' if film.pacing == 'fast' else 'slow'}.", self.pace(film))]

    def link(self, pick: Pick, *, other: bool = False) -> list[Sentence]:
        if self.quiet and not self.told:
            return [] if other else [self.say(f"这次没有用到剧情资料{'，所以照顾不到你喜欢的那种写法' if self.taste else ''}。",
                                              'No notes about the stories were used this time' + (", so I can't go by the kind of storytelling you like." if self.taste else "."), self.bare(pick))]
        if other or not self._first(pick):
            return super().link(pick, other=other)
        detail, claims = self.detail(pick.film), (*self.ranked(pick), self.echoes(pick.film))
        if detail:
            return [self.say((f"你说过喜欢前面留的线索能在后面接上，所以它排在前面。{detail}就值得留心。", f"它排在前面，是因为你说过喜欢前后能接上的线索，不妨留意{detail}。"),
                             (f"You've said you like early clues that pay off later, which is why it's up front. Here, {detail} worth noticing.",
                              f"It's up front because you've said you like early clues that pay off later. Here, {detail} worth keeping in mind."), *claims)]
        last = ("具体是哪一处我先不说。", " I won't say which ones.") if self.quiet else ("", "")
        return [self.say(f"你说过喜欢前面留的线索能在后面接上，它的资料里写着有，所以排在前面。{last[0]}",
                         f"You've said you like early clues that pay off later. Its notes say that it has them, which is why it's up front.{last[1]}", *claims)]

    def standing(self, lead: Pick, other: Pick) -> list[Sentence]:
        if lead.liked:
            return super().standing(lead, other)
        first, claims = self.title(lead.film), (*self.ranked(lead), *self.ranked(other))
        if self._first(lead) and not self._first(other):
            said = self.say(f"你喜欢的那种前后呼应，它的资料里没有提到，有没有我说不准，所以排在{first}后面。",
                            f"Its notes don't mention the kind of early detail you like. I can't say whether it has any, so it comes after {first}.", self.silent(other.film), *claims)
        elif self._first(lead):
            said = self.say("在你喜欢的这一点上，两部的资料写得一样，先后不代表高下。", "On the point that you like, the notes on both say the same, so neither is ahead of the other.", *self.level(lead, other))
        elif self.taste:
            said = self.say("你说过的喜好这次没有用来排先后，所以先后不代表高下。", "The taste you told me about wasn't used for the order this time, so neither is ahead of the other.", *claims)
        else:
            said = self.say("眼下没有点赞可以参考，先后不代表高下。", "There's no like to go by right now, so neither is ahead of the other.", *claims)
        return [said, *super().standing(lead, other)[1:]]  # And which of them is the slower one.

    # The answers

    def reply(self) -> list[Sentence]:
        if not self.picks or not self._first(self.picks[0]):
            return super().reply()
        lead = self.picks[0]
        name, alike = self.title(lead.film), len(self.picks) > 1 and self._first(self.picks[1])
        opener = self.say(*(((f"可以从{name}看起。", f"不妨先看{name}。"), (f"You could start with {name}.", f"{name} would be one to begin with.")) if alike else
                            ((f"那我会先挑{name}。", f"那我推荐{name}。"), (f"I'd start with {name}.", f"My pick would be {name}."))), *self.ranked(lead))
        return [opener, *self.link(lead), *self.story(lead), self.time(lead.film)]

    def other(self) -> list[Sentence]:
        return self.alternative() or super().why()  # There, that there is only one.

    def why(self) -> list[Sentence]:
        """To "I haven't liked anything, so why this one?". About the first film, and only by what did count."""
        if not self.picks:
            return self.nothing()
        lead = self.picks[0]
        name = self.title(lead.film)
        if lead.liked:
            ref = self.title(lead.liked)
            said = [self.say(f"这次其实参考了一个点赞，就是你点过喜欢的{ref}。", f"Actually, one like did count here: {ref}, which you liked.", *self.ranked(lead))]
            if lead.near:
                return [*said, self.say(f"{name}和它的叙事标注相同，也合你说过的喜好。", f"{name} has the same narrative label, and that fits what you've said you like.", *self.ranked(lead), self.echoes(lead.film))]
            return [*said, self.say(f"{name}和它同是悬疑惊悚片。", f"Like that one, {name} is a mystery thriller.", *self.ranked(lead))]
        fits = [self.pace(lead.film)] if self.tonight else []
        if self._first(lead):
            said = [self.say("没有点赞也可以挑。", "It doesn't take a like."), *self.link(lead)]
            if fits:
                said.append(self.say("它节奏也够快，合你今晚的要求。", "It's quick enough for what you want tonight, too.", *fits))
            return [*said, *(self.standing(lead, self.picks[1])[:1] if len(self.picks) > 1 and self._first(self.picks[1]) else ())]
        kept = self.say(f"{name}会在这里，是因为{'节奏够快，片长也' if fits else '片长'}在你留的 {self.cap} 分钟里。",
                        f"{name} is here because {'it moves quickly and ' if fits else 'it '}runs within the {self.cap} minutes you set aside.", *fits, self.length(lead.film))
        if self.taste and not self.told:
            used = self.say("这次没有剧情资料可以用，所以照顾不到你说过的喜好。", "There are no notes about the stories that I could use this time, so I can't go by the taste you told me about.", self.bare(lead))
        elif self.taste:
            used = self.say("你说过的喜好，这次没有用来排先后。", "The taste you told me about wasn't used for the order this time.", *self.ranked(lead))
        else:
            used = self.say("眼下没有点赞，也没有喜好可以参考。", "I have neither a like nor a taste of yours to go by right now.", *self.ranked(lead))
        return [kept, used, self.say("排在第一，不代表它更好。", "Being first doesn't mean that it's the better one.", *self.ranked(lead))]

    def hush(self) -> list[Sentence]:
        """To "no spoilers": how fast, how long and whether it is what they like. The writer is a quiet one by then."""
        if not self.picks:
            return self.nothing()
        lead = self.picks[0]
        return [self.say(f"好，{self.title(lead.film)}的情节我不说。", f"Sure, I'll leave out the story of {self.title(lead.film)}.", *self.ranked(lead)), *self.story(lead), *self.link(lead), self.time(lead.film)]


ANSWERS: Mapping[str, Callable[[_Writer], list[Sentence] | None]] = {
    "pick": _Writer.reply, "alternative": _Writer.alternative, "other": _Writer.other, "why": _Writer.why, "hush": _Writer.hush}


def write(state: Mapping[str, Any], checked: Checked, locale: str, answer: str = "pick", *, seed: int = 0, quiet: bool = False) -> Sequence[Sentence]:
    """One answer as sentences with their claims, for checks and for the table in the document."""
    if locale not in LOCALES or type(seed) is not int or seed < 0:
        raise ValueError("no such language or wording")
    return ANSWERS[answer](_Writer(state, checked, locale, seed, quiet or answer == "hush")) or ()


def render(state: Mapping[str, Any], ranked: Mapping[str, Any], locale: str, variant: str, answer: str = "pick", *, seed: int = 0, quiet: bool = False) -> dict[str, Any]:
    """An answer in the shape that the page gets. `alternative` always goes with `pick`, and to any other question `reply` is the answer."""
    checked = verify(state, ranked, variant)
    said = write(state, checked, locale, answer, seed=seed, quiet=quiet)
    other = write(state, checked, locale, "alternative", seed=seed, quiet=quiet) if answer == "pick" else ()
    order, glue = [one.film.id for one in checked.picks], "" if locale == "zh-CN" else " "
    claims = dict.fromkeys(claim for sentence in (*said, *other) for claim in sentence.claims) if order else ()
    return {"snapshot": SNAPSHOT, "order": order, "lead": order[0] if order else None, "reply": glue.join(one.text for one in said),
            "alternative": glue.join(one.text for one in other) or None,
            "basis": [{"kind": one.kind, "text": one.text, "refs": list(one.refs)} for one in sorted(claims, key=lambda one: KINDS.index(one.kind))],
            "preference_mode": checked.mode}


def render_trial(state: Mapping[str, Any], ranked: Mapping[str, Any], locale: str, variant: str) -> dict[str, Any]:
    """The agreed interface. Raises Withheld where the list does not belong to this state, and then it has to be made again."""
    return render(state, ranked, locale, variant)


def waiting(locale: str) -> dict[str, Any]:
    """In the same shape, what a page can show while the list is made again. It tells nothing of the old one."""
    return {**before.waiting(locale), "preference_mode": "none"}
