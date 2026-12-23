"""Exercise actual export and import serializers across two isolated Python environments."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from app.catalog.embeddings import EmbeddingRecord, _check_space, parse
from app.catalog.media import check_representation, content_hash
from app.catalog.texts import ApprovedText, _line
from app.db.embeddings import EmbeddingSpace
from backend.domains.media import Media, Provenance


def examples():
    for domain, title, description in (
        ("movie", "纸风船", "一只纸船沿河漂走。"),
        ("anime", "紙の舟", "子どもたちが川で紙の船を流す。"),
        ("tv", "Harbour Clock", "A clockmaker repairs the town clock."),
        ("game", "时钟工坊", "玩家用齿轮修复钟楼。"),
    ):
        item = Media(item_key=f"{domain}:synthetic:11", title=title, description=description,
                     provenance=Provenance("invented-v1", ("title", "description")))
        yield _line(ApprovedText(item.item_key, 1, "usable", True, item, content_hash(item)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--encoder-python", type=Path, required=True)
    args = parser.parse_args()
    check_representation()
    rows = list(examples())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        texts = root / "texts.jsonl"
        texts.write_bytes(b"".join(json.dumps(r, ensure_ascii=False).encode() + b"\n" for r in rows))
        sha = hashlib.sha256(texts.read_bytes()).hexdigest()
        original = None
        for file, expected in (("first", 4), ("again", 0)):
            path = root / file
            command = [str(args.encoder_python.resolve()), "-m", "ml.semantic_pipeline", str(texts),
                       "--sha256", sha, "--output", str(path), "--cache-dir", str(root / "cache"),
                       "--encoder", "fixture", "--batch-size", "2"]
            stats = json.loads(subprocess.check_output(command, cwd=Path(__file__).resolve().parents[2]))
            assert stats["encoded_texts"] == expected
            space = EmbeddingSpace(stats["embedding_model"], stats["model_version"], stats["dimension"])
            _check_space(space)
            data = path.read_bytes()
            assert original is None or original == data
            original = data
            for i, (line, row) in enumerate(zip(data.splitlines(), rows, strict=True), 1):
                record = parse(i, line, space)
                assert isinstance(record, EmbeddingRecord)
                assert (record.item_key, record.content_hash) == (row["item_key"], row["content_hash"])
            print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    main()
