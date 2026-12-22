"""Explicit GroupLens download. No network access at import or benchmark time."""

import argparse
import hashlib
import json
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

DEFAULT_DIR = Path("ml/raw/ml-32m")
URL = "https://files.grouplens.org/datasets/movielens/ml-32m.zip"
# File checksums published in the official ml-32m README.
OFFICIAL = {
    "movies.csv": "0df90835c19151f9d819d0822e190797",
    "ratings.csv": "cf12b74f9ad4b94a011f079e26d4270a",
}


def private_path(path: Path) -> Path:
    """Keep generated research data out of version control."""
    path = path.resolve()
    root = Path(__file__).resolve().parents[2]
    if path.is_relative_to(root):
        allowed = root / "ml" / "raw"
        if not path.is_relative_to(allowed):
            raise ValueError("use ml/raw/ or a local directory outside this repository")
    return path


def digests(path: Path) -> dict[str, str]:
    md5 = hashlib.md5(usedforsecurity=False)
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(2**20), b""):
            md5.update(block)
            sha.update(block)
    return {"md5": md5.hexdigest(), "sha256": sha.hexdigest()}


def verify(folder: Path, *, official: bool) -> dict:
    files = {name: digests(folder / name) for name in OFFICIAL}
    if official and any(files[name]["md5"] != expected for name, expected in OFFICIAL.items()):
        raise ValueError("MovieLens 32M checksum mismatch")
    return files


def download(destination: Path) -> dict:
    destination = private_path(destination)
    if destination.exists():
        return verify(destination, official=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)
        archive = stage / "ml-32m.zip"
        with urllib.request.urlopen(URL, timeout=120) as response, archive.open("xb") as out:
            shutil.copyfileobj(response, out, length=2**20)
        result = stage / "verified"
        result.mkdir()
        with zipfile.ZipFile(archive) as source:
            for name in OFFICIAL:
                with source.open("ml-32m/" + name) as data, (result / name).open("xb") as out:
                    shutil.copyfileobj(data, out, length=2**20)
        checksums = verify(result, official=True)
        manifest = {"source": URL, "archive": digests(archive), "files": checksums}
        (result / "checksums.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        result.rename(destination)
        return checksums


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args()
    print(json.dumps(download(args.data_dir), indent=2))
