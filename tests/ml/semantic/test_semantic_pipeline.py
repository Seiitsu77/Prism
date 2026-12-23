"""No network, model downloads, research data or real catalog reads."""

import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np

from ml.research.fixture import FixtureEncoder
from ml.semantic_pipeline import encode_export


def row(n, text="title: 灯船", domain="movie"):
    return dict(schema_version="1.0", item_key=f"{domain}:synthetic:{n}",
                source="synthetic", domain=domain, approved_revision=3, snapshot="demo",
                representation_version="semantic-text-1", approved_fields=["title", "description"],
                semantic_text=text, content_hash=hashlib.sha256(text.encode()).hexdigest())


class Spy(FixtureEncoder):
    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.append(texts)
        return super().encode(texts)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.encoder = Spy()

    def publish(self, rows, file="vectors", *, encoder=None, batch=2, checksum=None):
        path = self.root / "texts.jsonl"
        lines = [s if isinstance(s, str) else json.dumps(s, ensure_ascii=False) for s in rows]
        data = "".join(s + "\n" for s in lines).encode()
        path.write_bytes(data)
        return encode_export(path, sha256=checksum or hashlib.sha256(data).hexdigest(),
                             output=self.root / file, cache_dir=self.root / "cache",
                             encoder=encoder or self.encoder, batch_size=batch)

    def test_multilingual_snapshot_replay_and_incremental_update(self):
        rows = [row(1), row(2, "title: 夜の灯", "anime"), row(3, domain="tv"),
                row(4, "title: Moon boat\ndescription: Across the harbour", "game")]
        first = self.publish(rows)
        file = (self.root / "vectors").read_bytes()
        found = list(map(json.loads, file.splitlines()))
        self.assertEqual([r["item_key"] for r in found], [r["item_key"] for r in rows])
        self.assertEqual([r["content_hash"] for r in found], [r["content_hash"] for r in rows])
        self.assertEqual(first["output_sha256"], hashlib.sha256(file).hexdigest())
        self.assertEqual([len(c) for c in self.encoder.calls], [2, 1])
        self.assertEqual(first["encoded_texts"], 3)
        self.assertEqual(found[0]["embedding"], found[2]["embedding"])
        repeat = self.publish(rows, "again", batch=1)
        self.assertEqual(repeat["encoded_texts"], 0)
        self.assertEqual((self.root / "again").read_bytes(), file)
        updated = self.publish([dict(rows[0], approved_revision=8), row(2, "title: 新", "anime"),
                                row(9)], "next")
        self.assertEqual(updated["encoded_texts"], 1)
        self.assertEqual(self.encoder.calls[-1], ["title: 新"])
        self.assertEqual(len((self.root / "next").read_bytes().splitlines()), 3)
        with self.assertRaises(FileExistsError):
            self.publish([row(1)])
        self.assertEqual((self.root / "vectors").read_bytes(), file)

    def test_preflight_before_encoder_or_cache(self):
        bad = row(2)
        invalid = [None, {}, "not JSON", json.dumps(bad).replace("{", '{"source":"synthetic",', 1),
                   row(1), row(2, ""), row(2, "title:  space"), row(2, "title: a\ntitle: b"),
                   row(2, "title: a\ntags: 未批准"), row(2, "description: 本文\ntitle: 反序"),
                   row(2, "title: a\x00"), dict(bad, approved_revision=True),
                   dict(bad, approved_revision=0), dict(bad, source="wikidata"),
                   dict(bad, snapshot="MovieLens"), dict(bad, domain="game"),
                   dict(bad, approved_fields=["title", "title"]), dict(bad, approved_fields=[]),
                   dict(bad, approved_fields=["creators"]), dict(bad, schema_version=1),
                   dict(bad, research_only=True), dict(bad, representation_version="next"),
                   dict(bad, content_hash="0"*64), dict(bad, semantic_text="title: modified")]
        for name in ("movielens", "mal", "wikidata", "tmdb", "bangumi", "unknown"):
            invalid.append(dict(bad, source=name, item_key=f"movie:{name}:2"))
        for problem in invalid:
            with self.assertRaises(ValueError):
                self.publish([row(1), problem], batch=1)
        with self.assertRaises(ValueError):
            self.publish([row(1)], checksum="a"*64)
        with self.assertRaises(ValueError):
            self.publish([])
        self.assertFalse(self.encoder.calls)
        self.assertFalse((self.root / "cache").exists())
        self.assertFalse((self.root / "vectors").exists())

    def test_version_and_space_isolation(self):
        versions = set()
        for i, (recipe, revision) in enumerate([("mean", "v1"), ("cls", "v1"), ("cls", "v2")]):
            self.encoder.recipe, self.encoder.revision = recipe, revision
            stats = self.publish([row(1)], str(i))
            versions.add(stats["model_version"])
            self.assertEqual(stats["encoded_texts"], 1)
        self.assertEqual(len(versions), 3)
        self.encoder.name = "another/model"
        self.assertEqual(self.publish([row(1)], "other")["encoded_texts"], 1)
        for revision in ("main", "HEAD", "latest", "master", ""):
            self.encoder.revision = revision
            with self.assertRaises(ValueError):
                self.publish([row(1)])
        self.encoder.revision = "v1"
        self.encoder.name = "movielens-encoder"
        with self.assertRaises(ValueError):
            self.publish([row(1)])

    def test_interrupt_and_resume(self):
        rows = [row(i, f"title: {i}") for i in range(4)]

        class FailSecond(Spy):
            def encode(self, texts):
                if self.calls:
                    raise RuntimeError("stop")
                return super().encode(texts)

        with self.assertRaises(RuntimeError):
            self.publish(rows, encoder=FailSecond())
        self.assertFalse((self.root / "vectors").exists())
        self.assertFalse(list(self.root.glob("*.partial")))
        self.assertEqual(self.publish(rows)["encoded_texts"], 2)
        self.assertEqual(self.encoder.calls, [["title: 2", "title: 3"]])

    def test_bad_batches_and_corrupt_cache_not_published(self):
        for values in (np.ones((1, 31)), np.zeros((1, 32)), np.ones((1, 32), dtype=bool),
                       np.full((1, 32), np.nan), np.full((1, 32), np.inf)):
            broken = Spy()
            broken.encode = lambda texts: values
            with self.assertRaises(ValueError):
                self.publish([row(1)], encoder=broken)
        self.publish([row(1)], "good")
        db = sqlite3.connect(next((self.root/"cache").glob("*.sqlite3")))
        with db:
            db.execute("UPDATE vectors SET vector = zeroblob(128)")
        db.close()
        with self.assertRaises(ValueError):
            self.publish([row(1)])
        self.assertFalse((self.root / "vectors").exists())
