"""The measuring programs still work against a real server. What they measure here means nothing."""
import pytest

from app.db.embeddings import EmbeddingSpace

SPACE = EmbeddingSpace("synthetic", "1", 8)
KINDS = {
    "default": {}, "labels": {"PRISM_PERSONALIZATION": "labels"},
    "semantic": {"PRISM_PERSONALIZATION": "semantic", "PRISM_EMBEDDING_MODEL": SPACE.model,
                 "PRISM_EMBEDDING_VERSION": SPACE.version, "PRISM_EMBEDDING_DIMENSION": str(SPACE.dimension)}}


@pytest.fixture(scope="module")
def prepared(server):
    from app.db import make_engine
    from app.db.testing import temporary_database
    from app.personalization_benchmark import prepare
    with temporary_database(server) as url:
        engine = make_engine(url)
        prepare(engine, 200, SPACE)
        engine.dispose()
        yield url.render_as_string(hide_password=False)


@pytest.mark.parametrize("kind", KINDS)
def test_visitors_are_measured_on_both_sides(prepared, kind, monkeypatch):
    from app.load_test import under_load
    monkeypatch.setenv("PRISM_PERSONALIZATION", "labels")  # Somebody else's settings are not what is measured.
    found = under_load(prepared, KINDS[kind], visitors=3, seconds=1, warm_up=0.2)
    assert (found["error_rate"], found["errors"], found["within_target"]) == (0, {}, True)
    assert found["requests"] > 20 and found["p50_ms"] <= found["p95_ms"] <= found["max_ms"]
    seen = found["server"]
    # The same requests on both sides, give or take those that were on their way when counting began.
    assert abs(seen["requests"] - found["requests"]) <= 3
    assert 0 < seen["total_ms"]["p50"] < found["p50_ms"]
    assert all(seen[wait]["p50"] <= seen["total_ms"]["p50"] for wait in ("pool_ms", "db_ms", "commit_ms"))
    assert ("profile_ms" in seen, "semantic_ms" in seen) == (kind != "default", kind == "semantic")
    if kind == "default":
        assert seen["fallback_rate"] is None
    else:  # One of the three likes nothing.
        assert seen["fallbacks"].keys() == {"no_likes"} and 0.2 < seen["fallback_rate"] < 0.6


def test_a_cold_process_serves_somebody_who_was_here_before(prepared):
    from app.load_test import cold_start
    found = cold_start(prepared, KINDS["labels"], restarts=1)
    assert found["ready_ms"] > found["first_ms"] > found["warm_ms"] > 0
    # Nobody else asked before them, and the new process knew what they like.
    assert (found["server"]["requests"], found["server"]["fallbacks"]) == (12, {})


def test_several_workers_answer_and_none_of_them_stays_behind(prepared):
    """`__exit__` cannot delete the log while a process still writes to it, so it would complain."""
    from app.load_test import under_load
    found = under_load(prepared, KINDS["labels"], visitors=3, seconds=1, warm_up=0.2, workers=2)
    assert (found["workers"], found["errors"]) == (2, {}) and found["requests"] > 20


def test_nothing_is_measured_while_a_worker_is_still_starting(prepared, monkeypatch):
    from app.load_test import Server
    early, really = iter([1, 2]), Server._started  # Of three, whatever the log says, the first two times.
    monkeypatch.setattr(Server, "_started", lambda self: next(early, None) or really(self))
    with Server(prepared, KINDS["labels"], workers=3) as server:
        assert next(early, None) is None and really(server) == 3


def test_a_server_that_does_not_start_is_reported(prepared):
    from app.load_test import Server
    with pytest.raises(RuntimeError, match="did not start"):
        with Server(prepared, {"PRISM_PERSONALIZATION": "nonsense"}):
            pass


def test_personalisation_asks_the_database_a_fixed_number_of_questions(prepared):
    """Labels cost nothing extra. Vectors cost two statements, and one for each liked item up to five."""
    from app.personalization_benchmark import queries_per_request
    usual, labels, semantic = (queries_per_request(prepared, KINDS[kind]) for kind in KINDS)
    assert len(set(usual.values())) == 1 and labels == usual
    extra = {likes: count - usual[likes] for likes, count in semantic.items()}
    assert extra == {"0 likes": 0, "1 likes": 3, "5 likes": 7}
