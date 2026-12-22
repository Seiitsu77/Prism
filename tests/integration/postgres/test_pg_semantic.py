"""Finding approved items by vector. Every record and vector here is invented."""
import gc
import json
import math
import random
import subprocess
import sys
import threading
import time

import pytest
from sqlalchemy import event, text

from app.catalog.approval import approve, withdraw
from app.catalog.embeddings import import_embeddings
from app.catalog.semantic import Approximate, SemanticRetrieval, nearest_by_index
from app.catalog.serving import qualifying
from app.db.embeddings import EmbeddingSpace, build_index
from app.errors import StorageUnavailable
from app.synthetic import LABELS, SEMANTIC_FIELDS, embeddings, queries, records

MOVIES, ANIME = {"domain": "movie"}, {"domain": "anime"}
# Always through the index, however few items there are.
INDEX = Approximate(few=0)


@pytest.fixture(params=["exact", "index"])
def search(request, library):
    """Both ways have to give the same answers here, because the catalogues are tiny."""
    def run(vector, filters=MOVIES, *, limit=10, space=None, **options):
        space, retrieval = space or library.space, library.retrieval()
        if request.param == "exact":
            return retrieval.search(space, vector, filters, limit=limit, **options)
        library.index(space)
        found = retrieval.search(space, vector, filters, limit=limit, approximate=INDEX, **options)
        if found.exact and found.items:
            # There were fewer than `limit`. The index has to find the same if asked for just as many.
            full = retrieval.search(space, vector, filters, limit=len(found.items), approximate=INDEX, **options)
            assert not full.exact and full.items == found.items
        return found
    return run


def names(matches):
    return [match.item.item_key.rpartition(":")[2] for match in matches.items]


def test_the_most_similar_come_first(library, search):
    films = [library.record(name) for name in ("m1", "m2", "m3", "m4")]
    library.publish(*films)
    library.embed(*zip(films, ([1, 1, 0], [5, 0, 0], [-1, 0, 0], [0, 0, 1])))
    found = search([0.5, 0, 0])
    assert names(found) == ["m2", "m1", "m4", "m3"] and found.revision == 1
    assert [m.similarity for m in found.items] == pytest.approx([1, 1 / math.sqrt(2), 0, -1], abs=1e-6)
    # Whole records, as the recommendation module knows them.
    assert found.items[0].item == next(m for m in library.shop.catalog().candidates("movie").items if m.title == "片m2")
    assert names(search([0.5, 0, 0], limit=2)) == ["m2", "m1"]


def test_equally_similar_items_are_in_key_order(library, search):
    # Code point order, whatever the locale of the server is.
    films = [library.record(f"m{name}") for name in ("b", "B", "a", "_", "é", "1")]
    library.publish(*films)
    for n, film in enumerate(films):  # One by one, because an import sorts them.
        library.embed((film, [n + 1, 0, 0]))
    assert names(search([1, 0, 0])) == ["m1", "mB", "m_", "ma", "mb", "mé"]
    assert names(library.retrieval().search(library.space, [1, 0, 0], MOVIES, limit=2)) == ["m1", "mB"]


@pytest.fixture
def crowd(library):
    """300 invented works, and what the right answers are, worked out here in Python."""
    from app.catalog.importer import import_records
    space, lines = EmbeddingSpace("synthetic", "1", 32), list(records(300))
    assert import_records(library.engine, lines, strict=True).inserted == 300
    approve(library.engine, source="synthetic", basis="invented", semantic_fields=SEMANTIC_FIELDS)
    vectors = list(embeddings(space, lines))
    assert import_embeddings(library.engine, vectors, space, strict=True).inserted == 300
    works = [json.loads(line) | {"vector": json.loads(vector)["embedding"]} for line, vector in zip(lines, vectors)]

    def expected(query, filters, excluded=(), limit=10):
        def similarity(work):
            return sum(map(float.__mul__, query, work["vector"])) / math.hypot(*query) / math.hypot(*work["vector"])
        maximum = filters.get("max_minutes", filters.get("max_episodes"))
        fit = [w for w in works if w["item_key"].startswith(filters["domain"]) and w["item_key"] not in excluded
               and (not filters.get("themes") or {*w["themes"], *w["genres"], *w["tags"]} & {*filters["themes"]})
               and (maximum is None or (w.get("minutes") or w.get("episodes") or 1e9) <= maximum)]
        return [w["item_key"] for w in sorted(fit, key=lambda w: (-similarity(w), w["item_key"]))[:limit]]
    return space, expected


