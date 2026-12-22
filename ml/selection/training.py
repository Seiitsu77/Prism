"""Measure upstream builds as well as the small tree model."""

import json
from time import perf_counter

from ml.multistage.base import Base
from ml.multistage.ranker import examples, fit
from ml.research.comparison import resources
from .knn import ItemKNN
from .scoring import KNN, LTR, POP


def train(history, encoder, cache, device, cycles):
    start = perf_counter()
    with resources(device) as construction:
        base = Base(history.train, history.movies, encoder, cache, device, cycles)
        data = examples(base, history.requests)
        if data is None:
            raise ValueError("no historical training pairs")
        elapsed = perf_counter() - start
    detail = dict(historical_costs=base.cost, example_build_seconds=elapsed,
                  example_resources=construction, historical_encodings=base.encoded,
                  groups=len(data[3]), rows=len(data[2]), positive_rows=int(data[2].sum()))
    del base
    models, costs = fit(data, primary_only=True)
    detail.update(tree=costs[LTR], training_seconds=perf_counter()-start)
    print("historical and tree", detail["training_seconds"], flush=True)
    return models[LTR], detail


def assemble(split, encoder, cache, device, cycles, training):
    base = Base(split.train, split.movies, encoder, cache, device, cycles)
    with resources("cpu") as stats:
        start = perf_counter()
        knn = ItemKNN(split.train, base.counts)
        stats.update(training_seconds=perf_counter()-start, model_size_mb=knn.size/1e6)
    print("itemknn", stats["training_seconds"], flush=True)
    # Shared BGE matrix and each other serving asset count once. Historical models
    # are rebuilt during training only. Use compact UTF-8 for the static genre lists.
    genre_mb = len(json.dumps([sorted(g) for g in base.genres], ensure_ascii=False,
                              separators=(",", ":")).encode()) / 1e6
    stages = list(base.cost.values())
    builds = stages + [training["example_resources"], training["tree"]]
    costs = dict(base.cost)
    costs[KNN] = dict(stats, training_seconds=stats["training_seconds"] +
                      base.cost[POP]["training_seconds"])
    costs[LTR] = dict(
        training_seconds=training["training_seconds"] + sum(s["training_seconds"] for s in stages),
        model_size_mb=genre_mb + sum(s["model_size_mb"] for s in stages + [training["tree"]]),
        peak_memory_mb=max(s["peak_memory_mb"] for s in builds),
        peak_vram_mb=max((s["peak_vram_mb"] for s in builds if s["peak_vram_mb"] is not None),
                         default=None))
    return base, knn, costs
