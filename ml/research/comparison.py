"""Six scorers, one candidate policy. Keep user-level observations in memory."""

from contextlib import contextmanager
from threading import Event, Thread
from time import perf_counter

import numpy as np
import psutil
import torch

from ml.benchmark.evaluation import average, interval
from ml.benchmark.models import ALS, Content, Prediction, random_scores
from ml.benchmark.split import BUDGETS
from .embedding import BGE, vectors
from .recvae import train_model
from .selection import evaluator, search


class Semantic:
    def __init__(self, embeddings, device):
        self.known = np.any(embeddings, axis=1)
        self.matrix = torch.as_tensor(embeddings, device=device)

    @torch.inference_mode()
    def __call__(self, user, prefix):
        items = [i for i in prefix if self.known[i]]
        missing = len(prefix) - len(items)
        if items:
            profile = self.matrix[items].mean(0)
            norm = torch.linalg.vector_norm(profile)
            if norm > 0:
                return Prediction((self.matrix @ (profile / norm)).cpu().numpy(), missing)
        return Prediction(random_scores(user, len(self.known)), missing, True)


def semantic(movies, encoder, cache, device):
    texts = ["\n".join(filter(None, (m.title, " | ".join(m.genres)))) for m in movies]
    matrix, generated = vectors(texts, encoder, cache)
    return Semantic(matrix, device), dict(model=encoder.name, revision=encoder.revision,
                                         dimension=encoder.dimension, recipe=encoder.recipe,
                                         newly_encoded=generated)


@contextmanager
def resources(device):
    """Sample absolute process RSS during a stage, not incremental model memory."""
    proc = psutil.Process()
    stats = {"peak_memory_mb": proc.memory_info().rss / 1e6, "peak_vram_mb": None}
    done = Event()

    def sample():
        while not done.wait(.025):
            stats["peak_memory_mb"] = max(stats["peak_memory_mb"], proc.memory_info().rss / 1e6)

    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    worker = Thread(target=sample, daemon=True)
    worker.start()
    try:
        yield stats
    finally:
        done.set()
        worker.join()
        stats["peak_memory_mb"] = max(stats["peak_memory_mb"], proc.memory_info().rss / 1e6)
        if device == "cuda":
            stats["peak_vram_mb"] = torch.cuda.max_memory_allocated() / 1e6


def deltas(results, observations):
    for row in results:
        budget = row["feedback_budget"]
        own = observations[row["model"], budget]
        diff = own - observations["als", budget]
        low, high = interval(diff)
        row.update(ndcg_delta_vs_als=average(diff), delta_ci_low=low, delta_ci_high=high)
        diff = own - observations["als_tuned", budget]
        low, high = interval(diff)
        row.update(ndcg_delta_vs_reference=average(diff), delta_vs_reference_ci_low=low,
                   delta_vs_reference_ci_high=high)


def als_bytes(scorer):
    return sum(x.nbytes for x in (scorer.model.item_factors, scorer.popularity, scorer.trained))


def compare(split, device, cache, synthetic=False, encoder=None):
    judge = evaluator(split)
    rows, observations, details = [], {}, {}

    def measure(name, family, scorer, seconds, size, stats):
        print(f"Evaluating {name} after {seconds:.2f}s training", flush=True)
        for b in BUDGETS:
            row, observations[name, b] = judge.measure(scorer, b)
            if family == "popularity":
                row["unknown_item_fallback_rate"] = None
            row.update(model=name, model_family=family, uses_population_interactions=family != "content",
                       training_seconds=seconds, model_size_mb=size / 1e6)
            rows.append(row)
        details[name] = stats

    with resources("cpu") as stats:
        t = perf_counter()
        pop = np.asarray(split.train.sum(axis=0)).ravel()
        measure("popularity", "popularity", lambda u, p: Prediction(pop),
                perf_counter() - t, pop.nbytes, stats)

    with resources("cpu") as stats:
        t = perf_counter()
        tf = Content(split.movies, "tfidf_title_genres")
        seconds = perf_counter() - t
        size = tf.lengths.nbytes + sum(arr.nbytes for mat in (tf.x, tf.inverted)
                                      for arr in (mat.indptr, mat.indices, mat.data))
        measure("tfidf_title_genres", "content", tf, seconds, size, stats)
        del tf

    with resources("cpu") as stats:
        t = perf_counter()
        original = ALS(split.train, 32)
        seconds = perf_counter() - t
        measure("als", "collaborative", original, seconds, als_bytes(original), stats)

    with resources("cpu") as stats:
        t = perf_counter()
        best, selected, trials = search(split, original, seconds)
        search_seconds = perf_counter() - t
        measure("als_tuned", "collaborative", best, selected["training_seconds"],
                als_bytes(best), stats)
        del original, best

    with resources(device) as stats:
        t = perf_counter()
        rec, curve = train_model(split, device, cycles=2 if synthetic else 6)
        seconds = perf_counter() - t
        size = sum(p.numel() * p.element_size() for p in rec.net.parameters())
        measure("recvae", "collaborative", rec, seconds,
                size + rec.popularity.nbytes + rec.trained.nbytes, stats)
        del rec

    with resources(device) as stats:
        t = perf_counter()
        dense, metadata = semantic(split.movies, encoder or BGE(device), cache, device)
        seconds = perf_counter() - t
        measure("semantic_embedding", "content", dense, seconds,
                dense.matrix.nbytes + dense.known.nbytes, stats)

    deltas(rows, observations)
    for row in rows:
        row.update(details[row["model"]])
    return dict(results=rows, als_factors=32, als_validation=trials[:1],
                als_search_seconds=search_seconds, als_tuned_validation=trials,
                als_tuned_config=selected, recvae=curve, embedding=metadata)
