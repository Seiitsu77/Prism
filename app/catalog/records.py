"""The import format, version 1: one JSON object per record. docs/agent/catalog-import.md describes it.

Records are checked, never repaired. A value that breaks a rule rejects its record with the reason.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from math import isfinite
from typing import Annotated, Any, Generic, Literal, TypeVar
from urllib.parse import unquote, urlsplit

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    ValidationError,
    model_validator,
)

# Read as: this record has <relation> to the other item. Add a type here once its meaning is agreed.
RELATION_TYPES = frozenset({"sequel_of", "adaptation_of"})
# Not cleared for anything but research, so they must never reach a catalogue that serves users.
RESEARCH_SOURCES = re.compile(r"(movielens|myanimelist|mal([ 0-9_:-]|$)|anime[ _-]?compass)", re.IGNORECASE)

# Decided for phase 4: nothing of these is used, also if a source that is cleared passes it on. What people read
# can contain some of the words by chance, so there only the name counts that is no word.
_NOT_USED = re.compile(r"tmdb|the[ _-]?movie[ _-]?db|movielens|myanimelist|anime[ _-]?compass|(?<![a-z])mal(?![a-z])",
                       re.IGNORECASE)
_NOT_USED_IN_TEXT = re.compile("tmdb|themoviedb", re.IGNORECASE)
_TEXTS = frozenset({"title", "original_title", "alternative_titles", "description", "genres", "themes", "tags",
                    "creators", "studios", "platforms"})
# Pictures need a permission of their own, which nobody has given. An address may lead to one, whatever it looks like.
_ADDRESS = re.compile(r"[a-z][a-z0-9+.-]*:[\\/]{2}|%3a%2f%2f|(?<!\S)//|\bdata:[a-z]+/|\bwww\.\S+/", re.IGNORECASE)
_PICTURE = re.compile(r"\.(jpe?g|png|webp|gif|svg|avif|bmp|tiff?|heic|ico)(?![a-z0-9])", re.IGNORECASE)
_PICTURE_IN_TEXT = re.compile(r"/\S*" + _PICTURE.pattern, re.IGNORECASE)
_PICTURE_FIELD = re.compile(r"(poster|backdrop|image|img|thumb(nail)?|cover|photo|profile|logo|still|banner)s?"
                            r"([ _-]?(url|uri|path|src|link|file))?", re.IGNORECASE)
# The only places for an address: where a record comes from, and the text of its license.
_LINKS = ("url", "license")

ItemKey = Annotated[str, StringConstraints(max_length=128, pattern=r"^(anime|movie|tv|game):[a-z0-9_-]+:[^:\s]+$")]
Text = Annotated[str, StringConstraints(pattern=r"\S")]  # Anything but blank.
Label = Annotated[Text, StringConstraints(max_length=200)]  # Indexed, and index entries have a size limit.
Length = Annotated[int, Field(gt=0, lt=2**31)]


class Provenance(BaseModel):
    """What is known about where a record came from. Other keys are allowed and kept."""
    model_config = ConfigDict(extra="allow", strict=True)

    snapshot: Text
    retrieved_at: AwareDatetime | None = None
    url: Text | None = None
    license: Text | None = None
    content_hash: Text | None = None


class Relation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    relation: Text
    item_key: Text


class MediaRecord(BaseModel):
    """null, or leaving a field out, means unknown. So does an empty list: it never means "has none"."""
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    schema_version: Annotated[int, Field(ge=1, le=1)]
    item_key: ItemKey
    # Optional copies of the parts of the key.
    domain: str | None = None
    source: str | None = None
    external_id: str | None = None
    title: Text
    original_title: Text | None = None
    alternative_titles: list[Label] = []
    description: Text | None = None
    genres: list[Label] = []
    themes: list[Label] = []
    tags: list[Label] = []
    creators: list[JsonValue] = []
    studios: list[Label] = []
    platforms: list[Label] = []
    release_year: Annotated[int, Field(ge=1, le=9999)] | None = None
    family_id: Label | None = None
    quality_prior: Annotated[float, Field(ge=0, le=1)] | None = None
    popularity: Annotated[float, Field(ge=0)] | None = None
    rating_count: Annotated[int, Field(ge=0, lt=2**63)] | None = None
    episodes: Length | None = None
    minutes: Length | None = None
    metadata_json: dict[str, JsonValue] = {}
    # A bare key is a relation of unknown type.
    relations: list[Relation | Text] = []
    provenance: Provenance
    research_only: Literal[False] = False

    @model_validator(mode="after")
    def _parts_match_the_key(self) -> MediaRecord:
        parts = dict(zip(("domain", "source", "external_id"), self.item_key.split(":", 2)))
        for name, part in parts.items():
            if getattr(self, name) not in (None, part):
                raise ValueError(f"{name} does not match item_key")
            setattr(self, name, part)
        return self


Record = TypeVar("Record", bound=BaseModel)


@dataclass(frozen=True)
class Accepted(Generic[Record]):
    number: int
    media: Record
    provenance: dict[str, Any]  # As received, including keys this code does not know.


@dataclass(frozen=True)
class Rejected:
    number: int  # Position in the input, from 1.
    item_key: str | None
    reason: Literal["invalid_json", "invalid", "research_only", "not_cleared", "duplicate", "not_imported"]
    problems: tuple[str, ...]


def parse_records(lines: Iterable[str | bytes]) -> tuple[list[Accepted[MediaRecord]], list[Rejected]]:
    return parse(lines, MediaRecord, lambda record: record.item_key)


def parse(lines: Iterable[str | bytes], model: type[Record],
          key: Callable[[Record], Any]) -> tuple[list[Accepted[Record]], list[Rejected]]:
    """Checks every record on its own. Of several valid records with the same key, the first counts."""
    accepted: dict[Any, Accepted[Record]] = {}
    rejected = []
    for number, line in enumerate(lines, 1):
        result = _parse(number, line, model)
        if isinstance(result, Accepted):
            first = accepted.setdefault(key(result.media), result)
            if first is not result:
                result = Rejected(number, result.media.item_key, "duplicate", (f"same key as record {first.number}",))
        if isinstance(result, Rejected):
            rejected.append(result)
    return list(accepted.values()), rejected


def _parse(number: int, line: str | bytes, model: type[Record]) -> Accepted[Record] | Rejected:
    try:
        text = line.decode("utf-8-sig") if isinstance(line, bytes) else line
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        return Rejected(number, None, "invalid_json", (f"not valid UTF-8 JSON ({type(exc).__name__})",))
    if not isinstance(data, dict):
        return Rejected(number, None, "invalid", ("expected a JSON object",))
    key = data.get("item_key")
    key = key[:128] if isinstance(key, str) else None
    if problem := research_only(data, key):
        return Rejected(number, key, "research_only", (problem,))
    if problem := _unstorable(data):
        return Rejected(number, key, "invalid", (problem,))
    try:
        # Strict JSON mode: "12" is not a number and 1700000000 is not a date.
        media = model.model_validate_json(text)
    except ValidationError as exc:
        # Messages name the field and the rule, never the value.
        errors = exc.errors(include_url=False, include_context=False, include_input=False)
        problems = (": ".join(filter(None, (".".join(map(str, e["loc"])), e["msg"]))) for e in errors[:10])
        return Rejected(number, key, "invalid", tuple(problems))
    if problem := not_cleared(data):
        return Rejected(number, key, "not_cleared", (problem,))
    return Accepted(number, media, data["provenance"])


def research_only(data: dict[str, Any], key: str | None) -> str | None:
    """Why this must stay out of a catalogue that serves users, or None.

    Looked at first, so that a research record is named as such whatever else is wrong with it.
    """
    provenance = data.get("provenance")
    provenance = provenance if isinstance(provenance, dict) else {}
    if any(owner.get("research_only", False) is not False for owner in (data, provenance)):
        return "marked research_only"
    # The provenance counts too: matching such a record to another database's id does not free it.
    sources = [data.get("source"), *(key or "").split(":")[1:2], *provenance.values()]
    if any(isinstance(s, str) and RESEARCH_SOURCES.match(s) for s in sources):
        return "the source is licensed for research only"
    return None


def not_cleared(data: Mapping[str, Any]) -> str | None:
    """Why this record must not be kept although its source is cleared, or None. Names the field, never the value.

    Looks at all that is stored, also at keys this code does not know, and not only at what becomes a Media.
    It finds what says what it is. That a picture or a text without any mark is allowed, it cannot know.
    """
    for name, value in data.items():
        if name == "provenance" and isinstance(value, dict):
            value = {key: one for key, one in value.items() if not (key in _LINKS and _is_link(one))}
        if problem := _look_into(value, name in _TEXTS):
            return f"{name}: {problem}"
    return None


def not_a_name(text: str) -> str | None:
    """The same for a single text that people read."""
    return _look_into(text, True)


def _is_link(value: Any) -> bool:
    """A single web address that leads to no picture, to no source that is not used, and to no other address."""
    if not isinstance(value, str) or not re.fullmatch(r"https?://\S+", value):
        return False
    plain = value
    while (decoded := unquote(plain)) != plain:  # Each time it gets shorter.
        plain = decoded
    try:
        parts = urlsplit(value)
        if not parts.hostname or parts.username is not None:
            return False
    except ValueError:
        return False
    behind_the_host = re.sub(r"^https?://[^/?#]*[/?#]?", "", plain)
    return not ("\\" in plain or _NOT_USED.search(plain) or _PICTURE.search(plain) or _ADDRESS.search(behind_the_host))


def _look_into(value: Any, is_text: bool) -> str | None:
    names, picture = (_NOT_USED_IN_TEXT, _PICTURE_IN_TEXT) if is_text else (_NOT_USED, _PICTURE)

    def problem(text: str, names: re.Pattern[str], picture: re.Pattern[str]) -> str | None:
        if names.search(text):
            return "a source that is not used"
        if _ADDRESS.search(text):
            return "an address where none belongs"
        return "a picture" if picture.search(text) else None

    pending = [value]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            for key in value:  # Nobody reads these, so they have to be as clean as the names of sources.
                if _PICTURE_FIELD.fullmatch(key):
                    return "a field for a picture"
                if found := problem(key, _NOT_USED, _PICTURE):
                    return found
            pending += value.values()
        elif isinstance(value, list):
            pending += value
        elif isinstance(value, str) and (found := problem(value, names, picture)):
            return found
    return None


def _unstorable(data: Any) -> str | None:
    """Values that JSON readers let through and PostgreSQL cannot hold, at any depth."""
    pending = [data]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending += [*value.keys(), *value.values()]
        elif isinstance(value, list):
            pending += value
        elif isinstance(value, str) and "\x00" in value:
            return "text contains a NUL character"
        elif isinstance(value, float) and not isfinite(value):
            return "numbers must be finite"
    return None
