"""What ends up in the file, and that there is no file before everything is in it."""
import copy
import json
import multiprocessing
import os
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.wikidata import pipeline
from app.wikidata.client import Answer, Stopped
from app.wikidata.pipeline import Checkpoint, verify
from app.wikidata.selection import Selection
from tests.integration.wikidata.conftest import (
    NOW,
    PORNOGRAPHY,
    SUBGENRE,
    FakeWikidata,
    claim,
    entry,
    film,
    item,
    rows,
    shares,
    text,
)

DOCUMENT = (Path(__file__).parents[3] / "docs/agent/wikidata-adapter-handoff.md").read_text("utf-8")
DOCUMENTED = json.loads(re.search(r"^```json\n(.*?)^```", DOCUMENT, re.MULTILINE | re.DOTALL)[1])


def selection(count=60, **options):
    years = ((1980, 1989), (1990, 1999), (2000, 2009)) if count else ()
    return Selection(**{"snapshot": "wikidata-2027-01-15", "as_of": date(2027, 1, 15), "count": count, "years": years,
                        **options})


def only(*ids, **options):
    """No new films, only these."""
    return selection(0, previous=ids, **options)


@pytest.fixture
def output(tmp_path):
    return tmp_path / "out" / "films.jsonl"


def files(output):
    return sorted(path.name for path in output.parent.iterdir()) if output.parent.exists() else []


# The content.


def test_the_documented_line_is_what_the_command_writes(output):
    """The adapter is written from that example, so this is the agreement between the two modules."""
    entity = DOCUMENTED["entity"]
    received = {**copy.deepcopy(entity), "pageid": 1, "ns": 0, "title": entity["id"], "descriptions": {}}
    others = [entry(qid, claims=[claim("P1", text("not needed"))]) | copy.deepcopy(found)
              for qid, found in DOCUMENTED["referenced"].items()]
    for one in others:
        one["labels"]["fr"] = {"language": "fr", "value": "not one of the languages that names are kept in"}
    FakeWikidata(received, *others).run(only("Q900001"), output)
    assert rows(output) == [DOCUMENTED]


def test_statements_and_sitelinks_stay_exactly_as_they_were_received(output):
    """Whoever studies the ratings later needs the qualifiers, the ranks, the references and the order."""
    said = [
        claim("P136", item("Q1")), claim("P136", item("Q2"), rank="deprecated"), claim("P921", item("Q3")),
        claim("P179", item("Q4"), P1545=text("2", "string")), claim("P57", item("Q5")), claim("P161", item("Q6"), P453=item("Q7")),
        claim("P166", item("Q8"), P585=("time", {"type": "time", "value": {"time": "+1996-00-00T00:00:00Z", "precision": 9}})),
        claim("P345", text("tt0000000")), claim("P444", text("87%", "string"), P447=item("Q9"), P459=item("Q10")),
        claim("P444", text("7.4/10", "string"), rank="preferred", P447=item("Q11"), P459=None),
        claim("P7887", ("quantity", {"type": "quantity", "value": {"amount": "+52", "unit": "1"}}), P447=item("Q13"),
              P585=("time", {"type": "time", "value": {"time": "+2020-01-02T00:00:00Z", "precision": 11}})),
        claim("P9999", item("Q12")),
    ]
    links = {"zhwiki": {"site": "zhwiki", "title": "片", "badges": ["Q17437796"]}, "enwiki": {"site": "enwiki", "title": "F", "badges": []}}
    one = film(50, "1995-05-05", *said, sitelinks=links, aliases={
        "zh": [{"language": "zh", "value": "甲"}, {"language": "zh", "value": "乙"}], "ja": [{"language": "ja", "value": "x"}]},
        labels={"zh": "片\u2028名\\u0000", "mul": "F", "en": "F", "ja": "エフ"})
    names = [entry(f"Q{n}", {"en": f"Name {n}", "de": f"Name {n}"}) for n in range(1, 14)]
    FakeWikidata(one, *names).run(only("Q50"), output)
    [row] = rows(output)
    assert (row["entity"]["claims"], row["entity"]["sitelinks"]) == (one["claims"], links)
    assert (row["entity"]["labels"], row["entity"]["aliases"]) == (one["labels"], one["aliases"])
    assert set(row["entity"]) == {"id", "type", "lastrevid", "modified", "labels", "aliases", "claims", "sitelinks"}
    # Names for genre, subject, series, director, awards, and for who rated it and how. Not for the cast, roles or
    # unknown properties. The ids of the cast are still there, in the statements.
    assert set(row["referenced"]) == {f"Q{n}" for n in (1, 2, 3, 4, 5, 8, 9, 10, 11, 13)}
    assert row["entity"]["claims"]["P161"][0]["mainsnak"]["datavalue"]["value"]["id"] == "Q6"
    assert row["referenced"]["Q3"] == {"labels": {"en": {"language": "en", "value": "Name 3"}}}


