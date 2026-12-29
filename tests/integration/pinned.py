"""The recommendation module of one commit, beside the one of this branch and without touching it.

Read from the objects that git already has, into a directory of its own and under a name of its own, so that nothing of
it is committed here and `backend` stays what it was. Its modules only use each other by relative imports.
"""
import importlib
import io
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
V3 = "3dcdfdbef2332d3e7f607c6e022d0c375c515a7a"  # "Add synthetic multi-channel movie ranking, traceable evidence V3 and Phase 5 evaluation"


def load(directory, commit=V3, name="pinned_v3"):
    """Skips where git does not have the commit, as in a copy of the files or a shallow clone."""
    try:
        packed = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", commit, "backend/domains"], capture_output=True, timeout=30)
    except FileNotFoundError:
        pytest.skip("needs git")
    if packed.returncode:
        pytest.skip(f"git does not have commit {commit[:7]} here")
    target = Path(directory) / name
    with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as files:
        files.extractall(target, filter="data")
    (target / "__init__.py").touch()
    (target / "backend/__init__.py").touch()
    sys.path.insert(0, str(directory))
    try:
        return {part: importlib.import_module(f"{name}.backend.domains.{part}") for part in ("media", "structured", "semantic_v3", "evidence_v3")}
    finally:
        sys.path.remove(str(directory))
