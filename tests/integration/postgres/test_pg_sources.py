"""What nobody has cleared gets in nowhere: not as a source, and not inside a record of a source that is cleared.

Everything here is invented, the addresses too. Nothing is ever fetched.
"""
import json
import re
import socket
from pathlib import Path

import pytest

from app.catalog.approval import approve
from app.catalog.importer import import_records
from app.catalog.permissions import NotPermitted
from app.catalog.presentations import import_presentations
from app.catalog.titles import import_titles
from app.db.__main__ import main
from tests.integration.postgres.test_pg_display import MOVIES, SNAPSHOT, bundle, film, key

APP = Path(__file__).parents[3] / "app"
PICTURE = "https://image.tmdb.org/t/p/w500/invented.jpg"
OTHER = "https://pictures.example.invalid/cover.jpg"
PAGE, LICENSE = "https://www.wikidata.org/wiki/Q900001", "https://creativecommons.org/publicdomain/zero/1.0/"
TABLES = ("media_items", "media_sources", "media_relations", "media_presentations", "localized_titles",
          "catalog_entries")


def origin(**more):
    return {"provenance": {"snapshot": SNAPSHOT, "retrieved_at": "2026-12-01T00:00:00Z", **more}}


# The source is cleared in all of these, and one place alone has something that is not.
HIDDEN = {
    "description": {"description": f"见 {PICTURE}"},
    "a page": origin(page=PICTURE),
    "a page elsewhere": origin(page=OTHER),
    "a nested extra": origin(extra={"media": [{"cover": {"large": OTHER}}]}),
    "a name of a field": origin(extra={"poster_path": "/invented"}),
    "the source of an extra": origin(cache=[{"source": "TMDB", "id": 603}]),
    "the page of another source": origin(url="https://www.themoviedb.org/movie/603"),
    "a picture as the page": origin(url=OTHER),
    "a picture as the license": origin(license=OTHER),
    "metadata": {"metadata_json": {"ids": {"tmdb_id": 603}}},
    "nested metadata": {"metadata_json": {"a": [{"b": "//pictures.example.invalid/x"}]}},
    "a creator": {"creators": [{"name": "林远", "profile_path": "/invented"}]},
    "another name": {"alternative_titles": [OTHER]},
    "a relation": {"relations": [{"relation": "sequel_of", "item_key": "movie:tmdb:603"}]},
    "a series": {"family_id": "tmdb:10"},
}


def stored(shop):
    return {table: shop.sql(f"SELECT count(*) FROM {table}")[0][0] for table in TABLES}


@pytest.mark.parametrize("source", ["tmdb", "themoviedb", "somewhere"])
def test_a_source_nobody_has_decided_about_does_not_get_in(shop, source):
    record = film("A", item_key=f"movie:{source}:603")
    if source == "somewhere":
        with pytest.raises(NotPermitted, match="somewhere has no permission for 'store': nobody has decided"):
            import_records(shop.engine, [json.dumps(record)], strict=True, approve="invented")
    else:  # Not a question of permission.
        report = import_records(shop.engine, [json.dumps(record)], approve="invented")
        assert [one.reason for one in report.rejected] == ["not_cleared"]
    line = {"schema_version": 1, "item_key": f"movie:{source}:603", "source": source, "release_year": 1999,
            "provenance": {"snapshot": "p", "retrieved_at": "2026-12-01T00:00:00Z"}}
    if source == "somewhere":
        with pytest.raises(NotPermitted):
            import_presentations(shop.engine, [json.dumps(line)])
    else:
        assert [one.reason for one in import_presentations(shop.engine, [json.dumps(line)]).rejected] == ["not_cleared"]
    with pytest.raises(ValueError):
        import_titles(shop.engine, json.dumps({"schema_version": 1, "source": source, "snapshot": SNAPSHOT, "items": [
            {"item_key": f"movie:{source}:603", "title_zh_cn": "片", "title_en": None}]}).encode())
    assert not any(stored(shop).values())


