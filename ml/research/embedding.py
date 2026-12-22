"""Local dense encoders and an incremental, content-addressed vector cache."""

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Protocol

import numpy as np

from ml.benchmark.download import private_path
from .download import DIRECTORY, MODEL, REVISION, SHA256, WEIGHTS, digest


class Encoder(Protocol):
    name: str
    revision: str
    dimension: int
    recipe: str

    def encode(self, texts: list[str]) -> np.ndarray: ...


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class BGE:
    name = MODEL
    revision = REVISION
    dimension = 1024

    def __init__(self, device):
        self.device = device
        self.recipe = "cls-128-v1-" + str(device)
        self.model = None

    def _load(self):
        import torch
        from transformers import AutoModel, AutoTokenizer

        if digest(DIRECTORY / WEIGHTS) != SHA256:
            raise ValueError("BGE weights missing or corrupt")
        self.tokenizer = AutoTokenizer.from_pretrained(DIRECTORY, local_files_only=True)
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModel.from_pretrained(
            DIRECTORY, local_files_only=True, weights_only=True, dtype=dtype,
        ).eval().to(self.device)

    def encode(self, texts):
        import torch

        if self.model is None:
            self._load()
        batch = self.tokenizer(texts, return_tensors="pt", padding=True, truncation=True,
                               max_length=128).to(self.device)
        with torch.inference_mode():
            return self.model(**batch).last_hidden_state[:, 0].float().cpu().numpy()


def vectors(texts: list[str | None], encoder: Encoder, cache: Path | None = None,
            batch_size: int = 128):
    """Return normalized rows in source order, and number of distinct encodings made."""
    if batch_size < 1 or encoder.dimension < 1:
        raise ValueError("invalid batch or dimension")
    if cache is not None:
        cache = private_path(cache)
        cache.parent.mkdir(exist_ok=True, parents=True)
    matrix = np.zeros((len(texts), encoder.dimension), dtype="<f4")
    indices = {}
    for i, text in enumerate(texts):
        if text and text.strip():
            indices.setdefault(content_hash(text), []).append(i)
    namespace = (encoder.name, encoder.revision, encoder.recipe, encoder.dimension)
    with closing(sqlite3.connect(cache or ":memory:")) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS vectors (
            model TEXT, revision TEXT, recipe TEXT, dim INTEGER, hash TEXT, vector BLOB,
            PRIMARY KEY(model, revision, recipe, dim, hash))""")
        pending = []
        for key, rows in indices.items():
            hit = db.execute("""SELECT vector FROM vectors WHERE model=? AND revision=?
                              AND recipe=? AND dim=? AND hash=?""", (*namespace, key)).fetchone()
            if hit is None:
                pending.append(key)
                continue
            v = np.frombuffer(hit[0], dtype="<f4")
            if v.size != encoder.dimension or not np.isclose(np.linalg.norm(v), 1):
                raise ValueError("invalid cached vector")
            matrix[rows] = v
        for start in range(0, len(pending), batch_size):
            keys = pending[start:start + batch_size]
            raw = encoder.encode([texts[indices[k][0]] for k in keys])
            batch = np.asarray(raw, dtype="<f4")
            if batch.shape != (len(keys), encoder.dimension):
                raise ValueError("encoder dimension mismatch")
            lengths = np.linalg.norm(batch, axis=1, keepdims=True)
            if not np.isfinite(lengths).all() or (lengths <= 0).any():
                raise ValueError("invalid embedding")
            with db:
                for key, v in zip(keys, batch / lengths):
                    matrix[indices[key]] = v
                    db.execute("INSERT OR IGNORE INTO vectors VALUES (?,?,?,?,?,?)",
                               (*namespace, key, v.tobytes()))
    return matrix, len(pending)