@pytest.mark.parametrize("languages, kept", [((), set()), (("zh", "en", "ja"), {"ja"})])
def test_names_can_be_kept_in_other_languages_as_well(output, languages, kept):
    """Titles are, whatever is asked for."""
    one = film(50, "1995-05-05", claim("P57", item("Q5")), labels={"ja": "映画", "en": "F", "ko": "x"})
    options = {"languages": languages} if languages else {}
    FakeWikidata(one, entry("Q5", {"ja": "監督", "ko": "y"})).run(only("Q50", **options), output)
    [row] = rows(output)
    assert set(row["entity"]["labels"]) == {"ja", "en", "ko"} and set(row["referenced"]["Q5"]["labels"]) == kept


def test_a_title_in_any_language_is_kept_and_none_is_no_reason_to_leave_a_film_out(output):
    def title(language, value, **more):
        return claim("P1476", ("monolingualtext", {"type": "monolingualtext", "value": {"language": language, "text": value}}), **more)
    said = {
        1: ({"kn": "ಚಿತ್ರ"}, []),  # Only a label, and in the language of the film.
        2: ({}, [title("te", "చిత్రం"), title("hi", "चित्र", rank="preferred"), title("fr", "Le film", rank="deprecated")]),
        3: ({"zh-hant": "影片", "en": "Film", "pt-br": "Filme"}, [title("pt-br", "Filme")]),
        4: ({}, []),
    }
    language = entry("Q80002", {"en": "Kannada"}, [claim("P218", text("kn")), claim("P424", text("kn")), claim("P1", text("x"))])
    world = FakeWikidata(language, *(film(n, "1995-05-05", *titles, claim("P364", item("Q80002")), labels=labels)
                                     for n, (labels, titles) in said.items()))
    report = world.run(selection(4, years=((1990, 1999),)), output)["report"]
    found = {row["item_id"]: row for row in rows(output)}
    assert {qid: {code: one["value"] for code, one in row["entity"]["labels"].items()} for qid, row in found.items()} == {
        f"Q{n}": labels for n, (labels, _) in said.items()}
    assert {qid: row["entity"]["claims"].get("P1476", []) for qid, row in found.items()} == {
        f"Q{n}": titles for n, (_, titles) in said.items()}
    assert set(found["Q1"]["referenced"]["Q80002"]["claims"]) == {"P218", "P424"}  # To find the label in that language.
    assert report["titles"] == {"any_label": 2, "chinese": 1, "english": 1, "none": 1}


def test_empty_parts_are_empty_objects_and_unknown_names_are_left_out(output):
    """The API writes an empty object as []."""
    one = entry("Q50", claims=[claim("P57", item("Q404")), claim("P57", None), claim("P364", item("Q80001"))])
    world = FakeWikidata(one, entry("Q51"), entry("Q80001"))
    world.run(only("Q50", "Q51"), output)
    first, second = rows(output)
    assert (first["referenced"], second["referenced"]) == ({"Q80001": {"labels": {}, "claims": {}}}, {})
    assert [second["entity"][name] for name in ("labels", "aliases", "claims", "sitelinks")] == [{}, {}, {}, {}]


@pytest.mark.parametrize("names, marked", [({"en": "suicide", "mul": "Freitod"}, True), ({"mul": "suicide"}, True), ({"zh": "自杀"}, False)])
def test_whether_a_subject_is_sensitive_is_judged_by_its_english_name(output, names, marked):
    """Without one the subject is listed, so that a person can look."""
    report = FakeWikidata(film(50, "1995-05-05", claim("P921", item("Q80002"))), entry("Q80002", names)).run(only("Q50"), output)["report"]
    assert (list(report["review"]), report["unchecked_topics"]) == (["Q50"] if marked else [], ["Q80002"] if "zh" in names else [])


def test_a_language_that_is_also_a_subject_keeps_its_codes(output):
    one = film(50, "1995-05-05", claim("P921", item("Q80001")), claim("P364", item("Q80001")))
    FakeWikidata(one, entry("Q80001", {"en": "English"}, [claim("P218", text("en"))])).run(only("Q50"), output)
    assert set(rows(output)[0]["referenced"]["Q80001"]["claims"]) == {"P218"}


