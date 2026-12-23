"""python -m app.catalog verify-converted: which files of the recommendation module may be imported.

No network and no database, and every film is invented.
"""
import json
from types import SimpleNamespace

import pytest

from app.agent.genres import MOVIE_GENRES
from app.catalog.__main__ import main
from tests.integration import conversion

FILMS = [conversion.film(number, {MOVIE_GENRES[number % 13], MOVIE_GENRES[number * 5 % 13]}) for number in range(13)]
FILMS += [conversion.film(13), conversion.film(14, ["恐怖"], minutes=None)]
SIGNED = conversion.vocabulary()
BOTH = ("catalog.jsonl", "presentations.jsonl")


@pytest.fixture
def batch(tmp_path, capsys):
    """Everything as it should be. A test changes one thing and says what the command has to find."""
    folder = tmp_path / "ml" / "raw" / "catalog-5000-v4"
    folder.mkdir(parents=True)
    pairs = [conversion.convert(film, conversion.adapter(SIGNED)) for film in FILMS]
    found = SimpleNamespace(folder=folder, acquired=tmp_path / "films.jsonl", vocabulary=tmp_path / "signed.json",
                            works=[work for work, _ in pairs], cards=[card for _, card in pairs], reported={})
    conversion.acquire(found.acquired, FILMS)
    found.vocabulary.write_text(json.dumps(SIGNED, ensure_ascii=False, indent=1), "utf-8")

    def save():
        for name, records in zip(BOTH, (found.works, found.cards)):
            found.reported[name] = conversion.write(folder / name, records)

    def check():
        code = main(["verify-converted", str(folder), "--acquired", str(found.acquired), "--vocabulary",
                     str(found.vocabulary), "--catalog-sha256", found.reported[BOTH[0]],
                     "--presentations-sha256", found.reported[BOTH[1]].upper()])  # As PowerShell writes it.
        report = json.loads(capsys.readouterr().out)
        assert code == (0 if report["usable"] else 1) and report["usable"] is (not report["problems"])
        return report

    def problems():
        save()
        return {name: found["count"] for name, found in check()["problems"].items()}

    found.save, found.check, found.problems = save, check, problems
    save()
    return found


def everywhere(problem, count=len(FILMS)):
    return {f"{name}: {problem}": count for name in BOTH}


def test_a_complete_pair_is_usable_and_summed_up(batch):
    before = {path: path.read_bytes() for path in batch.folder.parents[2].rglob("*") if path.is_file()}
    report = batch.check()
    assert (report["usable"], report["films"], report["snapshot"], report["vocabulary"]) == (True, 15, conversion.SNAPSHOT, 4)
    assert report["adapters"] == [conversion.adapter(SIGNED)]
    assert (report["without_genre"], report["without_length"]) == (1, 1) and set(report["genres"]) == set(MOVIE_GENRES)
    assert {name: (file["sha256"], file["records"]) for name, file in report["files"].items()} == {
        name: (digest, 15) for name, digest in batch.reported.items()}
    # It only looks, and names no film.
    assert {path: path.read_bytes() for path in batch.folder.parents[2].rglob("*") if path.is_file()} == before
    assert "自编" not in json.dumps(report, ensure_ascii=False) and "movie:" not in json.dumps(report)


def test_files_that_changed_after_they_were_reported(batch):
    for name in BOTH:
        path = batch.folder / name
        content = path.read_bytes()
        path.write_bytes(content.replace(b"1999", b"1998", 1))
        assert batch.check()["problems"] == {f"{name}: is another file than the one that was reported": {"count": 1}}
        path.write_bytes(content[:-40])  # Such as a copy that was interrupted.
        found = batch.check()["problems"]
        assert found[f"{name}: would be rejected as invalid_json"] == {"count": 1, "first_record": 15}
        assert found[f"{name}: lacks films that were acquired"] == {"count": 1}
        path.write_bytes(content)
    assert batch.check()["usable"]


def test_a_conversion_with_an_earlier_or_another_vocabulary(batch):
    drafted = conversion.vocabulary(2, "proposed")
    corrected = conversion.vocabulary(P136={**SIGNED["P136"], "Q900300": {**SIGNED["P136"]["Q900300"], "basis": "other"}})
    expected = everywhere("was not made with version 4 of the vocabulary")
    for name in (conversion.adapter(drafted), conversion.adapter(corrected), conversion.adapter(SIGNED)[:-1],
                 "wikidata-movie-3", "preview-only-v3", None):  # The last ones used no vocabulary from a file.
        batch.works, batch.cards = map(list, zip(*(conversion.convert(film, name) for film in FILMS)))
        assert batch.problems() == expected
    for record in (*batch.works, *batch.cards):
        del record["provenance"]["adapter"]
    assert batch.problems().keys() > expected.keys()


def test_a_pair_from_two_runs(batch):
    newer = [conversion.convert(film, conversion.adapter(SIGNED, "wikidata-movie-4"))[1] for film in FILMS]
    batch.cards = newer
    assert batch.problems() == {"both: were not made by one version of the converter": 1}
    batch.works, batch.cards = batch.cards, batch.works
    assert set(batch.problems()) >= set(everywhere("would be rejected as invalid"))


def test_missing_added_and_repeated_films(batch):
    batch.works.pop(3)
    assert batch.problems() == {"catalog.jsonl: lacks films that were acquired": 1}
    batch.cards.pop(3)
    assert batch.problems() == everywhere("lacks films that were acquired", 1)
    # As many as there should be, but one of them is from the file that waits for a review.
    work, card = conversion.convert(conversion.film(91, ["恐怖"], review=["P921 Q900601 invented"]), conversion.adapter(SIGNED))
    batch.works.append(work)
    batch.cards.append(card)
    assert batch.problems() == (everywhere("lacks films that were acquired", 1) | everywhere("is marked for review", 1)
                                | everywhere("is not among the films that were acquired", 1))
    batch.works[-1:], batch.cards[-1:] = batch.works[:1], batch.cards[:1]
    assert batch.problems() == (everywhere("lacks films that were acquired", 1)
                                | everywhere("would be rejected as duplicate", 1))


