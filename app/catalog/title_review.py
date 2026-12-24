"""Chinese titles that a language model suggested, and what a person decided about each of them.

A suggestion stays a suggestion: it never reaches the database from here. What a person approved, one film
at a time and for a stated reason, is written to a new corrections file for `ml.bilingual_titles`. From
there it takes the same way as every other name. Needs no database. docs/agent/title-review.md explains it.
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, ValidationError,
                      field_validator, model_validator)

from app.catalog.embeddings import MOVING_NAMES
from app.catalog.jsonfiles import add_to_log, explain, parse, read_log
from app.catalog.model_use import ModelUses, Plain, Provider, Version1, tidy
from app.catalog.titles import LocalizedTitle, TitleFile, parse_titles
from app.files import keep_private, write_new
from app.schemas import MovieKey

MAX_CANDIDATES = 200  # What has been agreed on for a first trial. More than that needs a decision.
USES_LOG, REVIEWS_LOG = "model-use.jsonl", "reviews.jsonl"

Status = Literal["pending", "abstained", "approved", "rejected"]


def _exact(version: str) -> str:
    if version.casefold() in MOVING_NAMES:
        raise ValueError("can mean something else tomorrow; give the exact version")
    return version


Exact = Annotated[Plain, AfterValidator(_exact)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _Origin(_Strict):
    """Which model said it, about which state of the catalogue."""
    source: Literal["wikidata"]  # Of the films. Who made the suggestion is the provider.
    snapshot: Plain
    candidate_provider: Provider
    model: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$", max_length=200)]
    model_version: Exact
    prompt_version: Exact


class Candidate(_Strict):
    item_key: MovieKey
    candidate: Plain | None
    decision: Literal["suggest", "abstain"]
    review_status: Literal["pending"]  # Nobody can approve anything by writing it into this file.

    @model_validator(mode="after")
    def _consistent(self) -> Candidate:
        if (self.decision == "suggest") != (self.candidate is not None):
            raise ValueError("a suggestion has a candidate, and an abstention has none")
        return self


class CandidateFile(_Origin):
    schema_version: Version1
    items: Annotated[list[Candidate], Field(min_length=1, max_length=MAX_CANDIDATES)]

    @field_validator("items")
    @classmethod
    def _once_each(cls, items: list[Candidate]) -> list[Candidate]:
        repeated = [key for key, count in Counter(item.item_key for item in items).items() if count > 1]
        if repeated:
            raise ValueError(f"more than once: {', '.join(repeated[:5])}")
        return items


class Review(_Origin):
    """One line of the log. It says by itself where a title came from and why it was accepted."""
    schema_version: Version1 = 1
    candidate_id: str
    item_key: MovieKey
    candidate: Plain | None
    review_status: Literal["approved", "rejected"]
    title_zh_cn: Plain | None
    title_origin: Literal["model", "human"] | None  # human: it is not what the model suggested.
    basis: Plain
    decided_by: Plain
    decided_at: AwareDatetime

    @model_validator(mode="after")
    def _consistent(self) -> Review:
        if self.candidate_id != candidate_id(self, self.item_key, self.candidate):
            raise ValueError("the candidate is not the one that was decided about")
        if (self.review_status == "approved") != (self.title_zh_cn is not None):
            raise ValueError("an approval names the title, and a rejection names none")
        if self.title_origin != _title_origin(self.title_zh_cn, self.candidate):
            raise ValueError("the origin of the title is wrong")
        return self


def candidate_id(origin: _Origin, item_key: str, candidate: str | None) -> str:
    """The same suggestion has the same id in every file, so it is recognised when it comes again."""
    about = [getattr(origin, name) for name in _Origin.model_fields] + [item_key, candidate]
    return hashlib.sha256(json.dumps(about, ensure_ascii=False).encode()).hexdigest()


def _title_origin(title: str | None, candidate: str | None) -> str | None:
    return None if title is None else "model" if title == candidate else "human"


class _Correction(_Strict):
    title_zh_cn: str
    basis: str

    @field_validator("title_zh_cn", "basis")
    @classmethod
    def _usable(cls, value: str) -> str:
        """By the rules of `ml.bilingual_titles`, which tidies what it reads. Here it stays as it was written."""
        if not 1 <= len(tidy(value)) <= 300 or any(unicodedata.category(c) in ("Cc", "Cs") for c in tidy(value)):
            raise ValueError("is empty, too long or has control characters")
        return value


class CorrectionFile(_Strict):
    """What `ml.bilingual_titles --overrides` reads."""
    schema_version: Version1
    snapshot: Plain
    items: dict[MovieKey, _Correction]


@dataclass(frozen=True)
class Entry:
    """A suggestion as a reviewer sees it."""
    item: Candidate
    name: LocalizedTitle  # What the catalogue has now.
    status: Status
    review: Review | None
    others: tuple[str, ...]  # What was approved for this film from other suggestions.


class Reviews:
    """What people have decided. Of several decisions about one suggestion, the latest counts."""

    def __init__(self, path: Path, source: str, snapshot: str) -> None:
        log = [review for review in read_log(path, Review) if (review.source, review.snapshot) == (source, snapshot)]
        self.latest = {review.candidate_id: review for review in log}
        self.approved: dict[str, list[Review]] = {}
        for review in self.latest.values():
            if review.title_zh_cn is not None:
                self.approved.setdefault(review.item_key, []).append(review)
        # Titles that were approved once and are not any more.
        self.taken_back = {(r.item_key, r.title_zh_cn) for r in log if r.title_zh_cn is not None} - {
            (r.item_key, r.title_zh_cn) for reviews in self.approved.values() for r in reviews}


class TitleReview:
    """`folder` has the permissions and the log. `titles` is the approved catalogue's file of names.

    `synthetic` is for tests only and has no switch on the command line. Invented data is refused without
    it, and everything else is refused with it.
    """

    def __init__(self, folder: Path, titles: bytes, *, synthetic: bool = False) -> None:
        self._uses, self._log = folder / USES_LOG, folder / REVIEWS_LOG
        self._synthetic = synthetic
        self._file: TitleFile = parse_titles(titles)
        self._names = {item.item_key: item for item in self._file.items}
        self._check_kind(self._file.snapshot)

    def _check_kind(self, snapshot: str, model_version: str = "") -> None:
        invented = snapshot.casefold().startswith("synthetic")
        if self._synthetic and not invented:
            raise ValueError("a test must not use real data")
        if not self._synthetic and (invented or "fixture" in model_version.casefold()):
            raise ValueError("this is invented data, which is accepted in isolated tests only")

    def candidates(self, content: bytes) -> CandidateFile:
        """Raises ValueError unless all of the file is right and about films of this catalogue."""
        file = parse(CandidateFile, content)
        self._check_kind(file.snapshot, file.model_version)
        if (file.source, file.snapshot) != (self._file.source, self._file.snapshot):
            raise ValueError(f"the catalogue is {self._file.source} {self._file.snapshot!r}, "
                             f"and the suggestions are for {file.source} {file.snapshot!r}")
        if unknown := [item.item_key for item in file.items if item.item_key not in self._names]:
            raise ValueError(f"{len(unknown)} not in the approved catalogue: {', '.join(unknown[:5])}")
        return file

    def _reviews(self) -> Reviews:
        return Reviews(self._log, self._file.source, self._file.snapshot)

    def _require(self, origin: _Origin) -> None:
        ModelUses(self._uses).require(origin.source, origin.snapshot, origin.candidate_provider, origin.model)

    def entries(self, file: CandidateFile) -> Iterator[Entry]:
        """Raises NotPermitted if the model may not have (had) these titles."""
        self._require(file)
        reviews = self._reviews()
        for item in file.items:
            review = reviews.latest.get(candidate_id(file, item.item_key, item.candidate))
            status = review.review_status if review else "pending" if item.candidate else "abstained"
            others = {r.title_zh_cn for r in reviews.approved.get(item.item_key, []) if r != review}
            yield Entry(item, self._names[item.item_key], status, review, tuple(sorted(others)))

    def decide(self, file: CandidateFile, item_key: str, *, title: str | None, basis: str, decided_by: str,
               revise: bool = False) -> tuple[Review, bool]:
        """Approves `title` for one film, or rejects the suggestion if it is None. Says whether that is new.

        The title has to be given even if it is the suggested one: so it is what the reviewer has read.
        Rejecting needs no permission, because it only takes something away.
        """
        item = next((item for item in file.items if item.item_key == item_key), None)
        if item is None:
            raise ValueError(f"{item_key} is not in the file")
        origin = {name: getattr(file, name) for name in _Origin.model_fields}
        try:
            review = Review(**origin, candidate_id=candidate_id(file, item_key, item.candidate), item_key=item_key,
                            candidate=item.candidate, review_status="rejected" if title is None else "approved",
                            title_zh_cn=title, title_origin=_title_origin(title, item.candidate), basis=basis,
                            decided_by=decided_by, decided_at=datetime.now(timezone.utc))
        except ValidationError as exc:
            raise ValueError(explain(exc)) from None
        if title is not None:
            self._require(file)
        reviews = self._reviews()
        previous = reviews.latest.get(review.candidate_id)
        if previous is not None:
            if previous.model_copy(update={"decided_at": review.decided_at}) == review:
                return previous, False
            if not revise:
                raise ValueError(f"this suggestion was {previous.review_status} on {previous.decided_at:%Y-%m-%d}; "
                                 "add --revise to change that")
        if title is not None:
            if self._names[item_key].title_zh_cn is not None:
                raise ValueError(f"{item_key} has a Chinese name already, and a suggestion never replaces one")
            others = [r for r in reviews.approved.get(item_key, []) if r.candidate_id != review.candidate_id]
            if any(r.title_zh_cn != title for r in others):
                raise ValueError(f"another title was approved for {item_key}; change that decision first")
        add_to_log(self._log, review)
        return review, True

    def export(self, output: Path, *, earlier: bytes | None) -> dict[str, Any]:
        """Writes the earlier corrections and the approved titles to a new file, or nothing if none is new.

        The earlier ones are kept as they are. Whatever contradicts them, the catalogue or another approval
        stops all of it: a person has to say what is right.
        """
        kept = self._corrections(earlier) if earlier is not None else {}
        log = self._reviews()
        if gone := [key for key, entry in kept.items() if (key, tidy(entry["title_zh_cn"])) in log.taken_back]:
            raise ValueError(f"the approval was taken back for {', '.join(gone[:5])}; "
                             "remove it from a copy of the earlier corrections first")
        if not log.approved:
            raise ValueError("no title has been approved for this catalogue")
        added: dict[str, Review] = {}
        for key, reviews in log.approved.items():
            if key not in self._names:
                continue
            said = {review.title_zh_cn for review in reviews} | ({self._names[key].title_zh_cn} - {None})
            if key in kept:
                said.add(tidy(kept[key]["title_zh_cn"]))
            if len(said) > 1:
                raise ValueError(f"there are different titles for {key}: approved, in the catalogue or corrected earlier")
            if key not in kept:
                added[key] = max(reviews, key=lambda review: review.decided_at)
                self._require(added[key])
        report = {"written": bool(added), "kept": len(kept), "added": len(added),
                  "added_from": dict(Counter(review.title_origin for review in added.values())),
                  "not_in_catalogue": len(log.approved.keys() - self._names.keys())}
        if added:
            items = kept | {key: {"title_zh_cn": r.title_zh_cn, "basis": r.basis} for key, r in added.items()}
            content = json.dumps({"schema_version": 1, "snapshot": self._file.snapshot,
                                  "items": dict(sorted(items.items()))}, ensure_ascii=False, indent=2).encode() + b"\n"
            keep_private(output)
            write_new(output, content)
            report["sha256"] = hashlib.sha256(content).hexdigest()
        return report

    def _corrections(self, content: bytes) -> dict[str, dict[str, str]]:
        file = parse(CorrectionFile, content)
        if file.snapshot != self._file.snapshot:
            raise ValueError(f"the earlier corrections are for {file.snapshot!r}")
        if unknown := file.items.keys() - self._names.keys():
            raise ValueError(f"{len(unknown)} earlier corrections are not in the approved catalogue")
        return file.model_dump()["items"]
