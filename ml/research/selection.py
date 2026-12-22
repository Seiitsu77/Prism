"""Shared validation population and bounded implicit ALS search."""

from dataclasses import replace
from statistics import mean
from time import perf_counter

import numpy as np
from implicit.cpu.als import AlternatingLeastSquares

from ml.benchmark.evaluation import Evaluator, predict, relevance
from ml.benchmark.models import ALS
from ml.benchmark.split import SEED, partition, split_hash


def validation_only(data, development):
    # Filter by ID, before partition can construct any test histories/labels.
    events = data.events
    users = np.unique(events["user"])
    allowed = np.array([split_hash(int(u)) % 100 < 90 for u in users])
    mask = np.isin(events["user"], users[allowed])
    split = partition(replace(data, events=events[mask]), development=development)
    if split.test or split.stats.pop("test")["assigned"]:
        raise ValueError("unexpected test population")
    if not any(c.targets for c in split.validation):
        raise ValueError("validation labels required")
    return split


def evaluator(split):
    # The immutable 2.2 evaluator names its evaluation input 'test'.
    if split.test:
        raise ValueError("only validation can be scored")
    return Evaluator(replace(split, test=split.validation))


def objective(model, cases):
    return mean(relevance(predict(model, c, 5)[0], c.targets)[0]
                for c in cases if c.targets)


GRID = ((32, .1, 20, 8), (64, .1, 20, 8), (128, .1, 20, 8),
        (256, .1, 20, 8), (64, .01, 10, 12), (64, 1., 40, 16))


class TunedALS(ALS):
    def __init__(self, train, factors, regularization, alpha, iterations):
        self.popularity = np.asarray(train.sum(axis=0)).ravel()
        self.trained = np.flatnonzero(self.popularity)
        self.model = AlternatingLeastSquares(
            factors=factors, regularization=regularization, alpha=alpha,
            iterations=iterations, num_threads=8, random_state=SEED, use_cg=True,
            dtype=np.float32,
        )
        self.model.cg_steps = 3
        self.model.fit(train[:, self.trained], show_progress=False)


def search(split, original, seconds):
    best = original
    trials = []
    for i, config in enumerate(((32, .1, 20, 12), *GRID)):
        if i:
            start = perf_counter()
            candidate = TunedALS(split.train, *config)
            seconds = perf_counter() - start
        else:
            candidate = original
        score = objective(candidate, split.validation)
        f, reg, alpha, steps = config
        trial = dict(factors=f, regularization=reg, alpha=alpha, iterations=steps,
                     solver="cg3" if i else "exact", training_seconds=seconds,
                     ndcg_at_10=score)
        print("ALS", trial, flush=True)
        if not trials or score > selected["ndcg_at_10"]:
            best, selected = candidate, trial
        trials.append(trial)
        del candidate
    return best, selected, trials
