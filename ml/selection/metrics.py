"""Request-level observations are averaged in memory. Export aggregates only."""

import numpy as np

from ml.benchmark.evaluation import average, diversity, interval, relevance
from ml.benchmark.split import SEED
from ml.diagnostics.metrics import PopularityGroups
from ml.research.selection import evaluator
from .controls import SEEDS, recipients, sample_pairs
from .decision import relative
from .scoring import ALS, BGE, FAMILY, POP, predict, rank, remask


def novelty(counts):
    counts = np.asarray(counts, dtype=float)
    return -np.log2((counts + 1) / (counts.sum() + len(counts)))


def tail_relevance(top, targets, groups):
    tail = {i for i in targets if groups[i] == 2}
    return (relevance(top, tail)[0] if tail else None), len(tail)


def dissimilarity(tops, profiles, pairs):
    lists = [set(top) for top in tops]
    strata = {"shared": [], "disjoint": []}
    distances = []
    for i, j in pairs:
        union = lists[i] | lists[j]
        if not union:
            continue
        d = 1 - len(lists[i] & lists[j]) / len(union)
        distances.append(d)
        if profiles[i]:
            key = "disjoint" if profiles[i].isdisjoint(profiles[j]) else "shared"
            strata[key].append(d)
    result = dict(dissimilarity_at_10=average(distances), user_pairs=len(distances))
    for key, values in strata.items():
        result[key + "_pairs"] = len(values)
        result[key + "_dissimilarity_at_10"] = average(values)
    return result


def ratio_interval(real, shuffled):
    if len(real) < 2 or not shuffled.mean():
        return None, None
    rng = np.random.default_rng(SEED)
    draws = []
    for _ in range(20):
        indices = rng.integers(len(real), size=(100, len(real)))
        denom = shuffled[indices].mean(axis=1)
        if np.any(denom == 0):
            return None, None
        draws.extend(real[indices].mean(axis=1) / denom - 1)
    return tuple(map(float, np.percentile(draws, [2.5, 97.5])))


def paired(real, baseline, key):
    diff = real - baseline
    lo, hi = interval(diff)
    return {key: average(diff), key + "_ci_low": lo, key + "_ci_high": hi}


def personalization(real, controls, popularity, labeled, budget):
    # The statistical unit is a recipient, never a donor assignment or a seed.
    valid = np.array([len(x) for x in controls], dtype=int)
    ok = (valid > 0) & labeled
    matched = real[ok[labeled]]
    shuffled = np.array([(x[0] if min(x) == max(x) else np.mean(x))
                         for x, keep in zip(controls, ok) if keep], dtype=float)
    low, high = ratio_interval(matched, shuffled)
    row = dict(shuffle_users=int(ok.sum()), shuffle_pairs=int(valid[labeled].sum()),
               vetoed_pairs=int(len(SEEDS)*len(real) - valid[labeled].sum()) if budget else 0,
               matched_ndcg_at_10=average(matched), shuffled_ndcg_at_10=average(shuffled),
               personalization_relative=relative(average(matched), average(shuffled)),
               personalization_relative_ci_low=low, personalization_relative_ci_high=high)
    row.update(paired(matched, shuffled, "personalization_gain"))
    row.update(paired(real, popularity, "ndcg_delta_vs_popularity"))
    return row


