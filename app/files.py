"""Writing files that somebody else will rely on."""
from __future__ import annotations

import errno
import os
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
