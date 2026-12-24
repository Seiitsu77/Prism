"""Writing files that somebody else will rely on."""
from __future__ import annotations

import errno
import os
import secrets
import subprocess
from pathlib import Path


def publish(unfinished: Path, path: Path) -> None:
    """Gives the finished file its name in a single step, which fails if anything has that name already.

    `rename` replaces an existing file on Linux, and a hard link does so nowhere. Some file systems have
    none, such as FAT. The export fails there, because every other way could cost somebody a file.
    """
    try:
        os.link(unfinished, path)
    except FileExistsError:
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(path)) from None
    except OSError as exc:
        raise OSError(exc.errno, f"{exc.strerror} (the file system has to support hard links)", str(path)) from exc


def write_new(path: Path, content: bytes) -> None:
    """The whole file or none, and never in place of another one."""
    unfinished = path.with_name(f"prism-export-{secrets.token_hex(8)}.partial")
    try:
        with unfinished.open("xb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        publish(unfinished, path)
    finally:
        unfinished.unlink(missing_ok=True)


def keep_private(path: Path) -> None:
    """Refuses a place from where Git would take the file along. Real data must never be committed."""
    path = path.absolute()
    folder = next(parent for parent in path.parents if parent.is_dir())
    try:
        found = subprocess.run(["git", "-C", str(folder), "check-ignore", "--quiet", "--", str(path)],
                               capture_output=True, check=False)
    except FileNotFoundError:  # Without Git nothing is committed.
        return
    if found.returncode == 1:  # 0: it is ignored. 128: this is no repository.
        raise ValueError(f"Git does not ignore {path}, so it could be committed by mistake; use a folder below data")
