"""Bounded model matrix and comparisons, using the unchanged 2.3A validation population."""

import sqlite3
from contextlib import closing
from pathlib import Path
from time import perf_counter

import numpy as np

from ml.benchmark.evaluation import average, interval
from ml.benchmark.models import ALS, Prediction
from ml.benchmark.split import BUDGETS
from ml.research.comparison import Semantic, als_bytes, deltas, resources
from ml.research.embedding import BGE, vectors
from ml.research.selection import TunedALS, evaluator
from .metrics import measure
from .models import ContentRRF, Hybrid, Interests, LexicalMax, lexical, texts

WEIGHTS = {"hybrid_05": .05, "hybrid_10": .10, "hybrid_25": .25, "hybrid_50": .50}
TF = "tfidf_title_genres"
BGE_MEAN = "semantic_embedding"
TUNED = dict(factors=256, regularization=.1, alpha=20, iterations=8)


def seed_cache(cache, sources):
    """Only copy exact cache entries. The old databases are attached read-only."""
    cache.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(cache.resolve().as_uri(), uri=True)) as db:
        for source in sources:
            if not source.is_file():
                continue
            if source.resolve() == cache.resolve():
                raise ValueError("cache aliases source")
            db.execute("ATTACH DATABASE ? AS prior", (source.resolve().as_uri() + "?mode=ro",))
            with db:
                db.execute("""CREATE TABLE IF NOT EXISTS vectors (
                    model TEXT, revision TEXT, recipe TEXT, dim INTEGER, hash TEXT, vector BLOB,
                    PRIMARY KEY(model, revision, recipe, dim, hash))""")
                db.execute("INSERT OR IGNORE INTO vectors SELECT * FROM prior.vectors")
            db.execute("DETACH DATABASE prior")


def initialize(root, mode):
    cache = root / mode / "vectors.sqlite"
    sources = [Path("ml/raw/phase23") / mode / "vectors.sqlite"]
    if mode == "full":
        sources.append(root / "development" / "vectors.sqlite")
    seed_cache(cache, sources)
    return cache


def comparisons(observations):
    pairs = [(name, TF) for name in ("tfidf_title", "tfidf_genres", "tfidf_max",
                                      "content_rrf", BGE_MEAN)]
    pairs.extend((name, BGE_MEAN) for name in ("bge_title", "bge_genres", "bge_max",
                                               "bge_top2", "bge_centroids"))
    pairs.extend((name, "popularity") for name in (*WEIGHTS, "hybrid_rrf", BGE_MEAN))
    result = []
    for name, baseline in pairs:
        delta = observations[name, 5] - observations[baseline, 5]
        lo, hi = interval(delta)
        result.append(dict(model=name, baseline=baseline, feedback_budget=5,
                           ndcg_delta=average(delta), ci_low=lo, ci_high=hi))
    return result


def evaluate(split, device, cache, encoder_factory=BGE):
    judge = evaluator(split)
    rows, observations, groups, encodings = [], {}, {}, {}

    def run(build, name, family, scorer, seconds, size):
        start = perf_counter()
        with resources(device if build["peak_vram_mb"] is not None else "cpu") as usage:
            for b in BUDGETS:
                row, observations[name, b], by_group = measure(judge, scorer, b)
                if by_group:
                    groups[name] = by_group
                if family == "popularity":
                    row["unknown_item_fallback_rate"] = None
                row.update(model=name, model_family=family,
                           uses_population_interactions=family != "content",
                           training_seconds=seconds, model_size_mb=size / 1e6)
                rows.append(row)
        for row in rows[-len(BUDGETS):]:
            for key in usage:
                row[key] = None if usage[key] is None else max(usage[key], build[key])
        print(f"{name}: init={seconds:.2f}s eval={perf_counter()-start:.2f}s "
              f"NDCG@10(b=5)={average(observations[name, 5]):.6f}", flush=True)

    with resources("cpu") as build:
        start = perf_counter()
        counts = np.asarray(split.train.sum(axis=0)).ravel()
        pop_time = perf_counter() - start
    run(build, "popularity", "popularity", lambda user, prefix: Prediction(counts),
        pop_time, counts.nbytes)

    for name, cls, config in (("als", ALS, dict(factors=32)), ("als_tuned", TunedALS, TUNED)):
        with resources("cpu") as build:
            start = perf_counter()
            als = cls(split.train, **config)
            elapsed = perf_counter() - start
        run(build, name, "collaborative", als, elapsed, als_bytes(als))
        del als

    for field in ("title", "genres", "title_genres"):
        with resources("cpu") as build:
            start = perf_counter()
            sparse = lexical(split.movies, field)
            tf_time = perf_counter() - start
        tf_size = sparse.lengths.nbytes + sum(a.nbytes for m in (sparse.x, sparse.inverted)
                                              for a in (m.data, m.indptr, m.indices))
        run(build, "tfidf_" + field, "content", sparse, tf_time, tf_size)
    run(build, "tfidf_max", "content", LexicalMax(sparse), tf_time, tf_size)
    tf_peak = build

    for field, name in (("title", "bge_title"), ("genres", "bge_genres"),
                        ("title_genres", BGE_MEAN)):
        with resources(device) as build:
            start = perf_counter()
            encoder = encoder_factory(device)
            inputs = texts(split.movies, field)
            matrix, new = vectors(inputs, encoder, cache)
            dense = Semantic(matrix, device)
            dense_time = perf_counter() - start
            encodings[name] = dict(model=encoder.name, revision=encoder.revision,
                                   dimension=encoder.dimension, recipe=encoder.recipe,
                                   newly_encoded=new, distinct=len(set(inputs) - {""}))
            del encoder, matrix, inputs
        dense_size = dense.matrix.nbytes + dense.known.nbytes
        run(build, name, "content", dense, dense_time, dense_size)
        if field != "title_genres":
            del dense

    for method in ("max", "top2", "centroids"):
        run(build, "bge_" + method, "content", Interests(dense, method), dense_time, dense_size)

    for name, weight in [*WEIGHTS.items(), ("hybrid_rrf", None)]:
        start = perf_counter()
        hybrid = Hybrid(dense, counts, weight)
        run(build, name, "hybrid", hybrid, dense_time + pop_time + perf_counter() - start,
            dense_size + hybrid.pop.nbytes)

    build = dict(build, peak_memory_mb=max(build["peak_memory_mb"], tf_peak["peak_memory_mb"]))
    run(build, "content_rrf", "content", ContentRRF(sparse, dense), dense_time + tf_time, dense_size + tf_size)
    deltas(rows, observations)
    trials = [dict(model=m, semantic_weight=w, ndcg_at_10=average(observations[m, 5]))
              for m, w in [("popularity", 0.), *WEIGHTS.items(), (BGE_MEAN, 1.)]]
    return dict(results=rows, primary_comparisons=comparisons(observations),
                popularity_groups=groups, fusion_validation=trials,
                selected_fusion=max(trials, key=lambda t: t["ndcg_at_10"]),
                embedding=encodings[BGE_MEAN], representations=encodings,
                als_factors=32, als_tuned_config=dict(**TUNED, solver="cg3"),
                als_search_seconds=None, als_validation=[], als_tuned_validation=[])