def test_the_manifest_describes_the_file(world, output):
    manifest = world.run(selection(), output)
    assert files(output) == ["films.jsonl", "films.jsonl.manifest.json"]
    assert verify(output) == manifest == json.loads(output.with_name("films.jsonl.manifest.json").read_bytes())
    assert (manifest["films"], manifest["bytes"], manifest["snapshot"]) == (60, output.stat().st_size, "wikidata-2027-01-15")
    assert shares(manifest) == {"1980-1989": 20, "1990-1999": 20, "2000-2009": 20}
    assert manifest["report"]["decades"] == {"1980s": 20, "1990s": 20, "2000s": 20}
    assert {row["provenance"]["snapshot"] for row in rows(output)} == {"wikidata-2027-01-15"}
    assert "prism.test" not in json.dumps(manifest)  # The contact address is for Wikimedia, not for the file.


def test_the_manifest_says_what_is_known_about_how_many_films(output):
    """Only values count. Nothing here says how good they are."""
    other = ("quantity", {"type": "quantity", "value": {"amount": "+9", "unit": "1"}})
    films = [film(50, "1995-05-05", claim("P57", item("Q5")), claim("P444", text("7/10", "string"), P7887=other)),
             film(51, "1995-05-05", claim("P57", None), claim("P444", text("7/10", "string"), rank="deprecated", P7887=other),
                  claim("P2047", None)), entry("Q52"), film(53, "1995-05-05", claim("P7887", other))]
    films[2]["claims"]["P577"] = [claim("P577", text("not a date"))]
    report = FakeWikidata(*films).run(only("Q50", "Q51", "Q52", "Q53"), output)["report"]
    assert report["fields"] == {"P2047": 2, "P57": 1, "P444": 1, "P7887": 2}
    assert report["decades"] == {"1990s": 3, "unknown": 1} and report["wikipedias"] == {"0": 4}


def test_the_manifest_says_what_every_request_took(world, output):
    world.faults = {3: Answer(503, {}, b"busy"), 5: ConnectionResetError, 7: KeyboardInterrupt}
    with pytest.raises(KeyboardInterrupt):
        world.run(selection(), output)
    requests = world.run(selection(), output)["requests"]
    log = requests.pop("log")
    assert len(log) == len(world.asked) == requests["total"] and requests["retries"] == 3  # Also those before the interruption.
    assert requests["failed"] == {"HTTP 503": 1, "no complete answer (ConnectionResetError)": 1, "KeyboardInterrupt": 1}
    assert [entry["what"] for entry in log[:9]] == [
        "classes", "subclasses", *["candidates 1980-1989"] * 2, *["candidates 1990-1999"] * 2, *["candidates 2000-2009"] * 2, "films"]
    assert {entry["what"] for entry in log[9:]} == {"films", "topics", "names", "languages"}
    assert all(entry.keys() == {"at", "what", "host", "seconds", "bytes", "problem"} and entry["seconds"] == 0.25 for entry in log)
    hosts = requests["hosts"]
    assert set(hosts) == {"query.wikidata.org", "www.wikidata.org"}
    assert hosts["query.wikidata.org"] == {"requests": 7, "seconds": 1.8, "slowest": 0.25}
    assert requests["bytes"] == sum(entry["bytes"] for entry in log) > 1000


# What a person should look at first.


def test_sensitive_subjects_are_marked_and_kept(output):
    films = [film(1, "1995-05-05", claim("P921", item("Q61")), claim("P921", item("Q62"), rank="deprecated"), claim("P136", item("Q63"))),
             film(2, "1995-05-05", claim("P921", item("Q64")), claim("P136", item("Q65"))),
             film(3, "1995-05-05", claim("P921", item("Q66")), claim("P921", item("Q61")), claim("P921", item("Q404")))]
    names = [entry("Q61", {"en": "Suicide prevention", "zh": "预防自杀"}), entry("Q62", {"en": "torture"}), entry("Q63", {"mul": "Erotic thriller"}),
             entry("Q64", {"en": "war"}), entry("Q65", {"en": "drama film"}), entry("Q66", {"zh": "题材"})]
    report = FakeWikidata(*films, *names).run(selection(3, years=((1990, 1999),)), output)["report"]
    expected = {"Q1": ["P136 Q63 Erotic thriller", "P921 Q61 Suicide prevention"], "Q3": ["P921 Q61 Suicide prevention"]}
    assert report["review"] == expected and report["films"] == 3
    assert {row["item_id"]: row["provenance"].get("review") for row in rows(output)} == {**expected, "Q2": None}
    assert all(("review" in row["provenance"]) == (row["item_id"] in expected) for row in rows(output))
    assert report["unchecked_topics"] == ["Q66", "Q404"]  # Nobody can tell without an English name.


