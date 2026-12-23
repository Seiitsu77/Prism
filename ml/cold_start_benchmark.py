"""Synthetic ordering stress tests. No user labels or relevance estimates."""

import argparse
import json
from itertools import combinations
from math import ceil
from statistics import mean
from time import perf_counter_ns

from backend.domains import recommend_from
from backend.domains.cold_start import ColdStart
from backend.domains.ranking import distinct_families
from ml.adapters import WikidataMovieAdapter
from ml.wikidata_fixture import SNAPSHOT, duration, film, year

LIMIT = 10


def catalog(order):
    adapter = WikidataMovieAdapter()
    items, prominent = [], set()
    for pos in range(500):
        i = pos if order == "clustered" else pos * 137 % 500
        genre = 17*i // 500
        claims = dict(P136=[f"Q{900200+genre}"], P577=[year(1950 + i % 75)],
                      P2047=[duration(75+i % 70)])
        if i % 8 < 4:
            claims["P179"] = [f"Q{940000 + i//8}"]
        if i % 23 == 0:
            del claims["P2047"]
        if i % 19 == 0:
            del claims["P577"]
        if i % 7 == 0:
            claims["P136"].append(f"Q{900200 + (genre+3)%17}")
        item = adapter.normalize(film(950000 + pos, **claims), snapshot=SNAPSHOT)
        if i % 5 == 0:
            prominent.add(item.item_key)  # Independent synthetic exposure flag.
        items.append(item)
    return items, frozenset(prominent)


def scenarios(items):
    excluded = [m.item_key for m in items[::13]]
    for cap in (None, 95, 120):
        for labels in ([], ["悬疑", "科幻", "喜剧"], ["动作", "犯罪", "战争"], ["恋爱"]):
            filters = dict(domain="movie", themes=labels)
            if cap:
                filters["max_minutes"] = cap
            yield filters, excluded if cap else []


def evaluate(order="clustered", repeats=10):
    if order not in ("clustered", "interleaved") or repeats < 1:
        raise ValueError("invalid benchmark options")
    items, prominent = catalog(order)
    by_key = {m.item_key: m for m in items}
    stats = {}
    for method in ("prior", "prior_distinct", "cold"):
        shown, violations, duplicates, returned = set(), 0, 0, 0
        times, distances, coverage, decades, exposure = [], [], [], [], []
        for filters, excluded in scenarios(items):
            themes = set(filters["themes"])
            cap = filters.get("max_minutes")

            def eligible(m):
                return (m.domain == filters["domain"] and m.item_key not in excluded
                        and (not cap or bool(m.minutes and m.minutes <= cap))
                        and (not themes or not themes.isdisjoint(m.genres + m.themes + m.tags)))

            valid = [m for m in items if eligible(m)]
            available = set().union(*(m.genres for m in valid))
            kwargs = {}
            if method == "prior_distinct":
                kwargs = {"rerank": distinct_families}
            elif method == "cold":
                policy = ColdStart(salt=json.dumps(filters, sort_keys=True), prominent_keys=prominent)
                kwargs = {"score": policy.score, "rerank": policy.rerank}
            args = dict(catalog=lambda: items, filters=filters, excluded=excluded, limit=LIMIT, **kwargs)
            result = recommend_from(**args)
            for _ in range(repeats):
                start = perf_counter_ns()
                rerun = recommend_from(**args)
                times.append((perf_counter_ns() - start)/1e6)
                if result != rerun:
                    raise AssertionError("unstable ordering")
            selected = [by_key[r["item_key"]] for r in result]
            returned += len(selected)
            capacity = (len(valid) if method == "prior" else
                        len({m.family_id or m.item_key for m in valid}))
            if len(selected) != min(LIMIT, capacity):
                raise AssertionError("incomplete list")
            shown.update(m.item_key for m in selected)
            violations += sum(not eligible(m) for m in selected)
            families = [m.family_id for m in selected if m.family_id]
            duplicates += len(families) - len(set(families))
            labels = [set(m.genres) for m in selected]
            coverage.append(len(set.union(*labels))/len(available))
            distances.append(mean(1-len(a & b)/len(a | b) for a, b in combinations(labels, 2)))
            decades.append(len({m.release_year//10 for m in selected if m.release_year}))
            exposure.append(mean(m.item_key in prominent for m in selected))
        times.sort()
        stats[method] = dict(scenarios=len(coverage), calls=len(times), returned=returned,
                             genre_coverage=mean(coverage),
                             catalog_coverage=len(shown)/len(items), diversity=mean(distances),
                             decades=mean(decades), prominent_exposure=mean(exposure),
                             franchise_duplicates=duplicates, violations=violations,
                             p50_ms=times[ceil(.5*len(times))-1], p95_ms=times[ceil(.95*len(times))-1])
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=10)
    args = parser.parse_args()
    print(json.dumps({k: evaluate(k, args.repeats) for k in ("clustered", "interleaved")}, indent=2))
