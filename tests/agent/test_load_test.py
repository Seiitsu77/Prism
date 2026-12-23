"""The arithmetic behind docs/agent/serving-readiness.md, without a server."""
import httpx
import pytest

from app.load_test import TARGET_P95_MS, Sample, Visitor, outcome, percentiles, server_side


def test_a_percentile_needs_a_value_beyond_it():
    assert percentiles(range(100)) == {"p50": 50, "p95": 95, "p99": 99}
    assert percentiles(range(99)) == {"p50": 49, "p95": 94, "p99": None}
    assert percentiles(range(19)) == {"p50": 9, "p95": None, "p99": None}
    assert percentiles([7.0]) == percentiles([]) == {"p50": None, "p95": None, "p99": None}


def test_failures_count_as_errors_and_not_as_fast_answers():
    slow, refused = Sample(0.2), Sample(0.001, "503 SERVICE_UNAVAILABLE")
    found = outcome([slow] * 30 + [refused] * 9 + [Sample(60, "ReadTimeout")], elapsed=10)
    assert (found["p50_ms"], found["p95_ms"], found["max_ms"]) == (200, 200, 200)
    assert (found["requests"], found["requests_per_second"], found["error_rate"]) == (40, 3.0, 0.25)
    assert found["errors"] == {"503 SERVICE_UNAVAILABLE": 9, "ReadTimeout": 1}


@pytest.mark.parametrize("samples, verdict", [
    ([Sample(TARGET_P95_MS / 1000)] * 20, True),
    ([Sample(TARGET_P95_MS / 1000 + 0.001)] * 20, False),
    ([Sample(0.01)] * 1000 + [Sample(0.01, "500 INTERNAL_ERROR")], False),  # Fast, but not for everybody.
    ([Sample(0.01)] * 19, None),  # Too few to tell.
    ([], None),
])
def test_the_target_is_met_without_errors_or_not_at_all(samples, verdict):
    assert outcome(samples, elapsed=1)["within_target"] is verdict


def test_the_log_tells_how_often_and_why_lists_were_not_personal():
    lines = [{"rank_ms": 1.0, "total_ms": 5.0, "strategy": "labels", "fallback": None}] * 30 + [
        {"rank_ms": 1.0, "total_ms": 5.0, "strategy": "prior", "fallback": "no_likes"}] * 9 + [
        {"rank_ms": 1.0, "total_ms": 5.0, "strategy": "labels", "fallback": "no_vectors"}]
    found = server_side(lines)
    assert (found["fallback_rate"], found["fallbacks"]) == (0.25, {"no_likes": 9, "no_vectors": 1})
    assert found["rank_ms"] == {"p50": 1.0, "p95": 1.0} and "semantic_ms" not in found


def test_there_is_no_fallback_rate_without_personalisation():
    found = server_side([{"rank_ms": 1.0, "total_ms": 5.0}])
    assert (found["fallback_rate"], found["fallbacks"]) == (None, {})


def test_a_visitor_repeats_a_failed_request_and_goes_on():
    """An answer that got lost must not count as somebody asking for a stale version."""
    bodies, answers = [], [
        httpx.Response(503, json={"error": {"code": "SERVICE_UNAVAILABLE", "message": "…"}}),
        httpx.Response(502, text="<html>"),
        httpx.Response(200, json={"state_version": 8}), httpx.Response(200, json={"state_version": 9})]

    def answer(request):
        bodies.append(request.read())
        if len(bodies) == 1:
            raise httpx.ReadTimeout("no answer")
        return answers.pop(0)

    with httpx.Client(transport=httpx.MockTransport(answer), base_url="http://test") as http:
        visitor = Visitor(http, version=7)
        problems = [visitor.recommend().problem for _ in range(5)]
    assert problems == ["ReadTimeout", "503 SERVICE_UNAVAILABLE", "502 UNKNOWN", None, None]
    assert bodies[0] == bodies[1] == bodies[2] == bodies[3] != bodies[4]
