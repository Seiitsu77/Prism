import json
from pathlib import Path

FLOW = json.loads((Path(__file__).parents[2] / "contracts/flow.json").read_text(encoding="utf-8"))
ROOT = "/api/v2/"


def run(http, request_for=lambda step: step.get("request")):
    for step in FLOW:
        request = request_for(step)
        response = http.post(ROOT + step["path"], json=request) if request else http.get(ROOT + step["path"])
        yield step, response


def test_flow_matches_the_shared_contract_exactly(make_app, sequential_ids, helpers):
    http = helpers.Api(make_app(new_id=sequential_ids)).http
    for step, response in run(http):
        assert response.status_code == 200, response.text
        assert response.json() == helpers.contract(step["response"]), step["path"]


def test_flow_does_not_depend_on_example_ids(api, helpers):
    """Same flow with production ids: only the correlation ids may differ."""
    actual = {}

    def translate(step):
        return {k: actual.get(v, v) if isinstance(v, str) else v
                for k, v in step["request"].items()} if "request" in step else None

    for step, response in run(api.http, translate):
        body, expected = response.json(), dict(helpers.contract(step["response"]))
        for field in ("snapshot_id", "event_id"):
            if field in expected:
                actual[expected[field]] = body[field]
                expected[field] = body[field]
        assert body == expected
    assert actual["s1"] != "s1" and actual["e1"] != "e1" and actual["e2"] == "e2"


def test_new_session_starts_empty(api):
    response = api.session()
    assert response.json() == {
        "state_version": 0, "snapshot_id": None, "filters": {"domain": "anime", "themes": []}, "items": [],
    }


def test_openapi_lists_the_four_contract_routes_and_the_proposed_ones(api):
    paths = api.http.get("/openapi.json").json()["paths"]
    assert {(p, m) for p, ops in paths.items() for m in ops} == {
        ("/api/v2/chat", "post"), ("/api/v2/recommend", "post"),
        ("/api/v2/feedback", "post"), ("/api/v2/session", "get"),
        # Not in contracts/ yet, see docs/agent/bilingual-titles.md and docs/agent/phase4-api-proposal.md.
        ("/api/v2/presentations/lookup", "post"), ("/api/v2/search", "post"), ("/api/v2/explanations", "post"),
    }
