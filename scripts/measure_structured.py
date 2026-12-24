"""Local synthetic 5,000-film load check. Only uses a newly created temporary database."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from itertools import repeat

import httpx
from sqlalchemy import text

from app.catalog.importer import import_records
from app.catalog.permissions import decide
from app.db import make_engine
from app.db.testing import temporary_database
from app.load_test import Server, under_load
from app.synthetic import films

SETTINGS = {"PRISM_PERSONALIZATION": "structured", "PRISM_INTENT_MODE": "rules"}


def competing_writes(url, db, rounds=30):
    """Two connections share a cookie and contend for one version. Only one like can win."""
    with Server(url, SETTINGS, workers=2) as server, httpx.Client(
            base_url=server.url + "/api/v2/", timeout=10, trust_env=False) as client, ThreadPoolExecutor(2) as pool:
        first = client.post("recommend", json={"request_id": "start", "state_version": 0,
                            "filters": {"domain": "movie", "themes": []}, "limit": 10})
        first.raise_for_status()
        state = first.json()

        def send(body):
            return client.post("feedback?include=feedback", json=body)

        for i in range(rounds):
            likes = [{"event_id": f"like-{i}-{j}", "action": "like", "item_key": item["item_key"],
                      "state_version": state["state_version"], "snapshot_id": state["snapshot_id"]}
                     for j, item in enumerate(state["items"][:2])]
            results = list(pool.map(send, likes))
            assert sorted(r.status_code for r in results) == [200, 409]
            winner = next(r.json() for r in results if r.status_code == 200)
            undo = {"event_id": f"undo-{i}", "action": "undo", "target_event_id": winner["event_id"],
                    "state_version": winner["state_version"]}
            one, two = pool.map(send, repeat(undo, 2))
            assert one.status_code == two.status_code == 200 and one.json() == two.json()
            state = one.json()
            assert state["state_version"] == 3 + i * 2 and not state["feedback"]["active_events"]
        with db.connect() as conn:
            result = conn.execute(text("SELECT action, count(*) FROM interaction_events GROUP BY action"))
            assert dict(result.all()) == {"like": rounds, "undo": rounds}
    return {"rounds": rounds, "workers": 2, "likes": rounds, "undos": rounds}


def main():
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url:
        db = make_engine(url)
        try:
            decide(db, "synthetic", ("store", "display"), allowed=True, basis="synthetic only", decided_by="test")
            report = import_records(db, films(5000), strict=True, approve="synthetic load check")
            assert report.inserted == 5000 and not report.rejected
            assert report.approval and report.approval.added == 5000 and not report.approval.refused
            local = url.render_as_string(hide_password=False)
            print(json.dumps(competing_writes(local, db)), flush=True)
            for visitors, pause, workers in [(1, 0, 1), (30, 2, 1), (30, 2, 4)]:
                result = under_load(local, SETTINGS, visitors=visitors, pause=pause, seconds=15,
                                    warm_up=2, likes=(3,), workers=workers)
                print(json.dumps(result), flush=True)
        finally:
            db.dispose()


if __name__ == "__main__":
    main()
