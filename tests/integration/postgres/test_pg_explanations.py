"""Why something is on the list: only what really put it there, and only as long as that may be said."""
import json
import logging
from dataclasses import replace

import pytest
from backend.domains import structured

from app import synthetic
from app.catalog.approval import approve, withdraw
from app.catalog.permissions import decide
from app.catalog.titles import import_titles, remove_titles
from app.personalization.strategies import KNOWN_EVIDENCE, Structured
from tests.integration.evidence import stand_in
from tests.integration.postgres.test_pg_display import MOVIES, SNAPSHOT, film

# What somebody likes is number 1. The others share something with it, or nothing.
LIKED = 1
FACTS = {
    1: {"genres": ["科幻", "悬疑"], "creators": ["导演甲"], "studios": ["公司甲"], "release_year": 2000, "minutes": 100,
        "family_id": "series-1"},
    2: {"genres": ["科幻"], "creators": ["导演甲"], "release_year": 2002, "minutes": 105},
    3: {"genres": ["喜剧"], "creators": ["导演乙"], "release_year": 2000, "minutes": 100},  # Only as old and as long.
    4: {"genres": [], "creators": ["导演甲"], "release_year": 1960, "minutes": 170},
    5: {"genres": ["喜剧"], "studios": ["公司甲"], "release_year": 1960, "minutes": 170, "family_id": "series-1"},
    6: {"genres": ["科幻", "悬疑"], "release_year": 1960, "minutes": 170},
    7: {"genres": ["喜剧"], "release_year": 1955, "minutes": 180},
}
NAMES = {1: ("雾港", "Harbor of Fog"), **{n: (f"片{n}", f"Film {n}") for n in range(2, 8)}}


@pytest.fixture(autouse=True)
def winner_is_known(monkeypatch):
    stand_in(monkeypatch)


def key(number):
    return f"movie:wikidata:Q{number}"


def names(changed=()):
    items = [{"item_key": key(n), "title_zh_cn": zh, "title_en": en} for n, (zh, en) in (NAMES | dict(changed)).items()]
    return json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": SNAPSHOT, "items": items}).encode()


@pytest.fixture
def films(shop):
    shop.publish(*(film(n, title=f"目录名{n}", **facts) for n, facts in FACTS.items()))
    import_titles(shop.engine, names())
    return shop


@pytest.fixture(params=["postgres", "memory"])
def visit(films, browser, request):
    def start(personalization="structured", earlier=None):
        return browser(films.boot(storage=request.param, settings={"personalization": personalization}), earlier)
    return start


def explain(api, number, **changes):
    return api.http.post("/api/v2/explanations", json={
        "snapshot_id": api.state["snapshot_id"], "item_key": key(number)} | changes)


def why(api, number):
    response = explain(api, number)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body.pop("snapshot_id"), body.pop("item_key")) == (api.state["snapshot_id"], key(number))
    return body


def because(reason):
    return reason["reference"], [(one["field"], one["values"]) for one in reason["evidence"]]


def fan(visit, personalization="structured", locale="zh-CN", filters=MOVIES):
    """Somebody who likes number 1. It takes a search for its genre, because 5 is of the same series."""
    api = visit(personalization)
    api.recommend({"domain": "movie", "themes": ["悬疑"]}, locale=locale)
    assert api.feedback("like", key(LIKED), event_id="liked").status_code == 200
    api.recommend(filters)
    return api


FOG = {"item_key": key(1), "title": "雾港"}


def test_only_what_added_to_the_score_and_is_worth_mentioning(visit):
    api = fan(visit)
    assert because(why(api, 2)["reasons"][0]) == (
        FOG, [("genres", ["科幻"]), ("creators", []), ("release_year", [2002, 2000]), ("minutes", [105, 100])])
    # That they share somebody is known, and who or in which role is not.
    assert because(why(api, 4)["reasons"][0]) == (FOG, [("creators", [])])
    assert because(why(api, 5)["reasons"][0]) == (FOG, [("series", []), ("studios", [])])
    assert because(why(api, 6)["reasons"][0]) == (FOG, [("genres", ["悬疑", "科幻"])])
    assert {why(api, n)["category"] for n in (2, 4, 5, 6)} == {"preference"}
    # The same year and length add to the score, and so do forty years between them. Neither is a reason.
    for number in (3, 7):
        assert why(api, number) == {"category": "none", "reasons": []}


