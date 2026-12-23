"""Aggregate-only publication. A selection seal can already exist in the run folder."""

import json
from time import time

from mlflow.entities import Metric


def publish(client, report, folder):
    rid = report["run_id"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "benchmark_report.json"
    data = json.dumps(report, indent=2, allow_nan=False)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(data)
    now = int(time()*1000)
    metrics = [Metric(row["model"] + "." + k, float(v), now, row["feedback_budget"])
               for row in report["results"] for k, v in row.items()
               if k != "feedback_budget" and type(v) in (float, int)]
    for key in ("peak_rss_mib", "runtime_seconds", "preprocessing_seconds"):
        if report.get(key) is not None:
            metrics.append(Metric(key, report[key], now, 0))
    for i in range(0, len(metrics), 500):
        client.log_batch(rid, metrics=metrics[i:i+500])
    client.log_artifact(rid, str(path))
    print(path, flush=True)
