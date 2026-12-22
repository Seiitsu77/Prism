"""Run the isolated Phase 2.3A validation protocol on local files only."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter, time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

# Reuse the frozen loader, metadata and single-thread BLAS settings, never its test runner.
from ml.benchmark.__main__ import environment, peak_mib, read, revision
from ml.benchmark.download import DEFAULT_DIR, private_path
from ml.benchmark.split import BUDGETS, SEED

import torch
import transformers
from mlflow import MlflowClient
from mlflow.entities import Metric
from threadpoolctl import threadpool_limits

from .comparison import compare
from .selection import validation_only

PROTOCOL = "phase_2_3a_v1"
EXPERIMENT = "prism-validation-2.3a"


def track(client, run_id, report, directory):
    directory.mkdir(parents=True)
    path = directory / "benchmark_report.json"
    path.write_text(json.dumps(report, allow_nan=False, indent=2), encoding="utf-8")
    now = int(time() * 1000)
    metrics = [
        Metric(row["model"] + "." + key, float(value), now, row["feedback_budget"])
        for row in report["results"] for key, value in row.items()
        if key != "feedback_budget" and type(value) in (float, int)
    ]
    for key in ("peak_rss_mib", "runtime_seconds", "preprocessing_seconds", "als_search_seconds"):
        metrics.append(Metric(key, report[key], now, 0))
    for i, trial in enumerate(report["als_tuned_validation"]):
        metrics.append(Metric("search.ndcg_at_10", trial["ndcg_at_10"], now, i))
    for i, score in enumerate(report["recvae"]["validation_ndcg"], 1):
        metrics.append(Metric("recvae_cycle.ndcg_at_10", score, now, i))
    client.log_batch(run_id, metrics=metrics)
    client.log_artifact(run_id, str(path))
    print(path, flush=True)


def run(mode, folder, output):
    root = private_path(output)
    root.mkdir(exist_ok=True, parents=True)
    client = MlflowClient(tracking_uri="sqlite:///" + (root / "tracking.db").as_posix())
    exp = client.get_experiment_by_name(EXPERIMENT)
    eid = exp.experiment_id if exp else client.create_experiment(
        EXPERIMENT, artifact_location=(root / "artifacts").as_uri())
    sha, dirty = revision()
    run_id = client.create_run(eid, run_name=f"{mode}-{sha[:8]}").info.run_id
    print(run_id, flush=True)
    try:
        torch.set_num_threads(1)
        torch.use_deterministic_algorithms(True)
        device = "cuda" if torch.cuda.is_available() else "cpu"
        env = environment()
        env.update(device=device, torch=str(torch.__version__), transformers=transformers.__version__,
                   cuda=torch.version.cuda, gpu=torch.cuda.get_device_name() if device == "cuda" else None)
        params = dict(protocol_id=PROTOCOL, git_sha=sha, dirty=dirty, data_mode=mode,
                      seed=SEED, budgets=str(BUDGETS), evaluation_split="validation",
                      evaluation_mode="full_catalog", bootstrap_draws=2000)
        for key, value in params.items():
            client.log_param(run_id, key, value)
        start = perf_counter()
        data = read(mode, folder)
        stats = data.stats
        split = validation_only(data, mode == "development")
        del data
        prep = perf_counter() - start
        print(split.stats, flush=True)
        with threadpool_limits(limits=1, user_api="blas"):
            results = compare(split, device, root / mode / "vectors.sqlite", mode == "synthetic")
        report = dict(schema_version="1.0", dataset="MovieLens 32M", run_id=run_id,
                      experiment=EXPERIMENT, params=params, data_mode=mode,
                      protocol_id=PROTOCOL, evaluation_split="validation",
                      reference_model="als_tuned", evaluation_mode="full_catalog",
                      environment=env, dataset_stats=stats, split=split.stats,
                      preprocessing_seconds=prep, runtime_seconds=perf_counter() - start,
                      peak_rss_mib=peak_mib(), **results)
        track(client, run_id, report, root / mode / run_id)
    except BaseException:
        client.set_terminated(run_id, status="FAILED")
        raise
    client.set_terminated(run_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("synthetic", "development", "full"), required=True)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--output", type=Path, default=Path("ml/raw/phase23"))
    args = parser.parse_args()
    run(args.mode, args.data_dir, args.output)
