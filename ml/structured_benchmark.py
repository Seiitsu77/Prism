"""Fixed artificial profiles on the local v4 movies. Only aggregate output leaves memory."""

import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from statistics import mean
from time import perf_counter_ns

from app.catalog.media import to_media
from app.engine.adapter import EngineAdapter
from app.personalization.profile import TasteProfile
from app.personalization.scoring import TasteScore
from app.schemas import MovieFilters
from app.session import Signals
from backend.domains import recommend_from
from backend.domains.media import Media
from backend.domains.ranking import features, prior
from backend.domains.structured import StructuredTaste, recommend_movies

CATALOG = Path(__file__).resolve().parent / "raw/catalog-5000-v4/catalog.jsonl"
DIGEST = "4c8361373f026852f0a35a120edef1e36efd2a5bc128740f3fae3c573b8a06a2"
GROUPS = ("喜剧", "科幻", "恐怖", "纯喜剧", "双兴趣", "无类型", "缺辅助")
SEED = 2501
K = 10


def load():
    data = CATALOG.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("expected the approved v4 catalog")
    items = [to_media(dict(json.loads(line), relations=[])) for line in data.splitlines()]
    if len(items) != 5000 or len({m.item_key for m in items}) != len(items):
        raise ValueError("unexpected catalog size or duplicate keys")
    if any(m.domain != "movie" or m.quality_prior is not None or m.rating_count is not None
           or m.popularity is not None for m in items):
        raise ValueError("expected unrated movies")
    return sorted(items, key=lambda m: m.item_key)


def coverage(items):
    summary = {}
    for field in ("genres", "creators", "studios", "release_year", "minutes", "family_id"):
        values = [getattr(m, field) for m in items if getattr(m, field)]
        counts = Counter(v for x in values for v in (x if isinstance(x, tuple) else (x,)))
        summary[field] = [len(values), len(counts), sum(n >= 2 for n in counts.values())]
    return summary


@dataclass(frozen=True)
class Case:
    group: str
    number: int
    liked: tuple[Media, ...]
    targets: tuple[str, ...]
    hidden: tuple[str, ...] = ()
    hard: bool = False

    @property
    def filters(self):
        if self.hard:
            return dict(domain="movie", themes=["喜剧", "科幻"], max_minutes=120)
        return dict(domain="movie", themes=[])

    @property
    def avoided(self):
        return ("恐怖",) if self.hard else ()

    @property
    def excluded(self):
        return [*self.hidden, *(m.item_key for m in self.liked)]


def cases(items):
    for index, group in enumerate(GROUPS):
        rng = random.Random(SEED + index)
        if group in GROUPS[:3]:
            pool = [m for m in items if group in m.genres][:50]
        elif group == "纯喜剧":
            pool = [m for m in items if m.genres == ("喜剧",)][:50]
            first = rng.sample(pool, 20)
        elif group == "双兴趣":
            comedy = [m for m in items if "喜剧" in m.genres and "科幻" not in m.genres]
            sci = [m for m in items if "科幻" in m.genres and "喜剧" not in m.genres]
        elif group == "无类型":
            pool = [m for m in items if not m.genres]
        else:
            pool = [m for m in items if "喜剧" in m.genres and (not m.studios or not m.minutes)]
        for number in range(20):
            targets = ("喜剧",)
            if group in GROUPS[:3]:
                liked = pool[:5] if not number else rng.sample(pool, 5)
                targets = (group,)
            elif group == "纯喜剧":
                liked = [first[number], *rng.sample([m for m in pool if m != first[number]], 4)]
            elif group == "双兴趣":
                a, b, c = rng.sample(comedy, 3)
                d, e = rng.sample(sci, 2)
                liked = [a, d, b, e, c]
                targets = ("喜剧", "科幻")
            else:
                liked = rng.sample(pool, 5)
                if group == "无类型":
                    targets = ()
            for n in (1, 3, 5):
                yield Case(group, number, tuple(liked[:n]), targets[:n])
    for number in range(20):
        yield Case("冷启动", number, (), ())


def eligible(case, items):
    hidden = set(case.excluded)
    for m in items:
        if m.item_key in hidden or m.domain != "movie":
            continue
        if case.hard and (not m.minutes or m.minutes > 120 or "恐怖" in features(m)
                          or features(m).isdisjoint(("喜剧", "科幻"))):
            continue
        yield m


def labels(case):
    taste = TasteProfile.build(Signals(liked=tuple(m.item_key for m in case.liked)),
                               case.liked).within("movie")
    return TasteScore(taste) if taste.support else prior


def run(method, case, items):
    options = dict(filters=case.filters, limit=K, excluded=case.excluded)
    if method == "A":
        # The SQL layer normally removes unknown and explicitly avoided labels.
        pool = items
        if case.avoided:
            pool = [m for m in items if features(m) and features(m).isdisjoint(case.avoided)]
        return recommend_from(catalog=lambda: pool, score=labels(case), **options)
    return recommend_movies(catalog=lambda: items, liked=case.liked, avoided=case.avoided,
                            seed=str(SEED + case.number), diversify=method == "C", **options)


def raw_ties(case, pool):
    if not case.liked:
        return dict.fromkeys(("A", "D"), len(pool))

    def ties(score):
        scores = [score(m).value for m in pool]
        return scores.count(max(scores))

    structured = ties(StructuredTaste(case.liked).score)
    return {"A": ties(labels(case)), "B": structured, "C": structured}


