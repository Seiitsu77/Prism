"""Validated internal catalog records. No wire-format or storage dependencies."""

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from math import isfinite
from typing import Literal
from urllib.parse import unquote, urlsplit

Domain = Literal["anime", "movie", "tv", "game"]
TEXT_FIELDS = (
    "title", "original_title", "alternative_titles", "themes", "genres", "tags",
    "description",
)
_BLOCKED = re.compile(r"tmdb|the[ _-]?movie[ _-]?db|movielens|myanimelist|anime[ _-]?compass"
                      r"|(?:^|[^a-z])mal(?:[^a-z]|$)", re.I)
_ASSET = re.compile(r"^(?:poster|image|backdrop|thumbnail)(?:[_-]?(?:url|path))?$", re.I)
_ADDRESS = re.compile(r"https?://|(?<!\S)//|data:image/", re.I)
_IMAGE_PATH = re.compile(r"\.(?:jpe?g|png|webp|gif|svg|avif|bmp|tiff?|ico)(?:[/?#&]|$)", re.I)


def check_catalog_text(value: str | None):
    if value and _ADDRESS.search(value):
        raise ValueError("external address in catalog text")


def _source_link(value: str) -> bool:
    """A single source or license link. Syntax only, never an authorization or a fetch."""
    if not value.startswith(("http://", "https://")):
        return False
    decoded = unquote(value)
    if (any(c.isspace() or ord(c) < 32 for c in value) or "\\" in decoded
            or _BLOCKED.search(decoded) or _IMAGE_PATH.search(decoded)
            or _ADDRESS.search(decoded.partition("://")[2])):
        return False
    try:
        link = urlsplit(value)
        return bool(link.hostname) and link.username is None
    except ValueError:
        return False


def check_catalog_metadata(value, *, provenance=False):
    """Reject disallowed source markers and asset payloads, including nested extras."""
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or _BLOCKED.search(key) or _ASSET.fullmatch(key) or _ADDRESS.search(key):
                raise ValueError("unsupported catalog metadata")
            if (provenance and key in {"url", "license"} and isinstance(child, str)
                    and _source_link(child)):
                continue
            check_catalog_metadata(child)
    elif isinstance(value, list):
        for child in value:
            check_catalog_metadata(child)
    elif isinstance(value, str):
        if _BLOCKED.search(value) or _ADDRESS.search(value):
            raise ValueError("unsupported catalog source or address")


def check_catalog_record(record: dict) -> None:
    """Check a decoded catalog row before import and again before approving stored rows.

    Run before projection to Media so unknown nested fields are still present. Only the
    direct provenance object gets link exceptions. The caller checks schema and rights.
    """
    if not isinstance(record, dict) or not isinstance(record.get("provenance"), dict):
        raise ValueError("expected catalog record with provenance")
    check_catalog_metadata(record["provenance"], provenance=True)
    check_catalog_metadata({key: value for key, value in record.items() if key != "provenance"})


