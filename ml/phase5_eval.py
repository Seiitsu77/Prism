"""Deterministic synthetic mechanism checks. No catalog, model, database or network input."""

import argparse
import json
from collections import Counter
from itertools import combinations
from math import ceil, log2
from random import Random
from statistics import mean
from time import perf_counter

from backend.domains.evidence_v3 import Annotation, project
from backend.domains.media import Media, Provenance
from backend.domains.semantic_v3 import ExactVectors, experiment

SNAPSHOT = "synthetic-p5-1"
BUDGETS = (0, 1, 3, 5, 10)
ARMS = {
    "structured": (None, 0, False), "semantic": ("semantic", 1, False),
    "hybrid": ("semantic", .5, False), "hybrid_mmr": ("semantic", .5, True),
    "cf": ("cf", 1, False), "quarter": ("semantic", .25, False),
    "three_quarters": ("semantic", .75, False),
}
THEMES = ("rescue", "memory", "homecoming", "trust", "discovery", "rivalry", "loss", "justice")
SETTINGS = ("island", "city", "orbit", "forest")
GENRES = ("drama", "mystery", "adventure", "comedy")


def fixture(size=160, users=40):
    """Separate pools for history, candidates and reference movies. Latent tastes generate targets."""
    rng = Random(501)
    catalog, references, topics, vectors, annotations = [], [], {}, {}, {}
    for i in range(size + 80):
        topic = i % len(THEMES)
        # Independently noisy manifestations of a latent topic. No relevance labels in either index.
        genre = topic % 4 if rng.random() < .55 else rng.randrange(4)
        theme = topic if rng.random() < .70 else rng.randrange(8)
        setting = rng.choice(SETTINGS)
        description = f"{THEMES[theme]} in the {setting}" if rng.random() > .12 else None
        key = f"movie:synthetic:p{i}"
        movie = Media(item_key=key, title=f"Fixture {i}", description=description,
                      provenance=Provenance(SNAPSHOT, ("description",)),
                      genres=(GENRES[genre],) if rng.random() > .10 else (),
                      release_year=rng.randrange(1970, 2026), minutes=rng.randrange(70, 160),
                      creators=(f"author-{rng.randrange(80)}",), studios=(f"studio-{rng.randrange(24)}",),
                      family_id=f"pair-{i // 2}" if i % 10 < 2 and i < size else None)
        (catalog if i < size else references).append(movie)
        topics[key] = topic
        if description:
            # A small, auditable bag of words, deliberately no pretrained language understanding.
            words = description.split()
            vectors[key] = tuple(int(w in words) for w in THEMES + SETTINGS)
            annotations[key] = tuple(Annotation(key, SNAPSHOT, dim, words[n], "extracted",
                                                f"description.word-{n}", "fixture-parser-1")
                                     for dim, n in (("theme", 0), ("setting", 3)))

    def pool(items, t):
        return [m for m in items if topics[m.item_key] == t]

    history = Random(502)
    by_topic = [pool(catalog + references, t) for t in range(8)]
    cohort = [{m.item_key for m in history.sample(by_topic[u % 8], 10)
               + history.sample(catalog + references, 4)} for u in range(80)]
    counts = Counter(key for person in cohort for key in person)
    columns = {k: tuple(int(k in person) for person in cohort) for k in sorted(counts)}
    indexes = {"semantic": ExactVectors(SNAPSHOT, "fixture-bow-1", "semantic", vectors),
               "cf": ExactVectors(SNAPSHOT, "fixture-item-cos-1", "cf", columns)}
    people = []
    test = Random(503)
    for u in range(users):
        a, b = u % 8, (u + 3) % 8 if u % 3 else u % 8
        liked = test.sample(pool(references, a), 10)
        if a != b:
            liked[1::2] = test.sample(pool(references, b), 5)
        target = {m.item_key for m in catalog if topics[m.item_key] in (a, b)}
        people.append((liked, target))
    return catalog, people, indexes, annotations, counts


