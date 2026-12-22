"""Independent full-catalog scorers. A scorer never receives labels or hidden history."""

import re
from dataclasses import dataclass

import numpy as np
from implicit.cpu.als import AlternatingLeastSquares
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import MultiLabelBinarizer, normalize

from .split import SEED

MODELS = ("random", "popularity", "jaccard", "tfidf_genres", "tfidf_title_genres", "als")
FACTORS = (16, 32)
CONFIDENCE = 20.0
REGULARIZATION = 0.1
ITERATIONS = 12


@dataclass
class Prediction:
    values: np.ndarray
    unknown: int = 0
    fallback: bool = False


def random_scores(user, size):
    return np.random.default_rng([SEED, user]).random(size)


def terms(movie, with_title):
    yield from ("g:" + g for g in movie.genres)
    if with_title:
        yield from ("t:" + word for word in re.findall(r"\w+", movie.title.lower()))


class Content:
    def __init__(self, movies, name):
        self.jaccard = name == "jaccard"
        if self.jaccard:
            encoder = MultiLabelBinarizer(sparse_output=True)
            self.x = encoder.fit_transform([m.genres for m in movies]).astype(np.float32)
        else:
            docs = [list(terms(m, name == "tfidf_title_genres")) for m in movies]
            if any(docs):
                self.x = TfidfVectorizer(
                    analyzer=lambda doc: doc, dtype=np.float32, norm="l2", smooth_idf=True
                ).fit_transform(docs).tocsr()
            else:
                self.x = csr_matrix((len(movies), 0), dtype=np.float32)
        self.lengths = np.diff(self.x.indptr)
        self.inverted = self.x.T.tocsr()

    def __call__(self, user, prefix):
        known = [i for i in prefix if self.lengths[i]]
        missing = len(prefix) - len(known)
        if not known:
            return Prediction(random_scores(user, self.x.shape[0]), missing, True)
        # Sum sparse rows, keeping only nonzero features of the visible profile.
        weights = csr_matrix(np.ones((1, len(known)), dtype=np.float32))
        profile = weights @ self.x[known]
        if self.jaccard:
            profile.data.fill(1)
        else:
            normalize(profile, copy=False)
        scores = (profile @ self.inverted).toarray().ravel()
        if self.jaccard:
            scores /= self.lengths + profile.nnz - scores
        return Prediction(scores, missing)


class ALS:
    def __init__(self, train, factors):
        self.popularity = np.asarray(train.sum(axis=0)).ravel()
        self.model = AlternatingLeastSquares(
            factors=factors, regularization=REGULARIZATION, iterations=ITERATIONS,
            alpha=CONFIDENCE, random_state=SEED, num_threads=1, use_cg=False,
            dtype=np.float64,
        )
        self.trained = np.flatnonzero(self.popularity)
        self.model.fit(train[:, self.trained], show_progress=False)
        # The CPU implementation applies alpha in both fit and recalculate_user.

    def fold_in(self, known):
        row = csr_matrix((np.ones(len(known), dtype=np.float32),
                          (np.zeros(len(known), dtype=np.int32),
                           np.searchsorted(self.trained, known))),
                         shape=(1, len(self.trained)))
        return self.model.recalculate_user(0, row)

    def __call__(self, user, prefix):
        known = [i for i in prefix if self.popularity[i] > 0]
        missing = len(prefix) - len(known)
        if not known:
            return Prediction(self.popularity, missing, True)
        values = np.zeros(len(self.popularity), dtype=np.float64)
        values[self.trained] = self.model.item_factors @ self.fold_in(known)
        return Prediction(values, missing)


def fit(name, split, factors=None):
    if name == "random":
        size = len(split.movies)
        return lambda user, prefix: Prediction(random_scores(user, size))
    if name == "popularity":
        counts = np.asarray(split.train.sum(axis=0)).ravel()
        return lambda user, prefix: Prediction(counts)
    if name == "als":
        return ALS(split.train, factors)
    if name not in MODELS:
        raise ValueError("unknown model")
    return Content(split.movies, name)
