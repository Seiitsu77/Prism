"""What the quality report says about a catalogue, and what it must not say. Every record is invented."""
import json

import pytest

from app.catalog.approval import approve, withdraw
from app.catalog.embeddings import coverage
from app.catalog.quality import quality, render
from app.db.embeddings import EmbeddingSpace
from backend.domains import media as shared


@pytest.fixture
def report(library):
    def run(domain=None, source="synthetic"):
        found = quality(library.engine)
        assert json.loads(json.dumps(found)) == found and render(found).isascii()
        for part in (*found["groups"], found["total"]):
            texts = part["texts"]
            assert part["approved"] == sum(texts[s] for s in ("usable", "no_field_cleared", "empty", "outdated_approval",
                                                              "research_only"))
        if domain is None:
            return found
        return next(g for g in found["groups"] if (g["domain"], g["source"]) == (domain, source))
    return run


def test_an_empty_catalogue(report):
    found = report()
    assert (found["catalog_revision"], found["groups"], found["vectors"]) == (0, [], [])
    assert found["total"]["texts"]["characters"] is None and "Vectors: none" in render(found)


def test_which_fields_have_values_and_which_are_cleared(library, report):
    library.publish(library.record("m1", tags=["x"], description="简介", studios=["甲"], relations=[]),
                    library.record("m2", minutes=None))
    library.shop.load(library.record("m3", description="简介", original_title="o"), library.record(
        "m2", relations=[{"relation": "sequel_of", "item_key": "movie:synthetic:m1"}]))
    fields = report("movie")["fields"]
    assert fields["title"] == {"imported": 3, "approved": 2, "cleared": 2, "used": 2}
    assert fields["tags"] == {"imported": 1, "approved": 1, "cleared": 2, "used": 1}
    # Has values, but nobody cleared it.
    assert fields["description"] == {"imported": 2, "approved": 1, "cleared": 0, "used": 0}
    assert fields["original_title"] == {"imported": 1, "approved": 0, "cleared": 0, "used": 0}
    # These can never be part of a text.
    assert fields["studios"] == {"imported": 1, "approved": 1}
    # What was imported later has not been approved yet.
    assert fields["minutes"] == {"imported": 3, "approved": 1} and fields["relations"] == {"imported": 1, "approved": 0}
    assert fields["metadata_json"] == {"imported": 0, "approved": 0}


def test_a_field_that_makes_no_sense_in_a_domain_is_not_missing_there(library, report):
    library.shop.load(library.record("m1"), library.record("a1"),
                      {**library.record("m2"), "item_key": "game:synthetic:g1", "minutes": None, "platforms": ["pc"]},
                      {**library.record("m3"), "item_key": "tv:synthetic:t1", "episodes": 3})
    lengths = {g["domain"]: {"episodes", "minutes"} & g["fields"].keys() for g in report()["groups"]}
    assert lengths == {"movie": {"minutes"}, "anime": {"episodes", "minutes"}, "tv": {"episodes", "minutes"}, "game": set()}
    assert report("game")["fields"]["platforms"]["imported"] == 1


def test_texts_without_enough_information(library, report):
    library.publish(library.record("m1", tags=["x"]), library.record("m2"), library.record("m3", original_title="o"),
                    fields=("title", "original_title", "tags"), allow_export=True)
    library.publish(library.record("m4"), fields=())
    library.publish(library.record("m5"), fields=("description",))
    library.publish(library.record("m6", description="只有简介"), fields=("description",))
    texts = report("movie")["texts"]
    assert (texts["usable"], texts["exportable"], texts["no_field_cleared"], texts["empty"]) == (4, 3, 1, 1)
    assert (texts["names_only"], texts["insufficient"]) == (2, 4)
    # "description: 只有简介", then "title: 片m2" and so on.
    lengths = sorted([len("title: 片m1\ntags: x"), len("title: 片m2"), len("title: 片m3\noriginal_title: o"),
                      len("description: 只有简介")])
    assert texts["characters"] == {"min": lengths[0], "max": lengths[3], "p10": lengths[0], "p50": lengths[1],
                                   "p90": lengths[3], "p99": lengths[3]}


def test_equal_texts_count_within_a_domain_and_across_sources(library, report):
    same = {"title": "同名", "tags": ["x"]}
    library.publish(library.record("m1", **same), library.record("m2", **same), library.record("a1", **same),
                    library.record("m3"), library.record("m4", **same, item_key="movie:test:4"))
    found = report()
    assert {(g["domain"], g["source"]): g["texts"]["duplicates"] for g in found["groups"]} == {
        ("anime", "synthetic"): 0, ("movie", "synthetic"): 2, ("movie", "test"): 1}
    assert found["total"]["texts"]["duplicates"] == 3
    # Two different works, of which nothing but the same tag is cleared. m2 still equals the one from "test".
    library.publish(library.record("m3", tags=["x"]), library.record("m1", title="别的", tags=["x"]), fields=("tags",))
    assert report("movie")["texts"]["duplicates"] == 3