def relevance(keys, targets):
    if not targets:
        raise ValueError("empty holdout")
    def gain(i):
        return 1 / log2(i + 2)
    hits = [i for i, key in enumerate(keys[:10]) if key in targets]
    ideal = sum(gain(i) for i in range(min(len(targets), 10)))
    return sum(gain(i) for i in hits) / ideal, len(hits) / len(targets)


def diversity(items):
    labels = [set(m.genres) for m in items if m.genres]
    pairs = [1 - len(a & b) / len(a | b) for a, b in combinations(labels, 2)]
    return mean(pairs) if pairs else None


def content_match(evidence):
    return any(c["relation"] == "shared" and "uncertain" not in c["confidence"]
               for c in evidence["comparisons"])


def grounded(evidence):
    # Do not count cosine, inference, filters, year/minutes alone, or exploration.
    return any(f.get("shared") for f in evidence["ranking"]["factors"]) or content_match(evidence)


def percentile(times, fraction):
    return sorted(times)[ceil(len(times) * fraction) - 1]


def paired_interval(deltas):
    rng = Random(504)
    means = [mean(rng.choices(deltas, k=len(deltas))) for _ in range(1000)]
    return [round(percentile(means, q), 4) for q in (.025, .975)]


def evaluate(size=160, users=40, arms=ARMS, budgets=BUDGETS):
    catalog, people, indexes, marks, counts = fixture(size, users)
    keys = frozenset(m.item_key for m in catalog)
    total = sum(counts[k] for k in keys) + len(keys)
    for budget in budgets:
        baseline = None
        for name, (kind, share, diversify) in arms.items():
            covered, ndcg, recalls, ild, novelty, times = set(), [], [], [], [], []
            explained = content = cold = slots = 0
            for history, target in people:
                liked = history[:budget]
                start = perf_counter()
                slate = experiment(catalog=catalog, snapshot=SNAPSHOT, liked=liked, excluded=[],
                                   filters={"domain": "movie", "themes": []}, channel=indexes.get(kind),
                                   share=share, diversify=diversify)
                shown = [d.item for d in slate.decisions]
                proof = project(slate, snapshot=SNAPSHOT, allowed_keys=keys.union(slate.likes),
                                active_likes=frozenset(m.item_key for m in liked),
                                annotations=(a for m in liked + shown for a in marks.get(m.item_key, ())))
                times.append(1000 * (perf_counter() - start))
                returned = [m.item_key for m in shown]
                families = [m.family_id for m in shown if m.family_id]
                if (len(set(returned)) != len(returned) or len(families) != len(set(families))
                        or not keys.issuperset(returned) or not keys.isdisjoint(slate.likes)):
                    raise AssertionError("invalid evaluation pool")
                n, r = relevance(returned, target)
                ndcg.append(n)
                recalls.append(r)
                covered.update(returned)
                distance = diversity(shown)
                if distance is not None:
                    ild.append(distance)
                novelty.extend(-log2((counts[k] + 1) / total) for k in returned)
                explained += sum(map(grounded, proof))
                content += sum(map(content_match, proof))
                slots += len(proof)
                cold += slate.selection == "cold-start-1"
            if name == "structured":
                baseline = ndcg
            metrics = dict(ndcg=mean(ndcg), recall=mean(recalls), coverage=len(covered) / size,
                           diversity=mean(ild) if ild else None, novelty=mean(novelty) if novelty else None,
                           evidence=explained / slots if slots else None,
                           content=content / slots if slots else None,
                           p50=percentile(times, .50), p95=percentile(times, .95))
            yield dict(budget=budget, arm=name, requests=users, slots=slots, cold=cold, ild_n=len(ild),
                       **{k: round(v, 4) if v is not None else None for k, v in metrics.items()},
                       delta_ndcg_ci=paired_interval([n - b for n, b in zip(ndcg, baseline)]) if baseline else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scale", action="store_true", help="5000 synthetic movies, 10 likes and hybrid MMR")
    options = parser.parse_args()
    rows = evaluate(5000, 40, {"hybrid_mmr": ARMS["hybrid_mmr"]}, (10,)) if options.scale else evaluate()
    for row in rows:
        print(json.dumps(row, allow_nan=False))
