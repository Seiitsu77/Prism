"""Create sibling Prism worktrees from existing remote branches. Never reset."""
import json
from pathlib import Path
import subprocess

MAIN = Path(__file__).resolve().parents[1]


def git(*args, cwd=MAIN):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


def ensure(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    ensure((MAIN / ".git").exists() and Path(git("rev-parse", "--show-toplevel")).samefile(MAIN),
           "Run from a Prism clone.")
    ensure(git("branch", "--show-current") == "main", "Use prism-main on main.")
    remote = git("remote", "get-url", "origin").lower().removesuffix(".git")
    ensure(remote in ("https://github.com/seiitsu77/prism", "git@github.com:seiitsu77/prism"),
           "Unexpected origin. No changes made.")
    jobs = json.loads((MAIN / "docs/ownership.json").read_text(encoding="utf-8"))
    git("fetch", "origin")
    branches = set(git("branch", "--format=%(refname:short)").splitlines())
    pending = []
    for role, spec in jobs.items():
        folder = MAIN.parent / ("prism-" + role)
        branch = spec["branch"]
        ensure(not folder.is_symlink() and folder.resolve() == folder, f"Linked path: {folder}")
        if (folder / ".git").exists():
            common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=folder)
            ensure(Path(common).samefile(MAIN / ".git") and
                   git("branch", "--show-current", cwd=folder) == branch,
                   f"Unrelated checkout or wrong branch: {folder}")
            continue
        ensure(not folder.exists() or (folder.is_dir() and not any(folder.iterdir())),
               f"Occupied path: {folder}")
        git("rev-parse", "--verify", "refs/remotes/origin/" + branch)
        pending.append((folder, branch))
    for folder, branch in pending:
        if branch in branches:
            git("worktree", "add", str(folder), branch)
        else:
            git("worktree", "add", "--track", "-b", branch, str(folder), "origin/" + branch)
    print(git("worktree", "list"))


if __name__ == "__main__":
    main()
