"""A suggested title on its whole way: it changes what people see only after somebody approved it, and nothing else ever.

The recommendation module turns the corrections into the file of names, as it does for the real catalogue. All invented.
"""
import json

import pytest
from fastapi.testclient import TestClient

from app.catalog.model_use import ModelUses, decide_use
from app.catalog.permissions import USES, decide
from app.catalog.title_review import USES_LOG, TitleReview
from app.catalog.titles import import_titles
from app.db.__main__ import main as database_command
from ml import bilingual_titles
from tests.integration.test_title_review import CATALOGUE, FIRST, NAMED, SECOND, SNAPSHOT, THIRD, suggestion, suggestions

LABELS = [{"item_id": key.rpartition(":")[2], "provenance": {"snapshot": SNAPSHOT}, "entity": {"labels": {
    code: {"language": code, "value": name} for code, name in (("zh-cn", zh), ("en", en)) if name}}}
    for key, (zh, en) in CATALOGUE.items()]


def names(corrections=None):
    bundle, _ = bilingual_titles.convert(LABELS, keys=CATALOGUE.keys(), snapshot=SNAPSHOT, overrides=corrections)
    return json.dumps(bundle, ensure_ascii=False).encode()


@pytest.fixture
def films(shop):
    shop.publish(*({"schema_version": 1, "item_key": key, "title": f"旧名{key[-1]}", "minutes": 90, "genres": ["剧情"],
                    "provenance": {"snapshot": SNAPSHOT}} for key in CATALOGUE))
    import_titles(shop.engine, names())
    return shop


def everything(shop, *but):
    """Every row of every table, except for `but`."""
    tables = [row.tablename for row in shop.sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")]
    return {table: shop.sql(f'SELECT * FROM "{table}" t ORDER BY t::text') for table in tables if table not in but}


def test_a_suggestion_is_seen_only_after_it_was_approved(films, tmp_path):
    folder = tmp_path / "review"
    decide_use(folder / USES_LOG, source="wikidata", snapshot=SNAPSHOT, provider="ollama", use="local_inference", allowed=True,
               basis="自编数据", decided_by="项目")
    content = suggestions(suggestion(), suggestion(SECOND, "周二果园"), suggestion(THIRD, None))
    with TestClient(films.boot()) as http:
        def shown():
            answer = http.post("/api/v2/presentations/lookup", json={"item_keys": list(CATALOGUE)})
            assert answer.status_code == 200
            return {item["item_key"]: item["title_zh_cn"] for item in answer.json()["items"]}

        def listed(number):
            state = http.get("/api/v2/session").json()
            answer = http.post("/api/v2/recommend", json={"request_id": f"r{number}", "state_version": state["state_version"],
                                                          "filters": {"domain": "movie", "themes": [], "max_minutes": None}, "limit": 10})
            assert answer.status_code == 200
            return answer.json()["items"]

        http.get("/api/v2/session")
        ranked, before = listed(1), everything(films)
        assert len(ranked) == 4

        desk = TitleReview(folder, names(), synthetic=True)
        file = desk.candidates(content)
        assert [entry.status for entry in desk.entries(file)] == ["pending", "pending", "abstained"]
        with pytest.raises(ValueError, match="no title has been approved"):
            desk.export(folder / "corrections.json", earlier=None)
        with pytest.raises(ValueError):
            import_titles(films.engine, content)
        desk.decide(file, FIRST, title="流光时刻表", basis="核对过片方资料", decided_by="审核人")
        desk.decide(file, SECOND, title=None, basis="查不到这个译名", decided_by="审核人")
        desk.export(folder / "corrections.json", earlier=None)
        assert everything(films) == before  # The whole review has not touched the database.
        assert shown() == {FIRST: None, SECOND: None, THIRD: None, NAMED: "回声之城"}

        report = import_titles(films.engine, names(json.loads((folder / "corrections.json").read_bytes())))
        assert (report.inserted, report.updated, report.unchanged) == (0, 1, 3)
        assert shown() == {FIRST: "流光时刻表", SECOND: None, THIRD: None, NAMED: "回声之城"}
        names_only = ("localized_titles", "title_revisions")
        assert everything(films, *names_only) == {
            table: rows for table, rows in before.items() if table not in names_only}
        assert listed(2) == ranked

        decide(films.engine, "wikidata", ["display"], allowed=False, basis="试验", decided_by="项目")
        assert shown() == {}


def test_what_the_database_allows_is_no_permission_for_a_model(films, tmp_path, monkeypatch):
    decide(films.engine, "wikidata", list(USES), allowed=True, basis="试验", decided_by="项目")
    for provider in ("ollama", "gemini"):
        assert "nobody has decided" in ModelUses(tmp_path / USES_LOG).problem("wikidata", SNAPSHOT, provider, "x")
    monkeypatch.setenv("PRISM_DATABASE_URL", films.url.render_as_string(hide_password=False))
    for use in ("local_inference", "external_llm"):
        with pytest.raises(SystemExit) as refused:
            database_command(["allow", "--source", "wikidata", "--use", use, "--basis", "x", "--decided-by", "x"])
        assert refused.value.code == 2