def ild(items):
    pairs = [1 - len(a & b) / len(a | b)
             for a, b in combinations([set(m.genres) for m in items if m.genres], 2)]
    return mean(pairs) if pairs else None


@dataclass(frozen=True)
class Stats:
    case: Case
    keys: frozenset[str]
    ties: int
    hit: float | None
    both: bool | None
    diversity: float | None
    decades: int
    repeats: int
    violations: int
    ms: float


def observe(case, records, allowed, by_key, ties, ms):
    # Check the actual wire contract independently of the timed ranking code.
    adapter = EngineAdapter(lambda **kwargs: records)
    adapter.recommend(MovieFilters(**case.filters), K, case.excluded)
    if len(records) != K:
        raise ValueError("unexpected short slate")
    keys = frozenset(row["item_key"] for row in records)
    selected = [by_key[row["item_key"]] for row in records]
    families = [(m.domain, m.source, m.family_id) for m in selected if m.family_id]
    hits = [set(case.targets).intersection(m.genres) for m in selected]
    return Stats(case, keys, ties, sum(map(bool, hits)) / K if case.targets else None,
                 set(case.targets) == set().union(*hits) if len(case.targets) == 2 else None,
                 ild(selected), len({m.release_year // 10 for m in selected if m.release_year}),
                 len(families) - len(set(families)), len(keys - allowed), ms)


def summary(rows):
    def avg(values):
        valid = [x for x in values if x is not None]
        return round(mean(valid), 6) if valid else None

    groups = defaultdict(list)
    for row in rows:
        groups[row.case.group, len(row.case.liked)].append(row.keys)
    overlap = avg(len(a & b) / K for group in groups.values() for a, b in combinations(group, 2))
    times = sorted(r.ms for r in rows)
    n = len(rows)
    return dict(n=n, overlap=overlap, ties=avg(r.ties for r in rows),
                hit=avg(r.hit for r in rows), both=avg(r.both for r in rows),
                ild=avg(r.diversity for r in rows), known=sum(r.diversity is not None for r in rows),
                eras=avg(r.decades for r in rows), distinct=len(set().union(*(r.keys for r in rows))),
                repeat=sum(r.repeats for r in rows) / (K*n),
                violation=sum(r.violations for r in rows) / (K*n),
                p50=round(times[math.ceil(n*0.50)-1], 3), p95=round(times[math.ceil(n*0.95)-1], 3))


def main():
    items = load()
    by_key = {m.item_key: m for m in items}
    profiles = list(cases(items))
    warm = profiles[1]
    for method in "ABC":
        run(method, warm, items)
    run("D", profiles[-1], items)
    results = defaultdict(list)
    for index, case in enumerate(profiles):
        methods = "ABC" if case.liked else "AD"
        shift = index % len(methods)
        timed = {}
        for method in methods[shift:] + methods[:shift]:
            start = perf_counter_ns()
            records = run(method, case, items)
            timed[method] = records, (perf_counter_ns() - start) / 1e6
        pool = list(eligible(case, items))
        allowed = {m.item_key for m in pool}
        ties = raw_ties(case, pool)
        for method, (records, ms) in timed.items():
            row = observe(case, records, allowed, by_key, ties[method], ms)
            if row.violations or (method != "A" and row.repeats):
                raise ValueError("constraint or family violation")
            results[method].append(row)
            if not case.liked and method == "D" and run(method, case, items) != records:
                raise ValueError("cold replay mismatch")

    hard = defaultdict(list)
    for case in profiles:
        if case.group != "双兴趣" or len(case.liked) != 3:
            continue
        for liked, methods in ((case.liked, "ABC"), ((), "AD")):
            base = Case("约束", case.number, liked, case.targets if liked else (), hard=True)
            pool = list(eligible(base, items))
            hidden = tuple(m.item_key for m in pool[case.number:case.number+2])
            constrained = Case("约束", case.number, liked, base.targets, hidden, True)
            allowed = {m.item_key for m in eligible(constrained, items)}
            for method in methods:
                records = run(method, constrained, items)
                row = observe(constrained, records, allowed, by_key, 0, 0)
                if row.violations or (method != "A" and row.repeats):
                    raise ValueError("constrained query violation")
                hard[method].append(row)

    report = {}
    first_three = {}
    for method, rows in results.items():
        for budget in (0, 1, 3, 5, None):
            subset = [r for r in rows if (len(r.case.liked) == budget if budget is not None
                                          else bool(r.case.liked))]
            if not subset:
                continue
            report[f"{method}/{budget if budget is not None else 'all'}"] = summary(subset)
            if budget:
                for group in GROUPS:
                    group_rows = [r for r in subset if r.case.group == group]
                    report[f"{method}/{budget}/{group}"] = summary(group_rows)
                    if budget == 3 and group in GROUPS[:3]:
                        first_three[f"{method}/{group}"] = group_rows[0].ties
    print(json.dumps(dict(coverage=coverage(items), first_three=first_three,
                          constrained={k: [len(v), sum(r.violations for r in v),
                                           sum(r.repeats for r in v)] for k, v in hard.items()},
                          report=report), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