def test_an_earlier_film_that_is_pornographic_now_is_marked_and_kept(output):
    """Somebody may have liked it, and it may be a mistake. It cannot be approved together with the others."""
    world = FakeWikidata(film(10, "1995-05-05", kind=SUBGENRE), film(20, "1995-05-05"))
    report = world.run(only("Q10", "Q20"), output)["report"]
    reason = f"P31 {SUBGENRE} made-up kind of that kind"
    assert report["review"] == {"Q10": [reason]} and report["films"] == 2 and report["pornographic"] == {}
    assert rows(output)[0]["provenance"]["review"] == [reason]


@pytest.mark.parametrize("labels", [{}, {"en": "tide"}, {"zh": "色情"}])
def test_a_filter_with_the_wrong_class_is_not_used(world, output, labels):
    world.entries[PORNOGRAPHY] = entry(PORNOGRAPHY, labels)
    with pytest.raises(Stopped, match=f"class {PORNOGRAPHY} should be about pornography"):
        world.run(selection(), output)
    assert len(world.asked) == 1


# Two files without a film in common.


def test_films_of_another_file_are_not_taken_under_any_id(world, output, tmp_path):
    world.run(selection(120), tmp_path / "first.jsonl")
    first = [row["item_id"] for row in rows(tmp_path / "first.jsonl")]
    # One of them was merged since, into an entry that the query service lists. For another it is the other way round.
    world.entries["Q5000"] = film(5000, "1985-05-05")
    world.merge(first[0], "Q5000")
    world.entries["Q5001"] = film(5001, "1985-05-05")
    world.merge("Q5001", first[1])
    left = sum(entry["claims"].get("P577") is not None for entry in world.entries.values()) - 120 - 2
    report = world.run(selection(left, avoid=(*first, "Q5000")), output)["report"]
    taken = {qid for row in rows(output) for qid in (row["item_id"], row["entity"]["id"])}
    assert len(rows(output)) == left and not taken & {*first, "Q5000", "Q5001"}
    assert report["rejected"] == {"in_another_file": 1}


# Identity.


@pytest.mark.parametrize("key_by", ["asked", "target", "bare"])
def test_a_film_keeps_its_id_when_wikidata_merges_it(output, key_by):
    """Likes and saved lists point to the old id. The API may name either id in its answer, or none of them."""
    world = FakeWikidata(*(film(n, "1995-05-05") for n in (10, 20, 30, 40)))
    world.key_by = key_by
    world.merge("Q20", "Q99")
    world.entries["Q99"] = film(99, "1995-05-05")
    manifest = world.run(only("Q10", "Q20", "Q30", "Q40"), output)
    assert [(row["item_id"], row["entity"]["id"]) for row in rows(output)] == [
        ("Q10", "Q10"), ("Q20", "Q99"), ("Q30", "Q30"), ("Q40", "Q40")]
    assert rows(output)[1]["provenance"]["url"] == "https://www.wikidata.org/wiki/Q99"
    assert manifest["report"]["redirected"] == {"Q20": "Q99"}


@pytest.mark.parametrize("key_by", ["asked", "target", "bare"])
@pytest.mark.parametrize("ids, kept, duplicates", [
    (("Q10", "Q20", "Q30"), ["Q10", "Q30"], {"Q20": "Q10"}),  # 10 into 20: the one that came first stays.
    (("Q20", "Q10", "Q30"), ["Q20", "Q30"], {"Q10": "Q20"}),
])
def test_two_films_that_became_one_get_one_line(output, key_by, ids, kept, duplicates):
    world = FakeWikidata(*(film(n, "1995-05-05") for n in (10, 20, 30)))
    world.key_by = key_by
    world.merge("Q10", "Q20")
    report = world.run(only(*ids), output)["report"]
    assert ([row["item_id"] for row in rows(output)], report["duplicates"]) == (kept, duplicates)


