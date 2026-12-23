"""Which films to fetch: the queries that find candidates, and the check of each one that was fetched.

Nothing here looks at how popular a film is. The candidates of a range of years are put into an order that
depends only on the seed and on their ids, and the first ones that pass the check are taken.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, fields
from datetime import date, timedelta
from typing import Any

CHINESE = ("zh-hans", "zh-cn", "zh-sg", "zh-my", "zh", "zh-hant", "zh-tw", "zh-hk", "zh-mo")
FILM = ("Q11424", "Q24869", "Q29168811")  # Film, feature film, animated feature film.
NOT_A_FEATURE = ("Q24862", "Q506240", "Q21191270")  # Short film, television film, television series episode.
_SECONDS = {"Q11574": 1, "Q7727": 60, "Q25235": 3600}  # Second, minute, hour.
_ENTITY = "http://www.wikidata.org/entity/"
_PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""


@dataclass(frozen=True)
class Selection:
    """Everything that decides what ends up in the file. A run can only be resumed with the same."""
    snapshot: str
    as_of: date  # The day the run started. Films released later do not count as released.
    count: int  # Films in the file, those of `previous` included. 0: only those of `previous`.
    years: tuple[tuple[int, int], ...]
    seed: str = "1"
    include: tuple[str, ...] = FILM
    exclude: tuple[str, ...] = NOT_A_FEATURE
    min_minutes: int = 40
    require_chinese: bool = False
    require_properties: tuple[str, ...] = ()
    languages: tuple[str, ...] = (*CHINESE, "mul", "en")
    page_size: int = 5000
    # Ids that an earlier file used. They are fetched first, and keep their ids whatever became of them.
    previous: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name, valid, rule in (
            ("snapshot", re.fullmatch(r"wikidata-[0-9A-Za-z._-]{1,80}", self.snapshot), "like wikidata-2027-01-15"),
            ("count", self.count > 0 or self.count == 0 and self.previous, "at least 1"),
            ("count", not self.count or self.count >= len(self.previous), "at least the number of previous films"),
            ("years", self.years or not self.count, "at least one range"),
            ("years", all(1870 <= a <= b <= self.as_of.year for a, b in self.years), f"1870 to {self.as_of.year}"),
            ("years", all(a[1] < b[0] for a, b in zip(self.years, self.years[1:])), "in order, without overlaps"),
            ("include", self.include, "at least one class"),
            ("include", not set(self.include) & set(self.exclude), "none that is excluded too"),
            ("exclude", len(self.include) + len(self.exclude) <= 50, "at most 50 classes, those of include counted too"),
            ("min_minutes", self.min_minutes >= 0, "0 or more"),
            ("page_size", 1 <= self.page_size <= 10000, "1 to 10000"),
            ("languages", all(re.fullmatch(r"[a-z]{2,}(-[a-z0-9]+)*", code) for code in self.languages), "codes like ja"),
            ("previous", len(set(self.previous)) == len(self.previous), "without repeated ids"),
            *((name, all(re.fullmatch(rf"{letter}[1-9][0-9]*", value) for value in getattr(self, name)),
               f"ids like {letter}42")
              for name, letter in (("include", "Q"), ("exclude", "Q"), ("previous", "Q"), ("require_properties", "P"))),
        ):
            if not valid:
                raise ValueError(f"{name}: expected {rule}")

    def as_json(self) -> dict[str, Any]:
        def plain(value: Any) -> Any:
            return value.isoformat() if isinstance(value, date) else (
                [plain(v) for v in value] if isinstance(value, tuple) else value)
        return {field.name: plain(getattr(self, field.name)) for field in fields(self)}

    def in_order(self, ids: Iterable[str]) -> list[str]:
        return sorted(ids, key=lambda qid: (hashlib.sha256(f"{self.seed}:{qid}".encode()).digest(), qid))


def subclasses_query(classes: Collection[str]) -> str:
    return f"""{_PREFIXES}SELECT DISTINCT ?item WHERE {{
  VALUES ?root {{ {' '.join(f'wd:{c}' for c in classes)} }}
  ?item wdt:P279* ?root .
}}"""


def candidates_query(selection: Selection, year: int, after: int) -> str:
    """One page of the films with a release date in that year, by the number in their ids."""
    end = min(date(year + 1, 1, 1), selection.as_of + timedelta(days=1))
    excluded = f"""
  FILTER NOT EXISTS {{ VALUES ?other {{ {' '.join(f'wd:{c}' for c in selection.exclude)} }} ?item wdt:P31 ?other . }}"""
    return f"""{_PREFIXES}SELECT DISTINCT ?item ?number WHERE {{
  VALUES ?class {{ {' '.join(f'wd:{c}' for c in selection.include)} }}
  ?item wdt:P31 ?class ; wdt:P577 ?date .
  FILTER(?date >= "{year:04}-01-01T00:00:00Z"^^xsd:dateTime && ?date < "{end}T00:00:00Z"^^xsd:dateTime){
        excluded if selection.exclude else ''}
  BIND(xsd:integer(STRAFTER(STR(?item), "entity/Q")) AS ?number)
  FILTER(?number > {after})
}}
ORDER BY ?number
LIMIT {selection.page_size}"""


def item_id(value: Any) -> str | None:
    """The id in a query result, such as http://www.wikidata.org/entity/Q42."""
    found = re.fullmatch(re.escape(_ENTITY) + r"(Q[1-9][0-9]*)", value) if isinstance(value, str) else None
    return found and found[1]


