"""Binary item cosine. Retain a deterministic directed sparse top-100 graph."""

import numpy as np
from implicit.nearest_neighbours import normalize
from scipy.sparse import csr_matrix

from ml.benchmark.models import Prediction

K = 100
BLOCK = 128


def graph(train):
    # CSR rows index items. Keep all columns in numeric movieId order, even cold items.
    items = normalize(train.T.astype(np.float64)).tocsr()
    users = items.T.tocsr()
    n = items.shape[0]
    pointers = np.zeros(n + 1, dtype=np.int32)
    indices = np.empty(n * K, dtype=np.int32)
    weights = np.empty(n * K, dtype=np.float32)
    used = 0
    for start in range(0, n, BLOCK):
        block = items[start:start + BLOCK] @ users
        for local, (a, b) in enumerate(zip(block.indptr, block.indptr[1:])):
            row = start + local
            ids, sim = block.indices[a:b], block.data[a:b]
            valid = (ids != row) & (sim > 0)
            ids, sim = ids[valid], sim[valid]
            if len(ids) > K:
                cutoff = np.partition(sim, -K)[-K]
                above = np.flatnonzero(sim > cutoff)
                ties = np.flatnonzero(sim == cutoff)
                take = K - len(above)
                selected = np.r_[above, ties[np.argpartition(ids[ties], take - 1)[:take]]]
                ids, sim = ids[selected], sim[selected]
            end = used + len(ids)
            indices[used:end], weights[used:end] = ids, sim
            used = end
            pointers[row + 1] = used
    result = csr_matrix((weights[:used].copy(), indices[:used].copy(), pointers), shape=(n, n))
    result.sort_indices()
    return result


class ItemKNN:
    def __init__(self, train, counts):
        self.counts = counts
        self.graph = graph(train)

    @property
    def size(self):
        g = self.graph
        return self.counts.nbytes + g.data.nbytes + g.indptr.nbytes + g.indices.nbytes

    def __call__(self, user, prefix):
        g = self.graph
        values = np.zeros(len(self.counts), dtype=np.float64)
        missing = 0
        for i in prefix:
            a, b = g.indptr[i:i+2]
            missing += int(a == b)
            values[g.indices[a:b]] += g.data[a:b]
        if missing == len(prefix):
            return Prediction(self.counts, missing, True)
        return Prediction(values, missing)