def test_everything_on_the_page_refers_to_a_like_that_counts(films, visit):
    api = fan(visit)
    assert api.feedback("like", key(7), event_id="second").status_code == 200
    liked = {key(1), key(7)}
    referred = set()
    for item in api.state["items"]:
        number = int(item["item_key"].rpartition("Q")[2])
        for reason in why(api, number)["reasons"]:
            reference, evidence = because(reason)
            assert reason["kind"] == "preference" and reference["item_key"] in liked
            referred.add(reference["item_key"])
            theirs = FACTS[int(reference["item_key"].rpartition("Q")[2])]
            for name, values in evidence:
                if name == "genres":
                    assert values and {*values} <= {*theirs["genres"]} & {*FACTS[number]["genres"]}
                if name == "creators":
                    assert {*theirs.get("creators", ())} & {*FACTS[number].get("creators", ())}
    assert referred == liked


def test_what_was_taken_back_is_no_reason_any_more(visit, helpers):
    api = fan(visit)
    before = api.state["snapshot_id"]
    assert api.undo("liked").status_code == 200
    assert helpers.error_code(explain(api, 2, snapshot_id=before)) == (409, "STALE_STATE")
    for item in api.state["items"]:
        body = why(api, int(item["item_key"].rpartition("Q")[2]))
        assert body["category"] == "exploration"
        assert [(r["kind"], r["reference"]) for r in body["reasons"]] == [("exploration", None)]


def test_without_likes_there_is_only_what_is_shown_to_everybody(visit):
    api = visit()
    api.recommend(MOVIES, locale="zh-CN")
    api.feedback("save", key(2))  # To save something says nothing about taste.
    assert why(api, 6) == {"category": "exploration", "reasons": [
        {"kind": "exploration", "reference": None, "evidence": [
            {"field": "genres", "values": ["悬疑", "科幻"]}, {"field": "decade", "values": [1960]}]}]}
    assert [one["field"] for one in why(api, 4)["reasons"][0]["evidence"]] == ["decade"]


def test_conditions_are_kept_apart_from_taste(visit):
    api = fan(visit, filters={"domain": "movie", "themes": ["科幻"], "max_minutes": 120})
    body = why(api, 2)
    assert body["category"] == "preference" and [r["kind"] for r in body["reasons"]] == ["preference", "filters"]
    assert because(body["reasons"][1]) == (None, [("themes", ["科幻"]), ("max_minutes", [120])])
    api.chat("不要恐怖片")
    assert because(why(api, 2)["reasons"][1])[1][-1] == ("avoided", ["恐怖"])


@pytest.mark.parametrize("personalization", ["off", "labels"])
def test_without_personalisation_nothing_personal_is_said(visit, personalization):
    api = visit(personalization)
    api.recommend({"domain": "movie", "themes": ["科幻"]}, locale="zh-CN")
    if personalization == "off":
        assert api.feedback("like", key(1)).status_code == 200
    assert why(api, 2) == {"category": "filters", "reasons": [
        {"kind": "filters", "reference": None, "evidence": [{"field": "themes", "values": ["科幻"]}]}]}


@pytest.mark.parametrize("name", ["labels", "labels_cold_start"])
def test_shared_labels(visit, name):
    api = fan(visit, name)
    assert because(why(api, 6)["reasons"][0]) == (FOG, [("labels", ["悬疑", "科幻"])])
    assert why(api, 7)["category"] == "none"


def test_making_room_for_variety_is_a_reason_of_its_own(shop, browser):
    """An item that others further down fit better is there for variety. Without reranking there is none."""
    from backend.domains.structured import StructuredTaste
    records = {record["item_key"]: record for record in map(json.loads, synthetic.films(300))}
    shop.publish(*records.values())
    for name in ("structured_mmr", "structured"):
        api = browser(shop.boot(settings={"personalization": name}))
        liked = api.recommend({"domain": "movie", "themes": ["喜剧"]}).json()["items"][0]["item_key"]
        api.feedback("like", liked)
        page = [item["item_key"] for item in api.recommend(MOVIES).json()["items"]]
        media = shop.catalog().known([liked, *page], 1).records
        taste = StructuredTaste([media[liked]])
        fits = [taste.score(media[one]).value for one in page]
        early = {one for place, one in enumerate(page) if any(later > fits[place] for later in fits[place + 1:])}
        kinds = {one: [r["kind"] for r in explain(api, 0, item_key=one).json()["reasons"]] for one in page}
        assert {one for one in page if "diversity" in kinds[one]} == early
        assert bool(early) == (name == "structured_mmr")
        assert all(kinds[one][0] == "preference" for one in page)


