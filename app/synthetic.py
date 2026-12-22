"""Invented catalogues and vectors. The same arguments always produce the same data.

    python -m app.synthetic build/fixture --size 1000 --dimension 64

writes catalog.jsonl, embeddings.jsonl and queries.jsonl. docs/agent/semantic-retrieval.md shows how
to load them. With `--texts FILE` it takes the part of whoever computes vectors instead: it reads what
`python -m app.db export-texts` wrote, and writes embeddings.jsonl for those texts only. No model is involved: works that share labels get similar vectors, so that searches
have something to find, but nothing here says anything about how good real recommendations are.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

from backend.domains.media import TEXT_FIELDS, Media, Provenance

from app.db.embeddings import EmbeddingSpace

LABELS = [f"标签{n:03}" for n in range(200)]
WEIGHTS = [1 / (n + 1) for n in range(200)]  # A few labels are everywhere and most are rare.
SEMANTIC_FIELDS = ("title", "themes", "genres", "tags")


def records(size: int) -> Iterator[str]:
    """Half movies, half anime. A tenth has no known length and another tenth no quality prior."""
    rng = random.Random(size)
    for number in range(size):
        domain, unit, lengths = (("movie", "minutes", (60, 200)), ("anime", "episodes", (1, 60)))[number % 2]
        labels = rng.choices(LABELS, WEIGHTS, k=8)
        yield json.dumps({
            "schema_version": 1, "item_key": f"{domain}:synthetic:{number}", "title": f"合成作品 {number}",
            "description": "自编简介。" * 40, "themes": labels[:2], "genres": labels[2:4], "tags": labels[4:],
            "creators": [{"name": f"作者{rng.randrange(size)}", "role": "导演"}], "studios": ["合成工作室"],
            "release_year": rng.randint(1960, 2026), "quality_prior": rng.random() if rng.random() > 0.1 else None,
            unit: rng.randint(*lengths) if rng.random() > 0.1 else None,
            "provenance": {"snapshot": f"benchmark-{size}", "license": "CC0-1.0"}})


class Vectors:
    """Stands in for a model: a direction for each label, their sum for a work, and some noise."""

    def __init__(self, space: EmbeddingSpace) -> None:
        rng = random.Random(f"{space.model} {space.version} {space.dimension}")
        self._space, self._dimension = space, space.dimension
        self._directions = {label: [rng.gauss(0, 1) for _ in range(space.dimension)] for label in LABELS}
        self._noise = [rng.gauss(0, 1.5) for _ in range(space.dimension + 200_000)]

    def of(self, labels: Iterable[str], seed: str) -> list[float]:
        start = random.Random(seed).randrange(len(self._noise) - self._dimension)
        parts = [self._noise[start:start + self._dimension], *map(self._direction, sorted(set(labels)))]
        total = [math.fsum(values) for values in zip(*parts)]
        length = math.sqrt(math.fsum(value * value for value in total))
        return [round(value / length, 6) for value in total]

    def _direction(self, label: str) -> list[float]:
        if label not in self._directions:  # Not one of LABELS, so the text is not from `records`.
            rng = random.Random(f"{self._space.model} {self._space.version} {self._dimension} {label}")
            self._directions[label] = [rng.gauss(0, 1) for _ in range(self._dimension)]
        return self._directions[label]


def content_hash(record: dict[str, Any], semantic_fields: Sequence[str]) -> str:
    """Worked out from the record alone, as whoever computes the vectors has to do it."""
    media = Media(item_key=record["item_key"], provenance=Provenance(record["provenance"]["snapshot"],
                                                                     tuple(semantic_fields)),
                  **{name: record[name] for name in TEXT_FIELDS if record.get(name)})
    if media.semantic_text is None:
        raise ValueError(f"{media.item_key} has no text in {', '.join(semantic_fields) or 'any field'}")
    return hashlib.sha256(media.semantic_text.encode("utf-8")).hexdigest()


def embeddings(space: EmbeddingSpace, catalogue: Iterable[str],
               semantic_fields: Sequence[str] = SEMANTIC_FIELDS) -> Iterator[str]:
    """One line for each record, in the format that `python -m app.db import-embeddings` reads."""
    vectors = Vectors(space)
    for line in catalogue:
        record = json.loads(line)
        labels = [*record["themes"], *record["genres"], *record["tags"]]
        yield _line(space, record["item_key"], content_hash(record, semantic_fields),
                    vectors.of(labels, record["item_key"]))


def embed(space: EmbeddingSpace, exported: Iterable[str]) -> Iterator[str]:
    """The same for the lines of an export, which hold the text instead of the record."""
    vectors = Vectors(space)
    for line in exported:
        found = json.loads(line)
        if hashlib.sha256(found["semantic_text"].encode("utf-8")).hexdigest() != found["content_hash"]:
            raise ValueError(f"{found['item_key']}: the text does not match its content_hash")
        parts = dict(part.split(": ", 1) for part in found["semantic_text"].split("\n"))
        labels = [label for name in ("themes", "genres", "tags") if name in parts for label in parts[name].split(" | ")]
        yield _line(space, found["item_key"], found["content_hash"], vectors.of(labels, found["item_key"]))


def _line(space: EmbeddingSpace, item_key: str, content_hash: str, vector: list[float]) -> str:
    return json.dumps({"schema_version": "1.0", "item_key": item_key, "embedding_model": space.model,
                       "model_version": space.version, "dimension": space.dimension, "content_hash": content_hash,
                       "embedding": vector})


def queries(space: EmbeddingSpace, count: int) -> list[list[float]]:
    """What somebody might ask for: a few labels, and never exactly an existing work."""
    rng, vectors = random.Random(count), Vectors(space)
    return [vectors.of(rng.choices(LABELS, WEIGHTS, k=3), f"query {number}") for number in range(count)]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.synthetic", description=__doc__.partition("\n")[0])
    parser.add_argument("directory", type=Path, help="where to write; files of the same name are replaced")
    parser.add_argument("--size", type=int, default=1000, help="number of works, half of them movies")
    parser.add_argument("--dimension", type=int, default=64)
    parser.add_argument("--model", default="synthetic")
    parser.add_argument("--model-version", default="1")
    parser.add_argument("--queries", type=int, default=20)
    parser.add_argument("--texts", type=Path, metavar="FILE", help="only compute vectors for these exported texts")
    args = parser.parse_args(argv)
    space = EmbeddingSpace(args.model, args.model_version, args.dimension)
    args.directory.mkdir(parents=True, exist_ok=True)
    if args.texts:
        files = {"embeddings": embed(space, args.texts.read_text("utf-8").splitlines())}
    else:
        files = {"catalog": records(args.size), "embeddings": embeddings(space, records(args.size)),
                 "queries": map(json.dumps, queries(space, args.queries))}
    for name, lines in files.items():
        with (args.directory / f"{name}.jsonl").open("w", encoding="utf-8", newline="\n") as file:
            file.writelines(line + "\n" for line in lines)
    if not args.texts:
        print(f"Clear these fields when approving: {' '.join(SEMANTIC_FIELDS)}")


if __name__ == "__main__":
    main()
