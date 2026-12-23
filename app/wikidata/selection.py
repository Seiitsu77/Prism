"""Which films to fetch: the queries that find candidates, and the check of each one that was fetched.

The candidates are divided into strata, by the years of their release, by how many Wikimedia projects have a page
about them, or by both. Those of a stratum are put into an order that depends only on the seed and on their ids, and
the first ones that pass the check are taken.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, fields, is_dataclass
from datetime import date, timedelta
from typing import Any

from app.wikidata.groups import Band, Eligibility, Group, band_name, within

CHINESE = ("zh-hans", "zh-cn", "zh-sg", "zh-my", "zh", "zh-hant", "zh-tw", "zh-hk", "zh-mo")
FILM = ("Q11424", "Q24869", "Q29168811")  # Film, feature film, animated feature film.
NOT_A_FEATURE = ("Q24862", "Q506240", "Q21191270")  # Short film, television film, television series episode.
# Pornographic film, pornography. No setting turns this off.
PORNOGRAPHIC = ("Q185529", "Q291")
# Filed below those, and nobody has checked yet whether rightly. Left out as well until somebody has, whatever
# Wikidata files them under by then, and listed on their own.
PENDING = ("Q2292320", "Q141693752")
# A subject or genre whose English name has a word that begins like this is shown to a person before the public
# sees the film. It is not a reason to leave the film out.
SENSITIVE = ("child abuse", "child grooming", "child molest", "child pornography", "child sexual", "domestic abuse",
             "emotional abuse", "erotic", "hentai", "human trafficking", "incest", "paedophil", "pedophil", "porn",
             "psychological abuse", "rape", "self-harm", "sex abuse", "sex trafficking", "sexual abuse",
             "sexual assault", "sexual exploitation", "sexual harassment", "sexual slavery", "sexual violence",
             "spousal abuse", "spouse abuse", "suicid", "torture")
# How many Wikimedia projects have a page: from, to. Nearly all of these pages are Wikipedia articles.
VISIBILITY = ((0, 0), (1, 2), (3, 9), (10, 29), (30, None))
# These end in "wiki" like the Wikipedias, and are none.
_NO_WIKIPEDIA = frozenset(("commonswiki", "wikidatawiki", "specieswiki", "metawiki", "mediawikiwiki", "sourceswiki",
                           "incubatorwiki", "foundationwiki", "outreachwiki", "wikimaniawiki", "wikifunctionswiki"))
_SECONDS = {"Q11574": 1, "Q7727": 60, "Q25235": 3600}  # Second, minute, hour.
_ENTITY = "http://www.wikidata.org/entity/"
_PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
PREFIX wikibase: <http://wikiba.se/ontology#>
"""