def test_the_reference_is_named_in_the_language_of_the_list(films, visit):
    api = fan(visit, locale="en")
    assert because(why(api, 2)["reasons"][0])[0] == FOG | {"title": "Harbor of Fog"}
    before = api.state["snapshot_id"]
    api.recommend(MOVIES, locale="zh-CN")
    assert api.state["snapshot_id"] != before and because(why(api, 2)["reasons"][0])[0] == FOG
    # Liked in one language, and without a name in the other: the reason stays true, and nothing is made up.
    import_titles(films.engine, names({1: ("雾港", None)}))
    api.recommend(MOVIES, locale="en")
    reference, evidence = because(why(api, 2)["reasons"][0])
    assert reference is None and evidence[0] == ("genres", ["科幻"])


def test_without_a_language_the_catalogue_title_is_used(visit):
    api = fan(visit, locale=None)
    assert "display" not in api.state
    assert because(why(api, 2)["reasons"][0])[0] == FOG | {"title": "目录名1"}


def test_what_was_withdrawn_is_neither_explained_nor_referred_to(films, visit, helpers):
    api = fan(visit)
    withdraw(films.engine, basis="b", items=[key(LIKED)])
    assert why(api, 2) == {"category": "none", "reasons": []}
    withdraw(films.engine, basis="b", items=[key(2)])
    assert helpers.error_code(explain(api, 2)) == (404, "ITEM_UNAVAILABLE")
    approve(films.engine, basis="b", items=[key(1), key(2)])
    assert why(api, 2)["category"] == "preference"
    decide(films.engine, "wikidata", ["display"], allowed=False, basis="b", decided_by="r")
    assert helpers.error_code(explain(api, 2)) == (404, "ITEM_UNAVAILABLE")
    decide(films.engine, "wikidata", ["display"], allowed=True, basis="b", decided_by="r")
    remove_titles(films.engine, "wikidata")
    assert helpers.error_code(explain(api, 2)) == (404, "ITEM_UNAVAILABLE")


def test_a_corrected_record_does_not_rewrite_why_it_was_listed(films, visit):
    """The list was made from the earlier record, and so is its explanation."""
    api = fan(visit)
    before = why(api, 6)
    films.publish(film(6, title="目录名6", **FACTS[6] | {"genres": ["喜剧"]}))
    assert why(api, 6) == before
    api.recommend(MOVIES)
    assert why(api, 6)["category"] == "none"


def test_a_list_of_other_settings_gets_no_personal_reason(films, browser):
    def start(personalization, earlier=None):
        return browser(films.boot(settings={"personalization": personalization}), earlier)
    api = fan(start)
    assert why(api, 2)["category"] == "preference"
    for other in ("off", "labels", "structured_mmr"):
        assert why(start(other, api), 2) == {"category": "none", "reasons": []}
    assert why(start("structured", api), 2)["category"] == "preference"


# No version will ever be called that. A number that is still free today may be the next real one.
UNKNOWN = "a-version-that-nobody-has-looked-at"


@pytest.mark.parametrize("version", [None, "", UNKNOWN, f"{KNOWN_EVIDENCE[-1]}-{UNKNOWN}"])
def test_without_the_winner_nothing_is_made_up(films, visit, monkeypatch, version):
    """An older recommendation module does not name it, and what a newer one means nobody has looked at."""
    api = fan(visit)
    assert why(api, 2)["category"] == "preference"
    listed = api.state["items"]
    monkeypatch.setattr(structured, "EVIDENCE_VERSION", version)
    for number in (2, 6):
        assert why(api, number) == {"category": "none", "reasons": []}
    api.recommend(MOVIES)
    assert api.state["items"] == listed  # The order does not depend on it.


def test_the_start_says_if_reasons_will_be_missing(films, browser, monkeypatch, caplog):
    assert KNOWN_EVIDENCE == ("structured-evidence-1", "structured-evidence-2")
    for version, expected in (*((known, 0) for known in KNOWN_EVIDENCE), (None, 1), ("", 1), (UNKNOWN, 1)):
        monkeypatch.setattr(structured, "EVIDENCE_VERSION", version)
        caplog.clear()
        with browser(films.boot(settings={"personalization": "structured"})).http:
            assert caplog.text.count("explanations give no personal reason") == expected


# Two films with one name, from different years and of different genres, among others that share a genre with one of them.
EARLIER, LATER = 31, 32
SAME_GENRE = range(33, 39)
EDITIONS = {EARLIER: (2001, "喜剧"), LATER: (2002, "科幻"), **{n: (1950 + n, "科幻") for n in SAME_GENRE},
            **{n: (1950 + n, ("喜剧", "剧情")[n % 2]) for n in range(39, 49)}}


