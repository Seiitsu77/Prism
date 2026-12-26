"""Local-only, synthetic export -> versioned import-embeddings JSONL. No database."""

import argparse
import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from backend.domains.media import TEXT_FIELDS, check_catalog_metadata, clean, split_key
from ml.benchmark.download import private_path
from ml.research.embedding import Encoder, content_hash, vectors
from ml.research.fixture import FixtureEncoder

REPRESENTATION = "semantic-text-1"
FORMAT = "1.0"
FIELDS = {"schema_version", "item_key", "domain", "source", "snapshot", "approved_revision",
          "approved_fields", "representation_version", "semantic_text", "content_hash"}
MOVING = {"latest", "main", "master", "head", "newest", "current"}
RESEARCH = re.compile(r"movielens|myanimelist|mal([ 0-9_:-]|$)|anime[ _-]?compass", re.I)


@dataclass(frozen=True)
class Text:
    key: str
    text: str
    digest: str


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON member")
    return result


def _parse(line: bytes) -> Text:
    row = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
    if (not isinstance(row, dict) or row.keys() != FIELDS or row["schema_version"] != FORMAT
            or row["representation_version"] != REPRESENTATION):
        raise ValueError("unexpected text format")
    domain, source, _ = split_key(row["item_key"])
    check_catalog_metadata(row["snapshot"])
    if (domain != row["domain"] or source != "synthetic" or row["source"] != source
            or type(row["approved_revision"]) is not int or row["approved_revision"] < 1
            or not clean(row["snapshot"]) or RESEARCH.search(row["snapshot"])):
        raise ValueError("not a synthetic export")
    fields = row["approved_fields"]
    if (not isinstance(fields, list) or not fields or any(f not in TEXT_FIELDS for f in fields)
            or len(set(fields)) != len(fields)):
        raise ValueError("invalid approved fields")
    text = row["semantic_text"]
    if not isinstance(text, str) or content_hash(text) != row["content_hash"]:
        raise ValueError("content hash mismatch")
    previous = -1
    for part in text.split("\n"):
        name, _, value = part.partition(": ")
        if (name not in fields or TEXT_FIELDS.index(name) <= previous
                or not value or clean(value) != value):
            raise ValueError("invalid semantic field or order")
        previous = TEXT_FIELDS.index(name)
    if any("\x00" in row[k] for k in ("item_key", "snapshot", "semantic_text")):
        raise ValueError("invalid NUL")
    return Text(row["item_key"], text, row["content_hash"])


def read_export(path: Path, sha256: str) -> list[Text]:
    """Preflight the entire batch before any encoder call or cache write."""
    rows = []
    seen = set()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            digest.update(line)
            try:
                item = _parse(line)
            except (ValueError, TypeError, RecursionError):
                raise ValueError(f"invalid synthetic text export at line {number}") from None
            if item.key in seen:
                raise ValueError(f"duplicate item at line {number}")
            seen.add(item.key)
            rows.append(item)
    if not rows or digest.hexdigest() != sha256:
        raise ValueError("empty export or file checksum mismatch")
    return rows


class _Space:
    """Bind both cache and public version to the exact same recipe."""

    def __init__(self, encoder: Encoder):
        self.encoder = encoder
        self.name = encoder.name
        self.dimension = encoder.dimension
        if (type(self.dimension) is not int or not 1 <= self.dimension <= 16000
                or not all(isinstance(v, str) and v.strip() == v and v and "\0" not in v
                           for v in (self.name, encoder.revision, encoder.recipe))
                or len(self.name) > 200 or RESEARCH.search(self.name)
                or encoder.revision.casefold() in MOVING
                or not re.fullmatch(r"[a-zA-Z0-9._-]{1,90}", encoder.revision)):
            raise ValueError("invalid or unpinned encoder identity")
        self.recipe = f"synthetic/{REPRESENTATION}/l2-f32-v1/{self.dimension}/{encoder.recipe}"
        self.revision = f"{encoder.revision}+{REPRESENTATION}+l2-f32-v1+{content_hash(self.recipe)}"

    def encode(self, texts):
        values = np.asarray(self.encoder.encode(texts))
        if values.dtype.kind not in "fiu" or not np.isfinite(values).all():
            raise ValueError("expected finite numeric vectors")
        return values


def encode_export(path: Path, *, sha256: str, output: Path, cache_dir: Path,
                  encoder: Encoder, batch_size: int = 32) -> dict:
    """Recompute changed texts only. Publish a complete file for the current export."""
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch size must be positive")
    output = private_path(output)
    cache = private_path(cache_dir / "prism-synthetic-v1.sqlite3")
    if output.exists() or output == cache or path.resolve() == cache:
        raise FileExistsError("output exists or files overlap")
    space = _Space(encoder)
    rows = read_export(path, sha256)
    output.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    encoded = 0
    temporary = tempfile.NamedTemporaryFile(dir=output.parent, suffix=".partial", delete=False)
    tmp = Path(temporary.name)
    try:
        with temporary as stream:
            # Bound matrix allocation independently of catalog size. The cache
            # also deduplicates identical text across consecutive windows.
            window = max(batch_size, 1024)
            for start in range(0, len(rows), window):
                group = rows[start:start + window]
                matrix, changed = vectors([r.text for r in group], space, cache, batch_size)
                encoded += changed
                for item, vector in zip(group, matrix, strict=True):
                    if not np.isclose(np.linalg.norm(vector), 1.0):
                        raise ValueError("expected unit vector")
                    record = dict(schema_version=FORMAT, item_key=item.key, content_hash=item.digest,
                                  embedding_model=space.name, model_version=space.revision,
                                  dimension=space.dimension, embedding=vector.tolist())
                    line = (json.dumps(record, ensure_ascii=False, allow_nan=False,
                                       separators=(",", ":")) + "\n").encode("utf-8")
                    stream.write(line)
                    digest.update(line)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp, output)
    finally:
        tmp.unlink(missing_ok=True)
    return dict(embedding_model=space.name, model_version=space.revision, dimension=space.dimension,
                recipe=space.recipe, input_sha256=sha256, output_sha256=digest.hexdigest(),
                rows=len(rows), encoded_texts=encoded, reused_rows=len(rows)-encoded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("texts", type=Path)
    parser.add_argument("--sha256", required=True, help="digest from export-texts")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--encoder", choices=("fixture", "e5-small"), required=True)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args()
    if args.encoder == "e5-small":
        if not args.model_dir:
            parser.error("e5-small requires a local --model-dir")
        from ml.local_e5 import LocalE5
        encoder = LocalE5(args.model_dir, args.device)
    else:
        if args.model_dir or args.device != "cpu":
            parser.error("fixture does not accept model files or CUDA")
        encoder = FixtureEncoder()
    report = encode_export(args.texts, sha256=args.sha256, output=args.output,
                           cache_dir=args.cache_dir, encoder=encoder, batch_size=args.batch_size)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