@pytest.mark.parametrize("change, problem", [
    ({"genres": ["悬疑"]}, "has a label that is not in the vocabulary"),
    ({"themes": ["恋爱"]}, "has a label that is not in the vocabulary"),
    ({"tags": ["喜剧恐怖"]}, "has a label that is not in the vocabulary"),
    ({"quality_prior": 0.5}, "has a score"), ({"rating_count": 0}, "has a score"), ({"popularity": 3.0}, "has a score"),
    ({"minutes": 0}, "would be rejected as invalid"), ({"research_only": True}, "would be rejected as research_only"),
])
def test_works_with_something_that_was_not_agreed_on(batch, change, problem):
    batch.works[4] |= change
    lost = {"catalog.jsonl: lacks films that were acquired": 1} if "rejected" in problem else {}
    assert batch.problems() == {f"catalog.jsonl: {problem}": 1, **lost}
    assert batch.check()["problems"][f"catalog.jsonl: {problem}"]["first_record"] == 5


@pytest.mark.parametrize("change", [{"revision": "1"}, {"retrieved_at": "2027-01-01T00:00:00Z"}, {"note": "new"},
                                    {"snapshot": "wikidata-2026-12-24"}, {"license": "CC-BY-4.0"}])
def test_records_that_were_made_from_something_else(batch, change):
    for record in (batch.works[0], batch.cards[0]):
        record["provenance"] |= change
    assert batch.problems() == everywhere("has another provenance than the film that was acquired", 1)


def test_works_that_are_cleared_for_vectors_and_cards_of_another_source(batch):
    batch.works[0]["provenance"]["semantic_fields"] = ["title"]
    batch.cards[0]["source"] = "other"
    assert batch.problems() == {"catalog.jsonl: has another provenance than the film that was acquired": 1,
                                "presentations.jsonl: is from another source": 1}


def entries(**changes):
    first, *others = SIGNED["P136"].items()
    return dict([(first[0], {**first[1], **changes}), *others])


@pytest.mark.parametrize("words, reason", [
    (conversion.vocabulary(2), "version 2 of the vocabulary is a draft"),
    (conversion.vocabulary(3, "proposed"), "version 3 of the vocabulary is a draft"),
    (conversion.vocabulary("4"), "is a draft"), (conversion.vocabulary(True), "is a draft"),
    (conversion.vocabulary(4, "proposed"), "nobody has signed 13 of the 13 genres"),
    (conversion.vocabulary(P136=entries(status="proposed")), "nobody has signed 1 of the 13"),
    (conversion.vocabulary(P136=entries(reviewer=" ")), "nobody has signed 1 of the 13"),
    (conversion.vocabulary(P136=entries(term="悬疑")), "does not have the 13 genres"),
    (conversion.vocabulary(P136=dict(list(SIGNED["P136"].items())[1:])), "does not have the 13 genres"),
    (conversion.vocabulary(P136=SIGNED["P136"] | {"Q1": SIGNED["P136"]["Q900300"]}), "once each"),
    (conversion.vocabulary(P921={"Q900600": SIGNED["P136"]["Q900300"]}), "maps topics"),
    ({"P136": {"Q900300": "剧情"}, "P921": {}}, "is no vocabulary"), ([], "is no vocabulary"),
])
def test_a_vocabulary_that_nobody_signed(batch, words, reason):
    batch.vocabulary.write_text(json.dumps(words), "utf-8")
    with pytest.raises(SystemExit, match=f"^Not usable: .*{reason}"):
        batch.check()


def test_nothing_sound_to_compare_with(batch):
    batch.vocabulary.write_text("{", "utf-8")
    with pytest.raises(SystemExit, match="is no vocabulary"):
        batch.check()
    batch.vocabulary.write_text(json.dumps(SIGNED), "utf-8")
    batch.acquired.write_bytes(batch.acquired.read_bytes().replace(b"1999", b"1998"))
    with pytest.raises(SystemExit, match=r"^Not usable: .*films\.jsonl: the content has changed"):
        batch.check()
    conversion.acquire(batch.acquired, FILMS)
    (batch.folder / BOTH[1]).unlink()
    with pytest.raises(SystemExit, match=r"^Cannot read .*presentations\.jsonl"):
        batch.check()


def test_the_real_converter_writes_what_is_expected_here(batch, tmp_path, monkeypatch):
    real = pytest.importorskip("ml.catalog_5000", reason="that module is still on feature/recommendation")
    proposed = real.proposal()
    assert {entry["term"] for entry in proposed["P136"].values()} == set(MOVIE_GENRES)
    assert proposed["version"] == 3 and real.SNAPSHOT == conversion.SNAPSHOT
    # The real proposal waits for real people. Here it is replaced by invented ids that nobody can mistake for it.
    monkeypatch.setattr(real, "proposal", lambda: conversion.vocabulary(3, "proposed"))
    monkeypatch.setattr(real, "SIZE", len(FILMS))
    batch.folder = tmp_path / "converted"
    with batch.acquired.open(encoding="utf-8-sig", newline="") as stream:
        real.convert(stream, batch.folder, batch.vocabulary)
    for name, expected in zip(BOTH, (batch.works, batch.cards)):
        assert [json.loads(line) for line in (batch.folder / name).open("rb")] == expected
        batch.reported[name] = conversion.write(tmp_path / name, expected)
    assert batch.check()["usable"]
