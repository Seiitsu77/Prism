"""Invented catalogues and vectors. The same arguments always produce the same data.

    python -m app.synthetic build/fixture --size 1000 --dimension 64

writes catalog.jsonl, embeddings.jsonl and queries.jsonl. docs/agent/semantic-retrieval.md shows how
to load them. `--demonstration` writes works with recognisable genres instead, for
docs/agent/personalization-demo.md. With `--texts FILE` it takes the part of whoever computes vectors:
it reads what `python -m app.db export-texts` wrote, and writes embeddings.jsonl for those texts only.

No model is involved. Works that share labels get similar vectors, so that searches have something to
find, but nothing here says anything about how good real recommendations are.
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
from sqlalchemy import Engine

from app.catalog.permissions import decide
from app.db.embeddings import EmbeddingSpace

LABELS = [f"标签{n:03}" for n in range(200)]
WEIGHTS = [1 / (n + 1) for n in range(200)]  # A few labels are everywhere and most are rare.
SEMANTIC_FIELDS = ("title", "themes", "genres", "tags")


def permit(engine: Engine, source: str = "synthetic") -> None:
    """Nobody else has a say in what we made up ourselves. Only for tests and benchmarks."""
    decide(engine, source, ("store", "display", "embed", "redistribute"), allowed=True,
           basis="invented by app/synthetic.py", decided_by="project")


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


# For each genre, the themes and the tags that its works choose from. Some themes occur in several.
GENRES = {
    "科幻": (("时间旅行", "人工智能", "星际探索", "末日求生"), ("太空站", "机器人", "平行宇宙", "硬科幻", "赛博朋克")),
    "悬疑": (("心理博弈", "密室追凶", "身份之谜"), ("反转", "雨夜", "侦探", "小镇", "不可靠叙述")),
    "爱情": (("久别重逢", "跨越阶层", "时间旅行"), ("书信", "海边", "夏天", "异国", "错过")),
    "喜剧": (("阴差阳错", "小人物逆袭", "家庭和解"), ("方言", "婚礼", "公路", "冒牌货", "冷幽默")),
    "恐怖": (("古宅诅咒", "身份之谜", "末日求生"), ("伪纪录片", "民俗", "地下室", "午夜", "玩偶")),
    "战争": (("战友情谊", "绝境突围", "家国抉择"), ("战壕", "空战", "战地医院", "密电", "冬季")),
    "奇幻": (("屠龙冒险", "异界穿越", "成长试炼"), ("魔法学院", "古老预言", "精灵", "会说话的动物", "王国")),
    "犯罪": (("完美劫案", "卧底人生", "心理博弈"), ("黑帮", "码头", "法庭", "追车", "假钞")),
    "历史": (("王朝更迭", "家国抉择", "跨越阶层"), ("宫廷", "商队", "变法", "史官", "古城")),
    "音乐": (("乐队起落", "成长试炼", "小人物逆袭"), ("钢琴", "地下现场", "合唱团", "巡演", "唱片店")),
}
ANYWHERE = ("群像", "慢节奏", "双线叙事", "开放结局", "长镜头", "改编", "独立制作", "黑白")


def demonstration(movies: int = 24, anime: int = 6) -> Iterator[str]:
    """So many works for each genre. The titles only name the genre, so that a list explains itself."""
    rng = random.Random(23)
    number = 0
    for domain, unit, lengths, count in (("movie", "minutes", (80, 170), movies), ("anime", "episodes", (6, 48), anime)):
        for turn in range(1, count + 1):
            for genre, (themes, tags) in GENRES.items():
                number += 1
                yield json.dumps({
                    "schema_version": 1, "item_key": f"{domain}:taste:{number}",
                    "title": f"合成{genre}{'片' if domain == 'movie' else '动漫'} {turn:02}",
                    "description": f"自编的{genre}作品，用于演示。", "genres": [genre],
                    "themes": rng.sample(themes, rng.randint(1, 2)),
                    "tags": [*rng.sample(tags, 2), rng.choice(ANYWHERE)],
                    "quality_prior": round(rng.uniform(0.3, 0.95), 2) if rng.random() > 0.05 else None,
                    unit: rng.randint(*lengths) if rng.random() > 0.05 else None,
                    "provenance": {"snapshot": "taste-demo-1", "license": "CC0-1.0"}}, ensure_ascii=False)


# How many of 5,000 real films have each genre, as published in docs/agent/wikidata-import-plan.md.
FILM_GENRES = {"剧情": 2517, "喜剧": 959, "动作": 919, "惊悚": 634, "犯罪": 480, "冒险": 452, "恐怖": 447, "科幻": 443,
               "恋爱": 417, "奇幻": 407, "战争": 264, "历史": 127, "纪录": 96}
WITHOUT_GENRE, WITHOUT_LENGTH = 542 / 5000, 249 / 5000
WITHOUT_DIRECTOR, WITHOUT_STUDIO, IN_A_SERIES = 9 / 5000, 1860 / 5000, 485 / 5000
# How many different ones there are, for each film of the catalogue.
DIRECTORS, STUDIOS, ALL_SERIES = 3166 / 5000, 1337 / 5000, 263 / 5000


def films(size: int) -> Iterator[str]:
    """Films that know as little about themselves as the real ones: genres, year, length, who made them, series.

    No themes, tags or quality prior. Every genre is about as frequent as in reality, and some films
    have none. Which genres come together and all years are made up, and so is every single film.
    """
    rng, others = random.Random(size), random.Random(f"who made {size}")

    def one_of(share: float) -> int:
        return others.randint(1, max(1, round(share * size)))
    for number in range(1, size + 1):
        genres: list[str] = []
        known = rng.random() > WITHOUT_GENRE
        while known and not genres:
            # A film without any draws again, so each single chance is a little lower.
            genres = [genre for genre, count in FILM_GENRES.items() if rng.random() < 0.94 * count / 5000]
        yield json.dumps({
            "schema_version": 1, "item_key": f"movie:synthetic:{number}", "title": f"合成电影 {number}",
            "genres": genres, "themes": [], "tags": [], "release_year": rng.randint(1930, 2025),
            "minutes": rng.randint(70, 180) if rng.random() > WITHOUT_LENGTH else None,
            "creators": [f"合成导演 {one_of(DIRECTORS)}"] if others.random() > WITHOUT_DIRECTOR else [],
            "studios": [f"合成公司 {one_of(STUDIOS)}"] if others.random() > WITHOUT_STUDIO else [],
            "family_id": f"series-{one_of(ALL_SERIES)}" if others.random() < IN_A_SERIES else None,
            "provenance": {"snapshot": f"films-{size}", "license": "CC0-1.0"}}, ensure_ascii=False)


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
    parser.add_argument("--demonstration", action="store_true",
                        help="works with recognisable genres, always the same 300, instead of --size works")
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
        lines = list(demonstration() if args.demonstration else records(args.size))
        files = {"catalog": lines, "embeddings": embeddings(space, lines),
                 "queries": map(json.dumps, queries(space, args.queries))}
    for name, lines in files.items():
        with (args.directory / f"{name}.jsonl").open("w", encoding="utf-8", newline="\n") as file:
            file.writelines(line + "\n" for line in lines)
    if not args.texts:
        print(f"Clear these fields when approving: {' '.join(SEMANTIC_FIELDS)}")


if __name__ == "__main__":
    main()
