"""How far a decision about a source reaches today, and where it does not. docs/agent/phase6a-permissions.md

This puts on record how it is, not how it should be: whoever closes one of these gaps changes the test with it. Four of
them were closed when the product owner decided that nothing goes on being used without a permission: lists, what a
session was shown, vectors, and facts for a model. Each of those tests says what it used to expect.
All films and decisions are invented, also where a source has the name of a real one.
"""
import pytest

from app.agent.telling import ModelComposer
from app.catalog.model_use import ModelUses
from app.catalog.permissions import NEEDS, Permissions, Terms, decide
from app.catalog.titles import import_titles
from tests.agent.scripted_streams import Stream
from tests.integration.postgres.test_pg_display import MOVIES, bundle, film

SOURCE, KEYS = "wikidata", ["movie:wikidata:Q1", "movie:wikidata:Q2"]


@pytest.fixture
def films(shop):
    shop.publish(*(film(n, title=f"目录名{n}") for n in (1, 2)))
    import_titles(shop.engine, bundle({1: ("雾港", "Harbor of Fog"), 2: ("回声", "Echo")}))
    return shop


def settle(shop, *uses, allowed, source=SOURCE, **terms):
    return decide(shop.engine, source, uses, allowed=allowed, basis="invented", decided_by="reviewer", terms=Terms(**terms))


def expire(shop, use):
    """Time passes: this is what a decision from back then looks like."""
    shop.sql("INSERT INTO source_permissions (source, use, allowed, basis, decided_by, valid_until) "
             "VALUES (:source, :use, true, 'b', 'r', CAST(now() AT TIME ZONE 'UTC' AS date) - 1)", source=SOURCE, use=use)


def listed(api, **options):
    return [item["item_key"] for item in api.recommend(MOVIES, **options).json()["items"]]


@pytest.mark.parametrize("end", ["denied", "expired"])
@pytest.mark.parametrize("use", ["store", "display"])
def test_lists_ask_about_the_names_and_about_the_films(films, browser, use, end):
    """Before, the films stayed on every list that was asked for without a language, also after a restart."""
    app = films.boot()
    assert listed(browser(app), locale="en") == listed(browser(app)) == KEYS
    settle(films, use, allowed=False) if end == "denied" else expire(films, use)
    assert listed(browser(app), locale="en") == listed(browser(app)) == listed(browser(films.boot())) == []


def test_what_a_session_has_been_shown_does_not_stay_in_it(films, browser):
    """Before, the list was the same as ever. test_pg_past_lists.py has the rest of it."""
    api = browser(films.boot())
    before = api.recommend(MOVIES, locale="en").json()
    settle(films, "store", "display", allowed=False)
    assert before["items"] and api.http.get("/api/v2/session").json() == {**before, "items": []}


def test_searching_by_vectors_asks(library):
    """Before, vectors were found for as long as they were there."""
    record = library.record("m1")
    library.publish(record)
    library.embed((record, [1, 0, 0]))
    def found():
        return [match.item.item_key for match in library.retrieval().search(library.space, [1, 0, 0], MOVIES, limit=5).items]
    assert found() == ["movie:synthetic:m1"]
    settle(library.shop, "embed", allowed=False, source="synthetic")
    assert found() == []


@pytest.mark.parametrize("use", ["train", "image"])
def test_nothing_asks_about_training_or_pictures(shop, use):
    """They can be decided, and stay a note: no part of the application needs one of them."""
    assert settle(shop, use, allowed=True)["recorded"] == [use]
    assert not any(use in uses for uses in NEEDS.values())


def test_a_credit_that_is_required_cannot_be_met_yet(films):
    settle(films, "display", allowed=True, notice="虚构资料馆")
    with films.engine.connect() as db:
        assert Permissions(db, hold=False).problem(SOURCE, "display").endswith("it requires a notice, and nothing shows it yet")


def test_a_decision_holds_for_every_snapshot_and_field_of_a_source(films):
    """So a yes to names would be a yes to texts of the same source, had it any. Nothing narrower can be recorded."""
    with films.engine.connect() as db:
        decided = Permissions(db, hold=False).latest[(SOURCE, "display")]
    assert set(decided._fields) & {"snapshot", "version", "field", "fields", "item_key", "session_id", "model"} == set()


def test_leave_for_a_model_and_leave_to_show_know_nothing_of_each_other(films, tmp_path):
    settle(films, "store", "display", "embed", "redistribute", allowed=True)
    assert "nobody has decided" in ModelUses(tmp_path / "none.jsonl").problem(SOURCE, "fixture-1", "ollama", "model")


def test_the_assistant_gives_no_facts_to_a_model(films, browser):
    """Before, a local model got the title, the tags and the length of a film without anybody being asked. Nobody can
    allow that so far, because the decisions are only about titles. No model runs here: a stand-in notes what it gets."""
    model = Stream("想看科幻的晚上，放它正合适。", external=False)
    api = browser(films.boot(composer=ModelComposer(model)))
    api.recommend(MOVIES, locale="zh-CN")
    said = api.http.post("/api/v2/explanations?include=prose", json={"snapshot_id": api.state["snapshot_id"], "item_key": KEYS[0]})
    assert said.status_code == 200 and "雾港" in said.json()["prose"]["ranking"] and model.questions == []


@pytest.mark.parametrize("source", ["ml-32m", "tag-genome-2021", "amazon-reviews-2023"])
def test_a_ban_goes_by_the_name_that_somebody_types(shop, source):
    """MovieLens cannot be allowed under its own name, but under one that the list of names does not know."""
    with pytest.raises(ValueError, match="research only"):
        settle(shop, "store", allowed=True, source="movielens-32m")
    assert settle(shop, "store", allowed=True, source=source)["recorded"] == ["store"]