@pytest.mark.parametrize("filters", [
    MOVIES, ANIME, {**MOVIES, "themes": [LABELS[0]]}, {**MOVIES, "themes": [LABELS[20], LABELS[30]]},
    {**MOVIES, "max_minutes": 100}, {**ANIME, "max_episodes": 12, "themes": [LABELS[1]]}, {**MOVIES, "themes": ["无"]}])
def test_filters_give_what_a_plain_calculation_gives(crowd, search, filters):
    space, expected = crowd
    watched = [f"{filters['domain']}:synthetic:{n}" for n in range(0, 300, 7)]
    for query in queries(space, 5):
        for excluded, limit in (((), 10), (watched, 10), ((), 200)):
            found = search(query, filters, limit=limit, excluded=excluded, space=space)
            assert [m.item.item_key for m in found.items] == expected(query, filters, excluded, limit)


def test_the_index_is_really_used(crowd, library):
    """And only for the vectors that it was made for."""
    space, _ = crowd
    library.index(space)
    plans = []

    def explain(_connection, cursor, statement, values, *_):
        if "<=>" in statement:
            with cursor.connection.cursor() as other:
                plans.append("\n".join(row[0] for row in other.execute("EXPLAIN " + statement, values)))

    event.listen(library.engine, "before_cursor_execute", explain)
    retrieval, query = library.retrieval(), queries(space, 1)[0]
    for _ in range(12):  # Often enough for PostgreSQL to consider a generic plan, which could not use the index.
        assert not retrieval.search(space, query, MOVIES, limit=5, approximate=INDEX).exact
    assert len(plans) == 12 and all("Index Scan using hnsw_" in plan for plan in plans), plans[-1]
    plans.clear()
    assert retrieval.search(space, query, MOVIES, limit=5).exact
    assert len(plans) == 1 and "hnsw_" not in plans[0]


def test_few_candidates_are_compared_one_by_one(crowd, library):
    space, expected = crowd
    library.index(space)
    query, retrieval = queries(space, 1)[0], library.retrieval()
    for filters, few, exact in ((MOVIES, 149, False), (MOVIES, 150, True), ({**MOVIES, "themes": [LABELS[60]]}, 100, True)):
        found = retrieval.search(space, query, filters, limit=5, approximate=Approximate(few=few))
        assert found.exact is exact and [m.item.item_key for m in found.items][:1] == expected(query, filters)[:1]


def test_without_an_index_the_search_is_exact(crowd, library):
    space, expected = crowd
    build_index(library.engine, space, "anime")
    for filters, exact in ((MOVIES, True), (ANIME, False)):
        assert library.retrieval().search(space, queries(space, 1)[0], filters, limit=5, approximate=INDEX).exact is exact


@pytest.mark.parametrize("settings, iterative, exact", [
    # The index alone gives up early. Looking further finds the rest, and if that ends early too, every item is compared.
    (Approximate(ef_search=10, few=0), False, False), (Approximate(ef_search=10, max_scan_tuples=1, few=0), True, True)])
def test_a_filter_that_leaves_the_index_short_does_not_cost_results(library, settings, iterative, exact):
    """The only works that pass the filter are the farthest from the query."""
    films = [library.record(f"m{n:03}", tags=["远" if n >= 380 else "近"]) for n in range(400)]
    library.publish(*films)
    angles = [0.001 * n if n < 380 else 1 + 0.02 * (n - 380) for n in range(400)]
    library.embed(*((film, [math.cos(angle), math.sin(angle), 0]) for film, angle in zip(films, angles)))
    library.index()
    filters, query = {**MOVIES, "themes": ["远"]}, [1, 0, 0]
    with library.engine.begin() as db:
        found = nearest_by_index(db, library.space, "movie", query, qualifying("movie", themes=["远"]), 10, settings,
                                 iterative=iterative)
        assert len(found) < 10
    found = library.retrieval().search(library.space, query, filters, limit=10, approximate=settings)
    assert found.exact is exact and names(found) == [f"m{n}" for n in range(380, 390)]


