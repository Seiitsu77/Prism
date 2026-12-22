"""Phase 2.3C chronological ranking experiment. Only local, aggregate reports."""

import argparse
from pathlib import Path
from time import perf_counter

# The previous CLI sets offline, deterministic CUDA and BLAS flags before importing torch.
from ml.diagnostics.__main__ import track
from ml.benchmark.__main__ import environment, peak_mib, read, revision
from ml.benchmark.download import DEFAULT_DIR, private_path
from ml.benchmark.split import BUDGETS, CUTOFF, SEED
from ml.diagnostics.experiment import TUNED, seed_cache
from ml.research.comparison import resources
from ml.research.embedding import BGE
from ml.research.selection import validation_only

import lightgbm
import mlflow
import numpy as np
import psutil
import torch
import transformers
from threadpoolctl import threadpool_limits

from .base import Base
from .history import START, historical, synthetic_history
from .metrics import evaluate
from .ranker import examples, fit
from .retrieval import WEIGHTS

PROTOCOL = "phase_2_3c_v1"
EXPERIMENT = "prism-validation-2.3c"
ROOT = Path("ml/raw/phase23c")


def train_rankers(history, encoder, cache, device, cycles):
    start = perf_counter()
    stats = dict(cutoff=START, base_users=history.train.shape[0],
                 positives=int(history.train.nnz), catalog_size=len(history.movies),
                 requests=len(history.requests))
    print("historical", stats, flush=True)
    if not history.requests or not history.train.nnz:
        return {}, {}, stats
    base = Base(history.train, history.movies, encoder, cache, device, cycles)
    stats.update(base_cost=base.cost, newly_encoded=base.encoded)
    with resources(device) as usage:
        data = examples(base, history.requests)
    stats["feature_resources"] = usage
    if data is not None:
        names, x, y, groups = data
        stats.update(features=names, rows=len(y), query_groups=len(groups),
                     retrieved_positives=int(y.sum()),
                     zero_hit_groups=int(np.sum(np.add.reduceat(y, np.cumsum([0]+groups[:-1])) == 0)))
    stats["example_build_seconds"] = perf_counter() - start
    del base
    models, costs = fit(data)
    stats["total_seconds"] = perf_counter() - start
    print("fitted rankers", list(models), stats["total_seconds"], flush=True)
    return models, costs, stats


def experiment(mode, root, device, cycles, encoder):
    start = perf_counter()
    data = read(mode, DEFAULT_DIR)
    stats = data.stats
    split = validation_only(data, mode == "development")
    history = historical(synthetic_history(data) if mode == "synthetic" else data,
                         mode == "development")
    del data
    if mode == "full" and (split.train.shape, split.train.nnz, len(split.validation),
                           sum(bool(c.targets) for c in split.validation)) != (
                               (143598, 57979), 10928836, 1880, 1869):
        raise ValueError("validation drift")
    print("validation", split.stats, flush=True)
    cache = root / mode / "vectors.sqlite"
    sources = [Path("ml/raw") / phase / mode / "vectors.sqlite" for phase in ("phase23", "phase23b")]
    seed_cache(cache, sources)
    prep = perf_counter() - start
    models, boosts, training = train_rankers(history, encoder, cache, device, cycles)
    del history
    base = Base(split.train, split.movies, encoder, cache, device, cycles, original=True)
    with resources(device) as inference:
        report = evaluate(split, base, models, boosts)
    # Per-row resource fields are build peaks. Also expose the shared scoring high water mark.
    peaks = [*base.cost.values(), *training.get("base_cost", {}).values(), inference,
             training.get("feature_resources", {})]
    report.update(dataset_stats=stats, split=split.stats, ranker_training=training,
                  ranker_costs=boosts, base_costs=base.cost, inference_resources=inference,
                  peak_vram_mb=max((p["peak_vram_mb"] for p in peaks
                                    if p.get("peak_vram_mb") is not None), default=None),
                  embedding=dict(model=encoder.name, revision=encoder.revision,
                                 dimension=encoder.dimension, recipe=encoder.recipe,
                                 newly_encoded=base.encoded),
                  als_factors=32, als_tuned_config=dict(**TUNED, solver="cg3"),
                  preprocessing_seconds=prep, runtime_seconds=perf_counter()-start,
                  peak_rss_mib=peak_mib())
    return report


def run(mode, root=ROOT, without_recvae=False, encoder_factory=BGE):
    root = private_path(root)
    for phase in ("benchmark", "phase23", "phase23b"):
        old = Path("ml/raw", phase).resolve()
        if root.is_relative_to(old) or old.is_relative_to(root):
            raise ValueError("use a separate experiment root")
    root.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if mode == "full" and psutil.virtual_memory().available < 8 * 2**30:
        raise MemoryError("less than 8 GiB RAM available")
    if device == "cuda" and torch.cuda.mem_get_info()[0] < 4 * 2**30:
        device = "cpu"
    cycles = 1 if mode == "synthetic" else 6
    if without_recvae or (device == "cpu" and mode != "synthetic"):
        cycles = 0
    sha, dirty = revision()
    client = mlflow.MlflowClient(tracking_uri="sqlite:///" + (root / "tracking.db").as_posix())
    exp = client.get_experiment_by_name(EXPERIMENT)
    eid = exp.experiment_id if exp else client.create_experiment(
        EXPERIMENT, artifact_location=(root / "artifacts").as_uri())
    rid = client.create_run(eid, run_name=f"{mode}-{sha[:8]}").info.run_id
    print(rid, device, cycles, flush=True)
    try:
        env = environment()
        env.update(device=device, torch=str(torch.__version__), transformers=transformers.__version__,
                   cuda=torch.version.cuda, gpu=torch.cuda.get_device_name() if device == "cuda" else None,
                   lightgbm=lightgbm.__version__)
        params = dict(git_sha=sha, dirty=dirty, data_mode=mode, protocol_id=PROTOCOL, seed=SEED,
                      budgets=str(BUDGETS), evaluation_split="validation", primary_budget=5,
                      evaluation_mode="full_catalog", bootstrap_draws=2000, recvae_cycles=cycles,
                      depth=200, historical_cutoff=START, validation_cutoff=CUTOFF,
                      weights=str({k: v for k, v in WEIGHTS.items() if cycles or k != "recvae"}))
        for key, value in params.items():
            client.log_param(rid, key, value)
        with threadpool_limits(limits=1, user_api="blas"):
            report = experiment(mode, root, device, cycles, encoder_factory(device))
        report.update(schema_version="1.0", dataset="MovieLens 32M", run_id=rid,
                      experiment=EXPERIMENT, params=params, data_mode=mode,
                      protocol_id=PROTOCOL, evaluation_split="validation",
                      reference_model="als_tuned", evaluation_mode="full_catalog", environment=env)
        track(client, report, root / mode / rid)
    except BaseException:
        client.set_terminated(rid, status="FAILED")
        raise
    client.set_terminated(rid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("synthetic", "development", "full"), required=True)
    parser.add_argument("--output", type=Path, default=ROOT)
    parser.add_argument("--without-recvae", action="store_true")
    args = parser.parse_args()
    run(args.mode, args.output, args.without_recvae)
