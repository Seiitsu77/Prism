"""From candidates to a finished file, one request after the other.

What happens next depends only on the selection and on the answers so far, and every answer goes into the
checkpoint before it is used. To resume is therefore to run again: a request that was answered before is
read from the checkpoint. The output gets its name in the very last step, so it is complete or not there.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from itertools import islice
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import urlencode

from app.files import publish
from app.wikidata.client import Client, Stopped, Unusable
from app.wikidata.selection import Selection, candidates_query, has_chinese_label, item_id, subclasses_query, why_not

API = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
FORMAT = 1  # Of the checkpoint. An older one cannot be resumed.
BATCH = 50  # The most that the API answers at once.
MAX_LAG = 5
MAX_AGE = timedelta(days=7)  # Of a checkpoint. A snapshot should not mix data that is further apart.

LANGUAGE = "P364"
CODES = ("P305", "P218")  # The language codes in the entry of a language.
# Genre, director, production company, series, language, main subject, cast member, award.
REFERENCES = ("P136", "P57", "P272", "P179", LANGUAGE, "P921", "P161", "P166")
# Who gave a review score or counted ratings, and by which method. These are qualifiers of the score.
RATINGS, RATING_REFERENCES = ("P444", "P7887"), ("P447", "P459")
_QID = re.compile(r"Q[1-9][0-9]*")


@dataclass
class Report:
    films: int = 0
    per_range: dict[str, int] = field(default_factory=dict)
    candidates: int = 0
    with_chinese_label: int = 0
    # Looked at and not taken, by reason.
    rejected: dict[str, int] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    # Merged into another entry since: the id that is kept, and the one that it leads to.
    redirected: dict[str, str] = field(default_factory=dict)
    # The same film as another one in the file, so it has no line of its own.
    duplicates: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Paths:
    output: Path

    def _with(self, suffix: str) -> Path:
        return self.output.with_name(self.output.name + suffix)

    @property
    def manifest(self) -> Path:
        return self._with(".manifest.json")

    @property
    def checkpoint(self) -> Path:
        return self._with(".checkpoint")

    @property
    def unfinished(self) -> Path:
        return self._with(".partial")

    def check(self) -> None:
        """Nothing that somebody may need is ever replaced."""
        for path in (self.output,) if self.checkpoint.exists() else (self.output, self.manifest, self.unfinished):
            if os.path.lexists(path):
                raise FileExistsError(f"{path} exists already. Choose another name, or move it away first")


def started(checkpoint: Path) -> date | None:
    """The day a run began that can be resumed."""
    try:
        with checkpoint.open("rb") as file:
            line = file.readline()
        return date.fromisoformat(json.loads(line)["selection"]["as_of"]) if line.endswith(b"\n") else None
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError):
        raise Stopped(f"{checkpoint} is damaged. Delete it to start again") from None


class Checkpoint:
    """The answers so far, one per line. Only one run can have it open."""

    def __init__(self, path: Path, selection: Selection, now: Callable[[], datetime]):
        self._now, self._places, self.reused = now, {}, 0
        self._path = path
        self._file: BinaryIO = path.open("r+b" if path.exists() else "x+b")
        try:
            _lock(self._file)
            header = {"checkpoint": FORMAT, "selection": selection.as_json()}
            if found := self._read_all():
                self._check(found, header)
            else:
                self.started_at = now()
                self._append(_encode({**header, "started_at": _text(self.started_at)}))
        except BaseException:
            self._file.close()
            raise

    def _read_all(self) -> dict[str, Any] | None:
        """The first line. Remembers where the others are, and drops what a crash left unfinished."""
        header, place = None, 0
        for line in self._file:
            if not line.endswith(b"\n"):
                break
            try:
                entry = json.loads(line)
                if header is None:
                    header = entry
                else:
                    self._places[_key(entry["request"])] = place
            except (ValueError, KeyError, TypeError):
                raise Stopped(f"{self._path} is damaged. Delete it to start again") from None
            place += len(line)
        self._file.seek(place)
        self._file.truncate()
        return header

    def _check(self, found: dict[str, Any], header: dict[str, Any]) -> None:
        if found.get("checkpoint") != FORMAT:
            raise Stopped(f"{self._path} is from another version. Delete it to start again")
        expected, before = header["selection"], found["selection"]
        if changed := [name for name in expected if before.get(name) != expected[name]]:
            raise Stopped(f"{self._path} is from a run with different settings ({', '.join(changed)}). "
                          "Use the same ones to resume it, or delete it to start again")
        self.started_at = datetime.fromisoformat(found["started_at"].replace("Z", "+00:00"))
        if self._now() - self.started_at > MAX_AGE:
            raise Stopped(f"{self._path} is more than {MAX_AGE.days} days old. Delete it to start again")

    def ask(self, request: dict[str, Any], fetch: Callable[[Callable[[Any], bytes]], bytes]) -> dict[str, Any]:
        """The entry for a request: from the file, or by asking. Only an answer that was understood gets in."""
        key = _key(request)
        if key in self._places:
            self.reused += 1
        else:
            self._append(fetch(lambda answer: _encode({"request": request, "retrieved_at": _text(self._now()),
                                                       "answer": answer})), key)
        return self.read(key)

    def read(self, key: str) -> dict[str, Any]:
        self._file.seek(self._places[key])
        return json.loads(self._file.readline())

    def _append(self, line: bytes, key: str | None = None) -> None:
        place = self._file.seek(0, os.SEEK_END)
        self._file.write(line)
        self._file.flush()
        os.fsync(self._file.fileno())
        if key is not None:
            self._places[key] = place

    def close(self) -> None:
        self._file.close()


class Run:
    def __init__(self, selection: Selection, checkpoint: Checkpoint, client: Client, log: Callable[[str], None]):
        self.selection, self.checkpoint, self.client, self.log = selection, checkpoint, client, log
        self.report = Report()
        self.classes: dict[str, str | None] = {}
        self._ids: dict[str, str] = {}  # Every id that is taken, also as the target of a redirect, and by which film.
        self._gone: set[str] = set()
        self._films: list[tuple[str, str]] = []  # The id of a film, and the request that it was in the answer to.
        self._names: set[str] = set()
        self._languages: set[str] = set()

    # What is asked for.

    def _query(self, request: dict[str, Any], query: str) -> list[str]:
        url = f"{SPARQL}?{urlencode({'query': query})}"
        return self.checkpoint.ask(request, lambda encode: self.client.get(
            url, lambda data: encode(_found(data, request, self.selection.page_size)), "application/sparql-results+json"))["answer"]

    def _entities(self, ids: list[str], props: str, trim: Callable[[dict[str, Any]], Any]
                  ) -> Iterator[tuple[str, Any, str]]:
        """Each id with what is known about it, or None if there is no such entry, and the key of the request."""
        request = {"ids": ids, "props": props, "languages": list(self.selection.languages)}
        url = f"{API}?" + urlencode({
            "action": "wbgetentities", "format": "json", "ids": "|".join(ids), "props": props,
            "languages": "|".join(self.selection.languages), "redirects": "yes", "maxlag": MAX_LAG})
        answer = self.checkpoint.ask(request, lambda encode: self.client.get(
            url, lambda data: encode(_by_id(data, ids, trim))))["answer"]
        key = _key(request)
        yield from ((qid, answer[qid], key) for qid in ids if qid in answer)
        # The API leaves out what would make an answer too large. Two ids may also lead to the same entry.
        if rest := [qid for qid in ids if qid not in answer]:
            half = len(rest) if len(rest) < len(ids) else (len(rest) + 1) // 2
            for part in filter(None, (rest[:half], rest[half:])):
                yield from self._entities(part, props, trim)

    # The steps.

    def excluded_classes(self) -> set[str]:
        """With everything below them. Also makes sure that the ids mean what somebody thinks they mean."""
        wanted = [*self.selection.include, *self.selection.exclude]
        for qid, found, _ in self._entities(wanted, "labels", lambda entity: {"id": entity["id"], **self._labels(entity)}):
            if found is None or found["id"] != qid:
                raise Stopped(f"there is no class {qid}" if found is None else f"class {qid} is now {found['id']}")
            self.classes[qid] = next((found["labels"][code]["value"] for code in ("en", "mul", *found["labels"])
                                      if code in found["labels"]), None)
        self.log("classes: " + ", ".join(f"{qid} {name}" for qid, name in self.classes.items()))
        if not self.selection.exclude:
            return set()
        found = {*self.selection.exclude, *self._query({"subclasses": list(self.selection.exclude)},
                                                       subclasses_query(self.selection.exclude))}
        if both := found & set(self.selection.include):
            raise Stopped(f"{', '.join(sorted(both))} is included, and below an excluded class")
        return found

    def candidates(self, first: int, last: int, seen: set[str]) -> list[str]:
        """All films with a release date in these years, except those that an earlier year had already."""
        new: set[str] = set()
        for year in range(first, last + 1):
            after = 0
            while True:
                page = self._query({"year": year, "after": after}, candidates_query(self.selection, year, after))
                new.update(page)
                if len(page) < self.selection.page_size:
                    break
                after = int(page[-1][1:])
        new -= seen
        seen |= new
        self.report.candidates += len(new)
        self.log(f"{first}-{last}: {len(new)} candidates")
        return self.selection.in_order(new)

    def _take(self, ids: Iterable[str], check: Callable[[dict[str, Any]], str | None]) -> Iterator[str]:
        """Fetches films in batches and yields those that are kept, for as long as somebody asks for more."""
        remaining = filter(self._is_new, ids)
        while batch := list(islice(remaining, BATCH)):
            # All of the batch first: the order in which the answers come must not decide which film is kept.
            answers = {qid: (entity, key) for qid, entity, key in
                       self._entities(batch, "info|labels|aliases|claims|sitelinks", self._film)}
            for qid in batch:
                entity, key = answers[qid]
                if entity is None:
                    self.report.missing.append(qid)
                    self._gone.add(qid)
                elif problem := check(entity):
                    self.report.rejected[problem] = self.report.rejected.get(problem, 0) + 1
                elif other := self._ids.get(entity["id"]) or self._ids.get(qid):
                    self.report.duplicates[qid] = other
                else:
                    self._keep(qid, entity, key)
                    yield qid

    def _is_new(self, qid: str) -> bool:
        if (other := self._ids.get(qid, qid)) != qid:
            self.report.duplicates[qid] = other
        return qid not in self._ids and qid not in self._gone

    def _keep(self, qid: str, entity: dict[str, Any], key: str) -> None:
        self._ids[qid] = self._ids[entity["id"]] = qid
        self._films.append((qid, key))
        self.report.films += 1
        self.report.with_chinese_label += has_chinese_label(entity)
        if entity["id"] != qid:
            self.report.redirected[qid] = entity["id"]
        names, languages = references(entity)
        self._names |= names
        self._languages |= languages

    def select(self) -> None:
        for _ in self._take(self.selection.previous, lambda entity: None):
            pass
        if self.selection.previous:
            self.report.per_range["previous"] = self.report.films
            self.log(f"{self.report.films} of {len(self.selection.previous)} previous films are still there")
        if not self.selection.count:
            return
        excluded, seen, streams = self.excluded_classes(), set(), {}

        def check(entity: dict[str, Any]) -> str | None:
            try:
                return why_not(entity, self.selection, excluded)
            except (KeyError, TypeError, ValueError, AttributeError):
                return "unexpected_structure"

        for first, last in self.selection.years:
            streams[f"{first}-{last}"] = self._take(self.candidates(first, last, seen), check)
        # Equal shares. What a range cannot supply is shared among the others.
        while (lacking := self.selection.count - self.report.films) and streams:
            share, extra = divmod(lacking, len(streams))
            for number, (name, stream) in enumerate(list(streams.items())):
                wanted = share + (number < extra)
                got = sum(1 for _ in islice(stream, wanted))
                self.report.per_range[name] = self.report.per_range.get(name, 0) + got
                self.log(f"{name}: {self.report.per_range[name]} films, {self.report.films} in total")
                if got < wanted:
                    del streams[name]
        if lacking:
            raise Stopped(f"only {self.report.films} films qualify, not {self.selection.count}. "
                          "Delete the checkpoint, and ask for fewer films or for more years")

    def names(self) -> dict[str, Any]:
        """The names of everything that the films refer to, and the codes of the languages."""
        found = {}
        for ids, props, trim in ((self._languages, "labels|claims", self._language),
                                 (self._names - self._languages, "labels", self._labels)):
            queue = iter(sorted(ids, key=lambda qid: int(qid[1:])))
            while batch := list(islice(queue, BATCH)):
                found |= {qid: entity for qid, entity, _ in self._entities(batch, props, trim) if entity is not None}
                self.log(f"names: {len(found)}")
        return found

    def rows(self, names: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """In the order in which the films were taken. Only one answer is in memory at a time."""
        loaded, entry = None, {}
        for qid, key in self._films:
            if key != loaded:
                loaded, entry = key, self.checkpoint.read(key)
            entity = entry["answer"][qid]
            yield {"schema_version": 1, "item_id": qid, "entity": entity,
                   "referenced": {other: names[other] for other in set().union(*references(entity)) if other in names},
                   "provenance": {"snapshot": self.selection.snapshot, "retrieved_at": entry["retrieved_at"],
                                  "url": f"https://www.wikidata.org/wiki/{entity['id']}", "license": "CC0-1.0",
                                  "revision": str(entity["lastrevid"])}}

    # Which parts of an entry are kept.

    def _labels(self, entity: dict[str, Any]) -> dict[str, Any]:
        labels = _object(entity, "labels")
        if not all(isinstance(label, dict) and isinstance(label.get("value"), str) for label in labels.values()):
            raise Unusable("labels of another form than expected")
        return {"labels": {code: labels[code] for code in self.selection.languages if code in labels}}

    def _language(self, entity: dict[str, Any]) -> dict[str, Any]:
        claims = _object(entity, "claims")
        return self._labels(entity) | {"claims": {name: claims[name] for name in CODES if name in claims}}

    def _film(self, entity: dict[str, Any]) -> dict[str, Any]:
        """Claims and sitelinks as received. Of the labels and aliases, only those in the languages asked for."""
        aliases, claims = _object(entity, "aliases"), _object(entity, "claims")
        film = {**{name: entity.get(name) for name in ("id", "type", "lastrevid", "modified")}, **self._labels(entity),
                "aliases": {code: aliases[code] for code in self.selection.languages if code in aliases},
                "claims": claims, "sitelinks": _object(entity, "sitelinks")}
        if not (isinstance(film["id"], str) and _QID.fullmatch(film["id"]) and film["type"] == "item"
                and type(film["lastrevid"]) is int and isinstance(film["modified"], str)
                and all(isinstance(claim, dict) and isinstance(claim.get("mainsnak"), dict)
                        for some in claims.values() for claim in some)):
            raise Unusable("an entry of another form than expected")
        return film


def acquire(selection: Selection, output: Path, client: Client, *,
            now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
            log: Callable[[str], None] = lambda message: None) -> dict[str, Any]:
    """Writes the file and returns its manifest. After Stopped, or any crash, the same call goes on from there."""
    paths = Paths(output)
    paths.check()
    output.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = Checkpoint(paths.checkpoint, selection, now)
    try:
        paths.check()  # Again: until now another run could have finished it.
        run = Run(selection, checkpoint, client, log)
        run.select()
        names = run.names()
        digest, size = hashlib.sha256(), 0
        with paths.unfinished.open("wb") as file:
            for row in run.rows(names):
                line = _encode(row)
                digest.update(line)
                size += file.write(line)
            _to_disk(file)
        chosen = selection.as_json()
        manifest = {
            "schema_version": 1, "file": output.name, "films": run.report.films, "bytes": size,
            "sha256": digest.hexdigest(), "snapshot": selection.snapshot, "started_at": _text(checkpoint.started_at),
            "finished_at": _text(now()), "selection": {**chosen, "previous": len(chosen["previous"])},
            "classes": run.classes, "report": asdict(run.report)}
        _verify(paths.unfinished, manifest)
        with paths.manifest.open("wb") as file:
            file.write(json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n")
            _to_disk(file)
        publish(paths.unfinished, output)
    finally:
        checkpoint.close()
    for leftover in (paths.unfinished, paths.checkpoint):
        with suppress(OSError):  # The file is finished. What cannot be deleted now does no harm.
            leftover.unlink()
    return manifest


def verify(output: Path) -> dict[str, Any]:
    """The manifest, if the file is exactly the one that it describes. Raises ValueError otherwise."""
    try:
        manifest = json.loads(Paths(output).manifest.read_bytes())
        _verify(output, manifest)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"unexpected structure ({type(exc).__name__})") from None
    return manifest


def _verify(path: Path, manifest: dict[str, Any]) -> None:
    digest, films, ids, number = hashlib.sha256(), set(), set(), 0
    with path.open("rb") as file:
        for number, line in enumerate(file, 1):
            digest.update(line)
            try:
                row = json.loads(line)
            except ValueError:
                raise ValueError(f"line {number} is not valid JSON") from None
            for problem, wrong in (
                ("is not a complete line", not line.endswith(b"\n")),
                ("has other fields", row.keys() != {"schema_version", "item_id", "entity", "referenced", "provenance"}),
                ("has no usable id", not _QID.fullmatch(row["item_id"])),
                ("is there twice", row["item_id"] in films or row["entity"]["id"] in ids),
                ("is from another snapshot", row["provenance"]["snapshot"] != manifest["snapshot"]),
                ("is of another revision", row["provenance"]["revision"] != str(row["entity"]["lastrevid"])),
            ):
                if wrong:
                    raise ValueError(f"line {number} {problem}")
            films.add(row["item_id"])
            ids.add(row["entity"]["id"])
    if number != manifest["films"]:
        raise ValueError(f"{number} films, not {manifest['films']}")
    if digest.hexdigest() != manifest["sha256"]:
        raise ValueError("the content has changed")


def references(entity: dict[str, Any]) -> tuple[set[str], set[str]]:
    """The entries whose names it takes to understand a film, and the languages among them."""
    claims = entity["claims"]
    names = {_target(claim["mainsnak"]) for name in REFERENCES if name != LANGUAGE for claim in claims.get(name, ())}
    for name in RATINGS:
        for claim in claims.get(name, ()):
            qualifiers = claim.get("qualifiers") or {}
            names |= {_target(snak) for other in RATING_REFERENCES for snak in qualifiers.get(other, ())}
    languages = {_target(claim["mainsnak"]) for claim in claims.get(LANGUAGE, ())}
    return names - {None}, languages - {None}


def _target(snak: dict[str, Any]) -> str | None:
    """The entry that a value is, or None if the value is unknown or something else."""
    value = (snak.get("datavalue") or {}).get("value")
    found = value.get("id") if isinstance(value, dict) else None
    return found if isinstance(found, str) and _QID.fullmatch(found) else None


def _object(entity: dict[str, Any], name: str) -> dict[str, Any]:
    """The API writes an empty object as an empty list."""
    found = entity.get(name)
    if found == []:
        return {}
    if not isinstance(found, dict):
        raise Unusable(f"an entry without {name}")
    return found


def _by_id(data: dict[str, Any], ids: list[str], trim: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
    """The answer about each id. One that was merged into another entry gets that entry."""
    entities = data.get("entities")
    if not isinstance(entities, dict) or not all(isinstance(entity, dict) for entity in entities.values()):
        raise Unusable("no entries")
    known = {}
    for key, entity in entities.items():
        redirect = entity.get("redirects")
        for name in (entity.get("id"), redirect.get("from") if isinstance(redirect, dict) else None, key):
            known[str(name)] = entity
    found = {qid: known[qid] for qid in ids if qid in known}
    if len(ids) == 1 and not found:
        if len(entities) != 1:
            raise Unusable("not the entry that was asked for")
        found = dict(zip(ids, entities.values()))  # Asked for on its own, so it can only be this one.
    return {qid: None if "missing" in entity else trim(entity) for qid, entity in found.items()}


def _found(data: dict[str, Any], request: dict[str, Any], page_size: int) -> list[str]:
    try:
        found = data["results"]["bindings"]
        ids = [item_id(row["item"]["value"]) for row in found] if isinstance(found, list) else [None]
    except (KeyError, TypeError):
        raise Unusable("no query result") from None
    if None in ids:
        raise Unusable("a query result that is not an entry")
    if "after" in request:
        numbers = [request["after"], *(int(qid[1:]) for qid in ids)]
        if len(ids) > page_size or any(a >= b for a, b in zip(numbers, numbers[1:])):
            raise Unusable("a page that is not the one that was asked for")
    return ids


def _key(request: dict[str, Any]) -> str:
    return json.dumps(request, sort_keys=True)


def _encode(value: Any) -> bytes:
    """One line. The same value always gives the same one."""
    line = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    if "\\u0000" in line and re.search(r"(?<!\\)(?:\\\\)*\\u0000", line):
        raise Unusable("text with a NUL character")
    try:
        return line.encode("utf-8") + b"\n"
    except UnicodeEncodeError:
        raise Unusable("text that is not valid Unicode") from None


def _text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _to_disk(file: BinaryIO) -> None:
    """Otherwise a power failure could leave an empty file under the final name."""
    file.flush()
    os.fsync(file.fileno())


def _lock(file: BinaryIO) -> None:
    """Held until the file is closed or the process ends, however it ends."""
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(file.fileno(), 0x7FFFFFFE, os.SEEK_SET)  # Far from the content, which others may read.
            try:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            finally:
                os.lseek(file.fileno(), 0, os.SEEK_SET)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise Stopped(f"another run is using {file.name}") from None
