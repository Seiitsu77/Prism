"""Historical LambdaRank queries. Labels are joined only after retrieval and features."""

from time import perf_counter

import lightgbm as lgb
import numpy as np

from ml.benchmark.split import SEED
from ml.research.comparison import resources
from .history import SCHEDULE
from .retrieval import ALS, BGE, MEAN, POP, REC, TF, TOP2, channels, fuse, retrieve

OMIT = {"ltr": (), "ltr_no_semantic": (BGE, MEAN, TOP2),
        "ltr_no_collab": (ALS, REC), "ltr_no_pop": (POP,), "ltr_no_recvae": (REC,)}


def features(ids, scores, prefix, genres):
    # No user ID, item ID, fusion score or aggregate channel count that could
    # reintroduce ablated channels. A zero reciprocal rank means outside the pool.
    columns = {}
    for name in (ALS, REC, BGE, TF, POP, MEAN, TOP2):
        if name not in scores:
            continue
        c = scores[name]
        raw = c.prediction.values[ids].astype("f4")
        if name == REC:
            raw[raw == np.finfo(np.float32).min] = np.nan
        columns[name] = np.log1p(raw) if name == POP else raw
        if name not in (MEAN, TOP2):
            idx = np.argsort(c.order)
            positions = np.searchsorted(c.order, ids, sorter=idx)
            ranks = np.zeros(len(ids), dtype="f4")
            valid = positions < len(idx)
            matches = np.flatnonzero(valid)[c.order[idx[positions[valid]]] == ids[valid]]
            ranks[matches] = 1 / (1 + idx[positions[matches]])
            columns[name + "_rr"] = ranks
            columns[name + "_in"] = ranks > 0
    liked = frozenset().union(*(genres[i] for i in prefix))
    columns["genre"] = [len(liked & genres[i]) / max(1, len(liked | genres[i])) for i in ids]
    columns["budget"] = np.full(len(ids), len(prefix))
    return tuple(columns), np.column_stack(list(columns.values())).astype("f4")


def training_query(base, case, budget):
    prefix = case.prefix(budget)
    scores = retrieve(base, case.user, prefix, case.blocked)
    orders = {k: c.order for k, c in scores.items()}
    ids, _ = fuse(orders, channels(base.rec is not None))
    ids.sort()
    names, x = features(ids, scores, prefix, base.genres)
    y = np.array([i in case.targets for i in ids], dtype=np.int32)
    return ids, names, x, y


def examples(base, requests):
    if len(set(c.user for c in requests)) != len(requests):
        raise ValueError("ranker requests must be user disjoint")
    xs, ys, groups = [], [], []
    for index, case in enumerate(requests):
        budget = SCHEDULE[index % len(SCHEDULE)]
        ids, names, x, y = training_query(base, case, budget)
        if len(ids):
            xs.append(x)
            ys.append(y)
            groups.append(len(ids))
    if not groups or not any(0 < y.sum() < len(y) for y in ys):
        return None
    return names, np.vstack(xs), np.concatenate(ys), groups


def fit(data, *, primary_only=False):
    if data is None:
        return {}, {}
    names, x, y, groups = data
    if len(x) != len(y) or sum(groups) != len(y) or min(groups) <= 0:
        raise ValueError("invalid ranking groups")
    settings = dict(objective="lambdarank", metric="ndcg", ndcg_eval_at=[10],
                    lambdarank_truncation_level=13, label_gain=[0, 1], num_leaves=15,
                    learning_rate=.05, min_data_in_leaf=40, seed=SEED,
                    num_threads=4, deterministic=True, force_col_wise=True, verbosity=-1)
    models, costs = {}, {}
    for label, removed in OMIT.items():
        if primary_only and label != "ltr":
            continue
        if label == "ltr_no_recvae" and REC not in names:
            continue
        keep = [i for i, key in enumerate(names)
                if not any(key == col or key.startswith(col + "_") for col in removed)]
        with resources("cpu") as stats:
            start = perf_counter()
            train = lgb.Dataset(x[:, keep], label=y, group=groups,
                                feature_name=[names[i] for i in keep])
            model = lgb.train(settings, train, num_boost_round=60)
            stats.update(training_seconds=perf_counter()-start,
                         model_size_mb=len(model.model_to_string().encode()) / 1e6)
        models[label] = (model, keep)
        costs[label] = stats
    return models, costs


def rerank(ids, matrix, ranker):
    if not len(ids):
        return ids, np.empty(0)
    model, keep = ranker
    scores = model.predict(matrix[:, keep], num_threads=1)
    if not np.isfinite(scores).all():
        raise ValueError("invalid ranker scores")
    order = np.lexsort((ids, -scores))
    return ids[order], scores[order]
