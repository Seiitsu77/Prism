"""Explicit download of the pinned public dense encoder. No dataset goes online."""

import hashlib
from pathlib import Path

MODEL = "BAAI/bge-m3"
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
DIRECTORY = Path("ml/raw") / REVISION
WEIGHTS = "pytorch_model.bin"
SHA256 = "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download():
    import requests

    DIRECTORY.mkdir(exist_ok=True, parents=True)
    for name in ("config.json", "tokenizer_config.json", "special_tokens_map.json",
                 "tokenizer.json", WEIGHTS):
        dest = DIRECTORY / name
        if dest.exists():
            if name == WEIGHTS and digest(dest) != SHA256:
                raise ValueError("Unexpected model checksum")
            continue
        tmp = dest.with_suffix(".part")
        url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
        with requests.get(url, timeout=120, stream=True) as response:
            if response.status_code != 200:
                raise RuntimeError(f"Download failed: {name} HTTP {response.status_code}")
            with tmp.open("wb") as out:
                for chunk in response.iter_content(2**20):
                    out.write(chunk)
        if name == WEIGHTS and digest(tmp) != SHA256:
            raise ValueError("Unexpected model checksum")
        tmp.replace(dest)
        print(name, dest.stat().st_size, flush=True)


if __name__ == "__main__":
    download()
