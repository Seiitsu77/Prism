"""Aggregate only. Targets are consumed after all request rankings have been finalized."""

from collections import defaultdict
from itertools import combinations

import numpy as np

from ml.benchmark.evaluation import average, diversity, interval
from ml.benchmark.split import BUDGETS
from ml.diagnostics.metrics import DEPTHS, PopularityGroups, diagnostics
from ml.research.comparison import deltas
from ml.research.selection import evaluator
from .pipeline import recommend
from .retrieval import ALS, BGE, MEAN, TF, TOP2, channels


class Overlap:
    def __init__(self, names):
        self.names = names
        self.sim = defaultdict(list)
        self.unique = defaultdict(int)
        self.retained = defaultdict(int)
        self.targets = 0

    def add(self, outputs, targets):
        self.targets += len(targets)
        for k in DEPTHS:
            lists = {n: set(outputs[n].ids[:k].tolist()) for n in self.names}
            kept = set(outputs["weighted"].ids[:k].tolist())
            for a, b in combinations(lists, 2):
                union = lists[a] | lists[b]
                if union:
                    self.sim[k, a, b].append(len(lists[a] & lists[b]) / len(union))
            for name, items in lists.items():
                unique = (targets & items).difference(*(v for n, v in lists.items() if n != name))
                self.unique[k, name] += len(unique)
                self.retained[k, name] += len(unique & kept)

    def report(self):
        return {
            "target_pairs": self.targets,
            "jaccard": [dict(depth=k, a=a, b=b, mean=average(v))
                        for (k, a, b), v in self.sim.items()],
            "unique": [dict(depth=k, channel=n, count=v, retained=self.retained[k, n],
                            fraction=v / self.targets if self.targets else None)
                       for (k, n), v in self.unique.items()],
        }


class Aggregate:
    def __init__(self):
        self.latency = []
        self.samples = []
        self.coverage = set()
        self.exposures = np.zeros((4, 3), dtype=np.int64)
        self.bias = []
        self.diversity = []
        self.empty = self.fallback = self.missing = 0

    def add(self, result, targets, group, judge, mean):
        self.last = result
        self.latency.append((result.retrieval_ms, result.total_ms))
        self.fallback += result.fallback
        self.missing += result.unknown or 0
        ids = result.ids
        ten = ids[:10].tolist()
        self.empty += not ten
        self.coverage.update(ten)
        if ten:
            self.bias.append(judge.pop[ten].mean() - mean)
        dist = diversity(ten, judge.genres)
        if dist is not None:
            self.diversity.append(dist)
        labels = group[ids]
        for i, k in enumerate((10, *DEPTHS)):
            self.exposures[i] += np.bincount(labels[:k], minlength=3)
        sample = diagnostics(ids.tolist(), targets)
        if sample is not None:
            self.samples.append(sample)

    def finish(self, name, budget, catalog_size, costs, boosters):
        r = self.last
        n = len(self.latency)
        columns = {key: np.array([s[key] for s in self.samples]) for key in self.samples[0]}
        row = {k: average(v) for k, v in columns.items()}
        for k, counts in zip((10, *DEPTHS), self.exposures):
            total = int(counts.sum())
            for key, count in zip(("top_1pct", "top_10pct", "long_tail"),
                                  (counts[0], counts[:2].sum(), counts[2])):
                row[f"{key}_exposure_at_{k}"] = float(count / total) if total else None
        timings = np.percentile(self.latency, [50, 95], axis=0)
        lo, hi = interval(columns["ndcg_at_10"])
        # Shared arrays count once. All ablated boosters use identical feature extraction.
        deps = {BGE if k in (TOP2, MEAN) else k for k in r.sources}
        stages = [costs[k] for k in sorted(deps)]
        if r.ranker:
            stages.append(boosters[r.ranker])
        for key in ("training_seconds", "model_size_mb"):
            row[key] = sum(stage[key] for stage in stages)
        for key in ("peak_memory_mb", "peak_vram_mb"):
            row[key] = max((s[key] for s in stages if s[key] is not None), default=None)
        row.update(model=name, feedback_budget=budget, n_users=n, n_labeled=len(self.samples),
                   without_labels=n-len(self.samples), model_family=r.family,
                   uses_population_interactions=r.family != "content",
                   ndcg_ci_low=lo, ndcg_ci_high=hi,
                   coverage_at_10=len(self.coverage) / catalog_size if catalog_size else None,
                   diversity_at_10=average(self.diversity), popularity_bias=average(self.bias),
                   empty_result_rate=self.empty / n, profile_fallback_rate=self.fallback / n,
                   unknown_item_fallback_rate=(self.missing / (n * budget)
                                               if budget and r.unknown is not None else None),
                   retrieval_p50_ms=float(timings[0, 0]), retrieval_p95_ms=float(timings[1, 0]),
                   latency_p50_ms=float(timings[0, 1]), latency_p95_ms=float(timings[1, 1]))
        return row, columns


def comparisons(samples):
    pairs = [("weighted", ALS), ("quota", ALS), ("rrf", ALS), ("ltr", "weighted"),
             ("ltr", ALS), ("ltr", "ltr_als_pool"), ("ltr_mmr", "ltr"),
             ("content_mmr", "content_weighted"), ("content_weighted", BGE),
             ("content_quota", BGE), ("content_rrf", BGE), (TOP2, BGE)]
    pairs.extend(("ltr", k) for k in samples if k.startswith("ltr_no_"))
    pairs.extend(("weighted", k) for k in samples if k.startswith("without_"))
    result = []
    for a, b in pairs:
        if a not in samples or b not in samples:
            continue
        for key in ("ndcg_at_10", "recall_at_10", "recall_at_200", "oracle_ndcg_at_10_from_200"):
            delta = samples[a][key] - samples[b][key]
            lo, hi = interval(delta)
            result.append(dict(model=a, baseline=b, feedback_budget=5, metric=key,
                               delta=average(delta), ci_low=lo, ci_high=hi))
    return result


def evaluate(split, base, models, boosts):
    judge = evaluator(split)
    group = PopularityGroups(judge.pop).group
    overlap = Overlap(channels(base.rec is not None))
    rows, obs, primary = [], {}, {}
    for budget in BUDGETS:
        results = defaultdict(Aggregate)
        for case, mean in zip(judge.cases, judge.pool_means):
            output = recommend(base, models, case.user, case.prefix(budget), case.blocked)
            for name, result in output.items():
                if len(result.ids) != min(200, len(split.movies) - len(case.blocked)):
                    raise ValueError("unequal pool budget")
                results[name].add(result, case.targets, group, judge, mean)
            if budget == 5:
                overlap.add(output, case.targets)
        for name, agg in results.items():
            row, columns = agg.finish(name, budget, judge.catalog_size, base.cost, boosts)
            rows.append(row)
            obs[name, budget] = columns["ndcg_at_10"]
            if budget == 5:
                primary[name] = columns
        print("evaluated budget", budget, flush=True)
    deltas(rows, obs)
    return dict(results=rows, primary_comparisons=comparisons(primary), overlap=overlap.report())