def test_domains_never_mix(library, search):
    works = [library.record("m1"), library.record("a1"), library.record("a2")]
    # Even the same number in both domains.
    works.append({**library.record("a3"), "item_key": "anime:synthetic:m1"})
    library.publish(*works)
    library.embed(*zip(works, ([0, 1, 0], [1, 0, 0], [1, 0.1, 0], [1, 0.2, 0])))
    assert [m.item.item_key for m in search([1, 0, 0], MOVIES).items] == ["movie:synthetic:m1"]
    assert names(search([1, 0, 0], ANIME)) == ["a1", "a2", "m1"]


def test_spaces_never_mix(library, search):
    films = [library.record("m1"), library.record("m2")]
    library.publish(*films)
    # Same size, so the database itself would compare them without complaint.
    newer, other = EmbeddingSpace("synthetic", "2", 3), EmbeddingSpace("other", "1", 3)
    library.embed((films[0], [1, 0, 0]), (films[1], [0, 1, 0]))
    library.embed((films[0], [0, 1, 0]), space=newer)
    library.embed((films[1], [0.5, 0.5, 0]), space=other)
    assert names(search([1, 0, 0])) == ["m1", "m2"]
    # The other film has no vector of the new version yet, and the old one does not stand in for it.
    assert [(m.item.title, round(m.similarity, 3)) for m in search([1, 0, 0], space=newer).items] == [("片m1", 0)]
    assert names(search([1, 0, 0], space=other)) == ["m2"]


@pytest.mark.parametrize("space, query, filters, options, message", [
    (("synthetic", "9", 3), [1, 0, 0], MOVIES, {}, "unknown embedding space"),
    (("synthetic", "1", 2), [1, 0], MOVIES, {}, "has 3 dimensions, not 2"),
    (None, [1, 0], MOVIES, {}, "needs 3 dimensions, got 2"), (None, [0, 0, 0], MOVIES, {}, "zero"),
    (None, [math.nan, 0, 0], MOVIES, {}, "finite"), (None, [math.inf, 0, 0], MOVIES, {}, "finite"),
    (None, [1e-30, 0, 0], MOVIES, {}, "short"), (None, [1e30, 0, 0], MOVIES, {}, "long"),
    (None, [1, 0, 0], {"domain": "tv"}, {}, "domain"), (None, [1, 0, 0], {**MOVIES, "max_episodes": 1}, {}, "max_episodes"),
    (None, [1, 0, 0], MOVIES, {"limit": 0}, "limit"), (None, [1, 0, 0], MOVIES, {"limit": 1001}, "limit"),
])
def test_questions_that_make_no_sense_are_refused(library, search, space, query, filters, options, message):
    library.publish(library.record("m1"))
    library.embed((library.record("m1"), [1, 0, 0]))
    library.index()
    with pytest.raises(ValueError, match=message):
        library.retrieval().search(EmbeddingSpace(*space) if space else library.space, query, filters,
                                   **{"limit": 5, **options})


@pytest.mark.parametrize("settings", [{"ef_search": 0}, {"ef_search": 1001}, {"max_scan_tuples": 0}, {"few": -1}])
def test_settings_that_make_no_sense_are_refused(settings):
    with pytest.raises(ValueError):
        Approximate(**settings)


def test_nothing_to_find_is_an_empty_answer(library, search):
    library.publish(library.record("m1"), library.record("a1"))
    library.embed((library.record("a1"), [1, 0, 0]))
    assert (search([1, 0, 0]).items, search([1, 0, 0]).revision) == ([], 1)


def test_withdrawn_items_disappear_at_once(library, search):
    films = [library.record("m1"), library.record("m2")]
    library.publish(*films)
    library.embed(*((film, [1, n, 0]) for n, film in enumerate(films)))
    assert names(search([1, 0, 0])) == ["m1", "m2"]
    withdraw(library.engine, items=[films[0]["item_key"]], basis="test")
    found = search([1, 0, 0])
    assert (names(found), found.revision) == (["m2"], 2)
    # The vector is still stored, and approving the same text again makes it usable again.
    approve(library.engine, items=[films[0]["item_key"]], basis="test", semantic_fields=["title", "tags"])
    assert names(search([1, 0, 0])) == ["m1", "m2"]


