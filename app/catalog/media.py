"""From a stored media_items row to the recommendation module's own record."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any

from backend.domains.media import Media, Provenance

_PLAIN = ("title", "original_title", "description", "release_year", "family_id", "quality_prior", "popularity",
          "rating_count", "episodes", "minutes")
_LABELS = ("alternative_titles", "genres", "themes", "tags", "studios", "platforms")


# Names the way in which Media.semantic_text is written: the order of the fields, the separators and
# what is normalised. That code belongs to the recommendation module, and check_representation notices
# if it changes. Then this needs a new name, and the items have to be approved again.
REPRESENTATION = "semantic-text-1"
_WRITTEN = "title: Café b\noriginal_title: o\nalternative_titles: A | a\nthemes: t\ngenres: g\ntags: 1 | 2\ndescription: x y"


def check_representation() -> None:
    """Raises ValueError if texts are no longer written the way that REPRESENTATION stands for."""
    cleared = Provenance("probe", ("title", "original_title", "alternative_titles", "themes", "genres", "tags",
                                   "description"))
    full = Media(item_key="movie:probe:1", title=" Cafe\u0301  b", original_title="o", alternative_titles=("a", "A", "a"),
                 themes=("t",), genres=("g",), tags=("2", "1"), description="x\ny ", provenance=cleared)
    bare = Media(item_key="movie:probe:2", title="b", provenance=cleared)
    if (full.semantic_text, bare.semantic_text) != (_WRITTEN, "title: b"):
        raise ValueError(f"texts are no longer written as in {REPRESENTATION}: give REPRESENTATION in "
                         "app/catalog/media.py a new name, then approve the items again")


def content_hash(media: Media) -> str | None:
    """Identifies the text that vectors are computed from: its exact UTF-8 bytes. None if there is no text."""
    text = media.semantic_text
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


def to_media(row: Mapping[str, Any], semantic_fields: Iterable[str] = ()) -> Media:
    """`row` has the media_items columns and `relations`. Raises ValueError if it cannot be represented.

    Unknown values stay unknown. `semantic_fields` is the reviewer's decision: what the record's
    provenance says about its own permissions is ignored.
    """
    provenance = row["provenance"]
    if row["schema_version"] != 1:
        raise ValueError("unsupported schema_version")
    if not isinstance(provenance, dict) or not isinstance(provenance.get("snapshot"), str):
        raise ValueError("provenance without a snapshot")
    if not isinstance(row["metadata_json"], dict):
        raise ValueError("metadata_json is not an object")
    media = Media(
        item_key=row["item_key"],
        **{name: row[name] for name in _PLAIN},
        **{name: tuple(row[name]) for name in _LABELS},
        creators=tuple(_creator(c) for c in _list(row["creators"], "creators")),
        # Media has one untyped list. The types stay in media_relations and in the approved record.
        relations=(*(r["item_key"] for r in row["relations"]),
                   *_list(provenance.get("untyped_relations", []), "untyped_relations")),
        metadata_json=json.dumps(row["metadata_json"]) if row["metadata_json"] else None,
        provenance=_provenance(provenance["snapshot"], tuple(semantic_fields)),
    )
    if (media.domain, media.source, media.external_id) != (row["domain"], row["source"], row["external_id"]):
        raise ValueError("item_key does not match its parts")
    return media


# Records from one snapshot share it, which saves an object for each of them.
_provenance = lru_cache(maxsize=1024)(Provenance)


def _creator(value: Any) -> str:
    """A name, or an object with one. Media has no room for roles."""
    name = value.get("name") if isinstance(value, dict) else value
    if not isinstance(name, str):
        raise ValueError("creator without a name")
    return name


def _list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{name} is not a list")
    return value
