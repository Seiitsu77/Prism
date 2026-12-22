"""Two disjoint roles inside the training buckets, separated by a fixed clock."""

from dataclasses import dataclass, replace
from datetime import datetime, timezone

import numpy as np
from scipy.sparse import csr_matrix

from ml.benchmark.split import CUTOFF, WINDOW, Case, split_hash

START = int(datetime(2018, 1, 1, tzinfo=timezone.utc).timestamp())
SCHEDULE = (1, 3, 5, 5, 10)


@dataclass
class History:
    movies: tuple
    train: csr_matrix
    requests: list[Case]
    base_users: np.ndarray


def synthetic_history(data):
    events = data.events.copy()
    later = (events["user"] > 100) & (events["user"] <= 200)
    events["time"][later] = START + 1000 * events["item"][later]
    return replace(data, events=events)


def request(user, events, positions):
    """Input sorted by movieId. No row at or after the evaluation cutoff."""
    if not len(events) or events["time"].min() < START or events["time"].max() >= CUTOFF:
        return None
    items = positions[events["item"]]
    times = events["time"]
    liked = np.flatnonzero((items >= 0) & (events["rating"] >= 4))
    if len(liked) < 10:
        return None
    order = liked[np.argsort(times[liked], kind="stable")]
    t = int(times[order[9]])
    if t + WINDOW >= CUTOFF:
        return None
    future = order[(times[order] > t) & (times[order] <= t + WINDOW)]
    blocked = items[(items >= 0) & (times <= t)]
    return Case(int(user), tuple(items[order[:10]].tolist()), tuple(blocked.tolist()),
                frozenset(items[future].tolist()))


def historical(data, development):
    events = data.events
    users, starts = np.unique(events["user"], return_index=True)
    offsets = np.r_[starts, len(events)]
    hashes = np.array([split_hash(int(u)) for u in users], dtype=np.uint64)
    order = np.argsort(hashes, kind="stable")
    selected = order[hashes[order] % 100 < 80]
    if development:
        selected = selected[:10000]
    # Only consider the training partition. Build the catalog from pre-START rows alone.
    row_id = np.full(len(users), -1, dtype=np.int32)
    row_id[selected] = np.arange(len(selected))
    rows = np.repeat(row_id, np.diff(offsets))
    prior = (rows >= 0) & (events["time"] < START)
    available = np.zeros(len(data.movies), dtype=bool)
    available[events["item"][prior]] = True
    available &= [m.release_year is None or m.release_year < 2018 for m in data.movies]
    movies = tuple(m for m, ok in zip(data.movies, available) if ok)
    positions = np.full(len(available), -1, dtype=np.int32)
    positions[available] = np.arange(len(movies))
    use = prior & (events["rating"] >= 4) & available[events["item"]]
    cols = positions[events["item"][use]]
    train = csr_matrix((np.ones(len(cols), dtype="f4"), (rows[use], cols)),
                       shape=(len(selected), len(movies)))
    active = np.diff(train.indptr) > 0
    base_users = users[selected[active]]
    del rows, prior, use, cols
    cases = []
    for idx in selected:
        history = events[offsets[idx]:offsets[idx+1]]
        case = request(users[idx], history[history["time"] < CUTOFF], positions)
        if case:
            cases.append(case)
        if len(cases) >= (128 if development else 2400):
            break
    if set(base_users).intersection(c.user for c in cases):
        raise ValueError("base and ranker users overlap")
    return History(movies, train[active], cases, base_users)