@pytest.mark.parametrize("hidden", HIDDEN)
def test_a_cleared_source_cannot_bring_along_what_is_not(shop, hidden, caplog):
    """Refused before anything is written, whichever way it comes. The others in the file are not affected."""
    bad, good = json.dumps(film("A", **HIDDEN[hidden])), json.dumps(film("B"))
    report = import_records(shop.engine, [bad, good], strict=True, approve="invented")
    assert not report.written and not any(stored(shop).values())
    report = import_records(shop.engine, [bad], approve="invented")
    assert not any(stored(shop).values()) and report.approval.revision == 0
    [refused] = report.rejected
    assert (refused.item_key, refused.reason) == (key("A"), "not_cleared")
    # It says where, and not what.
    assert not re.search(r"https?:|//|tmdb|invented|603", " ".join(refused.problems), re.IGNORECASE)
    report = import_records(shop.engine, [bad, good], approve="invented")
    assert (report.inserted, len(report.rejected), report.approval.added) == (1, 1, 1)
    assert shop.sql("SELECT item_key FROM catalog_entries") == [(key("B"),)]


@pytest.mark.parametrize("hidden", [name for name in HIDDEN if name != "a relation"])
@pytest.mark.parametrize("named", [True, False])
def test_what_got_into_the_table_in_earlier_days_is_not_approved(shop, hidden, named):
    shop.load(film("A"), film("B"))
    changes = {name: value for name, value in HIDDEN[hidden].items()}
    for column, value in changes.items():
        kind = {"description": "text", "family_id": "text", "alternative_titles": "text[]"}.get(column, "jsonb")
        written = value if kind.startswith("text") else json.dumps(value)
        shop.sql(f"UPDATE media_items SET {column} = CAST(:value AS {kind}) WHERE item_key = :key",
                 value=written, key=key("A"))
    how = {"items": [key("A"), key("B")]} if named else {"source": "wikidata"}
    report = approve(shop.engine, basis="invented", **how)
    assert (report.added, [one.item_key for one in report.refused]) == (1, [key("A")])
    assert "not cleared" in report.refused[0].reason and "://" not in report.refused[0].reason
    assert shop.sql("SELECT item_key FROM catalog_entries") == [(key("B"),)]


def test_a_relation_to_such_a_work_is_not_approved_either(shop):
    shop.load(film("A"), film("B", item_key="movie:synthetic:1"))
    shop.sql("UPDATE media_items SET provenance = provenance || CAST(:more AS jsonb) WHERE item_key = :key",
             more=json.dumps({"untyped_relations": ["movie:tmdb:603"]}), key=key("A"))
    assert [one.item_key for one in approve(shop.engine, basis="b", source="wikidata").refused] == [key("A")]


def test_approving_again_finds_what_is_already_served(shop):
    """It goes on being served until somebody withdraws it: nothing is taken down as a side effect."""
    shop.publish(film("A"), film("B"))
    shop.sql("UPDATE media_items SET provenance = provenance || CAST(:more AS jsonb) WHERE item_key = :key",
             more=json.dumps({"page": OTHER}), key=key("A"))
    report = approve(shop.engine, basis="again", source="wikidata")
    assert (report.unchanged, [one.item_key for one in report.refused]) == (1, [key("A")])


@pytest.mark.parametrize("hidden", ["a page", "a page elsewhere", "a nested extra", "the page of another source"])
def test_nor_does_it_get_into_what_people_are_shown(shop, hidden):
    shop.load(film("A"))
    line = {"schema_version": 1, "item_key": key("A"), "source": "wikidata", "release_year": 1999, **HIDDEN[hidden]}
    report = import_presentations(shop.engine, [json.dumps(line)])
    assert [one.reason for one in report.rejected] == ["not_cleared"] and stored(shop)["media_presentations"] == 0