@pytest.mark.parametrize("key_by", ["asked", "target", "bare"])
def test_two_films_merged_into_a_third_get_one_line(output, key_by):
    world = FakeWikidata(*(film(n, "1995-05-05") for n in range(1, 71)))
    world.key_by = key_by
    world.merge("Q3", "Q70")
    world.merge("Q60", "Q70")  # In the second batch of fifty.
    world.merge("Q4", "Q70")
    report = world.run(only(*(f"Q{n}" for n in range(1, 71))), output)["report"]
    assert report["duplicates"] == {"Q4": "Q3", "Q60": "Q3", "Q70": "Q3"} and report["films"] == len(rows(output)) == 67


def test_films_of_an_earlier_file_come_first_and_none_is_there_twice(world, output, tmp_path):
    world.run(selection(30), tmp_path / "first.jsonl")
    before = [row["item_id"] for row in rows(tmp_path / "first.jsonl")]
    # Since then one film was merged into an entry that is a candidate now, and another one was deleted.
    world.entries["Q5000"] = film(5000, "1995-05-05")
    world.merge(before[0], "Q5000")
    world.deleted.add(before[1])
    report = world.run(selection(60, previous=tuple(before)), output)["report"]
    now = [row["item_id"] for row in rows(output)]
    assert now[:29] == [before[0], *before[2:]] and len(set(now)) == 60
    assert report["missing"] == [before[1]] and report["redirected"] == {before[0]: "Q5000"}
    assert "Q5000" not in now and len({row["entity"]["id"] for row in rows(output)}) == 60


@pytest.mark.parametrize("key_by", ["asked", "target", "bare"])
def test_a_new_film_is_not_an_old_one_under_its_new_id(output, key_by):
    world = FakeWikidata(*(film(n, "1995-05-05") for n in (10, 20, 30)))
    world.key_by = key_by
    world.merge("Q10", "Q20")
    report = world.run(selection(2, previous=("Q10",)), output)["report"]
    assert [row["item_id"] for row in rows(output)] == ["Q10", "Q30"] and report["strata"]["previous"]["films"] == 1


def test_films_of_an_earlier_file_stay_whatever_they_are_called_now(output):
    """Somebody has liked them. Whether they still fit the selection is for a person to decide."""
    world = FakeWikidata(film(10, "1995-05-05", kind="Q24862"), entry("Q20"))
    assert world.run(only("Q10", "Q20"), output)["films"] == 2


def test_entries_that_are_gone_are_reported_and_replaced(world, output):
    world.run(selection(), output.with_name("before.jsonl"))
    gone = [row["item_id"] for row in rows(output.with_name("before.jsonl"))][:3]
    world.deleted |= set(gone)  # The query service still has them.
    report = world.run(selection(), output)["report"]
    assert report["missing"] == gone and len(rows(output)) == 60


# Answers that are not what was asked for.


def test_what_the_api_leaves_out_is_asked_for_again(world, output):
    """It drops entries from an answer that would become too large."""
    world.run(selection(), output.with_name("before.jsonl"))
    world.left_out = lambda ids: ids[3:]
    world.run(selection(), output)
    assert output.read_bytes() == output.with_name("before.jsonl").read_bytes()


@pytest.mark.parametrize("body", [
    {}, {"entities": []}, {"entities": None}, {"entities": {"Q50": []}}, {"entities": {}},
    {"entities": {"Q50": {"id": "Q50", "type": "item"}}},
    *({"entities": {"Q50": {**film(50, "1995-05-05"), **wrong}}} for wrong in (
        {"id": None}, {"id": "P50"}, {"type": "property"}, {"lastrevid": "7"}, {"modified": None}, {"claims": None},
        {"claims": {"P31": [{}]}}, {"claims": {"P31": ["x"]}}, {"labels": "x"}, {"labels": {"en": "x"}}, {"sitelinks": 1},
        {"labels": {"en": {"language": "en", "value": "a\0b"}}}, {"labels": {"en": {"language": "en", "value": "\ud800"}}})),
], ids=lambda body: json.dumps(body)[-60:])
def test_a_malformed_entry_never_gets_into_the_file(output, body):
    world = FakeWikidata(film(50, "1995-05-05"))
    world.faults = {n: Answer(200, {}, json.dumps(body).encode()) for n in range(3, 8)}  # After the two about classes.
    with pytest.raises(Stopped, match="5 attempts failed, the last one with an unusable answer"):
        world.run(only("Q50"), output)
    assert files(output) == ["films.jsonl.checkpoint"]
    assert world.run(only("Q50"), output)["films"] == 1  # Once the server has recovered.


