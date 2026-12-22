"""RecVAE with alternating denoising updates and a frozen posterior mixture."""

from copy import deepcopy
from math import log

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from ml.benchmark.models import Prediction
from ml.benchmark.split import SEED
from .selection import objective


class Encoder(nn.Module):
    def __init__(self, items, hidden, latent):
        super().__init__()
        self.layers = nn.ModuleList(nn.Linear(width, hidden) for width in [items] + [hidden]*4)
        self.norms = nn.ModuleList(nn.LayerNorm(hidden, eps=.1) for _ in self.layers)
        self.posterior = nn.Linear(hidden, 2 * latent)

    def forward(self, x, noise=0.):
        h = F.dropout(F.normalize(x), p=noise, training=self.training)
        residual = 0.
        for linear, norm in zip(self.layers, self.norms):
            h = norm(F.silu(linear(h) + residual))
            residual = residual + h
        return self.posterior(h).chunk(2, dim=-1)


def log_density(z, mu, logvar):
    # Common Gaussian normalization cancels between posterior and mixture.
    return -.5 * (logvar + (z - mu).square() * torch.exp(-logvar))


def composite(z, previous):
    zeros = torch.zeros_like(z)
    terms = (log_density(z, zeros, zeros) + log(.15),
             log_density(z, *previous) + log(.75),
             log_density(z, zeros, zeros + 10) + log(.10))
    return torch.logsumexp(torch.stack(terms), dim=0)


class RecVAE(nn.Module):
    def __init__(self, items, hidden=256, latent=128):
        super().__init__()
        self.encoder = Encoder(items, hidden, latent)
        self.prior = deepcopy(self.encoder).requires_grad_(False)
        self.decoder = nn.Linear(latent, items)

    def loss(self, x, encode):
        mu, logvar = self.encoder(x, .5 if encode else 0.)
        z = mu + torch.randn_like(mu) * torch.exp(.5 * logvar)
        reconstruction = -(x * F.log_softmax(self.decoder(z), dim=1)).sum(1)
        if not encode:
            return reconstruction.mean()  # KL is constant w.r.t. decoder weights.
        kl = (log_density(z, mu, logvar) - composite(z, self.prior(x))).sum(1)
        return (reconstruction + .005 * x.sum(1) * kl).mean()


def minibatches(matrix, rng, device, size=512):
    order = rng.permutation(matrix.shape[0])
    for start in range(0, len(order), size):
        # Move only the sparse coordinates. Densify at most one batch on device.
        block = matrix[order[start:start + size]].tocoo()
        x = torch.zeros(block.shape, device=device)
        x[torch.as_tensor(block.row, device=device), torch.as_tensor(block.col, device=device)] = 1.
        yield x


class Scorer:
    def __init__(self, net, popularity, device):
        self.net = net
        self.device = device
        self.popularity = popularity
        self.trained = np.flatnonzero(popularity)

    @torch.inference_mode()
    def __call__(self, user, prefix):
        known = [i for i in prefix if self.popularity[i]]
        missing = len(prefix) - len(known)
        if not known:
            return Prediction(self.popularity, missing, True)
        x = torch.zeros((1, len(self.trained)), device=self.device)
        x[0, np.searchsorted(self.trained, known)] = 1.
        mean, _ = self.net.encoder(x)
        logits = self.net.decoder(mean).cpu().numpy()[0]
        values = np.full_like(self.popularity, np.finfo(np.float32).min)
        values[self.trained] = logits
        return Prediction(values, missing)


def train_model(split, device, cycles=6):
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    popularity = np.asarray(split.train.sum(axis=0)).ravel()
    matrix = split.train[:, popularity > 0]
    net = RecVAE(matrix.shape[1]).to(device)
    scorer = Scorer(net, popularity, device)
    optimizers = [torch.optim.Adam(module.parameters(), lr=.0005)
                  for module in (net.encoder, net.decoder)]
    curve = []
    for cycle in range(1, cycles + 1):
        net.train()
        for phase, passes in enumerate((3, 1)):
            encode = phase == 0
            net.encoder.requires_grad_(encode)
            net.decoder.requires_grad_(not encode)
            optimizer = optimizers[phase]
            for _ in range(passes):
                for x in minibatches(matrix, rng, device):
                    optimizer.zero_grad(set_to_none=True)
                    loss = net.loss(x, encode)
                    loss.backward()
                    optimizer.step()
            if encode:
                net.prior.load_state_dict(net.encoder.state_dict())
        net.eval()
        score = objective(scorer, split.validation)
        print(f"RecVAE cycle {cycle} NDCG@10 {score:.6f}", flush=True)
        if not curve or score > max(curve):
            best_cycle = cycle
            checkpoint = [deepcopy(m.state_dict()) for m in (net.encoder, net.decoder)]
        curve.append(score)
        if cycle - best_cycle >= 2:
            break
    for module, state in zip((net.encoder, net.decoder), checkpoint):
        module.load_state_dict(state)
    del net.prior
    return scorer, dict(best_cycle=best_cycle, validation_ndcg=curve)
