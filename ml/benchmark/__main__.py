"""Validate MovieLens or run the local Phase 2.2 benchmark."""

import argparse
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                 "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[variable] = "1"
os.environ["MLFLOW_ENABLE_ASYNC_LOGGING"] = "false"
os.environ["MLFLOW_ENABLE_SYSTEM_METRICS_LOGGING"] = "false"
os.environ["MLFLOW_ENABLE_TELEMETRY"] = "false"
os.environ["DO_NOT_TRACK"] = "1"

import psutil
from threadpoolctl import threadpool_limits

from .data import load, synthetic
from .download import DEFAULT_DIR, private_path
from .evaluation import evaluate
from .models import CONFIDENCE, FACTORS, ITERATIONS, MODELS, REGULARIZATION
from .split import BUDGETS, CUTOFF, END, SEED, WINDOW, partition

EXPERIMENT = "prism-movielens-2.2"
VERSION = "2.2.0"


def peak_mib():
    if sys.platform == "win32":
        return psutil.Process().memory_info().peak_wset / 2**20
    import resource
    units = 2**20 if sys.platform == "darwin" else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / units


def environment():
    return {
        "platform": platform.platform(), "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(), "threads": 1, "python": platform.python_version(),
        "ram_mib": psutil.virtual_memory().total / 2**20,
        "packages": {p: importlib.metadata.version(p) for p in (
            "implicit", "scipy", "numpy", "scikit-learn", "mlflow", "psutil", "pandas",
            "threadpoolctl",
        )},
    }


def revision():
    cwd = Path(__file__).resolve().parents[2]
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=cwd, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain", "--", "ml", "backend"],
                                    cwd=cwd, text=True)
    return head, bool(dirty)


def read(mode, folder):
    if mode != "synthetic":
        return load(folder, official=True)
    with tempfile.TemporaryDirectory() as tmp:
        synthetic(Path(tmp))
        return load(Path(tmp), official=False)


def run(mode, folder, output):
    from mlflow import MlflowClient

    root = private_path(output)
    root.mkdir(parents=True, exist_ok=True)
    uri = "sqlite:///" + (root / "tracking.db").as_posix()
    client = MlflowClient(tracking_uri=uri)
    experiment = client.get_experiment_by_name(EXPERIMENT)
    experiment_id = experiment.experiment_id if experiment else client.create_experiment(
        EXPERIMENT, artifact_location=(root / "artifacts").as_uri()
    )
    sha, dirty = revision()
    run_id = client.create_run(experiment_id, run_name=f"{mode}-{sha[:8]}").info.run_id
    try:
        start = perf_counter()
        data = read(mode, folder)
        stats = data.stats
        split = partition(data, development=mode == "development")
        del data
        preprocessing = perf_counter() - start
        params = {
            "git_sha": sha, "dirty": dirty, "model_version": VERSION,
            "models": ",".join(MODELS), "data_mode": mode, "dataset_version": stats["version"],
            "seed": SEED, "cutoff": CUTOFF, "end": END, "window_seconds": WINDOW,
            "positive_threshold": 4, "budgets": str(BUDGETS), "split": "sha256-80/10/10",
            "als_factors_grid": str(FACTORS), "als_confidence": CONFIDENCE,
            "als_regularization": REGULARIZATION, "als_iterations": ITERATIONS,
            "evaluation_mode": "full_catalog", "bootstrap_draws": 2000,
            **{name + "_sha256": hashes["sha256"] for name, hashes in stats["checksums"].items()},
        }
        for key, value in params.items():
            client.log_param(run_id, key, value)
        with threadpool_limits(limits=1):
            results, factors, validation = evaluate(split)
        client.log_param(run_id, "als_factors", factors)
        times = {"preprocessing_seconds": preprocessing, "runtime_seconds": perf_counter() - start,
                 "peak_rss_mib": peak_mib()}
        report = {
            "schema_version": "1.0", "dataset": "MovieLens 32M", "data_mode": mode,
            "run_id": run_id, "evaluation_mode": "full_catalog", "results": results,
            "experiment": EXPERIMENT, "params": params, "environment": environment(),
            "dataset_stats": stats, "split": split.stats, "als_validation": validation,
            "als_factors": factors, **times,
        }
        # Log only aggregate statistics. Never pass interaction frames to MLflow.
        from mlflow.entities import Metric
        import time
        now = int(time.time() * 1000)
        metrics = [Metric(key, value, now, 0) for key, value in times.items()]
        for row in results:
            for key, value in row.items():
                if key not in ("model", "feedback_budget") and value is not None:
                    metrics.append(Metric(row["model"] + "." + key, float(value), now,
                                          row["feedback_budget"]))
        client.log_batch(run_id, metrics=metrics)
        directory = root / mode / run_id
        directory.mkdir(parents=True)
        path = directory / "benchmark_report.json"
        path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        client.log_artifact(run_id, str(path))
        client.set_terminated(run_id)
        print(json.dumps({"report": str(path), **times}, indent=2))
    except BaseException:
        client.set_terminated(run_id, status="FAILED")
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["validate", "run"])
    parser.add_argument("--mode", choices=["synthetic", "development", "full"], required=True)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--output", type=Path, default=Path("ml/raw/benchmark"))
    args = parser.parse_args()
    if args.action == "validate":
        print(json.dumps(read(args.mode, args.data_dir).stats, indent=2))
    else:
        run(args.mode, args.data_dir, args.output)


if __name__ == "__main__":
    main()
