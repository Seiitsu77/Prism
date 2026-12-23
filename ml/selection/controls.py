"""Generate blind profile permutations and a disjoint post-selection user cohort."""

from dataclasses import replace

import numpy as np

from ml.benchmark.split import CUTOFF, cohort, split_hash

SEEDS = (23041, 23042, 23043, 23044, 23045)
PAIR_SEED = 23040


def derangement(n, seed, budget):
    if n < 2 or budget <= 0:
        raise ValueError("need distinct users with a visible profile")
    cycle = np.random.default_rng([seed, budget]).permutation(n)
    donor = np.empty_like(cycle)
    donor[cycle] = np.roll(cycle, -1)
    return donor


def recipients(cases, budget):
    """Reverse index for reusing raw scores. A veto can only remove a pair."""
    out = [[] for _ in cases]
    if not budget:
        return out
    prefixes = [case.prefix(budget) for case in cases]
    for seed in SEEDS:
        for i, donor in enumerate(derangement(len(cases), seed, budget)):
            if cases[i].targets.isdisjoint(prefixes[donor]):
                out[donor].append(i)
    return out


def sample_pairs(n):
    total = n * (n-1) // 2
    # Row-major lower triangle, excluding the diagonal. No square user matrix.
    ranks = np.random.default_rng(PAIR_SEED).choice(total, min(10000, total), replace=False)
    i = ((1 + np.sqrt(1 + 8*ranks)) // 2).astype(int)
    return list(zip(i.tolist(), (ranks - i*(i-1)//2).tolist()))


def confirmation(data, split, historical_users):
    """Only called after the selection record is sealed. No old test cases constructed."""
    ev = data.events
    starts = np.r_[0, np.flatnonzero(np.diff(ev["user"])) + 1, len(ev)]
    users = ev["user"][starts[:-1]]
    hashes = np.array([split_hash(int(u)) for u in users], dtype=np.uint64)
    order = np.argsort(hashes, kind="stable")
    assigned = order[hashes[order] % 100 < 10]
    first = np.minimum.reduceat(ev["time"], starts[:-1])
    eligible = assigned[first[assigned] >= CUTOFF]
    ids = set(users[eligible].tolist())
    forbidden = set(historical_users).union(c.user for c in split.validation)
    if (ids & forbidden or ids.intersection(users[first < CUTOFF]) or split.test
            or any(split_hash(u) % 100 >= 10 for u in ids)):
        raise ValueError("confirmation isolation failed")
    index = {m.item_key: i for i, m in enumerate(split.movies)}
    positions = np.array([index.get(m.item_key, -1) for m in data.movies], dtype=np.int32)
    cases, counts = cohort(ev, users, starts, eligible, positions, None)
    counts.update(bucket_users=len(assigned), excluded_prior=len(assigned)-len(eligible),
                  overlap=0)
    return replace(split, validation=cases, stats={"confirmation": counts})