def summarize(name, outputs, budget, judge, group, bits, profiles, pairs):
    tops = [o.top for o in outputs]
    quality, tail_scores, tail_count = [], [], 0
    bias, distances, information = [], [], []
    covered = set()
    exposures = np.zeros(3, dtype=int)
    for case, top, pool_mean in zip(judge.cases, tops, judge.pool_means):
        if len(set(top)) != len(top) or set(top).intersection(case.blocked):
            raise ValueError("invalid top ten")
        covered.update(top)
        if top:
            exposures += np.bincount(group[top], minlength=3)
            bias.append(judge.pop[top].mean() - pool_mean)
            information.append(bits[top].mean())
        distance = diversity(top, judge.genres)
        if distance is not None:
            distances.append(distance)
        metrics = relevance(top, case.targets)
        if metrics:
            quality.append(metrics)
        tail, count = tail_relevance(top, case.targets, group)
        if count:
            tail_scores.append(tail)
            tail_count += count
    ndcg, recall, hit = np.asarray(quality).T
    lo, hi = interval(ndcg)
    tlo, thi = interval(np.asarray(tail_scores))
    n = len(tops)
    total = int(exposures.sum())
    times = np.percentile([(o.candidate_ms, o.total_ms) for o in outputs], [50, 95], axis=0)
    unknown = sum(o.unknown or 0 for o in outputs)
    row = dict(model=name, feedback_budget=budget, model_family=FAMILY[name],
               uses_population_interactions=name != BGE, personalized=name != POP,
               n_users=n, n_labeled=len(quality), without_labels=n-len(quality),
               ndcg_at_10=average(ndcg), recall_at_10=average(recall), hit_rate_at_10=average(hit),
               ndcg_ci_low=lo, ndcg_ci_high=hi, coverage_at_10=len(covered)/judge.catalog_size,
               diversity_at_10=average(distances), popularity_bias=average(bias),
               tail_ndcg_at_10=average(tail_scores), tail_users=len(tail_scores),
               tail_positives=tail_count, tail_ci_low=tlo, tail_ci_high=thi,
               novelty_at_10=average(information), empty_result_rate=sum(not t for t in tops)/n,
               profile_fallback_rate=sum(o.fallback for o in outputs)/n,
               unknown_item_fallback_rate=(unknown/(budget*n)
                                           if budget and outputs[0].unknown is not None else None),
               retrieval_p50_ms=float(times[0, 0]), retrieval_p95_ms=float(times[1, 0]),
               latency_p50_ms=float(times[0, 1]), latency_p95_ms=float(times[1, 1]),
               ndcg_delta_vs_als=None, delta_ci_low=None, delta_ci_high=None)
    for key, count in zip(("top_1pct", "middle", "long_tail"), exposures):
        row[key + "_exposure_at_10"] = int(count) / total if total else None
    row["top_10pct_exposure_at_10"] = int(sum(exposures[:2])) / total if total else None
    row.update(dissimilarity(tops, profiles, pairs))
    return row, ndcg, np.asarray(tail_scores)


def evaluate(split, base, knn, ranker, costs, models, budgets):
    judge = evaluator(split)
    group = PopularityGroups(judge.pop).group
    bits = novelty(base.counts)
    cases = judge.cases
    labeled = np.array([bool(c.targets) for c in cases])
    pairs = sample_pairs(len(cases))
    rows = []
    for budget in budgets:
        assignments = recipients(cases, budget)
        outputs = {name: [] for name in models}
        controls = {name: [[] for _ in cases] for name in models}
        profiles = [set(c.prefix(budget)) for c in cases]
        for case, recipients_i in zip(cases, assignments):
            prefix = case.prefix(budget)
            scores = predict(base, knn, case.user, prefix, case.blocked, models)
            for name, out in rank(scores, models, prefix, judge.genres, ranker).items():
                outputs[name].append(out)
            for i in recipients_i:
                target = cases[i]
                if not labeled[i]:
                    continue
                shifted = remask(scores, target.user, target.blocked)
                for name, out in rank(shifted, models, prefix, judge.genres, ranker).items():
                    controls[name][i].append(relevance(out.top, target.targets)[0])
        values = {k: summarize(k, v, budget, judge, group, bits, profiles, pairs)
                  for k, v in outputs.items()}
        for name, (row, ndcg, tails) in values.items():
            diff = ndcg - values[ALS][1]
            low, high = interval(diff)
            row.update(ndcg_delta_vs_reference=average(diff),
                       delta_vs_reference_ci_low=low, delta_vs_reference_ci_high=high)
            row.update(paired(tails, values[ALS][2], "tail_delta_vs_reference"))
            row.update(personalization(ndcg, controls[name], values[POP][1], labeled, budget))
            row.update(costs[name])
            rows.append(row)
        print("evaluated budget", budget, flush=True)
    return rows
