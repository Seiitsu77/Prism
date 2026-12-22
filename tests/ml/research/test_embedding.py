"""No model downloads, no external metadata, no application database."""

import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from backend.domains.media import Provenance
from ml.adapters import MovieLensAdapter
from ml.benchmark.models import random_scores
from ml.research.comparison import Semantic, semantic
from ml.research.embedding import vectors
from ml.research.fixture import FixtureEncoder, examples, records


class RecordingEncoder(FixtureEncoder):
    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.append(texts)
        return super().encode(texts)


def research_movie():
    return MovieLensAdapter().normalize(
        dict(movieId="11", title="Synthetic (2010)", genres="Drama|Sci-Fi"), snapshot="s")


class EmbeddingTest(unittest.TestCase):
    def test_exact_bytes_and_only_authorized_fields(self):
        items = examples()
        encoded = list(records(items, FixtureEncoder()))
        self.assertEqual(encoded, list(records(items, FixtureEncoder())))
        self.assertEqual(len(encoded), 3)
        for item, row in zip(items, encoded):
            self.assertEqual(row["schema_version"], "1.0")
            self.assertEqual(row["item_key"], item.item_key)
            self.assertEqual(len(row["embedding"]), row["dimension"])
            self.assertAlmostEqual(np.linalg.norm(row["embedding"]), 1., places=6)
            json.dumps(row, allow_nan=False)
        exact = "title: 雾港第九夜\nthemes: 悬疑"
        self.assertEqual(encoded[0]["content_hash"], hashlib.sha256(exact.encode()).hexdigest())
        item = replace(items[0], description="hidden", genres=("other",))
        self.assertEqual(list(records([item], FixtureEncoder())), encoded[:1])
        denied = replace(item, provenance=Provenance("no-grant"))
        self.assertFalse(list(records([denied], FixtureEncoder())))

    def test_reject_mixed_or_duplicate_export_before_encoding(self):
        item = examples()[0]
        encoder = RecordingEncoder()
        for invalid in (item, replace(item, item_key="movie:other:1"), research_movie()):
            with self.assertRaises(ValueError):
                list(records([item, invalid], encoder))
        self.assertEqual(encoder.calls, [])

    def test_cache_incremental_and_batching(self):
        encoder = RecordingEncoder()
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / "vectors.db"
            x, made = vectors(["a", None, "b", "a", "c", " "], encoder, cache, 2)
            self.assertEqual((made, encoder.calls), (3, [["a", "b"], ["c"]]))
            np.testing.assert_array_equal(x[0], x[3])
            np.testing.assert_array_equal(x[[1, 5]], 0)
            y, made = vectors(["c", "a", "new"], encoder, cache)
            self.assertEqual(made, 1)
            np.testing.assert_array_equal(y[:2], x[[4, 0]])
            encoder.revision = "v2"
            self.assertEqual(vectors(["c"], encoder, cache)[1], 1)
            encoder.recipe = "other"
            self.assertEqual(vectors(["c"], encoder, cache)[1], 1)

    def test_invalid_vectors(self):
        for batch in (np.zeros((1, 32)), np.ones((1, 31)), np.full((1, 32), np.inf)):
            encoder = FixtureEncoder()
            encoder.encode = lambda _: batch
            with self.assertRaises(ValueError):
                vectors(["a"], encoder)

    def test_movie_fields_and_cosine_differential(self):
        encoder = RecordingEncoder()
        semantic([research_movie()], encoder, None, "cpu")
        self.assertEqual(encoder.calls, [["Synthetic\nDrama | Sci-Fi"]])
        rng = np.random.default_rng(2201)
        x = rng.normal(size=(48, 32)).astype("f4")
        x /= np.linalg.norm(x, axis=1)[:, None]
        x[0] = 0.
        model = Semantic(x, "cpu")
        for _ in range(100):
            known = rng.choice(np.arange(1, 48), 5, replace=False)
            pred = model(1, (0, *known.tolist()))
            ref = x[known].mean(axis=0)
            np.testing.assert_allclose(pred.values, x @ ref / np.linalg.norm(ref), atol=1e-6)
            self.assertEqual(pred.unknown, 1)
        np.testing.assert_array_equal(model(42, (0,)).values, random_scores(42, 48))
        self.assertTrue(model(42, ()).fallback)