def values(entity: dict[str, Any], property_: str) -> Iterator[Any]:
    """The known values that count: the preferred ones if there are any, and never the deprecated ones."""
    claims = [c for c in entity["claims"].get(property_, ()) if c.get("rank") != "deprecated"]
    preferred = [c for c in claims if c.get("rank") == "preferred"]
    for claim in preferred or claims:
        if claim["mainsnak"].get("snaktype") == "value":
            yield claim["mainsnak"]["datavalue"]["value"]


def why_not(entity: dict[str, Any], selection: Selection, excluded: Collection[str]) -> str | None:
    """Queries see an older copy and cannot see everything, so what was fetched decides."""
    classes = {value["id"] for value in values(entity, "P31")}
    if classes.isdisjoint(selection.include):
        return "not_a_film"
    if not classes.isdisjoint(excluded):
        return "excluded_class"
    released = [day for value in values(entity, "P577") if (day := _released(value, selection.as_of))]
    if not released:
        return "not_known_to_be_released"
    if not any(first <= min(released) <= last for first, last in selection.years):
        return "first_released_in_another_year"
    minutes = [m for value in values(entity, "P2047") if (m := _minutes(value)) is not None]
    if minutes and max(minutes) < selection.min_minutes:
        return "too_short"
    if selection.require_chinese and not has_chinese_label(entity):
        return "no_chinese_label"
    if any(next(values(entity, name), None) is None for name in selection.require_properties):
        return "lacks_a_required_property"
    return None


def has_chinese_label(entity: dict[str, Any]) -> bool:
    return any(code in entity["labels"] for code in CHINESE)


def _released(value: dict[str, Any], as_of: date) -> int | None:
    """The year of a date that has certainly passed. A date can be as vague as a century, or only a year."""
    found = re.match(r"\+0*([1-9][0-9]{0,3})-([0-9]{2})-([0-9]{2})T", value["time"])
    if not found or value["precision"] < 9:
        return None
    known = {9: 1, 10: 2}.get(value["precision"], 3)
    moment, today = tuple(map(int, found.groups()))[:known], (as_of.year, as_of.month, as_of.day)[:known]
    return moment[0] if moment < today or known == 3 and moment == today else None


def _minutes(value: dict[str, Any]) -> float | None:
    seconds = _SECONDS.get(value["unit"].rpartition("/")[2])
    return float(value["amount"]) * seconds / 60 if seconds else None
