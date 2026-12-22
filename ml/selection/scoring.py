"""Six scoring paths. Only raw, mask-independent predictions can cross requests."""

from dataclasses import dataclass
from time import perf_counter

import numpy as np

from ml.benchmark.models import Prediction, random_scores
from ml.diagnostics.metrics import pool
from ml.multistage.pipeline import milliseconds
from ml.multistage.ranker import features, rerank
from ml.multistage.retrieval import (ALS, BGE, DEPTH, MEAN, POP, REC, TF, TOP2, WEIGHTS,
                                     Channel, fuse, retrieve)

KNN, LTR = "itemknn", "ltr"
MODELS = (POP, ALS, KNN, REC, BGE, LTR)
FAMILY = {POP: "popularity", ALS: "collaborative", KNN: "collaborative",
          REC: "collaborative", BGE: "content", LTR: "hybrid"}


@dataclass
class Output:
    top: list
    candidate_ms: float
    total_ms: float
    fallback: bool
    unknown: int | None


def masked(pred, blocked, start):
    ids = np.asarray(pool(pred.values, blocked, DEPTH), dtype=np.int32)
    return Channel(pred, ids, milliseconds(start))


def predict(base, knn, user, prefix, blocked, models):
    if LTR in models:
        scores = retrieve(base, user, prefix, blocked)
    else:
        # The confirmation path evaluates only the frozen choice and references.
        from ml.diagnostics.models import Interests
        single = {POP: lambda u, p: Prediction(base.counts), ALS: base.als,
                  REC: base.rec, BGE: Interests(base.dense, "max")}
        scores = {}
        for name in models:
            if name != KNN:
                start = perf_counter()
                scores[name] = masked(single[name](user, prefix), blocked, start)
    if KNN in models:
        start = perf_counter()
        scores[KNN] = masked(knn(user, prefix), blocked, start)
    return scores


def remask(scores, user, blocked):
    # The scorers use only visible items, except for the user-keyed random fallback.
    # Do not share any donor ranks, exclusions, labels or post-mask features.
    result = {}
    for name, channel in scores.items():
        pred = channel.prediction
        if name in (BGE, MEAN, TOP2, TF) and pred.fallback:
            pred = Prediction(random_scores(user, len(pred.values)), pred.unknown, True)
        result[name] = masked(pred, blocked, perf_counter())
    return result


def rank(scores, models, prefix, genres, ranker):
    out = {}
    for name in models:
        if name == LTR:
            continue
        c = scores[name]
        out[name] = Output(c.order[:10].tolist(), c.ms, c.ms, c.prediction.fallback,
                           None if name == POP else c.prediction.unknown)
    if LTR in models:
        upstream = sum(scores[k].ms for k in WEIGHTS)
        extra = scores[MEAN].ms + scores[TOP2].ms
        start = perf_counter()
        if prefix:
            ids, _ = fuse({k: scores[k].order for k in WEIGHTS}, WEIGHTS)
            candidate = upstream + milliseconds(start)
            _, x = features(ids, scores, prefix, genres)
            ids, _ = rerank(ids, x, ranker)
        else:
            ids = scores[POP].order
            candidate = upstream + milliseconds(start)
        out[LTR] = Output(ids[:10].tolist(), candidate, upstream + extra + milliseconds(start),
                          not prefix, None)
    return out
