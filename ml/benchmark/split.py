"""User-disjoint and temporally anchored benchmark populations."""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
from scipy.sparse import csr_matrix

from ml.adapters import ResearchMovie
from .data import Dataset

SEED = 2201
CUTOFF = int(datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp())
END = int(datetime(2023, 10, 12, tzinfo=timezone.utc).timestamp())
WINDOW = 180 * 86400
BUDGETS = (0, 1, 3, 5, 10)


def split_hash(user: int) -> int:
    return int.from_bytes(hashlib.sha256(f"{SEED}:{user}".encode()).digest()[:8], "big")


@dataclass(frozen=True)
class Case:
    user: int
    support: tuple[int, ...]
    blocked: tuple[int, ...]
    targets: frozenset[int]

    def prefix(self, budget: int) -> tuple[int, ...]:
        if budget not in BUDGETS or len(self.support) != 10:
            raise ValueError("invalid feedback budget or history")
        return self.support[:budget]


@dataclass
class Split:
    movies: tuple[ResearchMovie, ...]
    train: csr_matrix
    validation: list[Case]
    test: list[Case]
    stats: dict


def cohort(events, users, offsets, selected, positions, limit):
    counts = dict(assigned=len(selected), returning=0, too_short=0, short_window=0,
                  matched=0, selected=0, without_labels=0)
    cases = []
    for idx in selected:
        history = events[offsets[idx]:offsets[idx + 1]]
        if history["time"].min() < CUTOFF:
            counts["returning"] += 1
            continue
        items = positions[history["item"]]
        positive = np.flatnonzero((items >= 0) & (history["rating"] >= 4))
        if len(positive) < 10:
            counts["too_short"] += 1
            continue
        # Source rows are already in ascending movieId order within each user.
        order = positive[np.argsort(history["time"][positive], kind="stable")]
        t = int(history["time"][order[9]])
        if t + WINDOW > END:
            counts["short_window"] += 1
            continue
        counts["matched"] += 1
        if limit and len(cases) >= limit:
            continue
        times = history["time"]
        blocked = items[(items >= 0) & (times <= t)]
        future = order[(times[order] > t) & (times[order] <= t + WINDOW)]
        cases.append(Case(int(users[idx]), tuple(items[order[:10]].tolist()),
                          tuple(blocked.tolist()), frozenset(items[future].tolist())))
    counts["selected"] = len(cases)
    counts["without_labels"] = sum(not c.targets for c in cases)
    return cases, counts


def partition(data: Dataset, *, development: bool) -> Split:
    ev = data.events
    starts = np.r_[0, np.flatnonzero(ev["user"][1:] != ev["user"][:-1]) + 1, len(ev)]
    users = ev["user"][starts[:-1]]
    hashes = np.array([split_hash(int(u)) for u in users], dtype=np.uint64)
    order = np.argsort(hashes, kind="stable")
    buckets = hashes[order] % 100
    training = order[buckets < 80]
    selected = training[:10000] if development else training
    has_history = np.minimum.reduceat(ev["time"], starts[:-1]) < CUTOFF
    active = selected[has_history[selected]]
    row_ids = np.full(len(users), -1, dtype=np.int32)
    row_ids[active] = np.arange(len(active))
    rows = np.repeat(row_ids, np.diff(starts))
    historical = (rows >= 0) & (ev["time"] < CUTOFF)
    available = np.zeros(len(data.movies), dtype=bool)
    available[ev["item"][historical]] = True
    available &= np.array([m.release_year is None or m.release_year < 2020 for m in data.movies])
    catalog = tuple(m for m, keep in zip(data.movies, available) if keep)
    if not catalog:
        raise ValueError("no pre-cutoff catalog")
    positions = np.full(len(available), -1, dtype=np.int32)
    positions[available] = np.arange(len(catalog))
    use = historical & (ev["rating"] >= 4) & available[ev["item"]]
    cols = positions[ev["item"][use]]
    train = csr_matrix((np.ones(len(cols), dtype=np.float32), (rows[use], cols)),
                       shape=(len(active), len(catalog)))
    train = train[np.diff(train.indptr) > 0]
    if not train.nnz:
        raise ValueError("no eligible training positives")
    del rows, historical, use, cols
    limit = 128 if development else None
    val, val_stats = cohort(ev, users, starts, order[(buckets >= 80) & (buckets < 90)],
                            positions, limit)
    test, test_stats = cohort(ev, users, starts, order[buckets >= 90], positions, limit)
    stats = {
        "seed": SEED, "cutoff": CUTOFF, "window_seconds": WINDOW, "end": END,
        "positive_threshold": 4, "catalog_size": len(catalog), "training_assigned": len(training),
        "training_selected": len(selected), "training_users": train.shape[0],
        "training_positives": int(train.nnz), "validation": val_stats, "test": test_stats,
    }
    return Split(catalog, train, val, test, stats)