@pytest.mark.parametrize("name", [PICTURE, f"片 {OTHER}", "//pictures.example.invalid/x"])
def test_an_address_is_not_a_name(shop, name):
    shop.publish(film("A"))
    for names in ((name, None), (None, name)):
        with pytest.raises(ValueError):
            import_titles(shop.engine, bundle({"A": names}))
    assert stored(shop)["localized_titles"] == 0


def test_where_a_record_comes_from_and_its_license_are_kept(shop):
    record = film("A", **origin(url=PAGE, license=LICENSE, revision="123", review=["P921 Q900601 suicide"]))
    assert shop.load(record).inserted == 1
    assert shop.sql("SELECT url, license FROM media_sources") == [(PAGE, LICENSE)]
    assert approve(shop.engine, basis="b", items=[key("A")]).added == 1
    line = {"schema_version": 1, "item_key": key("A"), "source": "wikidata", "release_year": 1999,
            **origin(url=PAGE, license=LICENSE)}
    assert import_presentations(shop.engine, [json.dumps(line)], strict=True).written


def test_the_command_says_so_and_fails(shop, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PRISM_DATABASE_URL", shop.url.render_as_string(hide_password=False))
    path = tmp_path / "films.jsonl"
    path.write_text(json.dumps(film("A", **HIDDEN["a page"])), "utf-8")
    assert main(["import", str(path)]) != 0
    output = capsys.readouterr()
    assert "not_cleared" in output.out and "tmdb" not in (output.out + output.err).lower()
    assert not any(stored(shop).values())


@pytest.mark.parametrize("field", ["poster_url", "image_url", "backdrop_path", "poster_path"])
def test_a_record_has_no_place_for_a_picture(shop, field):
    report = import_records(shop.engine, [json.dumps(film("A", **{field: PICTURE}))], strict=True)
    assert not report.written and report.rejected
    with pytest.raises(ValueError):
        named = json.loads(bundle({"A": ("片", None)}))
        named["items"][0][field] = PICTURE
        import_titles(shop.engine, json.dumps(named).encode())


def test_no_answer_has_an_address_and_nobody_else_is_asked(shop, browser, monkeypatch):
    """Not even those that are allowed to be there."""
    links = origin(url=PAGE, license=LICENSE)
    shop.publish(film("A", description="灯塔里的一夜。", **links), film("B", **links))
    import_titles(shop.engine, bundle({"A": ("片甲", "Film A"), "B": ("片乙", "Film B")}))
    asked, connect, look_up = [], socket.socket.connect, socket.getaddrinfo
    monkeypatch.setattr(socket.socket, "connect", lambda s, address: (asked.append(address), connect(s, address))[1])
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: (asked.append((host,)), look_up(host, *a, **k))[1])
    api = browser(shop.boot(settings={"personalization": "structured"}))
    answers = [api.recommend(MOVIES, locale="zh-CN"), api.chat("想看剧情电影"), api.feedback("like", key("B")), api.session(),
               api.http.post("/api/v2/search", json={"query": "片", "domain": "movie", "locale": "zh-CN", "limit": 5}),
               api.http.post("/api/v2/explanations", json={"snapshot_id": api.state["snapshot_id"], "item_key": key("A")}),
               api.http.post("/api/v2/presentations/lookup", json={"item_keys": [key("A"), key("B")]})]
    for answer in answers:
        assert answer.status_code == 200, answer.text
        assert not re.search(r"https?:|tmdb|\.jpg", answer.text)
    assert {str(address[0]) for address in asked} <= {"127.0.0.1", "::1", "localhost"}


def test_only_the_list_of_what_is_refused_knows_tmdb():
    files = [path for path in APP.rglob("*") if path.suffix in (".py", ".json", ".txt", ".toml", ".ini", ".yml")
             and ".venv" not in path.parts]
    assert len(files) > 50
    named = {path.name for path in files if re.search("tmdb|themoviedb", path.read_text("utf-8"), re.IGNORECASE)}
    assert named == {"records.py"}