@pytest.mark.parametrize("bindings", [
    None, {}, [{}], [{"item": {"type": "literal", "value": "Q5"}}], [{"item": {"value": "http://www.wikidata.org/entity/P5"}}],
    [{"item": {"value": f"http://www.wikidata.org/entity/Q{n}"}} for n in (7, 5)],
    [{"item": {"value": f"http://www.wikidata.org/entity/Q{n}"}} for n in (5, 5)],
    [{"item": {"value": f"http://www.wikidata.org/entity/Q{n}"}} for n in (1, 2, 3)],
], ids=lambda value: json.dumps(value)[:60])
def test_a_page_that_makes_no_sense_is_not_used(output, bindings):
    world = FakeWikidata(film(50, "1995-05-05"))
    world.faults = {n: Answer(200, {}, json.dumps({"results": {"bindings": bindings}}).encode()) for n in range(3, 8)}
    with pytest.raises(Stopped, match="5 attempts failed, the last one with an unusable answer"):
        world.run(selection(1, page_size=2), output)


@pytest.mark.parametrize("number, options, bindings", [
    (2, {}, [{"item": {"value": "http://www.wikidata.org/entity/Q5"}}]),
    (3, {"visibility": ((0, 9),)}, [{"item": {"value": "http://www.wikidata.org/entity/Q50"}}]),
    (3, {"visibility": ((0, 9),)}, [{"item": {"value": "http://www.wikidata.org/entity/Q50"}, "pages": {"value": "many"}}]),
])
def test_a_result_without_its_second_value_is_not_used(output, number, options, bindings):
    world = FakeWikidata(film(50, "1995-05-05"))
    world.faults = {n: Answer(200, {}, json.dumps({"results": {"bindings": bindings}}).encode()) for n in range(number, number + 5)}
    with pytest.raises(Stopped, match="5 attempts failed, the last one with an unusable answer"):
        world.run(selection(1, **options), output)


# Interruptions.


@pytest.fixture
def whole(world, output):
    """The file of a run that nothing happened to, and the number of requests it took."""
    path = output.with_name("whole.jsonl")
    world.run(selection(), path)
    asked, world.asked = world.asked, []
    return path.read_bytes(), len(asked)


def test_wherever_a_run_stops_the_next_one_goes_on_from_there(world, output, whole):
    content, requests = whole
    for number in range(1, requests + 1):
        path = output.with_name(f"{number}.jsonl")
        world.asked, world.faults = [], {number: Answer(403, {}, b"")}
        with pytest.raises(Stopped, match="HTTP 403"):
            world.run(selection(), path)
        assert [name for name in files(path) if name.startswith(f"{number}.jsonl")] == [f"{number}.jsonl.checkpoint"]
        world.run(selection(), path)
        assert path.read_bytes() == content
        assert len(world.asked) == requests + 1  # Only the one that failed was sent again.


def test_a_run_can_be_interrupted_at_every_single_request(world, output, whole):
    content, requests = whole
    for left in range(requests, 0, -1):
        world.asked, world.faults = [], {2: KeyboardInterrupt} if left > 1 else {}
        if left > 1:
            with pytest.raises(KeyboardInterrupt):
                world.run(selection(), output)
            assert not output.exists()
        else:
            world.run(selection(), output)
    assert output.read_bytes() == content


def test_a_checkpoint_that_was_cut_off_anywhere_can_be_resumed(world, output, whole, tmp_path):
    """A crash or a power failure can leave a part of the last line."""
    content, requests = whole
    world.faults = {requests: KeyboardInterrupt}
    with pytest.raises(KeyboardInterrupt):
        world.run(selection(), output)
    checkpoint = output.with_name("films.jsonl.checkpoint")
    full = checkpoint.read_bytes()
    answers = [n for n, line in enumerate(full.splitlines()) if b'"answer":' in line]
    ends = [n + 1 for n, byte in enumerate(full) if byte == 10]
    cuts = {0, 1, 20, ends[0] - 1, ends[0], ends[0] + 1, ends[1] - 1, ends[-2], ends[-2] + 1, ends[-1] - 1, ends[-1]}
    for cut in sorted(cuts):
        checkpoint.write_bytes(full[:cut])
        world.asked, world.faults = [], {2: KeyboardInterrupt}  # And then it is interrupted once more.
        complete = sum(end <= cut for end in ends)
        rest = requests - sum(n < complete for n in answers)
        if rest > 1:
            with pytest.raises(KeyboardInterrupt):
                world.run(selection(), output)
        world.run(selection(), output)
        assert output.read_bytes() == content
        assert len(world.asked) == rest + (rest > 1)
        output.unlink()
        output.with_name("films.jsonl.manifest.json").unlink()


