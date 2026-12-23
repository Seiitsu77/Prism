"""From candidates to a finished file, one request after the other.

What happens next depends only on the selection and on the answers so far, and every answer goes into the
checkpoint before it is used. To resume is therefore to run again: a request that was answered before is
read from the checkpoint. The output gets its name in the very last step, so it is complete or not there.

With groups there are two outputs: the films that nothing speaks against, and those that a person has to look at.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter, deque
from collections.abc import Callable, Iterator
from contextlib import ExitStack, suppress
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from itertools import islice
from math import ceil
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import urlencode

from app.files import publish
from app.wikidata.client import Client, Stopped, TooMuch, Unusable
from app.wikidata.groups import Group, allocate, band_name, weights, within
from app.wikidata.report import Report, Tally
from app.wikidata.selection import (
    Selection,
    Stratum,
    candidates_query,
    is_sensitive,
    item_id,
    pornographic,
    stated,
    subclasses_query,
    why_not,
)

API = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
FORMAT = 3  # Of the checkpoint. An older one cannot be resumed.
BATCH = 50  # The most that the API answers at once.
PATIENCE = 2  # How often a query about several years may fail as if it were too much, before it asks about fewer.
MAX_LAG = 5
MAX_AGE = timedelta(days=7)  # Of a checkpoint. A snapshot should not mix data that is further apart.

LANGUAGE = "P364"
# The language codes in the entry of a language. The last one is what labels and titles use.
CODES = ("P305", "P218", "P424")
# Genre, director, production company, series, language, main subject, award. Not the cast (P161): four in five
# names would be theirs, and nothing uses them. Their ids stay in the statements of the film.
REFERENCES = ("P136", "P57", "P272", "P179", LANGUAGE, "P921", "P166")
# Who gave a review score or counted ratings, and by which method. These are qualifiers of the score.
RATINGS, RATING_REFERENCES = ("P444", "P7887"), ("P447", "P459")
_QID = re.compile(r"Q[1-9][0-9]*")


@dataclass(frozen=True)
class Paths:
    output: Path
    groups: bool = False  # Then there is a second file.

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

    @property
    def review(self) -> Paths:
        """Of the films that a person has to look at, such as films.review.jsonl."""
        return Paths(self.output.with_name(f"{self.output.stem}.review{self.output.suffix}"))

    def check(self) -> None:
        """Nothing that somebody may need is ever replaced."""
        for path in (self.output,) if self.checkpoint.exists() else (
                *self._all(), *(self.review._all() if self.groups else ())):
            if os.path.lexists(path):
                raise FileExistsError(f"{path} exists already. Choose another name, or move it away first")

    def _all(self) -> tuple[Path, ...]:
        return self.output, self.manifest, self.unfinished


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
        self._now, self._places, self._path = now, {}, path
        self.attempts: list[dict[str, Any]] = []  # Those of earlier runs too.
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
                elif "attempt" in entry:
                    self.attempts.append(entry["attempt"])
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
        if key not in self._places:
            self._append(fetch(lambda answer: _encode({"request": request, "retrieved_at": _text(self._now()),
                                                       "answer": answer})), key)
        return self.read(key)

    def note(self, attempt: dict[str, Any]) -> None:
        self.attempts.append({"at": _text(self._now()), **attempt})
        self._append(_encode({"attempt": self.attempts[-1]}))

    def requests(self) -> dict[str, Any]:
        """What the whole acquisition asked for, however often it was interrupted."""
        hosts = {}
        for host in sorted({a["host"] for a in self.attempts}):
            seconds = [a["seconds"] for a in self.attempts if a["host"] == host]
            hosts[host] = {"requests": len(seconds), "seconds": round(sum(seconds), 1), "slowest": max(seconds)}
        return {"total": len(self.attempts), "retries": len(self.attempts) - len(self._places),
                "failed": dict(Counter(a["problem"] for a in self.attempts if a["problem"])),
                "bytes": sum(a["bytes"] for a in self.attempts), "hosts": hosts}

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
        self._pornographic: set[str] = set()  # The classes, with everything below them.
        self._pending: set[str] = set()  # The same, and none of them is in both.
        self._ids: dict[str, str] = {}  # Every id that is taken, also as the target of a redirect, and by which film.
        self._gone: set[str] = set()
        self._span = selection.years_per_query
        self._avoid = set(selection.avoid)
        self._films: list[tuple[str, str]] = []  # The id of a film, and the request that it was in the answer to.
        self._topics: dict[str, list[tuple[str, str]]] = {}  # The genres and subjects of each film.
        self._named: dict[str, dict[str, Any] | None] = {}  # What is known by name. None: there is no such entry.
        self._names: set[str] = set()
        self._languages: set[str] = set()

    # What is asked for.

    def _query(self, request: dict[str, Any], query: str, what: str, other: str | None = None,
               patience: int | None = None) -> list[tuple[str, Any]] | None:
        """Each id with the other value of its line. None if this is too much for the server, now or in an
        earlier run: the answer is remembered, so that nobody waits for the same failure again."""
        def fetch(encode: Callable[[Any], bytes]) -> bytes:
            try:
                return self.client.get(f"{SPARQL}?{urlencode({'query': query})}",
                                       lambda data: encode(_found(data, request, other, self.selection.page_size)),
                                       "application/sparql-results+json", what=what, patience=patience)
            except TooMuch:
                return encode(None)
        return self.checkpoint.ask(request, fetch)["answer"]

    def _entities(self, ids: list[str], props: str, trim: Callable[[dict[str, Any]], Any], what: str,
                  languages: tuple[str, ...] = ()) -> Iterator[tuple[str, Any, str]]:
        """Each id with what is known about it, or None if there is no such entry, and the key of the request.
        Names come in all languages unless some are given."""
        request = {"ids": ids, "props": props, "languages": list(languages)}
        url = f"{API}?" + urlencode({
            "action": "wbgetentities", "format": "json", "ids": "|".join(ids), "props": props,
            **({"languages": "|".join(languages)} if languages else {}), "redirects": "yes", "maxlag": MAX_LAG})
        answer = self.checkpoint.ask(request, lambda encode: self.client.get(
            url, lambda data: encode(_by_id(data, ids, trim)), what=what))["answer"]
        key = _key(request)
        yield from ((qid, answer[qid], key) for qid in ids if qid in answer)
        # The API leaves out what would make an answer too large. Two ids may also lead to the same entry.
        if rest := [qid for qid in ids if qid not in answer]:
            half = len(rest) if len(rest) < len(ids) else (len(rest) + 1) // 2
            for part in filter(None, (rest[:half], rest[half:])):
                yield from self._entities(part, props, trim, what, languages)

    # The steps.

    def excluded_classes(self) -> set[str]:
        """With everything below them. Also makes sure that the ids mean what somebody thinks they mean."""
        chosen = self.selection
        wanted = [*chosen.include, *chosen.exclude, *chosen.pornographic, *chosen.pending]
        for qid, found, _ in self._entities(wanted, "labels", lambda entity: {"id": entity["id"], **self._labels(entity)},
                                            "classes", chosen.languages):
            if found is None or found["id"] != qid:
                raise Stopped(f"there is no class {qid}" if found is None else f"class {qid} is now {found['id']}")
            self.classes[qid] = next((found["labels"][code]["value"] for code in ("en", "mul", *found["labels"])
                                      if code in found["labels"]), None)
            self._named[qid] = {"labels": found["labels"]}
        for qid in chosen.pornographic:
            if "porn" not in (self.classes[qid] or "").lower():  # Then the filter would let everything through.
                raise Stopped(f"class {qid} should be about pornography, and is called {self.classes[qid]}")
        self.log("classes: " + ", ".join(f"{qid} {name}" for qid, name in self.classes.items()))
        roots = [*chosen.exclude, *chosen.pornographic, *chosen.pending]
        below = self._query({"subclasses": roots}, subclasses_query(roots), "subclasses", "root")
        excluded, explicit, self._pending = (
            {*some, *(qid for qid, root in below if root in some)}
            for some in (chosen.exclude, chosen.pornographic, chosen.pending))
        self._pornographic = explicit - self._pending
        if both := (excluded | explicit | self._pending) & set(chosen.include):
            raise Stopped(f"{', '.join(sorted(both))} is included, and below an excluded class")
        return excluded

    def candidates(self) -> list[tuple[Stratum, list[str]]]:
        """Of every stratum, in their order. A film with several release dates counts where it is found first."""
        seen, released, found = set(), {}, []
        for years in self.selection.years:
            released[years] = {qid: pages for qid, pages in self._released_in(*years) if qid not in seen}
            seen |= released[years].keys()
        for stratum in self.selection.strata():
            ids = [qid for years in stratum.years for qid, pages in released[years].items()
                   if stratum.pages is None or within(pages, stratum.pages)]
            self.log(f"{stratum.name}: {len(ids)} candidates")
            found.append((stratum, self.selection.in_order(ids)))
        return found

    def _released_in(self, first: int, last: int) -> Iterator[tuple[str, int | None]]:
        """Asks about several years at once. If that is too much for the server, it is half as many from then on."""
        while first <= last:
            end = min(first + self._span - 1, last)
            if (found := self._pages(first, end)) is None:
                self._span = (end - first + 2) // 2
                self.log(f"{first}-{end}: too much at once, going on with {self._span} years")
                continue
            yield from found
            first = end + 1

    def _pages(self, first: int, last: int) -> list[tuple[str, int | None]] | None:
        found, after = [], 0
        while True:
            page = self._query({"years": [first, last], "after": after}, candidates_query(self.selection, first, last, after),
                               f"candidates {first}-{last}", "pages" if self.selection.by_pages else None,
                               PATIENCE if first < last else None)
            if page is None:
                return None
            found += page
            if len(page) < self.selection.page_size:
                return found
            after = int(page[-1][0][1:])

    def _take(self, wanted: int, stream: _Stream) -> int:
        """Goes on with a stratum until it has supplied so many more films, or has no others."""
        first = len(self._films)
        tally, before = stream.tally, stream.tally.films
        while (lacking := wanted - (tally.films - before)) > 0:
            if not stream.fetched:
                # As many as it will probably take, going by those of this stratum that were looked at so far.
                size = ceil(lacking * (tally.looked_at + 1) / (tally.films + 1))
                batch = list(islice(filter(self._is_new, stream.ids), min(BATCH, size)))
                if not batch:
                    stream.empty = True
                    break
                self.report.fetched += len(batch)
                # The order in which the answers come must not decide which film is kept.
                answers = {qid: (entity, key) for qid, entity, key in
                           self._entities(batch, "info|labels|aliases|claims|sitelinks", self._film, "films")}
                stream.fetched.extend((qid, *answers[qid]) for qid in batch)
            qid, entity, key = stream.fetched.popleft()
            tally.looked_at += 1
            if problem := self._problem(qid, entity, stream.check):
                tally.rejected[problem] = tally.rejected.get(problem, 0) + 1
            else:
                tally.films += 1
                self._keep(qid, entity, key)
        stream.taken = [qid for qid, _ in self._films[first:]]
        return tally.films - before

    def _is_new(self, qid: str) -> bool:
        if (other := self._ids.get(qid, qid)) != qid:
            self.report.duplicates[qid] = other
        return qid not in self._ids and qid not in self._gone and qid not in self._avoid

    def _problem(self, qid: str, entity: dict[str, Any] | None, check: Callable[[dict[str, Any]], str | None]) -> str | None:
        if entity is None:
            self.report.missing.append(qid)
            self._gone.add(qid)
            return "deleted"
        if problem := check(entity):
            if problem in ("pornographic", "pending_classification"):
                getattr(self.report, problem)[qid] = self._explicit(entity)
            return problem
        if other := self._ids.get(entity["id"]) or self._ids.get(qid):
            self.report.duplicates[qid] = other
            return "duplicate"
        return "in_another_file" if entity["id"] in self._avoid else None

    def _keep(self, qid: str, entity: dict[str, Any], key: str) -> None:
        self._ids[qid] = self._ids[entity["id"]] = qid
        self._films.append((qid, key))
        if entity["id"] != qid:
            self.report.redirected[qid] = entity["id"]
        # Only a film from an earlier file can be one. Somebody may have liked it, so a person decides.
        if found := self._explicit(entity):
            self.report.review[qid] = found
        self._topics[qid] = [(name, topic) for name in ("P136", "P921") for topic in stated(entity, name)]
        names, languages = references(entity)
        self._names |= names
        self._languages |= languages

    def _explicit(self, entity: dict[str, Any]) -> list[str]:
        found = pornographic(entity, self._pornographic | self._pending)
        self._names |= {reason.split()[1] for reason in found}  # So that a person can judge them later.
        return found

    def select(self) -> None:
        chosen, report = self.selection, self.report
        excluded = self.excluded_classes()
        if chosen.previous:
            earlier = _Stream(iter(chosen.previous), lambda entity: None, Tally(len(chosen.previous)))
            report.strata["previous"] = earlier.tally
            self._take(len(chosen.previous), earlier)
            self.log(f"{len(self._films)} of {len(chosen.previous)} previous films are still there")

        def checking(stratum: Stratum) -> Callable[[dict[str, Any]], str | None]:
            def check(entity: dict[str, Any]) -> str | None:
                try:
                    return why_not(entity, chosen, stratum, excluded, self._pornographic, self._pending)
                except (KeyError, TypeError, ValueError, AttributeError):
                    return "unexpected_structure"
            return check

        streams = {}
        for stratum, ids in self.candidates():
            streams[stratum.name] = _Stream(iter(ids), checking(stratum), Tally(len(ids)))
            report.strata[stratum.name] = streams[stratum.name].tally
            report.candidates += len(ids)
        if chosen.groups:
            each = len(chosen.years)
            for number, group in enumerate(chosen.groups):
                self._fill(group, list(streams.values())[number * each:(number + 1) * each])
            if not any(tally.films for tally in report.strata.values()):
                raise Stopped("no film qualifies. Delete the checkpoint, and ask for others")
        else:
            self._share(streams)
        report.finish()

    def _share(self, streams: dict[str, _Stream]) -> None:
        """Equal shares. What a stratum cannot supply is shared among the others."""
        while (lacking := max(0, self.selection.count - len(self._films))) and streams:
            share, extra = divmod(lacking, len(streams))
            for number, (name, stream) in enumerate(list(streams.items())):
                wanted = share + (number < extra)
                got = self._take(wanted, stream)
                self.log(f"{name}: {stream.tally.films} films, {len(self._films)} in total")
                if got < wanted:
                    del streams[name]
        if lacking:
            raise Stopped(f"only {len(self._films)} films qualify, not {self.selection.count}. "
                          "Delete the checkpoint, and ask for fewer films or for more years")

    def _fill(self, group: Group, streams: list[_Stream]) -> None:
        """Takes the films of a group. How many of which years follows from the numbers of candidates. What some
        years cannot supply comes from the others of the same group, and what these cannot either is reported.

        Going on until a stratum has enough films that need not be looked at gives the same films as deciding about
        each one in turn. It only takes far fewer requests for the names of their genres and subjects."""
        chosen, name = self.selection, f"{band_name(group.pages)} pages"
        sizes = [stream.tally.candidates for stream in streams]
        shares, limits = weights(sizes, chosen.uniform_percent), [size * chosen.cap_percent // 100 for size in sizes]
        goals = allocate(group.films, shares, limits)
        for stream, goal in zip(streams, goals):
            stream.tally.quota = goal
        while any(goal > stream.tally.films for stream, goal in zip(streams, goals)):
            while behind := [(stream, goal - stream.tally.films) for stream, goal in zip(streams, goals)
                             if goal > stream.tally.films and not stream.empty]:
                for stream, lacking in behind:
                    self._take(lacking, stream)
                self._set_aside([stream for stream, _ in behind])
            taken = [stream.tally.films for stream in streams]
            more = allocate(group.films - sum(taken), shares,
                            [0 if stream.empty else limit - films for stream, limit, films in zip(streams, limits, taken)])
            goals = [films + extra for films, extra in zip(taken, more)]
        films = sum(stream.tally.films for stream in streams)
        self.log(f"{name}: {films} films, and {sum(stream.tally.set_aside for stream in streams)} for a person to look at")
        if films < group.films:
            self.report.shortages[name] = group.films - films

    def _set_aside(self, streams: list[_Stream]) -> None:
        """Those of the films just taken that a person has to look at do not count."""
        self._mark([qid for stream in streams for qid in stream.taken])
        for stream in streams:
            marked = sum(qid in self.report.review for qid in stream.taken)
            stream.tally.films -= marked
            stream.tally.set_aside += marked

    def _mark(self, films: list[str]) -> None:
        self._learn({topic for qid in films for _, topic in self._topics[qid]}, "topics")
        for qid in films:
            if found := [f"{property_} {topic}" for property_, topic in self._topics[qid]
                         if is_sensitive(self._name(topic) or "", self.selection.sensitive)]:
                self.report.review.setdefault(qid, []).extend(found)

    def names(self) -> dict[str, Any]:
        """The names of everything that the films refer to, and the codes of the languages. With them, whatever is
        in the report can be understood without looking it up."""
        report = self.report
        if not self.selection.groups:
            self._mark([qid for qid, _ in self._films])
        self._learn(self._names - self._languages, "names")
        codes = self._look_up(self._languages, "labels|claims", self._language, "languages")
        for reasons in (report.pornographic, report.pending_classification, report.review):
            for qid, found in reasons.items():
                reasons[qid] = [" ".join(filter(None, (reason, self._name(reason.split()[1])))) for reason in found]
        report.unchecked_topics = sorted({topic for topics in self._topics.values() for _, topic in topics
                                          if self._name(topic) is None}, key=lambda qid: int(qid[1:]))
        return {qid: entity for qid, entity in (self._named | codes).items() if entity is not None}

    def _learn(self, ids: set[str], what: str) -> None:
        self._named |= self._look_up(ids - self._named.keys(), "labels", self._labels, what)

    def _look_up(self, ids: set[str], props: str, trim: Callable[[dict[str, Any]], Any], what: str) -> dict[str, Any]:
        found, queue = {}, iter(sorted(ids, key=lambda qid: int(qid[1:])))
        while batch := list(islice(queue, BATCH)):
            found |= {qid: entity for qid, entity, _ in self._entities(batch, props, trim, what, self.selection.languages)}
            self.log(f"{what}: {len(found)} of {len(ids)}")
        return found

    def _name(self, qid: str) -> str | None:
        labels = (self._named.get(qid) or {}).get("labels", {})
        return next((labels[code]["value"] for code in ("en", "mul") if code in labels), None)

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
                                  "revision": str(entity["lastrevid"]),
                                  # The adapter copies this, and approving a whole source then leaves the film out.
                                  **({"review": self.report.review[qid]} if qid in self.report.review else {})}}

    # Which parts of an entry are kept.

    def _labels(self, entity: dict[str, Any]) -> dict[str, Any]:
        labels = _named(entity)
        return {"labels": {code: labels[code] for code in self.selection.languages if code in labels}}

    def _language(self, entity: dict[str, Any]) -> dict[str, Any]:
        claims = _object(entity, "claims")
        return self._labels(entity) | {"claims": {name: claims[name] for name in CODES if name in claims}}

    def _film(self, entity: dict[str, Any]) -> dict[str, Any]:
        """Everything as received except the descriptions. Titles stay in all languages: many films have none in
        Chinese or English, and which one to show is for the adapter to decide."""
        claims = _object(entity, "claims")
        film = {**{name: entity.get(name) for name in ("id", "type", "lastrevid", "modified")}, "labels": _named(entity),
                "aliases": _object(entity, "aliases"), "claims": claims, "sitelinks": _object(entity, "sitelinks")}
        if not (isinstance(film["id"], str) and _QID.fullmatch(film["id"]) and film["type"] == "item"
                and type(film["lastrevid"]) is int and isinstance(film["modified"], str)
                and all(isinstance(claim, dict) and isinstance(claim.get("mainsnak"), dict)
                        for some in claims.values() for claim in some)):
            raise Unusable("an entry of another form than expected")
        return film


class _Stream:
    """The films of a stratum, in the order in which they are looked at."""

    def __init__(self, ids: Iterator[str], check: Callable[[dict[str, Any]], str | None], tally: Tally):
        self.ids, self.check, self.tally = ids, check, tally
        self.fetched: deque[tuple[str, dict[str, Any] | None, str]] = deque()  # And not looked at yet.
        self.empty = False  # There are no others.
        self.taken: list[str] = []  # The films that it supplied when it was last asked.


def acquire(selection: Selection, output: Path, client: Client, *,
            now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
            log: Callable[[str], None] = lambda message: None) -> dict[str, Any]:
    """Writes the file and returns its manifest. After Stopped, or any crash, the same call goes on from there."""
    paths = Paths(output, bool(selection.groups))
    paths.check()
    output.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = Checkpoint(paths.checkpoint, selection, now)
    try:
        paths.check()  # Again: until now another run could have finished it.
        client.note = checkpoint.note
        run = Run(selection, checkpoint, client, log)
        run.select()
        names = run.names()
        # The file with this name comes last. While it is not there, nothing is finished.
        files = [_Output(paths.review), _Output(paths)] if paths.groups else [_Output(paths)]
        with ExitStack() as opened:
            for file in files:
                opened.enter_context(file)
            for row in run.rows(names):
                aside = paths.groups and "review" in row["provenance"]
                if not aside:
                    run.report.describe(row["entity"], selection.as_of)
                files[0 if aside else -1].write(row)
        chosen, report = selection.as_json(), asdict(run.report)
        common = {"schema_version": 1, "snapshot": selection.snapshot, "started_at": _text(checkpoint.started_at),
                  "finished_at": _text(now()),
                  "selection": {**chosen, **{name: len(chosen[name]) for name in ("previous", "avoid")}}}
        manifests = [{**common, **files[-1].described(), "classes": run.classes, "report": report,
                      "requests": {**checkpoint.requests(), "log": checkpoint.attempts}}]
        if paths.groups:
            manifests = [{**common, **files[0].described(), "review_of": output.name,
                          "report": {"review": report["review"]}},
                         {**manifests[0], "review_file": files[0].described(), "report": {**report, "review": {}}}]
        for file in files:
            file.check()
        for file, manifest in zip(files, manifests):
            _verify(file.paths.unfinished, manifest)
            with file.paths.manifest.open("wb") as described:
                described.write(json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n")
                _to_disk(described)
        for file in files:
            file.publish()
    finally:
        checkpoint.close()
    for leftover in (*(file.paths.unfinished for file in files), paths.checkpoint):
        with suppress(OSError):  # The file is finished. What cannot be deleted now does no harm.
            leftover.unlink()
    return manifests[-1]


class _Output:
    """A file while it is written, under a name that says that it is not finished."""

    def __init__(self, paths: Paths):
        self.paths, self.films, self.size, self._digest = paths, 0, 0, hashlib.sha256()

    def __enter__(self) -> _Output:
        self._file = self.paths.unfinished.open("wb")
        return self

    def __exit__(self, kind: Any, *details: Any) -> None:
        with self._file:
            if kind is None:
                _to_disk(self._file)

    def write(self, row: dict[str, Any]) -> None:
        line = _encode(row)
        self._digest.update(line)
        self.size += self._file.write(line)
        self.films += 1

    def described(self) -> dict[str, Any]:
        return {"file": self.paths.output.name, "films": self.films, "bytes": self.size, "sha256": self._digest.hexdigest()}

    def check(self) -> None:
        """An interruption can come after the first of two files got its name. Then it is this very file. If it is
        somebody else's, its manifest must stay as well."""
        if os.path.lexists(self.paths.output) and not self._is_published():
            raise FileExistsError(f"{self.paths.output} exists already, and is not from this run. Move it away first")

    def publish(self) -> None:
        try:
            publish(self.paths.unfinished, self.paths.output)
        except FileExistsError:
            if not self._is_published():
                raise

    def _is_published(self) -> bool:
        digest = hashlib.sha256()
        with self.paths.output.open("rb") as file:
            while part := file.read(1 << 20):
                digest.update(part)
        return digest.digest() == self._digest.digest()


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


def _named(entity: dict[str, Any]) -> dict[str, Any]:
    labels = _object(entity, "labels")
    if not all(isinstance(label, dict) and isinstance(label.get("value"), str) for label in labels.values()):
        raise Unusable("labels of another form than expected")
    return labels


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


def _found(data: dict[str, Any], request: dict[str, Any], other: str | None, page_size: int) -> list[tuple[str, Any]]:
    """The entries of a query result, each with the other value: the class it is below, or its number of pages."""
    try:
        rows = data["results"]["bindings"]
        if not isinstance(rows, list):
            raise TypeError
        read = {None: lambda row: None, "root": lambda row: item_id(row["root"]["value"]),
                "pages": lambda row: int(row["pages"]["value"])}[other]
        found = [(item_id(row["item"]["value"]), read(row)) for row in rows]
    except (KeyError, TypeError, ValueError):
        raise Unusable("no query result") from None
    if any(qid is None for qid, _ in found):
        raise Unusable("a query result that is not an entry")
    if "after" in request:
        numbers = [request["after"], *(int(qid[1:]) for qid, _ in found)]
        if len(found) > page_size or any(a >= b for a, b in zip(numbers, numbers[1:])):
            raise Unusable("a page that is not the one that was asked for")
    return found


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
