"""Training-only base models. Fixed cycles, with no validation callback."""

from time import perf_counter

import numpy as np
import torch

from ml.benchmark.models import ALS
from ml.benchmark.split import SEED
from ml.diagnostics.experiment import TUNED
from ml.diagnostics.models import lexical, texts
from ml.research.comparison import Semantic, als_bytes, resources
from ml.research.embedding import vectors
from ml.research.recvae import RecVAE, Scorer, minibatches
from ml.research.selection import TunedALS


def fixed_recvae(train, device, cycles):
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    counts = np.asarray(train.sum(axis=0)).ravel()
    matrix = train[:, counts > 0]
    net = RecVAE(matrix.shape[1]).to(device)
    enc = torch.optim.Adam(net.encoder.parameters(), lr=.0005)
    dec = torch.optim.Adam(net.decoder.parameters(), lr=.0005)
    for cycle in range(cycles):
        for encode, optimizer, passes in ((True, enc, 3), (False, dec, 1)):
            net.encoder.requires_grad_(encode)
            net.decoder.requires_grad_(not encode)
            for _ in range(passes):
                for batch in minibatches(matrix, rng, device):
                    optimizer.zero_grad(set_to_none=True)
                    loss = net.loss(batch, encode)
                    loss.backward()
                    optimizer.step()
            if encode:
                net.prior.load_state_dict(net.encoder.state_dict())
        if not torch.isfinite(loss):
            raise ValueError("nonfinite RecVAE loss")
        print("RecVAE cycle", cycle + 1, flush=True)
    del net.prior
    net.zero_grad(set_to_none=True)
    return Scorer(net.eval(), counts, device)


class Base:
    """No user histories, targets or training matrix retained for scoring."""
    def __init__(self, train, movies, encoder, cache, device, cycles, original=False):
        self.cost = {}
        self.device = device

        def build(name, fn, size, gpu=False):
            with resources(device if gpu else "cpu") as stats:
                start = perf_counter()
                model = fn()
                elapsed = perf_counter() - start
                stats.update(training_seconds=elapsed, model_size_mb=size(model) / 1e6)
                self.cost[name] = stats
                print(name, round(elapsed, 2), "seconds", flush=True)
                return model

        self.counts = build("popularity", lambda: np.asarray(train.sum(axis=0)).ravel(),
                            lambda x: x.nbytes)
        if original:
            self.original = build("als", lambda: ALS(train, 32), als_bytes)
        self.als = build("als_tuned", lambda: TunedALS(train, **TUNED), als_bytes)
        self.rec = None
        if cycles:
            self.rec = build("recvae", lambda: fixed_recvae(train, device, cycles),
                             lambda r: r.popularity.nbytes + r.trained.nbytes +
                             sum(p.numel() * p.element_size() for p in r.net.parameters()), True)
        self.tf = build("tfidf_title_genres", lambda: lexical(movies, "title_genres"),
                        lambda m: m.lengths.nbytes + sum(a.nbytes for x in (m.x, m.inverted)
                                                        for a in (x.data, x.indptr, x.indices)))

        def dense():
            matrix, self.encoded = vectors(texts(movies, "title_genres"), encoder, cache)
            return Semantic(matrix, device)

        self.dense = build("bge_max", dense, lambda d: d.matrix.nbytes + d.known.nbytes, True)
        self.genres = [frozenset(m.genres) for m in movies]
