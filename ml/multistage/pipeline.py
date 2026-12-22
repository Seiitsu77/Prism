"""Per-request stages. Measured durations reuse the same channel predictions."""

from dataclasses import dataclass
from time import perf_counter

import numpy as np

from .ranker import features, rerank
from .retrieval import (ALS, BGE, CONTENT, MEAN, POP, TF, TOP2, channels, diversify,
                        fuse, retrieve)


@dataclass
class Result:
    ids: np.ndarray
    retrieval_ms: float
    total_ms: float
    family: str
    sources: tuple
    ranker: str | None = None
    fallback: bool = False
    unknown: int | None = None


def milliseconds(start):
    return (perf_counter() - start) * 1000


def recommend(base, models, user, prefix, blocked):
    scores = retrieve(base, user, prefix, blocked, controls=True)
    orders = {name: c.order for name, c in scores.items()}
    weights = channels(base.rec is not None)
    output = {}
    for name, c in scores.items():
        family = "collaborative"
        sources = (name,)
        if name in (BGE, MEAN, TOP2, TF):
            family = "content"
        elif name == POP:
            family = "popularity"
        elif name == "hybrid_25":
            family, sources = "hybrid", (POP, MEAN)
        output[name] = Result(c.order, c.ms, c.ms, family, sources,
                              fallback=c.prediction.fallback,
                              unknown=c.prediction.unknown if name != POP else None)

    def combine(label, sources, strategy, content=False):
        selected = {k: orders[k] for k in sources}
        start = perf_counter()
        if prefix:
            ids, values = fuse(selected, sources, strategy)
        else:
            ids = orders[BGE if content else POP]
            values = np.zeros(len(ids))
        elapsed = milliseconds(start) + sum(scores[k].ms for k in sources)
        output[label] = Result(ids, elapsed, elapsed, "content" if content else "hybrid",
                               tuple(sources), fallback=not prefix)
        return ids, values

    def mmr(label, original, values):
        start = perf_counter()
        ids = diversify(original.ids, values, base.genres) if prefix else original.ids
        output[label] = Result(ids, original.retrieval_ms, original.total_ms + milliseconds(start),
                               original.family, original.sources, original.ranker, not prefix)

    # Track B is confined to the two content lists, their scores and static genres.
    combine("content_quota", CONTENT, "quota", True)
    combine("content_rrf", CONTENT, "rrf", True)
    _, values = combine("content_weighted", CONTENT, "weighted", True)
    mmr("content_mmr", output["content_weighted"], values)

    combine("quota", weights, "quota")
    combine("rrf", weights, "rrf")
    candidates, _ = combine("weighted", weights, "weighted")
    for removed in weights:
        combine("without_" + removed, {k: w for k, w in weights.items() if k != removed},
                "weighted")
    if models:
        dependencies = (*weights, MEAN, TOP2)
        for single, ids in ((False, candidates), (True, orders[ALS])):
            retrieval_ms = output[ALS if single else "weighted"].retrieval_ms
            extra = (sum(scores[k].ms for k in dependencies if k != ALS) if single else
                     scores[MEAN].ms + scores[TOP2].ms)
            start = perf_counter()
            if prefix:
                _, x = features(ids, scores, prefix, base.genres)
            feature_ms = milliseconds(start)
            for key, model in models.items():
                if single and key != "ltr":
                    continue
                start = perf_counter()
                ranked, values = rerank(ids, x, model) if prefix else (ids, None)
                latency = retrieval_ms + extra + feature_ms + milliseconds(start)
                name = "ltr_als_pool" if single else key
                output[name] = Result(ranked, retrieval_ms, latency, "hybrid", dependencies,
                                      ranker=key, fallback=not prefix)
                if not single and key == "ltr":
                    mmr("ltr_mmr", output[name], values)
    return output
