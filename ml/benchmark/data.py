"""Columnar MovieLens input; rating values survive validation, including low ratings."""

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ml.adapters import MovieLensAdapter, ResearchMovie
from .download import verify

COLUMNS = ["userId", "movieId", "rating", "timestamp"]
EVENT = np.dtype([("user", "i4"), ("item", "i4"), ("rating", "f4"), ("time", "i4")])
VERSION = "ml-32m-2023-10-13"


@dataclass
class Dataset:
    movies: tuple[ResearchMovie, ...]
    events: np.ndarray
    stats: dict


def load(folder: Path, *, official: bool, chunk_size: int = 500_000) -> Dataset:
    checksums = verify(folder, official=official)
    adapter = MovieLensAdapter()
    version = VERSION if official else "synthetic-v1"
    with (folder / "movies.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(adapter.columns):
            raise ValueError("invalid movies.csv header")
        movies = {}
        for row in reader:
            item = adapter.normalize(row, snapshot=version)
            key = int(item.item_key.rsplit(":", 1)[1])
            if key > 2**31 - 1 or key in movies:
                raise ValueError("invalid or duplicate movie")
            movies[key] = item
    if not movies:
        raise ValueError("empty catalog")
    ids = np.array(sorted(movies), dtype=np.int32)
    path = folder / "ratings.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if next(csv.reader(stream), None) != COLUMNS:
            raise ValueError("invalid ratings.csv header")
    blocks = []
    previous = 0
    users = 0
    # The release is ordered by userId, movieId. Checking across block boundaries
    # detects duplicates without a 32-million-entry Python set.
    types = {name: "float64" if name == "rating" else "int64" for name in COLUMNS}
    with pd.read_csv(path, chunksize=chunk_size, dtype=types, skip_blank_lines=False) as chunks:
        for block in chunks:
            if not len(block):
                continue
            if not isinstance(block.index, pd.RangeIndex) or block.isna().any().any():
                raise ValueError("invalid or missing rating field")
            user, movie, rating, timestamp = (block[c].to_numpy() for c in COLUMNS)
            if min(user.min(), movie.min()) <= 0 or max(user.max(), movie.max()) >= 2**31:
                raise ValueError("invalid interaction identifier")
            if not np.isin(rating, np.arange(0.5, 5.5, 0.5)).all():
                raise ValueError("invalid rating")
            if timestamp.min() < 788918400 or timestamp.max() >= 1697241600:
                raise ValueError("timestamp outside release")
            pairs = (user << 32) + movie
            if pairs[0] <= previous or np.any(pairs[1:] <= pairs[:-1]):
                raise ValueError("duplicate or unsorted interaction")
            users += int(user[0] != (previous >> 32)) + np.count_nonzero(user[1:] != user[:-1])
            previous = int(pairs[-1])
            index = np.searchsorted(ids, movie)
            if index.max() >= len(ids) or np.any(ids[index] != movie):
                raise ValueError("unknown movie")
            events = np.empty(len(block), dtype=EVENT)
            events["user"], events["item"] = user, index
            events["rating"], events["time"] = rating, timestamp
            blocks.append(events)
    if not blocks:
        raise ValueError("empty ratings")
    events = np.concatenate(blocks)
    blocks.clear()
    if official and (len(ids), len(events), users) != (87585, 32000204, 200948):
        raise ValueError("unexpected MovieLens 32M cardinality")
    stats = {
        "version": version, "checksums": checksums, "movies": len(ids), "users": int(users),
        "ratings": len(events), "positives": int(np.count_nonzero(events["rating"] >= 4)),
        "first_timestamp": int(events["time"].min()), "last_timestamp": int(events["time"].max()),
    }
    return Dataset(tuple(movies[k] for k in ids), events, stats)


def synthetic(folder: Path) -> None:
    """Original fixture with historical users and future rating sessions."""
    with (folder / "movies.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(MovieLensAdapter.columns)
        for i in range(1, 65):
            writer.writerow([i, f"Trial Series {i} (2015)", ("Drama", "Mystery", "Comedy")[i % 3]])
    with (folder / "ratings.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(COLUMNS)
        for u in range(1, 401):
            if u <= 200:
                for i in range(1, 65):
                    writer.writerow([u, i, 4.5 if i % 3 == u % 3 else 2, 1500000000 + i])
            else:
                for i in range(1, 65):
                    if i % 3 == u % 3:
                        writer.writerow([u, i, 4, 1580000000 + i * 1000])
