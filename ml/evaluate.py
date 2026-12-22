"""Deterministic synthetic regression benchmark. Scores do not measure real utility."""

import json
from dataclasses import dataclass
from math import log2
from statistics import mean

from backend.domains import recommend_from
from backend.domains.media import Media, Provenance
from backend.domains.ranking import TagSimilarity, features, prior

BUDGETS = (0, 1, 3, 5, 10)


@dataclass(frozen=True)
class Observation:
    eligible: frozenset[str]
    relevant: frozenset[str]
    ranked: tuple[str, ...]


def metrics(rows: list[Observation], k: int = 10) -> dict:
    """Each observation represents one user. Missing positives do not count as misses."""
    if type(k) is not int or k < 1 or not rows:
        raise ValueError("positive cutoff and nonempty cohort required")
    eligible, covered = set(), set()
    ndcg, recall = [], []
    for row in rows:
        if not row.relevant <= row.eligible or not set(row.ranked) <= row.eligible:
            raise ValueError("ineligible label or result")
        if len(row.ranked) != len(set(row.ranked)):
            raise ValueError("duplicate recommendation")
        top = row.ranked[:k]
        eligible.update(row.eligible)
        covered.update(top)
        if not row.relevant:
            continue
        gains = [1 / log2(i + 2) for i, key in enumerate(top) if key in row.relevant]
        ideal = sum(1 / log2(i + 2) for i in range(min(k, len(row.relevant))))
        ndcg.append(sum(gains) / ideal)
        recall.append(len(gains) / len(row.relevant))
    return {
        "users": len(rows),
        "without_labels": len(rows) - len(ndcg),
        f"ndcg@{k}": mean(ndcg) if ndcg else None,
        f"recall@{k}": mean(recall) if recall else None,
        f"coverage@{k}": len(covered) / len(eligible) if eligible else None,
        "empty_rate": mean(not row.ranked for row in rows),
    }


def compare(
    candidates: tuple[Media, ...],
    cases: list[tuple[tuple[Media, ...], frozenset[str]]],
    *, domain: str, budget: int,
) -> dict:
    """Frozen candidate pool, disjoint support, one held-out set per synthetic user."""
    pool = frozenset(item.item_key for item in candidates)
    if len(pool) != len(candidates) or any(item.domain != domain for item in candidates):
        raise ValueError("expected unique candidates in the target domain")
    if budget not in BUDGETS:
        raise ValueError("unexpected feedback budget")
    results = {"prior": [], "jaccard": [], "tags_only": []}
    for history, relevant in cases:
        keys = {item.item_key for item in history}
        if len(keys) != len(history) or keys & pool or len(history) < budget:
            raise ValueError("invalid feedback partition")
        if any(item.domain != domain for item in history):
            raise ValueError("cross-domain feedback disabled")
        visible = history[:budget]
        interests = frozenset(tag for item in visible for tag in features(item))
        tags = frozenset(tag for item in visible for tag in item.tags)
        for name, strategy in (
            ("prior", prior),
            ("jaccard", TagSimilarity(interests)),
            ("tags_only", TagSimilarity(tags, lambda item: frozenset(item.tags))),
        ):
            hits = recommend_from(
                catalog=lambda: candidates, score=strategy, limit=10, excluded=[],
                filters={"domain": domain, "themes": []},
            )
            ranked = tuple(hit["item_key"] for hit in hits)
            results[name].append(Observation(pool, relevant, ranked))
    return {name: metrics(rows) for name, rows in results.items()}


def synthetic(domain: str):
    """Fixed examples for plumbing checks only. No randomness, files or learned weights."""
    def item(index: int, tag: int) -> Media:
        return Media(
            item_key=f"{domain}:synthetic:{index}", title=f"样本 {index}",
            provenance=Provenance("benchmark-v1"), tags=(f"标签{tag}",),
            themes=(f"主题{index % 3}",), quality_prior=(index % 7) / 7,
        )

    pool = tuple(item(i, i % 4) for i in range(20))
    cases = []
    for user, targets in enumerate(((4, 12), (1, 18), (7, 11), (2, 16))):
        history = tuple(item(20 + user * 10 + i, (user + i // 4) % 4) for i in range(10))
        cases.append((history, frozenset(pool[i].item_key for i in targets)))
    return pool, cases


def benchmark() -> dict:
    report = {"fixture": "synthetic-v1", "cutoff": 10, "domains": {}}
    for domain in ("anime", "movie"):
        pool, cases = synthetic(domain)
        report["domains"][domain] = {
            str(n): compare(pool, cases, domain=domain, budget=n) for n in BUDGETS
        }
    return report


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, allow_nan=False))
