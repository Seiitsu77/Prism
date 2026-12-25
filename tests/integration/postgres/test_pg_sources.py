"""Only sources that somebody has decided about get in, and nothing from any other place gets out. All invented."""
import json
import re
import socket
from pathlib import Path

import pytest

from app.catalog.importer import import_records
from app.catalog.permissions import NotPermitted
from app.catalog.presentations import import_presentations
from app.catalog.titles import import_titles
from tests.integration.postgres.test_pg_display import MOVIES, SNAPSHOT, bundle, film, key

APP = Path(__file__).parents[3] / "app"
PICTURE = "https://image.tmdb.org/t/p/w500/invented.jpg"


@pytest.mark.parametrize("source", ["tmdb", "themoviedb", "somewhere"])
def test_a_source_nobody_has_decided_about_does_not_get_in(shop, source):
    record = film("A", item_key=f"movie:{source}:603")
    with pytest.raises(NotPermitted, match=f"{source} has no permission for 'store': nobody has decided"):
        import_records(shop.engine, [json.dumps(record)], strict=True, approve="invented")
    line = {"schema_version": 1, "item_key": f"movie:{source}:603", "source": source, "release_year": 1999,
            "provenance": {"snapshot": "p", "retrieved_at": "2026-12-01T00:00:00Z"}}
    with pytest.raises(NotPermitted):
        import_presentations(shop.engine, [json.dumps(line)])
    with pytest.raises(ValueError):
        import_titles(shop.engine, json.dumps({"schema_version": 1, "source": source, "snapshot": SNAPSHOT, "items": [
            {"item_key": f"movie:{source}:603", "title_zh_cn": "片", "title_en": None}]}).encode())
    for table in ("media_items", "media_presentations", "localized_titles", "catalog_entries"):
        assert shop.sql(f"SELECT count(*) FROM {table}") == [(0,)]


@pytest.mark.parametrize("field", ["poster_url", "image_url", "backdrop_path", "poster_path"])
def test_a_record_has_no_place_for_a_picture(shop, field):
    report = import_records(shop.engine, [json.dumps(film("A", **{field: PICTURE}))], strict=True)
    assert not report.written and report.rejected
    with pytest.raises(ValueError):
        named = json.loads(bundle({"A": ("片", None)}))
        named["items"][0][field] = PICTURE
        import_titles(shop.engine, json.dumps(named).encode())


def test_no_answer_has_an_address_and_nobody_else_is_asked(shop, browser, monkeypatch):
    """Even if a record mentions one where anything can be written."""
    shop.publish(film("A", description=f"见 {PICTURE}", provenance={"snapshot": SNAPSHOT, "page": PICTURE}), film("B"))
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


def test_the_code_knows_no_address_of_tmdb():
    files = [path for path in APP.rglob("*") if path.suffix in (".py", ".json", ".txt", ".toml", ".ini", ".yml")
             and ".venv" not in path.parts]
    assert len(files) > 50
    assert not [path.name for path in files if re.search("tmdb|themoviedb", path.read_text("utf-8"), re.IGNORECASE)]
