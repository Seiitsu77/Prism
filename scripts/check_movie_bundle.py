"""Read-only preflight for the first movie batch. No network, database or title output."""
import argparse
import hashlib
from pathlib import Path

# Frozen inputs in docs/agent/local-real-catalog.md. A new batch requires a separate review.
EXPECTED = {
    "catalog-5000-v4/catalog.jsonl": "4c8361373f026852f0a35a120edef1e36efd2a5bc128740f3fae3c573b8a06a2",
    "catalog-5000-v4/presentations.jsonl": "3607324de09cfeb8798c8a802c75b565a770da4a3fe05fa802366fc441ebc9c4",
    "phase26b/titles-v1.json": "07a75b3850f69fb8defeed5be51bf27b96f47df31f0865a432aa7ed8ca7cdee7",
}


def check(folder: Path, expected: dict[str, str]) -> dict[str, str]:
    result = {}
    for name, checksum in expected.items():
        digest = hashlib.sha256()
        try:
            with (folder / name).open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
        except FileNotFoundError:
            result[name] = "missing"
        except OSError:
            result[name] = "unreadable"
        else:
            result[name] = "ok" if digest.hexdigest() == checksum else "mismatch"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="path to the recommendation worktree's ml/raw directory")
    results = check(parser.parse_args().folder, EXPECTED)
    for filename, status in results.items():
        print(f"{status:10} {filename}")
    raise SystemExit(0 if all(status == "ok" for status in results.values()) else 1)
