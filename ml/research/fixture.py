"""Generate JSONL only for authorized, synthetic Media. No research row adapter."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from backend.domains.media import Media, Provenance
from ml.benchmark.download import private_path
from .embedding import BGE, content_hash, vectors


class FixtureEncoder:
    """Shape and interchange tests only. Has no semantic meaning."""
    name = "prism/synthetic-sha256"
    revision = "sha256-centered-32-v1"
    dimension = 32
    recipe = revision

    def encode(self, texts):
        return np.stack([np.frombuffer(hashlib.sha256(t.encode()).digest(), dtype="u1")
                         for t in texts]).astype("f4") - 127.5


def records(items, encoder):
    items = list(items)
    if any(not isinstance(m, Media) or m.source != "synthetic" for m in items):
        raise ValueError("only approved synthetic Media can be exported")
    if len({m.item_key for m in items}) != len(items):
        raise ValueError("duplicate key")
    approved = [m for m in items if m.semantic_text]
    matrix, _ = vectors([m.semantic_text for m in approved], encoder)
    for item, row in zip(approved, matrix):
        yield dict(schema_version="1.0", item_key=item.item_key, embedding_model=encoder.name,
                   model_version=encoder.revision, dimension=encoder.dimension,
                   content_hash=content_hash(item.semantic_text), embedding=row.tolist())


def examples():
    grant = Provenance("demo-1", ("title", "themes"))
    return [
        Media(item_key="movie:synthetic:101", title="雾港第九夜", themes=("悬疑",), provenance=grant),
        Media(item_key="movie:synthetic:102", title="倒数的棋手", themes=("心理博弈",), provenance=grant),
        Media(item_key="anime:synthetic:204", title="山猫便当", themes=("治愈", "日常"), provenance=grant),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bge", action="store_true")
    args = parser.parse_args()
    encoder = FixtureEncoder()
    if args.bge:
        import torch
        encoder = BGE("cuda" if torch.cuda.is_available() else "cpu")
    output = private_path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(row, allow_nan=False) for row in records(examples(), encoder)]
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