@dataclass(frozen=True)
class Stratum:
    name: str
    years: tuple[tuple[int, int], ...]
    pages: Band | None = None
    eligibility: Eligibility | None = None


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
    # Of the names of people, genres and so on. The titles of the films are kept in all languages.
    languages: tuple[str, ...] = (*CHINESE, "mul", "en")
    pornographic: tuple[str, ...] = PORNOGRAPHIC
    pending: tuple[str, ...] = PENDING
    sensitive: tuple[str, ...] = SENSITIVE
    # Without these, every range of years is a stratum. With them, each of these is one, over all the years.
    visibility: tuple[Band, ...] = ()
    # Or these, each with its own number of films. Every range of years in a group is a stratum then. This much of
    # a group is divided equally among the years, and the rest by how many candidates they have. No stratum gives
    # more than so much of its candidates. Films with a sensitive subject do not count, and go into another file.
    groups: tuple[Group, ...] = ()
    uniform_percent: int = 50
    cap_percent: int = 80
    # These two only decide how many requests it takes, not which films are found.
    years_per_query: int = 10
    page_size: int = 50_000
    # Ids that an earlier file used. They are fetched first, and keep their ids whatever became of them.
    previous: tuple[str, ...] = ()
    # Ids that must not get into this file, because they are in another one.
    avoid: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        bands = sorted((group.pages for group in self.groups), key=lambda pages: pages[0])
        for name, valid, rule in (
            ("snapshot", re.fullmatch(r"wikidata-[0-9A-Za-z._-]{1,80}", self.snapshot), "like wikidata-2027-01-15"),
            ("count", self.count > 0 or self.count == 0 and self.previous, "at least 1"),
            ("count", not self.count or self.count >= len(self.previous), "at least the number of previous films"),
            ("years", self.years or not self.count, "at least one range"),
            ("years", all(1870 <= a <= b <= self.as_of.year for a, b in self.years), f"1870 to {self.as_of.year}"),
            ("years", all(a[1] < b[0] for a, b in zip(self.years, self.years[1:])), "in order, without overlaps"),
            ("include", self.include, "at least one class"),
            ("include", not set(self.include) & set(self.exclude), "none that is excluded too"),
            ("exclude", len(self.include) + len(self.exclude) + len(self.pornographic) + len(self.pending) <= 50,
             "fewer classes, at most 50 with all others"),
            ("visibility", all(0 <= a and (b is None or a <= b) for a, b in self.visibility), "ranges like 1-2 or 30-"),
            ("visibility", all(a[1] is not None and a[1] < b[0] for a, b in zip(self.visibility, self.visibility[1:])),
             "in order, without overlaps"),
            ("groups", all(a[1] is not None and a[1] < b[0] for a, b in zip(bands, bands[1:])), "no overlaps"),
            ("groups", not (self.groups and (self.visibility or self.previous)), "neither visibility nor previous films"),
            ("count", not self.groups or self.count == sum(g.films for g in self.groups), "the sum of all groups"),
            ("uniform_percent", type(self.uniform_percent) is int and 0 <= self.uniform_percent <= 100, "0 to 100"),
            ("cap_percent", type(self.cap_percent) is int and 1 <= self.cap_percent <= 100, "1 to 100"),
            ("years_per_query", self.years_per_query >= 1, "at least 1"),
            ("min_minutes", self.min_minutes >= 0, "0 or more"),
            ("page_size", 1 <= self.page_size <= 100_000, "1 to 100000"),
            ("languages", all(re.fullmatch(r"[a-z]{2,}(-[a-z0-9]+)*", code) for code in self.languages), "codes like ja"),
            ("previous", len(set(self.previous)) == len(self.previous), "without repeated ids"),
            ("previous", not set(self.previous) & set(self.avoid), "no film that is to be avoided"),
            ("sensitive", all(word.strip() for word in self.sensitive), "words"),
            *((name, all(re.fullmatch(rf"{letter}[1-9][0-9]*", value) for value in getattr(self, name)),
               f"ids like {letter}42")
              for name, letter in (("include", "Q"), ("exclude", "Q"), ("previous", "Q"), ("avoid", "Q"),
                                   ("pending", "Q"), ("require_properties", "P"))),
        ):
            if not valid:
                raise ValueError(f"{name}: expected {rule}")

    def as_json(self) -> dict[str, Any]:
        def plain(value: Any) -> Any:
            if is_dataclass(value):
                return {field.name: plain(getattr(value, field.name)) for field in fields(value)}
            return value.isoformat() if isinstance(value, date) else (
                [plain(v) for v in value] if isinstance(value, tuple) else value)
        return plain(self)

    def strata(self) -> list[Stratum]:
        if not self.count:
            return []
        if self.groups:
            return [Stratum(f"{band_name(group.pages)} pages, {first}-{last}", ((first, last),), group.pages, group.eligibility)
                    for group in self.groups for first, last in self.years]
        if not self.visibility:
            return [Stratum(f"{first}-{last}", ((first, last),)) for first, last in self.years]
        return [Stratum(f"{band_name((low, high))} pages", self.years, (low, high)) for low, high in self.visibility]

    @property
    def by_pages(self) -> bool:
        return bool(self.visibility or self.groups)

    def in_order(self, ids: Iterable[str]) -> list[str]:
        return sorted(ids, key=lambda qid: (hashlib.sha256(f"{self.seed}:{qid}".encode()).digest(), qid))


def subclasses_query(classes: Collection[str]) -> str:
    """Everything below each of these classes, and the classes themselves."""
    return f"""{_PREFIXES}SELECT DISTINCT ?item ?root WHERE {{
  VALUES ?root {{ {' '.join(f'wd:{c}' for c in classes)} }}
  ?item wdt:P279* ?root .
}}"""