@pytest.fixture
def editions(shop):
    called = {n: ("回声湾", "Echo Bay") if n in (EARLIER, LATER) else (f"轨道{n}", f"Orbit {n}") for n in EDITIONS}
    shop.publish(*(film(n, title=f"目录名{n}", release_year=year, genres=[genre], minutes=60 + n)
                   for n, (year, genre) in EDITIONS.items()))
    import_titles(shop.engine, json.dumps({
        "schema_version": 1, "source": "wikidata", "snapshot": SNAPSHOT,
        "items": [{"item_key": key(n), "title_zh_cn": zh, "title_en": en} for n, (zh, en) in called.items()]}).encode())
    return shop


@pytest.mark.parametrize("name", ["structured", "structured_mmr"])
def test_a_known_match_is_explained_by_the_edition_that_was_chosen(editions, browser, helpers, name):
    """All the way from a search to a restart. An empty answer is a failure here, however correct its form is."""
    def visit(earlier=None):
        return browser(editions.boot(settings={"personalization": name}), earlier)

    def top(api):
        return int(api.state["items"][0]["item_key"].rpartition("Q")[2])

    def explained(api, title):
        assert top(api) in SAME_GENRE
        body = why(api, top(api))
        assert body["category"] == "preference"
        [reason] = [one for one in body["reasons"] if one["kind"] == "preference"]
        reference, evidence = because(reason)
        assert reference == {"item_key": key(LATER), "title": title}
        assert dict(evidence)["genres"] == ["科幻"]
        return body

    api = visit()
    api.recommend(MOVIES, limit=3, locale="en")
    first = api.state["items"]
    assert why(api, top(api))["category"] == "exploration"
    page = api.http.post("/api/v2/search", json={"query": "Echo Bay", "domain": "movie", "locale": "en", "limit": 10}).json()
    [chosen] = [item for item in page["items"] if item["release_year"] == 2002]
    assert len(page["items"]) == 2 and chosen["item_key"] == key(LATER)
    assert key(LATER) not in [item["item_key"] for item in first]
    assert api.post("feedback", {"event_id": "liked", "state_version": api.state["state_version"], "action": "like",
                                 "item_key": chosen["item_key"], "search_id": page["search_id"]}).status_code == 200
    assert api.state["items"] != first
    english, before = explained(api, "Echo Bay"), api.state["snapshot_id"]

    api.recommend(MOVIES, limit=3, locale="zh-CN")
    chinese = explained(api, "回声湾")
    assert english != chinese
    assert helpers.error_code(explain(api, top(api), snapshot_id=before)) == (409, "STALE_STATE")

    api = visit(api)  # Another process, which knows nothing but the database.
    assert explained(api, "回声湾") == chinese
    withdraw(editions.engine, basis="b", items=[key(LATER)])
    assert why(api, top(api)) == {"category": "none", "reasons": []}  # And not the other film of that name.
    approve(editions.engine, basis="b", items=[key(LATER)])
    assert explained(api, "回声湾") == chinese

    api.recommend(MOVIES, limit=3, locale="en")
    assert api.undo("liked").status_code == 200
    assert api.state["items"] == first and why(api, top(api))["category"] == "exploration"


class Louder(Structured):
    """Says that it is the same version, and scores differently."""

    def plan(self, context):
        plan = super().plan(context)
        if not plan.because:
            return plan
        return replace(plan, score=lambda media: plan.score(media)._replace(value=plan.score(media).value * 2))


def test_a_score_that_does_not_come_out_again_is_not_explained(films, browser):
    settings = {"personalization": "structured"}
    api = fan(lambda _: browser(films.boot(settings=settings, strategy=Louder())))
    assert why(api, 2)["category"] == "preference"  # As long as the same code looks at it.
    assert why(browser(films.boot(settings=settings), api), 2) == {"category": "none", "reasons": []}


def test_only_for_what_is_on_the_current_list_of_this_session(films, visit, helpers):
    api, other = fan(visit), fan(visit)
    assert helpers.error_code(explain(api, LIKED)) == (422, "INVALID_REQUEST")
    for snapshot in ("s-invented", other.state["snapshot_id"]):
        assert helpers.error_code(explain(api, 2, snapshot_id=snapshot)) == (404, "SNAPSHOT_NOT_FOUND")
    stranger = visit()
    answer = explain(stranger, 2, snapshot_id=api.state["snapshot_id"])
    assert helpers.error_code(answer) == (404, "SNAPSHOT_NOT_FOUND") and "set-cookie" not in answer.headers
    for body in ({}, {"snapshot_id": "s"}, {"snapshot_id": "s", "item_key": key(2), "locale": "en"}):
        assert helpers.error_code(api.http.post("/api/v2/explanations", json=body)) == (422, "INVALID_REQUEST")


