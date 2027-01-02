"""The states of the 6C trial and what the task expects of them. The films are those of 6B, and all of it is invented.

`run_trial` stands in for ml.phase6c_trial.run_trial until both are put together: the list of 6B, and in the group
`direct` a second look at it. It is no part of what is checked here, and the advisor never calls it.
"""
from __future__ import annotations

from collections.abc import Mapping
from itertools import product
from typing import Any, NamedTuple

from tests.agent import phase6b_cases as base
from tests.agent.phase6b_cases import FILMS, INITIAL, REFERENCE, SNAPSHOT

VARIANTS = ("control", "direct")
SWITCHES = ("liked", "taste", "tonight", "evidence")  # In the order of the four digits, which only tests may use.


def state(digits: str) -> dict[str, Any]:
    like, *rest = (digit == "1" for digit in digits)
    return {"liked": [REFERENCE] * like, "max_minutes": INITIAL["max_minutes"], **dict(zip(SWITCHES[1:], rest, strict=True))}


STATES: Mapping[str, dict[str, Any]] = {"".join(digits): state("".join(digits)) for digits in product("01", repeat=4)}


class Expected(NamedTuple):
    control: list[str]
    direct: list[str]
    matches: list[str]  # Of `direct`. In `control` there are none.


# As the task has them. Only for comparison: nothing that ranks, checks or writes may read this.
EXPECTED = {
    "0111": Expected(["b2", "b3"], ["b3", "b2"], ["b3"]),
    "0101": Expected(["b5", "b2", "b3", "b1"], ["b3", "b1", "b5", "b2"], ["b3", "b1"]),
    "0011": Expected(["b2", "b3"], ["b2", "b3"], []),
    "0001": Expected(["b5", "b2", "b3", "b1"], ["b5", "b2", "b3", "b1"], []),
    "0110": Expected([], [], []),
    "0100": Expected(["b5", "b2", "b3", "b1"], ["b5", "b2", "b3", "b1"], []),
    "1111": Expected(["b3", "b2"], ["b3", "b2"], []),
    "1101": Expected(["b1", "b3", "b2", "b5"], ["b1", "b3", "b2", "b5"], []),
}


def run_trial(parts: Mapping[str, Any], state: Mapping[str, Any], variant: str) -> dict[str, Any]:
    """`parts` is what pinned.load gives."""
    made = base.run_trial(parts, state)
    applies = variant == "direct" and not state["liked"] and state["taste"] and state["evidence"]
    matches = [code for code in made["order"] if applies and FILMS[code].narrative == "payoff"]
    return {"snapshot": SNAPSHOT, "variant": variant, "base": made, "order": [*matches, *(code for code in made["order"] if code not in matches)], "matches": matches}