def test_a_vector_of_an_older_text_is_not_used(library, search):
    films = [library.record("m1"), library.record("m2")]
    library.publish(*films)
    library.embed(*((film, [1, n, 0]) for n, film in enumerate(films)))
    # Not reviewed yet, so what was approved is still what counts.
    changed = library.record("m1", title="新标题")
    library.shop.load(changed)
    assert names(search([1, 0, 0])) == ["m1", "m2"]
    library.publish(changed)
    assert names(search([1, 0, 0])) == ["m2"]
    library.embed((changed, [0, 0, 1]))
    assert [(m.item.title, round(m.similarity, 3)) for m in search([0, 0, 1]).items] == [("新标题", 1), ("片m2", 0)]


@pytest.mark.parametrize("fields", [(), ("title",), ("title", "tags", "description")])
def test_a_vector_is_only_used_while_its_fields_are_cleared(library, search, fields):
    film = library.record("m1", tags=["标签"], description="简介")
    library.publish(film)
    library.embed((film, [1, 0, 0]))
    assert names(search([1, 0, 0])) == ["m1"]
    approve(library.engine, items=[film["item_key"]], basis="other terms", semantic_fields=fields)
    assert names(search([1, 0, 0])) == []


def test_a_past_catalogue_never_uses_newer_vectors(library, search):
    old, new = library.record("m1", title="旧"), library.record("m1", title="新")
    other, longer = library.record("m2"), library.record("m2", minutes=200)
    library.publish(old, other)
    library.embed((old, [1, 0, 0]), (other, [0, 1, 0]))
    library.publish(new, longer)

    def titles(revision=None):
        found = search([1, 0, 0], revision=revision)
        assert found.revision == (revision or 2)
        return [(m.item.title, m.item.minutes) for m in found.items]

    # The text of m2 is the same in both, and each catalogue has its own record of it.
    assert (titles(1), titles(2), titles()) == ([("旧", 90), ("片m2", 90)], [("片m2", 200)], [("片m2", 200)])
    library.embed((new, [1, 0, 0]))
    assert (titles(1), titles()) == ([("片m2", 90)], [("新", 90), ("片m2", 200)])


@pytest.mark.parametrize("dimension", [1, 2, 1536, 4000])
def test_any_dimension_can_be_searched_and_indexed(library, search, dimension):
    space, rng = EmbeddingSpace("synthetic", f"d{dimension}", dimension), random.Random(dimension)
    films = [library.record(f"m{n}") for n in range(20)]
    library.publish(*films)
    vectors = [[rng.gauss(0, 1) for _ in range(dimension)] for _ in films]
    library.embed(*zip(films, vectors), space=space)
    found = search(vectors[7], space=space, limit=1 if dimension > 1 else 20)
    assert "m7" in names(found) and found.items[0].similarity == pytest.approx(1)


def test_deleted_vectors_of_another_size_do_not_stop_an_index(library):
    """PostgreSQL also indexes deleted rows while an older transaction might still look at them."""
    film = library.record("m1")
    library.publish(film)
    library.embed((film, [1] * 5), space=EmbeddingSpace("synthetic", "1", 5))
    with library.engine.connect().execution_options(isolation_level="REPEATABLE READ") as reader:
        assert reader.execute(text("SELECT count(*) FROM media_embeddings")).scalar() == 1
        for table in ("media_embeddings", "embedding_spaces"):
            library.shop.sql(f"DELETE FROM {table}")
        library.embed((film, [1, 0, 0]))
        library.index()
    found = library.retrieval().search(library.space, [1, 0, 0], MOVIES, limit=1, approximate=INDEX)
    assert names(found) == ["m1"] and not found.exact


def test_more_dimensions_than_an_index_can_hold_are_searched_exactly(library):
    space, film = EmbeddingSpace("synthetic", "big", 4001), library.record("m1")
    library.publish(film)
    library.embed((film, [1.0] * 4001), space=space)
    with pytest.raises(ValueError, match="4000"):
        build_index(library.engine, space, "movie")
    found = library.retrieval().search(space, [1.0] * 4001, MOVIES, limit=5, approximate=INDEX)
    assert found.exact and names(found) == ["m1"]


def test_very_long_and_short_vectors_are_indexed_too(library, search):
    """The index holds half precision numbers, which end at 65504."""
    films = [library.record(f"m{n}") for n in range(4)]
    library.publish(*films)
    library.embed(*zip(films, ([1e8, 0, 0], [1e-8, 1e-8, 0], [0, 1, 0], [-1e8, 0, 0])))
    for length in (1e-8, 1, 1e8):
        assert names(search([length, 0, 0])) == ["m0", "m1", "m2", "m3"]