def test_it_changes_nothing_and_the_log_says_only_how_it_went(films, visit, caplog):
    api = fan(visit)
    before = api.http.get("/api/v2/session?include=feedback").json()
    stored = [films.sql(f"SELECT count(*) FROM {table}") for table in ("sessions", "interaction_events", "idempotency_records")]
    caplog.set_level(logging.DEBUG)
    for number in (2, 3, 4):
        explain(api, number)
    assert api.http.get("/api/v2/session?include=feedback").json() == before
    assert stored == [films.sql(f"SELECT count(*) FROM {t}") for t in ("sessions", "interaction_events", "idempotency_records")]
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
    assert [{k: v for k, v in line.items() if k not in ("time", "total_ms", "queued_ms")} for line in lines] == [
        {"event": "explanation", "outcome": "OK", "category": category} for category in ("preference", "none", "preference")]
    written = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("prism"))
    assert not any(secret in written for secret in ("wikidata", "雾港", "科幻", "导演", api.state["snapshot_id"]))


# Side by side with the liked one, and in words. Both only for those who ask.

def extras(api, number, *include, **headers):
    response = api.http.post("/api/v2/explanations", params={"include": include}, headers=headers,
                             json={"snapshot_id": api.state["snapshot_id"], "item_key": key(number)})
    assert response.status_code == 200, response.text
    return response.json()


def test_side_by_side_only_for_those_who_ask(films, visit):
    api = fan(visit)
    plain = why(api, 2)
    assert "comparison" not in plain["reasons"][0] and "prose" not in plain
    first, *others = extras(api, 2, "comparison")["reasons"]
    assert first.pop("comparison") == {"pick_only": [], "liked_only": ["悬疑"], "minutes_delta": 5}
    assert [first, *others] == plain["reasons"]  # It is no evidence and changes none.
    assert "comparison" in extras(api, 2, Prefer="include-comparison")["reasons"][0]
    withdraw(films.engine, items=[key(1)], basis="test")
    assert not any("comparison" in one for one in extras(api, 2, "comparison")["reasons"])


class Words:
    """In place of a model that words the advice."""
    def __init__(self, text):
        self.text, self.asked = text, []

    def compose(self, facts, lang):
        return None

    def advice(self, work, liked, lang):
        self.asked.append((work.title, liked and liked.title, lang))
        return self.text

    def chat(self, message, lang):
        return None


@pytest.mark.parametrize(("text", "number", "source"), [("想看科幻的晚上，放它正合适。", 2, "model"), (None, 6, "template")])
def test_in_words_the_ranking_and_the_advice_stay_apart(films, browser, text, number, source):
    words = Words(text)
    app = films.boot(storage="memory", settings={"personalization": "structured"}, composer=words)
    api = fan(lambda _: browser(app))
    before = api.http.get("/api/v2/session?include=feedback").json()
    prose = extras(api, number, "prose")["prose"]
    assert "雾港" in prose["ranking"] and "科幻" in prose["ranking"] and prose["viewing"]["source"] == source
    assert not text or text in prose["viewing"]["text"] and text not in prose["ranking"]
    assert prose["version"].startswith("voice-1") and ("persona" in prose["version"]) == (source == "model")
    assert words.asked == [(f"片{number}", "雾港", "zh")]
    assert api.http.get("/api/v2/session?include=feedback").json() == before
    withdraw(films.engine, items=[key(1)], basis="test")  # What must not be shown any more is not told, either.
    assert "雾港" not in json.dumps(extras(api, number, "prose")["prose"], ensure_ascii=False)


def test_without_anything_on_record_there_is_no_advice(visit):
    assert extras(fan(visit), 2, "prose")["prose"]["viewing"] is None  # No synopsis, an ordinary length and nothing new.


def test_the_list_never_waits_for_the_words(films, browser):
    words = Words("想看科幻的晚上，放它正合适。")
    app = films.boot(storage="memory", settings={"personalization": "structured"}, composer=words)
    api = fan(lambda _: browser(app))
    why(api, 2), extras(api, 2, "comparison")
    assert words.asked == []