def candidates_query(selection: Selection, first: int, last: int, after: int) -> str:
    """One page of the films with a release date in these years, by the number in their ids."""
    end = min(date(last + 1, 1, 1), selection.as_of + timedelta(days=1))
    excluded = " ".join(f"wd:{c}" for c in (*selection.exclude, *selection.pornographic))
    pages = " ; wikibase:sitelinks ?pages" if selection.by_pages else ""
    return f"""{_PREFIXES}SELECT DISTINCT ?item ?number{' ?pages' if pages else ''} WHERE {{
  VALUES ?class {{ {' '.join(f'wd:{c}' for c in selection.include)} }}
  ?item wdt:P31 ?class ; wdt:P577 ?date{pages} .
  FILTER(?date >= "{first:04}-01-01T00:00:00Z"^^xsd:dateTime && ?date < "{end}T00:00:00Z"^^xsd:dateTime)
  FILTER NOT EXISTS {{ VALUES ?other {{ {excluded} }} ?item wdt:P31 ?other . }}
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


def known(claims: Iterable[dict[str, Any]]) -> bool:
    return any(claim.get("rank") != "deprecated" and claim["mainsnak"].get("snaktype") == "value" for claim in claims)


def stated(entity: dict[str, Any], property_: str) -> list[str]:
    """The entries that any statement names, unless it is known to be wrong. For what must not be overlooked."""
    found = [((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") for c in entity["claims"].get(property_, ())
             if c.get("rank") != "deprecated"]
    return list(dict.fromkeys(v["id"] for v in found if isinstance(v, dict) and isinstance(v.get("id"), str)))


def pornographic(entity: dict[str, Any], classes: Collection[str]) -> list[str]:
    """What says that it is: its class, or its genre. A film about the subject (P921) is something else."""
    return [f"{name} {qid}" for name in ("P31", "P136") for qid in stated(entity, name) if qid in classes]


def is_sensitive(name: str, words: Collection[str]) -> bool:
    return any(re.search(rf"\b{re.escape(word)}", name, re.IGNORECASE) for word in words)


def wikipedias(entity: dict[str, Any]) -> int:
    return sum(site.endswith("wiki") and site not in _NO_WIKIPEDIA for site in entity["sitelinks"])


def first_year(entity: dict[str, Any], as_of: date) -> int | None:
    return min((day for value in values(entity, "P577") if (day := _released(value, as_of))), default=None)


def why_not(entity: dict[str, Any], selection: Selection, stratum: Stratum, excluded: Collection[str],
            explicit: Collection[str], pending: Collection[str]) -> str | None:
    """Queries see an older copy and cannot see everything, so what was fetched decides."""
    if pornographic(entity, explicit):
        return "pornographic"
    if pornographic(entity, pending):
        return "pending_classification"
    classes = {value["id"] for value in values(entity, "P31")}
    if classes.isdisjoint(selection.include):
        return "not_a_film"
    if not classes.isdisjoint(excluded):
        return "excluded_class"
    released = first_year(entity, selection.as_of)
    if released is None:
        return "not_known_to_be_released"
    if not any(first <= released <= last for first, last in stratum.years):
        return "first_released_in_another_year"
    if stratum.pages and not within(len(entity["sitelinks"]), stratum.pages):
        return "other_visibility"
    minutes = [m for value in values(entity, "P2047") if (m := _minutes(value)) is not None]
    if minutes and max(minutes) < selection.min_minutes:
        return "too_short"
    if selection.require_chinese and not has_chinese_label(entity):
        return "no_chinese_label"

    def has(name: str) -> bool:
        return any(map(_is_usable, values(entity, name)))

    if not all(map(has, selection.require_properties)):
        return "lacks_a_required_property"
    return None if stratum.eligibility is None or stratum.eligibility.met(has) else "not_eligible"


def _is_usable(value: Any) -> bool:
    """What refers to an entry has to say which one. Of everything else it is enough that there is a value."""
    if isinstance(value, dict) and value.keys() & {"entity-type", "id"}:
        return isinstance(value.get("id"), str) and re.fullmatch(r"Q[1-9][0-9]*", value["id"]) is not None
    return value is not None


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
