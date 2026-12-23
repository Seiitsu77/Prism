"""Groups of films by how many Wikimedia projects have a page about them, each with a number of its own.

A plan names the groups, how each is divided among the years of release, and what else a film of a group needs.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Band = tuple[int, "int | None"]  # From, to. The last one can be open.


@dataclass(frozen=True)
class Eligibility:
    """The statements a film needs, by the ids of their properties. What the values mean does not matter, so another
    vocabulary of genres never changes which films qualify."""
    all_of: tuple[str, ...] = ()
    any_of: tuple[tuple[str, ...], ...] = ()  # At least one of each.
    at_least: int = 0  # So many
    of: tuple[str, ...] = ()  # of these.

    def __post_init__(self) -> None:
        names = (*self.all_of, *(name for some in self.any_of for name in some), *self.of)
        for valid, rule in (
            (names, "at least one property"),
            (all(isinstance(name, str) and re.fullmatch(r"P[1-9][0-9]*", name) for name in names), "ids like P136"),
            (all(self.any_of), "no empty list in any_of"),
            (len(set(self.of)) == len(self.of), "no property twice in of"),
            (type(self.at_least) is int and bool(self.of) == (0 < self.at_least <= len(self.of)),
             "at_least and of together, and no more than there are"),
        ):
            if not valid:
                raise ValueError(f"eligibility: expected {rule}")

    def met(self, has: Callable[[str], bool]) -> bool:
        return (all(map(has, self.all_of)) and all(any(map(has, some)) for some in self.any_of)
                and sum(map(has, self.of)) >= self.at_least)


@dataclass(frozen=True)
class Group:
    pages: Band
    films: int
    eligibility: Eligibility | None = None

    def __post_init__(self) -> None:
        low, high = self.pages
        if type(self.films) is not int or self.films < 1 or low < 0 or high is not None and high < low:
            raise ValueError("groups: expected at least 1 film in each, and ranges like 1-2 or 30-")


@dataclass(frozen=True)
class Plan:
    groups: tuple[Group, ...]
    uniform_percent: int
    cap_percent: int
    undecided: tuple[Band, ...]  # The groups whose rule is only a proposal. No films are fetched by such a plan.


def read_plan(path: Path) -> Plan:
    """A misspelled key would silently drop a rule, so nothing unknown is accepted."""
    try:
        plan = _only(json.loads(path.read_bytes()), "groups", "uniform_percent", "cap_percent", optional=("about",))
        groups, undecided = [], []
        for found in plan["groups"]:
            found = _only(found, "pages", "films", optional=("eligibility",))
            pages, rule = band(found["pages"]), found.get("eligibility")
            if rule is not None:
                rule = _only(rule, "decided", optional=("all_of", "any_of", "at_least", "of"))
                if rule.pop("decided") is not True:
                    undecided.append(pages)
                rule = Eligibility(all_of=_names(rule.get("all_of", [])), any_of=tuple(map(_names, rule.get("any_of", []))),
                                   at_least=rule.get("at_least", 0), of=_names(rule.get("of", [])))
            groups.append(Group(pages, found["films"], rule))
        return Plan(tuple(groups), plan["uniform_percent"], plan["cap_percent"], tuple(undecided))
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{path} is not a usable plan: {exc}") from None


def _only(found: Any, *required: str, optional: tuple[str, ...] = ()) -> dict[str, Any]:
    if not isinstance(found, dict) or not set(required) <= found.keys() <= {*required, *optional}:
        raise ValueError(f"expected an object with {', '.join(required)}"
                         + (f", and maybe {', '.join(optional)}" if optional else ""))
    return dict(found)


def _names(found: Any) -> tuple[str, ...]:
    if not isinstance(found, list):
        raise ValueError("eligibility: expected lists of properties")
    return tuple(found)


def band(text: str) -> Band:
    found = re.fullmatch(r"([0-9]{1,4})(-([0-9]{1,4})?)?", text)
    if not found:
        raise ValueError("expected a range like 1-2, a number, or 30- for everything from there")
    return int(found[1]), int(found[3]) if found[3] else None if found[2] else int(found[1])


def band_name(pages: Band) -> str:
    low, high = pages
    return f"{low}+" if high is None else str(low) if low == high else f"{low}-{high}"


def within(number: int, pages: Band) -> bool:
    return pages[0] <= number and (pages[1] is None or number <= pages[1])


def weights(sizes: Sequence[int], uniform_percent: int) -> list[int]:
    """How a group is divided among its cells: so much of it equally, and the rest by how many candidates each has."""
    return [uniform_percent * sum(sizes) + (100 - uniform_percent) * len(sizes) * size for size in sizes]


def allocate(films: int, shares: Sequence[int], limits: Sequence[int]) -> list[int]:
    """Whole numbers in these proportions, none above its limit. What is above goes to the others, in the same
    proportions. Together they are `films`, or less if all are at their limits. Only integers, so that the result
    is the same everywhere."""
    given, open_ = [0] * len(shares), set(range(len(shares)))
    while open_:
        whole = sum(shares[n] for n in open_)
        full = {n for n in open_ if films * shares[n] >= limits[n] * whole}
        if not full:
            break
        for n in full:
            given[n] = limits[n]
        films -= sum(limits[n] for n in full)
        open_ -= full
    if open_:
        for n in open_:
            given[n] = films * shares[n] // whole
        left = films - sum(given[n] for n in open_)
        for n in sorted(open_, key=lambda n: (-(films * shares[n] % whole), n))[:left]:
            given[n] += 1
    return given
