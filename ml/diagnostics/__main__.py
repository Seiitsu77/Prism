"""Phase 2.3B. Local validation, no network, no application export."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter, time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

from ml.benchmark.__main__ import environment, peak_mib, read, revision
from ml.benchmark.download import DEFAULT_DIR, private_path
from ml.benchmark.split import BUDGETS, SEED

import torch
import transformers
from mlflow import MlflowClient
from mlflow.entities import Metric
from threadpoolctl import threadpool_limits

from ml.research.selection import validation_only
from .experiment import evaluate, initialize

PROTOCOL = "phase_2_3b_v1"
EXPERIMENT = "prism-validation-2.3b"
OUTPUT = Path("ml/raw/phase23b")


def track(client, report, folder):
    rid = report["run_id"]
    folder.mkdir(parents=True)
    path = folder / "benchmark_report.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    now = int(time() * 1000)
    metrics = [Metric(r["model"] + "." + key, float(v), now, r["feedback_budget"])
               for r in report["results"] for key, v in r.items()
               if key != "feedback_budget" and type(v) in (float, int)]
    for key in ("peak_rss_mib", "runtime_seconds", "preprocessing_seconds"):
        metrics.append(Metric(key, report[key], now, 0))
    for i in range(0, len(metrics), 500):
        client.log_batch(rid, metrics=metrics[i:i+500])
    client.log_artifact(rid, str(path))
    print(path, flush=True)


def run(mode, root=OUTPUT):
    root = private_path(root)
    previous = Path("ml/raw/phase23").resolve()
    if root.is_relative_to(previous) or previous.is_relative_to(root):
        raise ValueError("output must be independent of Phase 2.3A")
    root.mkdir(exist_ok=True, parents=True)
    client = MlflowClient(tracking_uri="sqlite:///" + (root / "tracking.db").as_posix())
    exp = client.get_experiment_by_name(EXPERIMENT)
    eid = exp.experiment_id if exp else client.create_experiment(
        EXPERIMENT, artifact_location=(root / "artifacts").as_uri())
    sha, dirty = revision()
    rid = client.create_run(eid, run_name=f"{mode}-{sha[:8]}").info.run_id
    print(rid, flush=True)
    try:
        torch.set_num_threads(1)
        torch.use_deterministic_algorithms(True)
        device = "cuda" if torch.cuda.is_available() else "cpu"
        env = environment()
        env.update(device=device, torch=str(torch.__version__), transformers=transformers.__version__,
                   cuda=torch.version.cuda, gpu=torch.cuda.get_device_name() if device == "cuda" else None)
        params = dict(protocol_id=PROTOCOL, git_sha=sha, dirty=dirty, data_mode=mode,
                      seed=SEED, budgets=str(BUDGETS), evaluation_split="validation",
                      evaluation_mode="full_catalog", bootstrap_draws=2000, primary_budget=5)
        for key, value in params.items():
            client.log_param(rid, key, value)
        start = perf_counter()
        data = read(mode, DEFAULT_DIR)
        stats = data.stats
        split = validation_only(data, mode == "development")
        del data
        print(split.stats, flush=True)
        if mode == "full" and (split.train.shape, split.train.nnz, len(split.validation),
                               sum(bool(c.targets) for c in split.validation)) != (
                                   (143598, 57979), 10928836, 1880, 1869):
            raise ValueError("population drift")
        cache = initialize(root, mode)
        prep = perf_counter() - start
        with threadpool_limits(limits=1, user_api="blas"):
            results = evaluate(split, device, cache)
        report = dict(schema_version="1.0", dataset="MovieLens 32M", run_id=rid,
                      experiment=EXPERIMENT, params=params, data_mode=mode,
                      protocol_id=PROTOCOL, evaluation_split="validation",
                      reference_model="als_tuned", evaluation_mode="full_catalog",
                      environment=env, dataset_stats=stats, split=split.stats,
                      preprocessing_seconds=prep, runtime_seconds=perf_counter() - start,
                      peak_rss_mib=peak_mib(), **results)
        track(client, report, root / mode / rid)
    except BaseException:
        client.set_terminated(rid, status="FAILED")
        raise
    client.set_terminated(rid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("synthetic", "development", "full"), required=True)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    run(args.mode, args.output)
