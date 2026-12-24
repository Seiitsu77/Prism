"""Check byte identity without possessing any production input."""
import hashlib
from pathlib import Path

from scripts.check_movie_bundle import EXPECTED, check


def test_manifest_agrees_with_the_handoff():
    guide = Path("docs/agent/local-real-catalog.md").read_text(encoding="utf-8")
    assert len(EXPECTED) == len(set(EXPECTED.values())) == 3
    for name, digest in EXPECTED.items():
        assert Path(name).name in guide and digest in guide


def test_report_all_inputs_and_never_modify_them(tmp_path):
    content = b"x" * (1024 * 1024) + b"\r\n"
    digest = hashlib.sha256(content).hexdigest()
    manifest = {name: digest for name in ("present", "changed", "unreadable", "missing")}
    (tmp_path / "present").write_bytes(content)
    (tmp_path / "changed").write_bytes(content[:-2] + b"\n")
    (tmp_path / "unreadable").mkdir()
    assert check(tmp_path, manifest) == {
        "present": "ok", "changed": "mismatch", "unreadable": "unreadable", "missing": "missing"}
    assert (tmp_path / "present").read_bytes() == content
    assert (tmp_path / "changed").read_bytes() == content[:-2] + b"\n"
    assert not (tmp_path / "missing").exists()
