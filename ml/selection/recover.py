"""Recover a sealed aggregate from a failed publication. No dataset or scorer imports."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from time import time

from mlflow import MlflowClient
from mlflow.entities import Metric

from .report import publish


def restore_rows(sealed, metrics):
    # A numeric field must be present even for zero. Never copy validation values.
    names = tuple(dict.fromkeys(("popularity", "als_tuned", sealed["selection"]["selected"])))
    schemas = {r["model"]: r for r in sealed["results"] if r["feedback_budget"] == 5}
    rows, remaining = [], dict(metrics)
    for name in names:
        row = {}
        for key, value in schemas[name].items():
            if key == "feedback_budget" or type(value) not in (float, int):
                row[key] = value  # static family/flags, budget, and null fields
                continue
            metric = remaining.pop("confirmation." + name + "." + key)
            if type(value) is int and not float(metric).is_integer():
                raise ValueError("invalid count")
            row[key] = type(value)(metric)
        rows.append(row)
    if remaining or len({(r["n_users"], r["n_labeled"]) for r in rows}) != 1:
        raise ValueError("unexpected metric set")
    return rows


def recover(source, root=Path("ml/raw/phase23d")):
    if not re.fullmatch("[a-f0-9]{32}", source):
        raise ValueError("invalid source run")
    root = root.resolve()
    client = MlflowClient(tracking_uri="sqlite:///" + (root / "tracking.db").as_posix())
    run = client.get_run(source)
    path = root / "full" / source / "selection.json"
    raw = path.read_bytes()
    sealed = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    if (run.info.status != "FAILED" or sealed["run_id"] != source
            or sealed["params"]["protocol_id"] != "phase_2_3d_v1"
            or run.data.params["selection_sha256"] != digest
            or (root / "artifacts" / source / "artifacts" / path.name).read_bytes() != raw
            or len(sealed["results"]) != 30):
        raise ValueError("source failed integrity checks")
    rows = restore_rows(sealed, run.data.metrics)
    # Use a separate reporting record. The original FAILED status, seal and
    # confirmation observations remain unmodified.
    rid = client.create_run(run.info.experiment_id, run_name="aggregate-recovery-" + source[:8],
                            tags={"source_run_id": source, "report_only": "true"}).info.run_id
    print("report-only", rid, flush=True)
    try:
        folder = root / "full" / rid
        folder.mkdir(parents=True)
        copy = folder / "selection.json"
        with copy.open("xb") as stream:
            stream.write(raw)
        client.log_artifact(rid, str(copy))
        for key, value in run.data.params.items():
            client.log_param(rid, key, value)
        client.log_batch(rid, metrics=[Metric(k, v, int(time()*1000), 5)
                                       for k, v in run.data.metrics.items()])
        counts = {k: rows[0][k] for k in ("n_users", "n_labeled", "without_labels")}
        report = dict(sealed, run_id=rid, source_run_id=source, report_only=True,
                      selection_sha256=digest, schema_version="1.0", dataset="MovieLens 32M",
                      experiment=client.get_experiment(run.info.experiment_id).name,
                      data_mode="full", protocol_id=sealed["params"]["protocol_id"],
                      evaluation_split="validation", reference_model="als_tuned",
                      evaluation_mode="full_catalog", peak_rss_mib=None, peak_vram_mb=None,
                      runtime_seconds=None, preprocessing_seconds=None,
                      source_elapsed_seconds=(run.info.end_time-run.info.start_time)/1000,
                      environment=None, dataset_stats=None, split=None,
                      confirmation=dict(status="completed", counts=counts,
                                        models=[r["model"] for r in rows], results=rows))
        publish(client, report, folder)
    except BaseException:
        client.set_terminated(rid, status="FAILED")
        raise
    client.set_terminated(rid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    recover(parser.parse_args().source)
