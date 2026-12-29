"""An adapter for recommendation-evidence-3, tried out on invented films only. docs/agent/evidence-v3-adapter.md

Nothing in the service uses it, and no setting turns it on. The older evidence stays with KNOWN_EVIDENCE, because this
one has another shape. A row is only a claim about the past: everything that is said is compared with what the server
knows at this moment, and one thing that does not fit withholds all of it. No model takes any part. The rows, the
locators and the scores never leave this module, only finished sentences with the places in the row that they rest on.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as TooLate
from dataclasses import dataclass
from math import fsum, isclose
from time import monotonic
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

VERSION = "recommendation-evidence-3"
NEAR = {"release_year": 3, "minutes": 10}  # What counts as near there. Checked again here.
_BASIS = {"fact": "recorded", "extracted": "text_supported", "inferred": "uncertain"}
_FIELD = {"genres": "genres", "repetition": "genres", "creators": "creators", "studios": "studios", "year": "release_year",
          "minutes": "minutes", "family": "family_id"}

Code = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]{0,63}$")]
Dimension = Literal["theme", "setting", "mood", "pacing", "relationship", "narrative"]
Positive = Annotated[float, Field(gt=0, le=1)]
Share = Annotated[float, Field(ge=0, le=1)]
Pair = Annotated[list[int], Field(min_length=2, max_length=2)]


# --- The shape. Whatever is new or missing is another version ------------------------------------------------------

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Mark(_Strict):
    item_key: str
    snapshot: str
    dimension: Dimension
    value: Code
    origin: Literal["fact", "extracted", "inferred"]
    locator: Code
    method_version: Code


class _Comparison(_Strict):
    dimension: Dimension
    relation: Literal["shared", "different"]
    use: Literal["display_only"]
    candidate: Mark
    reference: Mark
    confidence: Annotated[list[str], Field(min_length=2, max_length=2)]


class _Shared(_Strict):
    genres: list[str] | None = None
    creators: list[str] | None = None
    studios: list[str] | None = None
    family_id: str | None = None
    release_year: Pair | None = None
    minutes: Pair | None = None


class _Structured(_Strict):
    channel: Literal["structured"]
    reference_key: str
    origin: Literal["fact"]
    use: Literal["ranking"]
    contributions: dict[Literal["genres", "repetition", "creators", "studios", "year", "minutes", "family"], Positive]
    repetition_sources: dict[str, list[str]]
    shared: _Shared
    confidence: Literal["observed_fields_only"]


class _Computed(_Strict):
    channel: Literal["semantic", "cf"]
    reference_key: str
    origin: Literal["computed"]
    use: Literal["ranking"]
    space: str
    cosine: Positive
    contributions: dict[Literal["cosine"], Positive]
    confidence: Literal["similarity_only"]


class _Filters(_Strict):
    themes: list[str]
    matched: list[str]
    max_minutes: int | None
    minutes: int | None
    avoided: list[str]


class _Ranking(_Strict):
    strategy: str
    space: str | None
    requested_share: Share
    effective_share: Share
    relevance: Share
    factors: Annotated[list[Annotated[_Structured | _Computed, Field(discriminator="channel")]], Field(max_length=2)]


class _Exploration(_Strict):
    genres: list[str]
    decade: int | None


class _Selection(_Strict):
    method: Literal["families", "mmr-1", "cold-start-1"]
    rank: Annotated[int, Field(ge=1)]
    mmr_penalty: Annotated[float, Field(ge=0)]
    family_id: str | None
    exploration: _Exploration | None


class Evidence(_Strict):
    version: Literal["recommendation-evidence-3"]
    item_key: str
    source: str
    snapshot: str
    filters: _Filters
    ranking: _Ranking
    selection: _Selection
    comparisons: list[_Comparison]


# --- What only the server knows ------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Film:
    """A film that may be shown now, as its record was in the snapshot of the list."""

    title: str  # In the language of the list.
    facts: Mapping[str, Any]  # genres, creators, studios, family_id, release_year, minutes, and labels for the conditions
    marks: Mapping[str, Mark]  # The approved ones, by dimension.
    cleared: frozenset[tuple[str, str]]  # A field, a dimension or "vectors", and "ranking" or "display".


@dataclass(frozen=True)
class Now:
    """Read for this request and for nobody else. A list that is not current any more has none."""

    list_id: str
    snapshot: str
    strategy: str
    space: str | None
    order: tuple[str, ...]
    themes: tuple[str, ...]
    max_minutes: int | None
    avoided: tuple[str, ...]
    likes: frozenset[str]
    films: Mapping[str, Film]


@dataclass(frozen=True)
class Replay:
    """The rows do not say which likes they were made from, and one that is no reference still has a part in the scores."""

    likes: frozenset[str]
    rows: Sequence[Mapping[str, Any]]


@dataclass(frozen=True)
class Statement:
    text: str
    cites: tuple[str, ...]  # Places in the row, for a check by somebody else. Not for the page.


@dataclass(frozen=True)
class Told:
    """The three never mix: `content` had no part in the order of the list."""

    list_id: str
    item_key: str
    ranking: tuple[Statement, ...]
    conditions: tuple[Statement, ...]
    content: tuple[Statement, ...]


class Withheld(Exception):
    """Nothing is said. `reason` is for a log, and names neither films nor people."""

    def __init__(self, reason: Literal["gone", "unavailable", "timeout", "form", "list", "likes", "permission", "facts", "changed"]) -> None:
        super().__init__(reason)
        self.reason = reason


def _must(holds: Any, reason: str) -> None:
    if not holds:
        raise Withheld(reason)


class Adapter:
    """`read` gives the state of now, or None if that list is not current. `produce` replays the ranking for that state.

    `words` has the names of the controlled vocabulary, as (Chinese, English). A value without one is not mentioned.
    """

    def __init__(self, read: Callable[[], Now | None], produce: Callable[[Now], Replay],
                 words: Mapping[str, tuple[str, str]], *, within: float = 0.5, clock: Callable[[], float] = monotonic) -> None:
        self._read, self._produce, self._words, self._within, self._clock = read, produce, words, within, clock
        # Whatever hangs keeps its place here, so that at most two can. The others are then told that it is too late.
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="evidence-v3")

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def explain(self, item_key: str, lang: Literal["zh", "en"] = "zh") -> Told:
        ends = self._clock() + self._within
        now = self._read()
        _must(now is not None, "gone")
        work = self._pool.submit(self._produce, now)
        try:
            replay = work.result(timeout=max(0.0, ends - self._clock()))
        except TooLate:
            work.cancel()
            raise Withheld("timeout") from None
        except Exception:
            raise Withheld("unavailable") from None
        _must(isinstance(replay, Replay), "form")
        _must(replay.likes == now.likes, "likes")
        place, evidence = _parse(replay.rows, now, item_key)
        _check(evidence, now, place)
        told = Told(now.list_id, item_key, tuple(_ranking(evidence, now, self._words, lang)), tuple(_conditions(evidence, now, self._words, lang)),
                    tuple(_content(evidence, now, self._words, lang)))
        # Undoing a like or withdrawing a film takes effect at once, also for a sentence that is ready.
        _must(self._read() == now, "changed")
        _must(self._clock() <= ends, "timeout")
        return told


# --- Checks --------------------------------------------------------------------------------------------------------

def _parse(rows: Sequence[Mapping[str, Any]], now: Now, item_key: str) -> tuple[int, Evidence]:
    """All rows, because a list that came out differently now is not the one on the page."""
    try:
        found = [Evidence.model_validate_json(json.dumps(row, allow_nan=False)) for row in rows]
    except (ValidationError, TypeError, ValueError):
        raise Withheld("form") from None
    _must(tuple(one.item_key for one in found) == now.order and item_key in now.order, "list")
    place = now.order.index(item_key)
    return place, found[place]


def _check(evidence: Evidence, now: Now, place: int) -> None:
    ranking, selection, filters = evidence.ranking, evidence.selection, evidence.filters
    _must(evidence.snapshot == now.snapshot and evidence.source == evidence.item_key.split(":")[1] and selection.rank == place + 1
          and (ranking.strategy, ranking.space) == (now.strategy, now.space)
          and (tuple(filters.themes), filters.max_minutes, tuple(filters.avoided)) == (now.themes, now.max_minutes, now.avoided), "list")
    used = {factor.reference_key for factor in ranking.factors} | {comparison.reference.item_key for comparison in evidence.comparisons}
    counted = {key for factor in ranking.factors if isinstance(factor, _Structured) for keys in factor.repetition_sources.values() for key in keys}
    _must(used | counted <= now.likes and evidence.item_key not in now.likes, "likes")
    _must({evidence.item_key, *used, *counted} <= now.films.keys(), "permission")
    item = now.films[evidence.item_key]
    labels = {*item.facts["labels"]}
    _must(filters.minutes == item.facts["minutes"] and filters.matched == sorted(labels.intersection(filters.themes))
          and (filters.matched or not filters.themes) and (now.max_minutes is None or filters.minutes and filters.minutes <= now.max_minutes)
          and (not now.avoided or labels and labels.isdisjoint(now.avoided)) and selection.family_id == item.facts["family_id"], "facts")
    channels = [factor.channel for factor in ranking.factors]
    _must(len({*channels}) == len(channels) and ranking.effective_share in (0, ranking.requested_share)
          and isclose(ranking.relevance, fsum(v for f in ranking.factors for v in f.contributions.values()), abs_tol=1e-9), "facts")
    for factor in ranking.factors:
        reference = now.films[factor.reference_key]
        if isinstance(factor, _Structured):
            _structured(factor, item, reference, now)
        else:
            _must(factor.space == now.space and isclose(factor.contributions.get("cosine", 0), ranking.effective_share * factor.cosine, abs_tol=1e-9), "facts")
            _must(_may("vectors", "ranking", item, reference), "permission")
    explored = selection.exploration
    _must((explored is not None) == (selection.method == "cold-start-1"), "form")
    if explored:
        year = item.facts["release_year"]
        _must(not ranking.factors and explored.genres == [*item.facts["genres"]] and explored.decade == (year // 10 * 10 if year else None), "facts")
    seen = set()
    for one in evidence.comparisons:
        reference = now.films[one.reference.item_key]
        _must(one.reference.item_key in {factor.reference_key for factor in ranking.factors} and (one.reference.item_key, one.dimension) not in seen, "form")
        seen.add((one.reference.item_key, one.dimension))
        # Exactly the approved ones: the same source, place and method, and not only the same value.
        _must(one.candidate.item_key == evidence.item_key and one.candidate == item.marks.get(one.dimension)
              and one.reference == reference.marks.get(one.dimension) and one.candidate.snapshot == one.reference.snapshot == now.snapshot
              and (one.relation == "shared") == (one.candidate.value == one.reference.value)
              and one.confidence == [_BASIS[one.candidate.origin], _BASIS[one.reference.origin]], "facts")


def _structured(factor: _Structured, item: Film, reference: Film, now: Now) -> None:
    gave, shared = factor.contributions, factor.shared
    # Where a field may not take part in a ranking any more, the list itself has to be made again.
    _must(all(_may(_FIELD[part], "ranking", item, reference) for part in gave), "permission")
    for name in ("genres", "creators", "studios"):
        both = sorted({*item.facts[name]} & {*reference.facts[name]})
        _must((getattr(shared, name) or []) == (both if name in gave else []) and (both or name not in gave), "facts")
    _must((shared.family_id is not None) == ("family" in gave)
          and (shared.family_id is None or shared.family_id == item.facts["family_id"] == reference.facts["family_id"]), "facts")
    for name, part in (("release_year", "year"), ("minutes", "minutes")):
        if (pair := getattr(shared, name)) is not None:
            _must(part in gave and pair == [item.facts[name], reference.facts[name]] and abs(pair[0] - pair[1]) <= NEAR[name], "facts")
    _must({*factor.repetition_sources} == {*(shared.genres or [])} and ("repetition" in gave) == ("genres" in gave), "facts")
    for genre, keys in factor.repetition_sources.items():
        _must(keys == sorted(key for key in now.likes if key in now.films and genre in now.films[key].facts["genres"]), "likes")


def _may(field: str, use: str, *films: Film) -> bool:
    return all((field, use) in film.cleared for film in films)


# --- Sentences -----------------------------------------------------------------------------------------------------

_DIMENSION = {"theme": ("主题", "theme"), "setting": ("设定", "setting"), "mood": ("氛围", "mood"), "pacing": ("节奏", "pacing"),
              "relationship": ("人物关系", "relationship"), "narrative": ("叙事方式", "narrative")}


def _said(values: Sequence[str], words: Mapping[str, tuple[str, str]], lang: str) -> str | None:
    """None unless there is a name for each. A code is not for people to read."""
    if not values or any(value not in words for value in values):
        return None
    return ("、" if lang == "zh" else ", ").join(words[value][lang == "en"] for value in values)


def _titled(film: Film, lang: str) -> str:
    return f"《{film.title}》" if lang == "zh" else f"“{film.title}”"


def _ranking(evidence: Evidence, now: Now, words: Mapping[str, tuple[str, str]], lang: str) -> Iterator[Statement]:
    zh, item = lang == "zh", now.films[evidence.item_key]
    for number, factor in enumerate(evidence.ranking.factors):
        reference, at = now.films[factor.reference_key], f"ranking.factors.{number}"
        liked, cites = _titled(reference, lang), (f"{at}.reference_key", f"{at}.contributions")
        if isinstance(factor, _Computed):
            how = {"semantic": ("内容特征", "what the films are about"), "cf": ("互动数据", "how people interact with them")}[factor.channel][not zh]
            yield Statement(f"按{how}计算，它和你喜欢过的{liked}接近，这也参与了排序。这只是计算结果，不说明剧情相同。" if zh else
                            f"A calculation from {how} puts it close to {liked}, which you liked, and that counted too. It does not say that the stories are alike.",
                            (*cites, f"{at}.cosine", f"{at}.space"))
            continue
        shared = factor.shared
        if not (shared.genres or shared.creators or shared.studios or shared.family_id):
            continue  # Two films of the same year and length have nothing in common that anybody would call a reason.
        for name in ("genres", "creators", "studios", "family_id", "release_year", "minutes"):
            value = getattr(shared, name)
            if value is None or not _may(name, "display", item, reference):
                continue
            text = None
            if name == "genres" and (named := _said(value, words, lang)):
                text = f"它和你喜欢过的{liked}同属{named}类。" if zh else f"Like {liked}, which you liked, it is {named}."
            elif name == "creators":
                text = f"它和你喜欢过的{liked}主创有重合。" if zh else f"It shares some of the people behind {liked}, which you liked."
            elif name == "studios":
                text = f"它和你喜欢过的{liked}制作方有重合。" if zh else f"It shares a studio with {liked}, which you liked."
            elif name == "family_id":
                text = f"它和你喜欢过的{liked}同属一个系列。" if zh else f"It belongs to the same series as {liked}, which you liked."
            elif name == "release_year":
                text = f"它和{liked}年代接近，分别是 {value[0]} 年和 {value[1]} 年。" if zh else f"It is from {value[0]}, and {liked} is from {value[1]}."
            elif name == "minutes":
                text = f"它和{liked}片长接近，分别是 {value[0]} 分钟和 {value[1]} 分钟。" if zh else f"It runs {value[0]} minutes, and {liked} runs {value[1]}."
            if text:
                yield Statement(text, (*cites, f"{at}.shared.{name}"))
    explored = evidence.selection.exploration
    if explored:
        why = ("还没有可以参考的喜欢" if not now.likes else "这次没有和你的喜欢对得上的") if zh else ("There are no likes to go by yet" if not now.likes else "Nothing here matches what you liked")
        yield Statement(f"{why}，所以先照顾不同的类型和年代。" if zh else f"{why}, so this list covers different genres and decades.", ("selection.method",))
        named = _said(explored.genres, words, lang) if _may("genres", "display", item) else None
        if named:
            yield Statement(f"它属于{named}类。" if zh else f"This one is {named}.", ("selection.exploration.genres",))
        if explored.decade and _may("release_year", "display", item):
            yield Statement(f"它是 {explored.decade} 年代的。" if zh else f"This one is from the {explored.decade}s.", ("selection.exploration.decade",))
    if evidence.selection.mmr_penalty > 0:
        yield Statement("排序时扣掉了它和前面作品重复的部分，让列表不太雷同。" if zh else "Some of its score was taken off for what it repeats from the films above it, to keep the list varied.",
                        ("selection.method", "selection.mmr_penalty"))


def _conditions(evidence: Evidence, now: Now, words: Mapping[str, tuple[str, str]], lang: str) -> Iterator[Statement]:
    zh, item, filters = lang == "zh", now.films[evidence.item_key], evidence.filters
    if (named := _said(filters.matched, words, lang)) and _may("genres", "display", item):
        yield Statement(f"它符合你要的{named}。" if zh else f"It is {named}, as you asked.", ("filters.themes", "filters.matched"))
    if filters.max_minutes is not None and _may("minutes", "display", item):
        yield Statement(f"片长 {filters.minutes} 分钟，在 {filters.max_minutes} 分钟的上限内。" if zh else f"It runs {filters.minutes} minutes, within the limit of {filters.max_minutes}.",
                        ("filters.minutes", "filters.max_minutes"))


def _content(evidence: Evidence, now: Now, words: Mapping[str, tuple[str, str]], lang: str) -> Iterator[Statement]:
    """Only labels side by side. Nothing is said about the whole films, and no text of a record is quoted."""
    zh, item = lang == "zh", now.films[evidence.item_key]
    for number, one in enumerate(evidence.comparisons):
        reference, origins = now.films[one.reference.item_key], {one.candidate.origin, one.reference.origin}
        here, there = _said([one.candidate.value], words, lang), _said([one.reference.value], words, lang)
        if "inferred" in origins or not here or not there or not _may(one.dimension, "display", item, reference):
            continue
        name = _DIMENSION[one.dimension][not zh]
        basis = {("extracted",): ("依据简介", "from the synopses"), ("fact",): ("依据资料", "from the records")}.get(tuple(origins), ("依据资料和简介", "from the records and synopses"))[not zh]
        mine, theirs = _titled(item, lang), _titled(reference, lang)
        if one.relation == "shared":
            text = f"{mine}和{theirs}的{name}都标为“{here}”（{basis}）。" if zh else f"{mine} and {theirs} both have the {name} “{here}” ({basis})."
        else:
            text = f"{name}不同：{mine}标为“{here}”，{theirs}标为“{there}”（{basis}）。" if zh else f"The {name} differs: “{here}” in {mine}, “{there}” in {theirs} ({basis})."
        yield Statement(text, (f"comparisons.{number}.candidate", f"comparisons.{number}.reference"))