@pytest.mark.parametrize("model", ["it's \"100%\" :model", "50%s", "%(name)s", "a\\b"])
def test_any_model_name_and_several_builders_at_once(library, model):
    space, film = EmbeddingSpace(model, "v'1", 3), library.record("m1")
    library.publish(film)
    library.embed((film, [1, 0, 0]), space=space)
    built = []
    threads = [threading.Thread(target=lambda: built.append(build_index(library.engine, space, "movie"))) for _ in range(4)]
    with library.engine.begin() as importing:
        importing.exec_driver_sql("LOCK TABLE media_embeddings IN ROW EXCLUSIVE MODE")
        for thread in threads:
            thread.start()
        # All of them have got as far as they can when they wait for the import to finish.
        deadline = time.monotonic() + 4
        while library.shop.sql("SELECT count(*) FROM pg_locks WHERE NOT granted AND relation = "
                               "'media_embeddings'::regclass") != [(4,)] and time.monotonic() < deadline:
            time.sleep(0.02)
    for thread in threads:
        thread.join()
    assert sorted(built) == [False, False, False, True]
    # Whether the index holds the vectors of just this space.
    assert library.shop.sql("SELECT reltuples FROM pg_class WHERE relname LIKE 'hnsw%'") == [(1,)]
    found = library.retrieval().search(space, [1, 0, 0], MOVIES, limit=1, approximate=INDEX)
    assert names(found) == ["m1"] and not found.exact


@pytest.mark.parametrize("approximate", [None, INDEX])
def test_a_change_during_a_search_does_not_count(library, approximate):
    from app.db.connection import make_engine
    films = [library.record("m1"), library.record("m2")]
    library.publish(*films)
    library.embed(*((film, [1, 0, 0]) for film in films))
    library.index()
    engine, changes = make_engine(library.shop.url), []

    def interfere(*args):
        if "<=>" in args[2] and not changes:
            changes.append(withdraw(library.engine, items=[films[0]["item_key"]], basis="test").revision)

    event.listen(engine, "before_cursor_execute", interfere)
    retrieval = library.retrieval(engine)
    first, second = (retrieval.search(library.space, [1, 0, 0], MOVIES, limit=n, approximate=approximate) for n in (2, 1))
    assert (names(first), first.revision, changes) == (["m1", "m2"], 1, [2])
    assert (names(second), second.revision) == (["m2"], 2)
    engine.dispose()


@pytest.mark.parametrize("approximate", [None, INDEX])
def test_reading_while_vectors_and_approvals_change(library, approximate):
    """Each text has a vector of its own, so a wrong pairing shows in the similarity."""
    def edition(number):
        return [library.record(f"m{n}", title=f"第{number % 2}版") for n in range(20)]

    vectors = [[1, 0, 0], [0, 1, 0]]
    library.publish(*edition(0))
    library.embed(*((film, vectors[0]) for film in edition(0)))
    library.index()
    retrieval, done, problems, seen, withdrawn = library.retrieval(max_kept=5), threading.Event(), [], [], {}

    def read():
        try:
            while not done.is_set():
                found = retrieval.search(library.space, [1, 0, 0], MOVIES, limit=50, approximate=approximate)
                for match in found.items:
                    if round(match.similarity, 3) != (match.item.title == "第0版"):
                        problems.append((found.revision, match.item.title, match.similarity))
                if "m0" in names(found) and found.revision in withdrawn:
                    problems.append(("withdrawn", found.revision))
                seen.append(len(found.items))
        except Exception as exc:
            problems.append(repr(exc))

    threads = [threading.Thread(target=read) for _ in range(6)]
    for thread in threads:
        thread.start()
    for number in range(1, 9):
        library.publish(*edition(number))
        library.embed(*((film, vectors[number % 2]) for film in edition(number)))
        withdrawn[withdraw(library.engine, items=["movie:synthetic:m0"], basis="test").revision] = True
    done.set()
    for thread in threads:
        thread.join()
    assert problems == [] and len(seen) > 30
    assert len(names(retrieval.search(library.space, [1, 0, 0], MOVIES, limit=50, approximate=approximate))) == 19


