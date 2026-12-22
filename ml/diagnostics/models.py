"""Scorers have no access to the evaluation masks, targets, or future feedback."""

from dataclasses import replace

import numpy as np
import torch
from torch.nn import functional as F

from ml.benchmark.models import Content, Prediction
from ml.research.comparison import Semantic


def lexical(movies, fields):
    if fields == "title":
        movies = [replace(m, genres=()) for m in movies]
    elif fields not in ("genres", "title_genres"):
        raise ValueError(fields)
    return Content(movies, "tfidf_genres" if fields == "genres" else "tfidf_title_genres")


def texts(movies, fields):
    if fields not in ("title", "genres", "title_genres"):
        raise ValueError(fields)
    return ["\n".join(filter(None, (m.title if fields != "genres" else "",
                                    " | ".join(m.genres) if fields != "title" else "")))
            for m in movies]


class LexicalMax:
    def __init__(self, base):
        self.base = base

    def __call__(self, user, prefix):
        base = self.base
        items = [i for i in prefix if base.lengths[i]]
        if len(items) <= 1:
            return base(user, prefix)
        scores = (base.x[items] @ base.inverted).toarray().max(axis=0)
        return Prediction(scores, len(prefix) - len(items))


def centers(rows):
    """One deterministic spherical assignment. None denotes a single interest."""
    if len(rows) < 3:
        return None
    pairs = torch.triu_indices(len(rows), len(rows), 1, device=rows.device)
    cosines = rows @ rows.T
    distances = cosines[pairs[0], pairs[1]]
    seeds = pairs[:, distances.argmin()]
    sides = cosines[:, seeds]
    second = sides[:, 1] > sides[:, 0]
    if torch.equal(rows[seeds[0]], rows[seeds[1]]) or not second.any() or second.all():
        return None
    means = torch.stack([rows[~second].mean(0), rows[second].mean(0)])
    if (torch.linalg.vector_norm(means, dim=1) == 0).any():
        return None
    return F.normalize(means)


class Interests:
    def __init__(self, base: Semantic, method: str):
        if method not in ("max", "top2", "centroids"):
            raise ValueError(method)
        self.base = base
        self.method = method

    @torch.inference_mode()
    def __call__(self, user, prefix):
        items = [i for i in prefix if self.base.known[i]]
        if len(items) < 2:
            return self.base(user, prefix)
        profiles = self.base.matrix[items]
        if self.method == "centroids":
            profiles = centers(profiles)
            if profiles is None:
                return self.base(user, prefix)
        scores = self.base.matrix @ profiles.T
        if self.method == "top2":
            values = scores.topk(2, dim=1).values.mean(dim=1)
        else:
            values = scores.amax(dim=1)
        return Prediction(values.cpu().numpy(), len(prefix) - len(items))


def scale(scores):
    span = np.ptp(scores)
    return (scores - scores.min()) / span if span else np.zeros_like(scores)


def reciprocal(scores):
    # Catalog order is numeric movieId. Stable ties match the final selection rule.
    order = np.argsort(-scores, kind="stable")
    result = np.empty(len(scores), dtype=np.float64)
    result[order] = 1. / np.arange(61, 61 + len(scores))
    return result


class Hybrid:
    def __init__(self, base, counts, weight):
        self.base = base
        self.weight = weight
        self.pop = reciprocal(counts) if weight is None else scale(np.log1p(counts.astype(float)))

    def __call__(self, user, prefix):
        if not prefix:
            return Prediction(self.pop, 0, True)
        pred = self.base(user, prefix)
        if pred.fallback:
            return Prediction(self.pop, pred.unknown, True)
        if self.weight is None:
            fused = self.pop + reciprocal(pred.values)
        else:
            fused = (1 - self.weight) * self.pop + self.weight * scale(pred.values)
        return Prediction(fused, pred.unknown)


class ContentRRF:
    def __init__(self, sparse, dense):
        self.sparse = sparse
        self.dense = dense

    def __call__(self, user, prefix):
        a = self.sparse(user, prefix)
        b = self.dense(user, prefix)
        if a.fallback:
            return b
        if b.fallback:
            return a
        missing = sum(not self.sparse.lengths[i] and not self.dense.known[i] for i in prefix)
        return Prediction(reciprocal(a.values) + reciprocal(b.values), missing)