def clean(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("expected text")
    value.encode("utf-8")  # Reject unpaired surrogates from escaped JSON input.
    return unicodedata.normalize("NFC", " ".join(value.split()))


def required(value: str) -> str:
    value = clean(value)
    if not value:
        raise ValueError("empty text")
    return value


def labels(values: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise ValueError("expected a list of labels")
    return tuple(sorted({required(v) for v in values}))


def split_key(key: str) -> tuple[str, str, str]:
    if not isinstance(key, str) or len(key) > 128 or not re.fullmatch(
        r"(anime|movie|tv|game):[a-z0-9_-]+:[^:\s]+", key
    ):
        raise ValueError("invalid media key")
    key.encode("utf-8")
    domain, source, external_id = key.split(":")
    return domain, source, external_id


@dataclass(frozen=True)
class Provenance:
    snapshot: str
    semantic_fields: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "snapshot", required(self.snapshot))
        check_catalog_metadata(self.snapshot)
        fields = labels(self.semantic_fields)
        if set(fields) - set(TEXT_FIELDS):
            raise ValueError("unsupported semantic field")
        object.__setattr__(self, "semantic_fields", fields)


@dataclass(frozen=True, kw_only=True)
class Media:
    item_key: str
    title: str
    provenance: Provenance
    domain: Domain = field(init=False)
    source: str = field(init=False)
    external_id: str = field(init=False)
    original_title: str | None = None
    alternative_titles: tuple[str, ...] = ()
    description: str | None = None
    genres: tuple[str, ...] = ()
    themes: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    creators: tuple[str, ...] = ()
    studios: tuple[str, ...] = ()
    release_year: int | None = None
    family_id: str | None = None
    relations: tuple[str, ...] = ()
    quality_prior: float | None = None
    popularity: float | None = None
    rating_count: int | None = None
    episodes: int | None = None
    minutes: int | None = None
    platforms: tuple[str, ...] = ()
    metadata_json: str | None = None
    semantic_text: str | None = field(init=False)
    schema_version: int = field(default=1, init=False)

    def __post_init__(self):
        domain, source, external_id = split_key(self.item_key)
        check_catalog_metadata(source)
        object.__setattr__(self, "domain", domain)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "external_id", external_id)
        if not isinstance(self.provenance, Provenance):
            raise ValueError("provenance required")
        object.__setattr__(self, "title", required(self.title))
        for name in ("description", "original_title", "family_id"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, clean(value) or None)
        for name in ("alternative_titles", "genres", "themes", "tags", "creators",
                     "studios", "relations", "platforms"):
            object.__setattr__(self, name, labels(getattr(self, name)))
        for text in (self.title, self.original_title, self.description, self.family_id,
                     *self.alternative_titles, *self.genres, *self.themes, *self.tags,
                     *self.creators, *self.studios, *self.platforms):
            check_catalog_text(text)
        for key in self.relations:
            check_catalog_metadata(split_key(key)[1])
        for name in ("release_year", "episodes", "minutes", "rating_count"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"invalid {name}")
        if self.release_year is not None and not 1 <= self.release_year <= 9999:
            raise ValueError("invalid release year")
        if self.episodes is not None and domain not in ("anime", "tv"):
            raise ValueError("episodes not applicable")
        if self.minutes is not None and domain == "game":
            raise ValueError("runtime not applicable")
        for name in ("quality_prior", "popularity"):
            value = getattr(self, name)
            if value is not None and (
                type(value) not in (float, int) or not isfinite(value) or value < 0
            ):
                raise ValueError(f"invalid {name}")
        if self.quality_prior is not None and self.quality_prior > 1:
            raise ValueError("prior must be in [0, 1]")
        if self.metadata_json is not None:
            if not isinstance(self.metadata_json, str):
                raise ValueError("expected JSON text")
            data = json.loads(self.metadata_json)
            if not isinstance(data, dict):
                raise ValueError("expected metadata object")
            check_catalog_metadata(data)
            canonical = json.dumps(data, sort_keys=True, allow_nan=False)
            object.__setattr__(self, "metadata_json", canonical)
        object.__setattr__(self, "semantic_text", build_semantic_text(self))

    def record(self) -> dict:
        return asdict(self)

    def to_database_record(self) -> dict:
        """JSON-compatible media_items values, without mutating the source record."""
        if self.source == "bangumi":
            raise ValueError("offline anime diagnostics only")
        row = self.record()
        # Neither generated text nor untyped links are media_items columns.
        del row["semantic_text"]
        relations = row.pop("relations")
        provenance = row["provenance"]
        provenance["dataset"] = self.source
        provenance["source_revision"] = self.provenance.snapshot
        provenance["semantic_fields"] = list(self.provenance.semantic_fields)
        if relations:
            provenance["untyped_relations"] = list(relations)
        for name in ("episodes", "minutes"):
            if row[name] == 0:
                provenance.setdefault("raw_durations", {})[name] = 0
                row[name] = None
        row["metadata_json"] = json.loads(self.metadata_json) if self.metadata_json else {}
        for name in ("alternative_titles", "genres", "themes", "tags", "creators",
                     "studios", "platforms"):
            row[name] = list(row[name])
        return row


def build_semantic_text(item: Media) -> str | None:
    """Stable field order. Neither input records nor free-form JSON grant permission."""
    lines = []
    for name in TEXT_FIELDS:
        if name not in item.provenance.semantic_fields:
            continue
        value = getattr(item, name)
        if value:
            text = value if isinstance(value, str) else " | ".join(value)
            lines.append(f"{name}: {text}")
    return "\n".join(lines) or None