@pytest.mark.parametrize("limit", ["lock_timeout", "statement_timeout"])
def test_a_database_that_does_not_answer_in_time_is_an_outage(library, monkeypatch, limit):
    from app.db import connection
    library.publish(library.record("m1"))
    library.embed((library.record("m1"), [1, 0, 0]))
    monkeypatch.setitem(connection._LIMITS, limit, "200ms")
    impatient = connection.make_engine(library.shop.url)
    retrieval = library.retrieval(impatient)
    with library.engine.begin() as db:
        db.exec_driver_sql("LOCK TABLE media_embeddings IN ACCESS EXCLUSIVE MODE")
        with pytest.raises(StorageUnavailable):
            retrieval.search(library.space, [1, 0, 0], MOVIES, limit=1)
    assert names(retrieval.search(library.space, [1, 0, 0], MOVIES, limit=1)) == ["m1"]
    impatient.dispose()


def test_an_unreachable_database_is_an_outage(library):
    from app.db.connection import make_engine
    nowhere = make_engine("postgresql://nobody@127.0.0.1:1/none")
    with pytest.raises(StorageUnavailable):
        library.retrieval(nowhere).search(library.space, [1, 0, 0], MOVIES, limit=1)


def test_the_settings_of_a_search_do_not_outlive_it(crowd, library):
    space, _ = crowd
    library.index(space)
    from app.db.connection import make_engine
    engine = make_engine(library.shop.url)
    read = text("SELECT current_setting('enable_sort'), current_setting('plan_cache_mode')")
    with engine.connect() as db:
        before = db.execute(read).one()
    library.retrieval(engine).search(space, queries(space, 1)[0], MOVIES, limit=5, approximate=INDEX)
    with engine.connect() as db:  # The same connection, from the pool.
        assert db.execute(read).one() == before
    engine.dispose()


def test_the_cache_and_the_garbage_collector_are_left_alone(crowd, library, monkeypatch):
    space, expected = crowd
    policy, calls = (gc.isenabled(), gc.get_threshold(), gc.get_freeze_count()), []
    for name in ("freeze", "unfreeze", "collect", "enable", "disable", "set_threshold"):
        monkeypatch.setattr(gc, name, lambda *_, name=name: calls.append(name))
    catalog = library.shop.catalog(max_kept=20)
    retrieval = SemanticRetrieval(library.engine, catalog)
    for query in queries(space, 5):
        found = retrieval.search(space, query, MOVIES, limit=100)
        assert [m.item.item_key for m in found.items] == expected(query, MOVIES, limit=100)
        assert len(catalog._kept) <= 20
    assert calls == [] and (gc.isenabled(), gc.get_threshold(), gc.get_freeze_count()) == policy


def test_recommendations_do_not_change(library, browser):
    """Storing and indexing vectors has no effect on what the endpoints answer."""
    films = [library.record(f"m{n}", quality_prior=n / 10) for n in range(10)]
    library.publish(*films, fields=())

    def recommend():
        api = browser(library.shop.boot())
        return api.recommend(MOVIES, limit=5).json()["items"]

    before = recommend()
    approve(library.engine, source="synthetic", basis="text cleared", semantic_fields=["title", "tags"])
    library.embed(*((film, [1, n, 0]) for n, film in enumerate(films)))
    library.index()
    assert recommend() == before and [i["item_key"][-2:] for i in before] == ["m9", "m8", "m7", "m6", "m5"]


def test_the_server_loads_neither_the_retrieval_nor_a_model_library():
    code = ("import sys, app.main; app.main.create_app(); "
            "print({'torch', 'transformers', 'numpy', 'app.catalog.semantic'} & {*sys.modules})")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "set()"


def test_the_benchmark_still_works(server):
    """Its numbers mean nothing at this size. It is run by hand, see docs/agent/semantic-retrieval.md."""
    from app.retrieval_benchmark import run
    result = run(size=60, dimension=8, query_count=3, rounds=1)
    assert (result["first_import"]["inserted"], result["repeated_import"]["unchanged"]) == (60, 60)
    everything = result["scenarios"]["no filter"]
    assert everything["candidates"] == 30 and everything["exact"]["returned"] == {"least": 30, "most": 30}
    assert everything["index"]["top 10"]["default settings"]["recall"] == 1