def test_a_failure_while_writing_leaves_no_file_under_the_final_name(world, output, whole, monkeypatch):
    content, _ = whole
    stages = {"rows": (pipeline.Run, "rows"), "check": (pipeline, "_verify"), "name": (pipeline, "publish"),
              "disk": (pipeline, "_to_disk")}
    for owner, name in stages.values():
        def fail(*args, **options):
            if name == "rows":
                yield next(original(*args))
            raise OSError(28, "No space left on device")
        original = getattr(owner, name)
        broken = fail if name == "rows" else lambda *args: next(fail(*args))
        monkeypatch.setattr(owner, name, broken)
        with pytest.raises(OSError, match="No space"):
            world.run(selection(), output)
        assert not output.exists() and output.with_name("films.jsonl.checkpoint").exists()
        monkeypatch.setattr(owner, name, original)
    world.asked = []
    world.run(selection(), output)
    assert output.read_bytes() == content and world.asked == []
    assert [name for name in files(output) if name.startswith("films")] == ["films.jsonl", "films.jsonl.manifest.json"]


def _die(output, number, world):
    """In a process of its own, which ends without any chance to tidy up."""
    world.faults = {number: lambda: os._exit(9)} if number else {}
    if not number:
        pipeline.publish = lambda *paths: os._exit(9)
    world.run(selection(), output)


@pytest.mark.parametrize("number", [1, 6, 0])
def test_a_process_that_is_killed_leaves_nothing_that_looks_finished(world, output, whole, number):
    """At the first request, in the middle, or just before the finished file gets its name."""
    content, requests = whole
    left_out, world.left_out = world.left_out, None  # A lambda cannot be sent to another process.
    process = multiprocessing.get_context("spawn").Process(target=_die, args=(output, number, _Portable(world)))
    process.start()
    process.join(60)
    assert process.exitcode == 9
    world.left_out = left_out
    assert not output.exists() and output.with_name("films.jsonl.checkpoint").exists()
    world.run(selection(), output)
    assert output.read_bytes() == content
    assert len(world.asked) == (requests - number + 1 if number else 0)


class _Portable:
    def __init__(self, world):
        self.entries, self.faults = world.entries, {}

    def run(self, *args):
        world = FakeWikidata()
        world.entries, world.faults = self.entries, self.faults
        return world.run(*args)


@pytest.mark.parametrize("change", [
    {"count": 61}, {"seed": "2"}, {"min_minutes": 41}, {"snapshot": "wikidata-2"}, {"previous": ("Q1007",)},
    {"years": ((1980, 1989),)}, {"exclude": ()}, {"languages": ("en",)}, {"page_size": 4999}, {"as_of": date(2027, 1, 14)},
    {"visibility": ((0, 5),)}, {"avoid": ("Q5",)}, {"years_per_query": 9}, {"sensitive": ()}, {"pending": ()},
    {"uniform_percent": 49}, {"cap_percent": 79},
])
def test_a_run_cannot_be_resumed_with_other_settings(world, output, change):
    world.faults = {5: KeyboardInterrupt}
    with pytest.raises(KeyboardInterrupt):
        world.run(selection(), output)
    before = output.with_name("films.jsonl.checkpoint").read_bytes()
    with pytest.raises(Stopped, match=f"different settings .{next(iter(change))}."):
        world.run(selection(**{"count": 60, **change}), output)
    assert output.with_name("films.jsonl.checkpoint").read_bytes() == before


def test_a_checkpoint_does_not_stay_good_forever(world, output):
    """Otherwise a snapshot could mix this week's films with last year's."""
    world.faults = {5: KeyboardInterrupt}
    with pytest.raises(KeyboardInterrupt):
        world.run(selection(), output)
    with pytest.raises(Stopped, match="more than 7 days old"):
        world.run(selection(), output, now=lambda: NOW + timedelta(days=7, seconds=1))
    world.run(selection(), output, now=lambda: NOW + timedelta(days=7))
    assert {row["provenance"]["retrieved_at"] for row in rows(output)} == {"2027-01-22T03:00:00Z"}
    assert verify(output)["started_at"] == "2027-01-15T03:00:00Z"


