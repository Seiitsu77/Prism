"""Whether the two files that the recommendation module converted are the ones that were agreed on.

It reads them where that module left them, needs no database and writes nothing. How an entry of Wikidata
becomes a work is decided in `ml` and not repeated here: this compares what came out with what went in, and
with the vocabulary that people signed. docs/agent/wikidata-import-plan.md says when to use it.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from app.agent.genres import MOVIE_GENRES
from app.catalog.presentations import PresentationRecord
from app.catalog.records import Accepted, Rejected, parse, parse_records
from app.wikidata import pipeline

CATALOG, PRESENTATIONS = "catalog.jsonl", "presentations.jsonl"
LAST_DRAFT = 3  # No vocabulary up to this version was ever signed.
SCORES = ("quality_prior", "rating_count", "popularity")  # Wikidata's ratings are for diagnosis only.


def verify(folder: Path, *, acquired: Path, vocabulary: Path, sha256: tuple[str, str]) -> dict[str, Any]:
    """What is in the files, and under `problems` every reason not to import them.

    `acquired` is the file that was converted, with its manifest next to it, and `sha256` what the recommendation
    module reported for the two files. Raises ValueError if there is nothing sound to compare them with.
    """
    version, terms, signature = _signed(vocabulary)
    try:
        snapshot = pipeline.verify(acquired)["snapshot"]
    except ValueError as exc:
        raise ValueError(f"{acquired}: {exc}") from None
    films = _origins(acquired)
    problems = _Problems()
    files, adapters, works = {}, set(), []
    for name, expected, read in ((CATALOG, sha256[0], parse_records), (PRESENTATIONS, sha256[1], _parse_shown)):
        # Read once, so that what is checked below has the digest that is reported.
        content = (folder / name).read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        accepted, rejected = read(io.BytesIO(content))
        files[name] = {"sha256": digest, "bytes": len(content), "records": len(accepted) + len(rejected)}
        if digest != expected.lower():
            problems.add(name, "is another file than the one that was reported")
        for record in rejected:
            problems.add(name, f"would be rejected as {record.reason}", record.number)
        for record in accepted:
            adapter = record.provenance.get("adapter")
            adapters.add(adapter)
            if not (isinstance(adapter, str) and re.fullmatch(rf"wikidata-movie-[1-9][0-9]*{re.escape(signature)}", adapter)):
                problems.add(name, f"was not made with version {version} of the vocabulary", record.number)
            if record.provenance.get("review"):
                problems.add(name, "is marked for review", record.number)
            origin = films.get(record.media.item_key)
            if origin is None:
                problems.add(name, "is not among the films that were acquired", record.number)
            elif record.provenance != origin | {"adapter": adapter} | _added(name, snapshot):
                problems.add(name, "has another provenance than the film that was acquired", record.number)
        found = {record.media.item_key for record in accepted}
        for _ in range(len(films.keys() - found)):
            problems.add(name, "lacks films that were acquired")
        if name == CATALOG:
            works = accepted
        else:
            for record in accepted:
                if record.media.source != "wikidata":
                    problems.add(name, "is from another source", record.number)
    if len(adapters) > 1:
        problems.add("both", "were not made by one version of the converter")
    for record in works:
        media = record.media
        if not {*media.genres} <= terms or media.themes or media.tags:
            problems.add(CATALOG, "has a label that is not in the vocabulary", record.number)
        if any(getattr(media, name) is not None for name in SCORES):
            problems.add(CATALOG, "has a score", record.number)
    return {
        "usable": not problems.found, "problems": problems.found, "films": len(films), "snapshot": snapshot,
        "vocabulary": version, "adapters": sorted(map(str, adapters)), "files": files,
        "genres": dict(Counter(genre for record in works for genre in set(record.media.genres)).most_common()),
        "without_genre": sum(not record.media.genres for record in works),
        "without_length": sum(record.media.minutes is None for record in works)}


class _Problems:
    def __init__(self) -> None:
        self.found: dict[str, dict[str, int]] = {}

    def add(self, file: str, problem: str, record: int | None = None) -> None:
        """Counts it. Only the first record is named, by its position, because a wrong file is wrong everywhere."""
        entry = self.found.setdefault(f"{file}: {problem}", {"count": 0, **({"first_record": record} if record else {})})
        entry["count"] += 1


def _signed(path: Path) -> tuple[int, set[str], str]:
    """The version, the genres, and how the converter's name ends if it used exactly this vocabulary."""
    try:
        data = json.loads(path.read_bytes())
        version, entries = data["version"], data["P136"].values()
        terms = {entry["term"] for entry in entries}
        unsigned = sum(entry["status"] != "verified" or not entry.get("reviewer", "").strip() for entry in entries)
        topics = len(data["P921"])
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise ValueError(f"{path} is no vocabulary ({type(exc).__name__})") from None
    if type(version) is not int or version <= LAST_DRAFT:
        raise ValueError(f"version {version} of the vocabulary is a draft. Expected a later one than {LAST_DRAFT}")
    if unsigned:
        raise ValueError(f"nobody has signed {unsigned} of the {len(entries)} genres in {path}")
    if len(entries) != len(terms) or terms != set(MOVIE_GENRES):
        raise ValueError(f"{path} does not have the {len(MOVIE_GENRES)} genres that the assistant knows, once each")
    if topics:
        raise ValueError(f"{path} maps topics, which nobody has agreed to yet")
    # As `Vocabulary.from_data` in ml/wikidata.py computes it.
    return version, terms, f"+v{version}+{hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()}"


def _origins(acquired: Path) -> dict[str, dict[str, Any]]:
    with acquired.open("rb") as lines:
        return {f"movie:wikidata:{row['item_id']}": row["provenance"] for row in map(json.loads, lines)}


def _added(name: str, snapshot: str) -> dict[str, Any]:
    """What `Media.to_database_record` adds to the provenance of a work. Presentations go without it."""
    return {"dataset": "wikidata", "source_revision": snapshot, "semantic_fields": []} if name == CATALOG else {}


def _parse_shown(lines: Iterable[bytes]) -> tuple[list[Accepted[PresentationRecord]], list[Rejected]]:
    return parse(lines, PresentationRecord, lambda record: (record.item_key, record.source))
