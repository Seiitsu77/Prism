"""Local, validation-first selection. Confirmation opens only after selection is sealed."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter, time

import ml.diagnostics.__main__  # set offline and deterministic flags first
from ml.benchmark.__main__ import environment, peak_mib, read, revision
from ml.benchmark.download import DEFAULT_DIR, private_path
from ml.benchmark.split import BUDGETS, SEED
from ml.diagnostics.experiment import seed_cache
from ml.multistage.history import historical, synthetic_history
from ml.research.comparison import resources
from ml.research.embedding import BGE
from ml.research.selection import validation_only

import lightgbm
import mlflow
import psutil
import torch
import transformers
from mlflow.entities import Metric
from threadpoolctl import threadpool_limits

from .controls import PAIR_SEED, SEEDS, confirmation
from .decision import decide
from .knn import K
from .metrics import evaluate
from .scoring import ALS, MODELS, POP
from .training import assemble, train
from .report import publish

PROTOCOL = "phase_2_3d_v1"
EXPERIMENT = "prism-selection-2.3d"
ROOT = Path("ml/raw/phase23d")


def seal(client, folder, report):
    # Write once before constructing confirmation requests. Only aggregate fields.
    summary = {k: report[k] for k in ("run_id", "params", "selection", "results")}
    data = json.dumps(summary, sort_keys=True, allow_nan=False).encode()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "selection.json"
    with path.open("xb") as stream:
        stream.write(data)
    digest = hashlib.sha256(data).hexdigest()
    client.log_param(report["run_id"], "selection_sha256", digest)
    client.log_artifact(report["run_id"], str(path))
    report["selection_sha256"] = digest
    print("sealed", report["selection"]["selected"], digest, flush=True)


def confirm(data, split, users, selected, base, knn, ranker, costs):
    held = confirmation(data, split, users)
    counts = held.stats["confirmation"]
    if len(held.validation) < 2 or not any(c.targets for c in held.validation):
        return dict(status="pending", counts=counts)
    names = tuple(dict.fromkeys((POP, ALS, selected)))
    rows = evaluate(held, base, knn, ranker, costs, names, (5,))
    return dict(status="completed", counts=counts, models=names, results=rows)


def experiment(root, report, device, encoder, client):
    start = perf_counter()
    mode = report["data_mode"]
    cycles = report["params"]["recvae_cycles"]
    data = read(mode, DEFAULT_DIR)
    split = validation_only(data, mode == "development")
    if mode == "full" and (split.train.shape, split.train.nnz, len(split.validation),
                           sum(bool(c.targets) for c in split.validation)) != (
                               (143598, 57979), 10928836, 1880, 1869):
        raise ValueError("validation drift")
    history = historical(synthetic_history(data) if mode == "synthetic" else data,
                         mode == "development")
    historical_users = set(history.base_users.tolist()).union(c.user for c in history.requests)
    print("validation", split.stats, flush=True)
    cache = root / mode / "vectors.sqlite"
    seed_cache(cache, [Path("ml/raw/phase23c") / mode / "vectors.sqlite"])
    prep = perf_counter()-start
    ranker, training = train(history, encoder, cache, device, cycles)
    del history
    base, knn, costs = assemble(split, encoder, cache, device, cycles, training)
    with resources(device) as inference:
        rows = evaluate(split, base, knn, ranker, costs, MODELS, BUDGETS)
    report.update(results=rows, split=split.stats, dataset_stats=data.stats,
                  preprocessing_seconds=prep, training=training, costs=costs,
                  inference_resources=inference, validation_seconds=perf_counter()-start,
                  embedding=dict(model=encoder.name, revision=encoder.revision, recipe=encoder.recipe,
                                 dimension=encoder.dimension, newly_encoded=base.encoded))
    if mode == "full":
        report["selection"] = decide(rows)
        seal(client, root / mode / report["run_id"], report)
        before = perf_counter()
        with resources(device) as usage:
            extra = confirm(data, split, historical_users, report["selection"]["selected"],
                            base, knn, ranker, costs)
        extra.update(seconds=perf_counter()-before, resources=usage)
        report["confirmation"] = extra
        metrics = [Metric(f"confirmation.{r['model']}.{k}", float(v), int(time()*1000), 5)
                   for r in extra.get("results", []) for k, v in r.items()
                   if type(v) in (int, float) and k != "feedback_budget"]
        if metrics:
            client.log_batch(report["run_id"], metrics=metrics)
    peaks = list(costs.values()) + [inference, report.get("confirmation", {}).get("resources", {})]
    report.update(runtime_seconds=perf_counter()-start, peak_rss_mib=peak_mib(),
                  peak_vram_mb=max((s["peak_vram_mb"] for s in peaks
                                    if s.get("peak_vram_mb") is not None), default=None))


def run(mode, root=ROOT, encoder_factory=BGE):
    root = private_path(root)
    for phase in ("benchmark", "phase23", "phase23b", "phase23c"):
        old = Path("ml/raw", phase).resolve()
        if root.is_relative_to(old) or old.is_relative_to(root):
            raise ValueError("separate output required")
    root.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    sha, dirty = revision()
    if mode == "full":
        if (psutil.virtual_memory().available < 8 * 2**30 or device != "cuda"
                or torch.cuda.mem_get_info()[0] < 4 * 2**30 or dirty):
            raise RuntimeError("full requires a clean build, 8 GiB free RAM and 4 GiB free CUDA")
        # One official run per protocol, including any attempted confirmation.
        if root != ROOT.resolve():
            raise ValueError("use default root for full")
        with (root / (PROTOCOL + ".lock")).open("x") as lock:
            lock.write(sha)
    client = mlflow.MlflowClient(tracking_uri="sqlite:///" + (root / "tracking.db").as_posix())
    exp = client.get_experiment_by_name(EXPERIMENT)
    eid = exp.experiment_id if exp else client.create_experiment(
        EXPERIMENT, artifact_location=(root / "artifacts").as_uri())
    rid = client.create_run(eid, run_name=f"{mode}-{sha[:8]}").info.run_id
    print(rid, device, flush=True)
    try:
        env = environment()
        env.update(device=device, torch=str(torch.__version__), transformers=transformers.__version__,
                   cuda=torch.version.cuda, gpu=torch.cuda.get_device_name() if device == "cuda" else None,
                   lightgbm=lightgbm.__version__)
        params = dict(git_sha=sha, dirty=dirty, data_mode=mode, protocol_id=PROTOCOL, seed=SEED,
                      budgets=str(BUDGETS), evaluation_split="validation", primary_budget=5,
                      evaluation_mode="full_catalog", bootstrap_draws=2000, itemknn_k=K,
                      shuffle_seeds=str(SEEDS), pair_seed=PAIR_SEED,
                      recvae_cycles=1 if mode == "synthetic" else 6)
        for key, value in params.items():
            client.log_param(rid, key, value)
        report = dict(schema_version="1.0", dataset="MovieLens 32M", run_id=rid,
                      experiment=EXPERIMENT, params=params, data_mode=mode,
                      protocol_id=PROTOCOL, evaluation_split="validation",
                      reference_model=ALS, evaluation_mode="full_catalog", environment=env)
        with threadpool_limits(limits=1, user_api="blas"):
            experiment(root, report, device, encoder_factory(device), client)
        publish(client, report, root / mode / rid)
    except BaseException:
        client.set_terminated(rid, status="FAILED")
        raise
    client.set_terminated(rid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("synthetic", "development", "full"), required=True)
    parser.add_argument("--output", type=Path, default=ROOT)
    args = parser.parse_args()
    run(args.mode, args.output)
