"""An evening with the 6C trial, on the server's side. All of it is invented and in memory.

Who confirmed what, for how long and in which session is kept and checked by the desk of 6B, and so is everything about
answers that come too late. New here are the group, which the desk is given and which no list may choose, and the script.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from tests.agent import phase6b_session as before
from tests.agent import phase6c_advisor as advisor
from tests.agent.phase6c_advisor import Withheld
from tests.agent.phase6c_cases import VARIANTS

# Fixed lines for tests. That they are answered says nothing about any other way to put them.
SCRIPT = {
    "zh-CN": {"今晚看什么？": "pick", "没有点赞，为什么也推荐它？": "why", "那另一部呢？": "other", "别剧透": "hush", "我不在意伏笔了": "taste", "今晚可以慢一点": "tonight"},
    "en": {"What should I watch tonight?": "pick", "I haven't liked anything, so why this one?": "why", "And the other one?": "other", "No spoilers, please": "hush",
           "I don't care about foreshadowing any more": "taste", "Slower is fine tonight": "tonight"},
}
# What was taken back is not named again.
PREFACE = {"taste": {"zh-CN": "好，这一点不算了，我重新挑过。", "en": "Sure, I've dropped that and chosen again. "}, "tonight": before.PREFACE["slower"]}


class Desk(before.Desk):
    """`rank` is the other module: it gets a state and a group and gives a list. One desk serves one group."""

    def __init__(self, rank: Callable[[Mapping[str, Any], str], Mapping[str, Any]], variant: str, *, within: float = 5.0) -> None:
        if variant not in VARIANTS:
            raise ValueError("no such group")
        super().__init__(lambda state: rank(state, variant), within=within)
        self.variant = variant

    def _render(self, state: Mapping[str, Any], ranked: Mapping[str, Any], locale: str, answer: str, **how: Any) -> dict[str, Any]:
        return advisor.render(state, ranked, locale, self.variant, answer, **how)

    def say(self, session: str, text: str, locale: str, *, seed: int = 0) -> dict[str, Any]:
        """One line of the script. Anything else is a KeyError, because nothing here reads language."""
        meant = SCRIPT[locale][text]
        try:
            if meant == "hush":
                self._session(session).quiet = True
            if meant not in PREFACE:
                return self.ask(session, locale, meant, seed=seed)
            self.undo(session, meant)  # Only this. Whatever else was confirmed stays, and a like does not come back.
            said = self.ask(session, locale, seed=seed)
            return {**said, "reply": PREFACE[meant][locale] + said["reply"]}
        except Withheld:
            return advisor.waiting(locale)