@pytest.mark.parametrize("damage", [
    lambda lines: [*lines[:2], b"{broken}\n", *lines[3:]], lambda lines: [*lines[:2], b"\0" * 40 + b"\n", *lines[3:]],
    lambda lines: [*lines[:2], b"[]\n", *lines[3:]], lambda lines: [b"nonsense\n", *lines[1:]],
    lambda lines: [lines[0].replace(b'"checkpoint":3', b'"checkpoint":2'), *lines[1:]]])
def test_a_damaged_checkpoint_is_not_guessed_at(world, output, damage):
    world.faults = {5: KeyboardInterrupt}
    with pytest.raises(KeyboardInterrupt):
        world.run(selection(), output)
    checkpoint = output.with_name("films.jsonl.checkpoint")
    checkpoint.write_bytes(b"".join(damage(checkpoint.read_bytes().splitlines(keepends=True))))
    with pytest.raises(Stopped, match="Delete it to start again"):
        world.run(selection(), output)
    assert not output.exists()


def test_two_runs_cannot_use_one_checkpoint(world, output):
    output.parent.mkdir()
    path = output.with_name("films.jsonl.checkpoint")
    first = Checkpoint(path, selection(), lambda: NOW)
    try:
        with pytest.raises(Stopped, match="another run is using"):
            world.run(selection(), output)
        assert world.asked == [] and pipeline.started(path) == date(2027, 1, 15)  # It can still be looked at.
    finally:
        first.close()
    assert world.run(selection(), output)["films"] == 60


@pytest.mark.parametrize("name", ["films.jsonl", "films.jsonl.manifest.json", "films.jsonl.partial"])
def test_nothing_that_exists_is_replaced(world, output, name):
    output.parent.mkdir()
    output.with_name(name).write_bytes(b"somebody's")
    with pytest.raises(FileExistsError, match="exists already"):
        world.run(selection(), output)
    assert (files(output), output.with_name(name).read_bytes(), world.asked) == ([name], b"somebody's", [])


def test_leftovers_that_cannot_be_deleted_do_not_turn_success_into_failure(world, output, monkeypatch):
    def busy(self, missing_ok=False):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(Path, "unlink", busy)
    assert world.run(selection(), output) == verify(output)


def test_a_file_that_appears_in_the_meantime_is_not_replaced(world, output, monkeypatch):
    original = pipeline._verify

    def appear(path, manifest):
        original(path, manifest)
        output.write_bytes(b"somebody's")
    monkeypatch.setattr(pipeline, "_verify", appear)
    with pytest.raises(FileExistsError):
        world.run(selection(), output)
    assert output.read_bytes() == b"somebody's"


# Checking a file later.


@pytest.mark.parametrize("change, problem", [
    (lambda lines: lines[:-1], "59 films, not 60"), (lambda lines: [], "0 films, not 60"),
    (lambda lines: [*lines[:-1], lines[-1][:-1]], "line 60 is not a complete line"),
    (lambda lines: [*lines[:-1], lines[-1][:-9]], "line 60 is not valid JSON"),
    (lambda lines: [*lines, lines[0]], "line 61 is there twice"), (lambda lines: [*lines[:3], b"\n", *lines[3:]], "line 4 is not valid JSON"),
    (lambda lines: [lines[1], lines[0], *lines[2:]], "the content has changed"),
    (lambda lines: [lines[0].replace(b"Film", b"Movie"), *lines[1:]], "the content has changed"),
    (lambda lines: [lines[0].replace(b"wikidata-2027-01-15", b"wikidata-2027-01-16"), *lines[1:]], "line 1 is from another snapshot"),
    (lambda lines: [re.sub(rb'"revision":"\d+"', b'"revision":"1"', lines[0]), *lines[1:]], "line 1 is of another revision"),
    (lambda lines: [lines[0].replace(b'"referenced"', b'"references"'), *lines[1:]], "line 1 has other fields"),
    (lambda lines: [b"{}\n", *lines[1:]], "unexpected structure|other fields"), (lambda lines: [b"[]\n"], "unexpected structure"),
])
def test_a_changed_or_shortened_file_is_noticed(world, output, change, problem):
    world.run(selection(), output)
    output.write_bytes(b"".join(change(output.read_bytes().splitlines(keepends=True))))
    with pytest.raises(ValueError, match=problem):
        verify(output)


def test_a_file_without_its_manifest_cannot_be_checked(world, output):
    world.run(selection(), output)
    output.with_name("films.jsonl.manifest.json").write_text("{}")
    with pytest.raises(ValueError):
        verify(output)
    output.with_name("films.jsonl.manifest.json").unlink()
    with pytest.raises(FileNotFoundError):
        verify(output)