def test_every_way_in_which_a_vector_gets_old(library, report):
    names = ("current", "renamed", "narrowed", "revoked", "withdrawn", "new", "uncleared")
    films = {name: library.record(f"m-{name}", tags=["x"]) for name in names}
    library.publish(*films.values())
    library.embed(*((film, [1, 0, 0]) for name, film in films.items() if name not in ("new", "uncleared")))
    library.publish(library.record("m-renamed", tags=["x"], title="新标题"))
    library.publish(films["narrowed"], fields=("title",))
    library.publish(films["revoked"], films["uncleared"], fields=())
    withdraw(library.engine, items=[films["withdrawn"]["item_key"]], basis="licence ended")
    [vectors] = report()["vectors"]
    assert vectors == {"space": {"model": "synthetic", "version": "1", "dimension": 3}, "domain": "movie",
                       "source": "synthetic", "approved": 6, "current": 1, "stale": 2, "missing": 1, "without_text": 2,
                       "revoked": 2}
    assert vectors["current"] + vectors["stale"] + vectors["revoked"] == len(library.stored()) == 5
    # Only the one that is current can be found.
    found = library.retrieval().search(library.space, [1, 0, 0], {"domain": "movie"}, limit=9)
    assert [m.item.item_key for m in found.items] == [films["current"]["item_key"]]


def test_a_new_model_version_starts_without_vectors(library, report):
    films = [library.record("m1"), library.record("m2"), library.record("a1"), library.record("m3", item_key="movie:test:3")]
    library.publish(*films)
    library.embed(*((film, [1, 0, 0]) for film in films))
    library.embed((films[0], [1, 0, 0, 0]), space=EmbeddingSpace("synthetic", "2", 4))
    assert [(v["space"]["version"], v["domain"], v["source"], v["current"], v["missing"]) for v in report()["vectors"]] == [
        ("1", "anime", "synthetic", 1, 0), ("1", "movie", "synthetic", 2, 0), ("1", "movie", "test", 1, 0),
        ("2", "anime", "synthetic", 0, 1), ("2", "movie", "synthetic", 1, 1), ("2", "movie", "test", 0, 1)]


def test_vectors_of_a_revoked_source_are_still_counted(library):
    film = library.record("m1")
    library.publish(film)
    library.embed((film, [1, 0, 0]))
    withdraw(library.engine, source="synthetic", basis="licence ended")
    [left] = coverage(library.engine)
    assert (left.source, left.approved, left.current, left.missing, left.revoked) == ("synthetic", 0, 0, 0, 1)


def test_another_way_of_writing_texts_shows_up(library, report, monkeypatch):
    film = library.record("m1", tags=["x", "y"])
    library.publish(film, library.record("m2"), allow_export=True)
    library.embed((film, [1, 0, 0]))
    assert report()["representation_is_current"]
    write = shared.build_semantic_text
    monkeypatch.setattr(shared, "build_semantic_text", lambda item: (write(item) or "").replace(" | ", ", ") or None)
    found = report()
    texts = found["groups"][0]["texts"]
    assert not found["representation_is_current"]
    # The text of m2 has no list in it, so it is the same in both ways, and so is its vector.
    assert (texts["usable"], texts["outdated_approval"], texts["exportable"]) == (1, 1, 1)
    assert "1 approved texts are outdated" in render(found) and "another way" in render(found)
    approve(library.engine, source="synthetic", basis="b", semantic_fields=["title", "tags"])
    found = report()
    assert found["groups"][0]["texts"]["outdated_approval"] == 0 and found["vectors"][0]["stale"] == 1


def test_the_parts_of_a_report_are_from_one_moment(library, report, monkeypatch):
    from app.catalog import quality as module
    films = [library.record("m1"), library.record("m2")]
    library.publish(*films)
    library.embed(*((film, [1, 0, 0]) for film in films))
    count = module.coverage_in

    def meanwhile(db):
        withdraw(library.engine, items=["movie:synthetic:m1"], basis="meanwhile")
        return count(db)

    monkeypatch.setattr(module, "coverage_in", meanwhile)
    for revision, approved in ((1, 2), (2, 1)):
        found = report()
        assert (found["catalog_revision"], found["total"]["approved"], found["vectors"][0]["approved"]) == (
            revision, approved, approved)


def test_the_report_contains_no_metadata(library, report):
    secret = "机密"
    film = library.record("m-key-secret", title=secret + "标题", description=secret + "简介", tags=[secret],
                          creators=[secret], studios=[secret], metadata_json={secret: secret}, family_id=secret,
                          provenance={"snapshot": secret, "url": secret})
    library.shop.load(film)
    approve(library.engine, source="synthetic", basis=secret, semantic_fields=["title", "tags", "description"])
    library.embed((film, [1, 0, 0]), fields=("title", "tags", "description"))
    for shown in (json.dumps(report(), ensure_ascii=False), render(report())):
        assert secret not in shown and "key-secret" not in shown


def test_command_line(library, monkeypatch, capsys):
    from app.db.__main__ import main
    monkeypatch.setenv("PRISM_DATABASE_URL", library.shop.url.render_as_string(hide_password=False))
    film = library.record("m1", tags=["x"])
    library.publish(film, library.record("m2"))
    library.publish(library.record("a1"), fields=())
    library.embed((film, [1, 0, 0]))
    assert main(["metadata-quality", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == quality(library.engine)
    assert main(["metadata-quality"]) == 0
    shown = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]
    assert "movie from synthetic: 2 imported, 2 approved" in shown and "All sources" in shown
    assert "tags 1 (50%) 1 (50%) 2 (100%) 1 (50%)" in shown and "studios 0 (0%) 0 (0%) - -" in shown
    assert "names only 1 (50%)" in shown and "insufficient information 2 (67%)" in shown
    assert ("synthetic 1, 3 dimensions, movie from synthetic: 1 (50%) of 2 approved items can be found, 0 stale, "
            "1 missing, 0 without text, 0 revoked") in shown
