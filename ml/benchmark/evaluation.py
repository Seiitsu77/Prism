"""Shared full-catalog evaluator. User-level arrays remain in process memory."""

from itertools import combinations
from math import log2
from statistics import mean
from time import perf_counter

import numpy as np

from .models import FACTORS, MODELS, fit
from .split import BUDGETS, SEED


def top_ten(values, blocked):
    if not np.isfinite(values).all():
        raise ValueError("nonfinite scores")
    scores = values.copy()
    scores[list(blocked)] = -np.inf
    k = min(10, len(scores) - len(blocked))
    if k <= 0:
        return []
    cutoff = np.partition(scores, -k)[-k]
    better = np.flatnonzero(scores > cutoff)
    tied = np.flatnonzero(scores == cutoff)[:k - len(better)]
    indices = np.concatenate([better, tied])
    return indices[np.lexsort((indices, -scores[indices]))].tolist()


def relevance(ranked, targets):
    if not targets:
        return None
    gains = [1 / log2(rank + 2) for rank, i in enumerate(ranked[:10]) if i in targets]
    ideal = sum(1 / log2(i + 2) for i in range(min(10, len(targets))))
    return sum(gains) / ideal, len(gains) / len(targets), float(bool(gains))


def diversity(ranked, genres):
    known = [genres[i] for i in ranked if genres[i]]
    if len(known) < 2:
        return None
    return mean(1 - len(a & b) / len(a | b) for a, b in combinations(known, 2))


def interval(values):
    """Resample the same ordered users, in small blocks, for scores and paired deltas."""
    if len(values) < 2:
        return None, None
    rng = np.random.default_rng(SEED)
    draws = [rng.choice(values, size=(100, len(values))).mean(axis=1) for _ in range(20)]
    low, high = np.percentile(np.concatenate(draws), [2.5, 97.5])
    return float(low), float(high)


def average(values):
    return float(np.mean(values)) if len(values) else None


def predict(model, case, budget):
    prediction = model(case.user, case.prefix(budget))
    return top_ten(prediction.values, case.blocked), prediction


class Evaluator:
    def __init__(self, split):
        self.cases = split.test
        if not self.cases or len({c.user for c in self.cases}) != len(self.cases):
            raise ValueError("expected a nonempty unique test cohort")
        self.genres = [frozenset(item.genres) for item in split.movies]
        self.pop = np.log1p(np.asarray(split.train.sum(axis=0)).ravel().astype(float))
        blocked_by_all = set(self.cases[0].blocked)
        total = self.pop.sum()
        self.pool_means = []
        for case in self.cases:
            blocked = set(case.blocked)
            if (len(blocked) != len(case.blocked) or not set(case.support) <= blocked
                    or case.targets & blocked or len(set(case.support)) != 10
                    or any(i < 0 or i >= len(self.pop) for i in blocked | case.targets)):
                raise ValueError("invalid evaluation partition")
            blocked_by_all.intersection_update(blocked)
            size = len(self.pop) - len(blocked)
            self.pool_means.append((total - self.pop[list(blocked)].sum()) / size if size else None)
        self.catalog_size = len(self.pop) - len(blocked_by_all)

    def measure(self, model, budget):
        scores, latencies, ils, bias = [], [], [], []
        covered = set()
        empty = missing = fallback = 0
        for case, pool_mean in zip(self.cases, self.pool_means):
            start = perf_counter()
            ranked, prediction = predict(model, case, budget)
            latencies.append((perf_counter() - start) * 1000)
            missing += prediction.unknown
            fallback += prediction.fallback
            empty += not ranked
            covered.update(ranked)
            if ranked:
                bias.append(self.pop[ranked].mean() - pool_mean)
            distance = diversity(ranked, self.genres)
            if distance is not None:
                ils.append(distance)
            measured = relevance(ranked, case.targets)
            if measured is not None:
                scores.append(measured)
        n = len(self.cases)
        ndcg, recall, hit = np.asarray(scores, dtype=float).reshape(-1, 3).T
        low, high = interval(ndcg)
        return {
            "feedback_budget": budget, "n_users": n, "n_labeled": len(scores),
            "without_labels": n - len(scores), "ndcg_at_10": average(ndcg),
            "recall_at_10": average(recall), "hit_rate_at_10": average(hit),
            "coverage_at_10": len(covered) / self.catalog_size if self.catalog_size else None,
            "diversity_at_10": average(ils), "popularity_bias": average(bias),
            "empty_result_rate": empty / n, "profile_fallback_rate": fallback / n,
            "unknown_item_fallback_rate": missing / (n * budget) if budget else None,
            "latency_p50_ms": float(np.percentile(latencies, 50)),
            "latency_p95_ms": float(np.percentile(latencies, 95)),
            "ndcg_ci_low": low, "ndcg_ci_high": high,
        }, ndcg


def select_als(split):
    validation = []
    for factors in FACTORS:
        start = perf_counter()
        model = fit("als", split, factors)
        elapsed = perf_counter() - start
        scores = [relevance(predict(model, c, 5)[0], c.targets)[0]
                  for c in split.validation if c.targets]
        if not scores:
            raise ValueError("no validation labels")
        validation.append((mean(scores), factors, model, elapsed))
    best = max(validation, key=lambda trial: (trial[0], -trial[1]))
    trials = [{"factors": f, "ndcg_at_10": v, "training_seconds": t}
              for v, f, _, t in validation]
    return best[2], best[1], best[3], trials


def evaluate(split):
    als, factors, als_time, trials = select_als(split)
    evaluator = Evaluator(split)
    results, observations = [], {}
    for name in MODELS:
        start = perf_counter()
        model = als if name == "als" else fit(name, split)
        elapsed = als_time if name == "als" else perf_counter() - start
        for budget in BUDGETS:
            row, observations[name, budget] = evaluator.measure(model, budget)
            if name in ("popularity", "random"):
                row["unknown_item_fallback_rate"] = None
            row.update(model=name, training_seconds=elapsed)
            results.append(row)
    for row in results:
        b = row["feedback_budget"]
        diff = observations[row["model"], b] - observations["als", b]
        low, high = interval(diff)
        row.update(ndcg_delta_vs_als=average(diff), delta_ci_low=low, delta_ci_high=high)
    return results, factors, trials
