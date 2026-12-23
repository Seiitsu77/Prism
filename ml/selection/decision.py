"""Preregistered quality objectives and engineering limits at budget five."""

from .scoring import ALS


def relative(value, reference):
    if value is None or not reference:
        return None
    return (value - reference) / reference


def decide(rows):
    primary = {r["model"]: r for r in rows if r["feedback_budget"] == 5}
    ref = primary[ALS]
    checks = {}
    for name, r in primary.items():
        objectives = {
            "ndcg": r["ndcg_at_10"] >= 1.05 * ref["ndcg_at_10"],
            "recall": r["recall_at_10"] >= 1.05 * ref["recall_at_10"],
            "hit": r["hit_rate_at_10"] >= ref["hit_rate_at_10"],
            "paired": (r["delta_vs_reference_ci_low"] or 0) > 0,
            "personalization": (r["personalization_relative"] or 0) >= .05,
        }
        guards = {
            "diversity": (ref["diversity_at_10"] is not None and r["diversity_at_10"] is not None
                          and r["diversity_at_10"] >= ref["diversity_at_10"] - .02),
            "head": r["top_1pct_exposure_at_10"] <= ref["top_1pct_exposure_at_10"] + .02,
            "coverage": r["coverage_at_10"] >= .90 * ref["coverage_at_10"],
            "latency": r["latency_p95_ms"] <= 25,
        }
        for k in ("tail_ndcg_at_10", "novelty_at_10"):
            guards[k] = (r[k] is not None and r[k] >= .95 * ref[k]) if ref[k] else None
        checks[name] = dict(objectives=objectives, guards=guards,
                            passes=all(objectives.values()) and all(guards.values()))
    winners = [m for m in primary if checks[m]["passes"]]
    choice = min(winners, key=lambda m: (-primary[m]["ndcg_at_10"],
                                         primary[m]["latency_p95_ms"], m), default=ALS)
    frontier = [m for m, a in primary.items() if not any(
        b["latency_p95_ms"] <= a["latency_p95_ms"] and b["ndcg_at_10"] >= a["ndcg_at_10"]
        and (b["latency_p95_ms"] < a["latency_p95_ms"] or b["ndcg_at_10"] > a["ndcg_at_10"])
        for b in primary.values())]
    return dict(selected=choice, fallback=not winners, checks=checks, pareto=frontier)
