"""Check committed, staged, modified and untracked paths from the current branch."""
import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=root).decode("utf-8")


specs = json.loads((root / "docs/ownership.json").read_text(encoding="utf-8"))
branch = git("branch", "--show-current").strip()
rule = next((s for s in specs.values() if s["branch"] == branch), None)
if not rule:
    raise SystemExit("Select a registered feature branch.")
paths = set()
for args in [("diff", "--no-renames", "--name-only", "-z", "origin/main...HEAD"),
             ("diff", "--no-renames", "--name-only", "-z", "HEAD"),
             ("ls-files", "--others", "--exclude-standard", "-z")]:
    paths.update(git(*args).split(chr(0)))
bad = sorted(p for p in paths if p and not p.startswith(tuple(rule["prefixes"])))
if bad:
    raise SystemExit("Outside assigned scope: " + ", ".join(bad))
print("Scope OK:", branch)
