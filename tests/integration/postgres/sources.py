"""Two invented sources that share one list, and the ways in which one of them can end. Nothing in here is real.

A is `synthetic` and has Echo Bay, B is `wikidata` and has Orbit 8. Both also have an anime. The names of A come from a
third source as soon as a test wants to tell the two apart.
"""
import itertools
import json

from sqlalchemy import text

from app.catalog.permissions import decide

MOVIES, ANIME = {"domain": "movie", "themes": []}, {"domain": "anime", "themes": []}
A, B, NAMES = "synthetic", "wikidata", "other"
ECHO, ORBIT, GLASS = "movie:synthetic:900023", "movie:wikidata:Q900018", "movie:synthetic:900099"
TIDE, COMET = "anime:synthetic:900031", "anime:wikidata:Q900032"
FILMS = {ECHO: ("回声湾", "Echo Bay"), ORBIT: ("轨道八号", "Orbit 8")}
# Whatever of A must not be seen any more: its names, its length and its genre.
SECRETS = ("Echo Bay", "回声湾", "回声目录", "103", "悬疑", "潮汐动画")


def record(key, title, **changes):
    domain = key.split(":")[0]
    return {"schema_version": 1, "item_key": key, "title": title, "quality_prior": 0.5,
            "provenance": {"snapshot": f"invented-{key.split(':')[1]}"}, **({"minutes": 90} if domain == "movie" else {"episodes": 12}), **changes}


def echo(**changes):
    return record(ECHO, **{"title": "回声目录", "minutes": 103, "genres": ["悬疑"], "quality_prior": 0.9, "release_year": 2001, **changes})


def orbit(**changes):
    return record(ORBIT, **{"title": "轨道目录", "minutes": 115, "genres": ["科幻"], "quality_prior": 0.8, "release_year": 2003, **changes})


def tide(**changes):
    return record(TIDE, **{"title": "潮汐动画", "themes": ["治愈"], "quality_prior": 0.9, **changes})


def comet(**changes):
    return record(COMET, **{"title": "彗星动画", "themes": ["科幻"], "quality_prior": 0.8, **changes})


def name(shop, titles, source=None):
    """The names of films, as an import would write them. Without `source` each comes from where its film does."""
    by_source = {}
    for key, names in titles.items():
        by_source.setdefault(source or key.split(":")[1], {})[key] = names
    with shop.engine.begin() as db:
        for origin, films in by_source.items():
            revision = db.scalar(text("SELECT max(revision) + 1 FROM title_revisions"))
            db.execute(text("INSERT INTO title_revisions (revision, action, source) VALUES (:r, 'import', :s)"), {"r": revision, "s": origin})
            for key, (zh, en) in films.items():
                db.execute(text("UPDATE localized_titles SET to_revision = :r WHERE item_key = :k AND to_revision IS NULL"), {"r": revision, "k": key})
                db.execute(text("INSERT INTO localized_titles (item_key, from_revision, source, snapshot, title_zh_cn, title_en) "
                                "VALUES (:k, :r, :s, :snapshot, :zh, :en)"),
                           {"k": key, "r": revision, "s": origin, "snapshot": f"invented-{origin}", "zh": zh, "en": en})


def allow(shop, *uses, source=A):
    return decide(shop.engine, source, uses or ("store", "display"), allowed=True, basis="invented", decided_by="reviewer")


def deny(shop, *uses, source=A):
    return decide(shop.engine, source, uses or ("store", "display"), allowed=False, basis="invented", decided_by="reviewer")


def expire(shop, *uses, source=A):
    """Time passes: this is what a decision from back then looks like."""
    for use in uses or ("store", "display"):
        shop.sql("INSERT INTO source_permissions (source, use, allowed, basis, decided_by, valid_until) "
                 "VALUES (:source, :use, true, 'b', 'r', CAST(now() AT TIME ZONE 'UTC' AS date) - 1)", source=source, use=use)


def forget(shop, *uses, source=A):
    """As if nobody had ever decided."""
    for use in uses or ("store", "display"):
        shop.sql("DELETE FROM source_permissions WHERE source = :source AND use = :use", purge=True, source=source, use=use)


ENDS = {"denied": deny, "expired": expire, "undecided": forget}


def erase(shop, *keys):
    """All that the catalogue has of these works, in every version."""
    for key in keys:
        shop.sql("DELETE FROM catalog_entries WHERE item_key = :k", purge=True, k=key)
        shop.sql("DELETE FROM media_items WHERE item_key = :k", k=key)


def ids():
    """No random letters and no two digits next to each other, so that a "103" in an answer is the length of Echo Bay."""
    count = itertools.count(1)
    return lambda kind: f"{kind}_{'-'.join(str(next(count)))}"


def places(state):
    """How a message names each item of a list: 第一部 or 第二部."""
    return {item["item_key"]: name for item, name in zip(state["items"], ("第一部", "第二部", "第三部"))}


def session(api):
    response = api.http.get("/api/v2/session?include=feedback")
    assert response.status_code == 200, response.text
    return response.json()


def events(state):
    return {event["event_id"]: event["title"] for event in state["feedback"]["active_events"]}


def leaks(response):
    """What of A is in there, in any field."""
    body = response if isinstance(response, dict) else response.json()
    said = json.dumps(body, ensure_ascii=False)
    return [secret for secret in SECRETS if secret in said]


def count(shop):
    return {table: shop.sql(f"SELECT count(*) FROM {table}")[0][0] for table in (
        "recommendation_snapshots", "interaction_events", "idempotency_records")}
