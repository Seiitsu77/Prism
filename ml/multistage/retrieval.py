"""Label-free channel scoring, masking and exact unions."""

from dataclasses import dataclass
from time import perf_counter

import numpy as np

from ml.benchmark.models import Prediction
from ml.diagnostics.metrics import pool
from ml.diagnostics.models import Hybrid, Interests

ALS, REC, BGE, TF, POP = "als_tuned", "recvae", "bge_max", "tfidf_title_genres", "popularity"
MEAN, TOP2 = "semantic_embedding", "bge_top2"
WEIGHTS = {ALS: 37, REC: 37, BGE: 10, TF: 6, POP: 10}
CONTENT = {BGE: 3, TF: 1}
DEPTH = 200


def channels(recvae):
    return {k: v for k, v in WEIGHTS.items() if recvae or k != REC}


@dataclass
class Channel:
    prediction: Prediction
    order: np.ndarray
    ms: float


def retrieve(base, user, prefix, blocked, controls=False):
    scorers = {ALS: base.als, BGE: Interests(base.dense, "max"), TF: base.tf,
               POP: lambda u, p: Prediction(base.counts),
               MEAN: base.dense, TOP2: Interests(base.dense, "top2")}
    if base.rec:
        scorers[REC] = base.rec
    if controls:
        scorers.update(als=base.original, hybrid_25=Hybrid(base.dense, base.counts, .25))
    out = {}
    for name, scorer in scorers.items():
        start = perf_counter()
        pred = scorer(user, prefix)
        order = np.asarray(pool(pred.values, blocked, DEPTH), dtype=np.int32)
        out[name] = Channel(pred, order, (perf_counter() - start) * 1000)
    return out


def quota(lists, depth):
    # A duplicate consumes no slot. Advance that channel until it supplies a new item.
    streams = [iter(x) for x in lists]
    chosen = {}
    while len(chosen) < depth:
        before = len(chosen)
        for stream in streams:
            for item in stream:
                if item not in chosen:
                    chosen[item] = None
                    break
            if len(chosen) == depth:
                break
        if len(chosen) == before:
            break
    return np.asarray(list(chosen), dtype=np.int32)


def fuse(orders, weights, strategy="weighted", depth=DEPTH):
    """Return IDs plus their scores in rank order. No data outside the named lists."""
    lists = [orders[k] for k in weights]
    if strategy == "quota":
        ids = quota(lists, depth)
        return ids, np.arange(len(ids), 0, -1, dtype=float)
    if strategy not in ("rrf", "weighted"):
        raise ValueError(strategy)
    ids, inverse = np.unique(np.concatenate(lists), return_inverse=True)
    contributions = [(w if strategy == "weighted" else 1) / np.arange(61, 61 + len(items))
                     for w, items in zip(weights.values(), lists)]
    scores = np.bincount(inverse, weights=np.concatenate(contributions), minlength=len(ids))
    idx = np.lexsort((ids, -scores))[:depth]
    return ids[idx], scores[idx]


def diversify(ids, scores, genres, penalty=.15):
    """Greedy genre MMR on the same pool. No popularity inputs."""
    if len(ids) < 2:
        return ids
    values = scores.astype(float)
    span = np.ptp(values)
    values = (values - values.min()) / span if span else np.zeros_like(values)
    redundancy = np.zeros(len(ids))
    picked = []
    for _ in range(min(10, len(ids))):
        objective = values - penalty * redundancy
        best = np.flatnonzero(objective == objective.max())
        idx = best[ids[best].argmin()]
        values[idx] = -np.inf
        picked.append(idx)
        g = genres[ids[idx]]
        if g:
            similarity = np.fromiter((len(g & genres[i]) / len(g | genres[i]) for i in ids),
                                     dtype=float, count=len(ids))
            np.maximum(redundancy, similarity, out=redundancy)
    return np.concatenate([ids[picked], ids[np.isfinite(values)]])
