"""Evaluation-only, binary relevance. No model sees a candidate pool or its labels."""

from math import ceil, log2
from time import perf_counter

import numpy as np

from ml.benchmark.evaluation import average, diversity, interval, predict, relevance

DEPTHS = (50, 100, 200)
IDEAL = [sum(1 / log2(i + 2) for i in range(n)) for n in range(11)]
GROUPS = ("head", "middle", "tail")


def pool(values, blocked, depth=200):
    """Exact score-descending, ID-ascending prefix, including ties at the boundary."""
    if not np.isfinite(values).all():
        raise ValueError("nonfinite scores")
    k = min(len(values) - len(blocked), depth)
    if k <= 0:
        return []
    scores = values.copy()
    scores[list(blocked)] = -np.inf
    boundary = np.partition(scores, -k)[-k]
    above = np.flatnonzero(scores > boundary)
    tied = np.flatnonzero(scores == boundary)[:k - len(above)]
    ids = np.concatenate([above, tied])
    return ids[np.lexsort((ids, -scores[ids]))].tolist()


def diagnostics(ranked, targets):
    if not targets:
        return None
    actual, recall, hit = relevance(ranked, targets)
    result = dict(ndcg_at_10=actual, recall_at_10=recall, hit_rate_at_10=hit)
    denominator = IDEAL[min(len(targets), 10)]
    for k in DEPTHS:
        count = len(targets.intersection(ranked[:k]))
        oracle = IDEAL[min(count, 10)] / denominator
        result[f"recall_at_{k}"] = count / len(targets)
        result[f"hit_rate_at_{k}"] = float(count > 0)
        result[f"oracle_ndcg_at_10_from_{k}"] = oracle
        result[f"ranking_gap_from_{k}"] = oracle - actual
    return result


class PopularityGroups:
    """Micro recall within target popularity strata, distinct from macro recall."""
    def __init__(self, popularity):
        order = np.argsort(-popularity, kind="stable")
        self.group = np.full(len(order), 2, dtype=np.int8)
        self.group[order[:ceil(len(order) / 10)]] = 1
        self.group[order[:ceil(len(order) / 100)]] = 0
        self.counts = np.zeros((4, 3), dtype=np.int64)

    def add(self, ranked, targets):
        for counts, items in zip(self.counts, (targets, targets.intersection(ranked[:10]),
                                               targets.intersection(ranked), ranked[:10])):
            if items:
                counts += np.bincount(self.group[list(items)], minlength=3)

    def report(self):
        exposures = int(self.counts[3].sum())
        result = {}
        for name, values in zip(GROUPS, self.counts.T):
            targets, ten, two_hundred, shown = map(int, values)
            result[name] = dict(targets=targets, recall_at_10=ten / targets if targets else None,
                                recall_at_200=two_hundred / targets if targets else None,
                                exposure_at_10=shown / exposures if exposures else None)
        return result


def measure(judge, scorer, budget):
    latencies, distances, bias, observations = [], [], [], []
    covered = set()
    missing = fallback = empty = 0
    groups = PopularityGroups(judge.pop) if budget == 5 else None
    for case, pool_mean in zip(judge.cases, judge.pool_means):
        start = perf_counter()
        ten, prediction = predict(scorer, case, budget)
        latencies.append((perf_counter() - start) * 1000)
        ranked = pool(prediction.values, case.blocked)
        if ten != ranked[:10]:
            raise ValueError("diagnostic and benchmark ranks differ")
        if groups:
            groups.add(ranked, case.targets)
        sample = diagnostics(ranked, case.targets)
        if sample is not None:
            observations.append(sample)
        missing += prediction.unknown
        fallback += prediction.fallback
        empty += not ten
        covered.update(ten)
        if ten:
            bias.append(judge.pop[ten].mean() - pool_mean)
        distance = diversity(ten, judge.genres)
        if distance is not None:
            distances.append(distance)

    n = len(judge.cases)
    # The CLI requires at least one labeled validation user.
    columns = {key: np.array([s[key] for s in observations]) for key in observations[0]}
    ndcg = columns["ndcg_at_10"]
    low, high = interval(ndcg)
    row = dict(feedback_budget=budget, n_users=n, n_labeled=len(ndcg), without_labels=n-len(ndcg),
               ndcg_ci_low=low, ndcg_ci_high=high, diversity_at_10=average(distances),
               coverage_at_10=len(covered) / judge.catalog_size if judge.catalog_size else None,
               popularity_bias=average(bias), empty_result_rate=empty / n,
               profile_fallback_rate=fallback / n,
               unknown_item_fallback_rate=missing / (n * budget) if budget else None,
               latency_p50_ms=float(np.percentile(latencies, 50)),
               latency_p95_ms=float(np.percentile(latencies, 95)))
    row.update({k: average(v) for k, v in columns.items()})
    if groups:
        for k in DEPTHS:
            key = f"ranking_gap_from_{k}"
            row[key + "_ci_low"], row[key + "_ci_high"] = interval(columns[key])
    return row, ndcg, groups.report() if groups else None
