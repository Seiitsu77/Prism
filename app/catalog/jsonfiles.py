"""Reading JSON files that people and other programs wrote, and logs that only grow. Needs no database."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.files import keep_private

Model = TypeVar("Model", bound=BaseModel)


def explain(error: ValidationError) -> str:
    """Which entry breaks which rule, and never what the entry says."""
    errors = error.errors(include_url=False, include_context=False, include_input=False)
    problems = [": ".join(filter(None, (".".join(map(str, e["loc"])), e["msg"]))) for e in errors[:10]]
    return "; ".join(problems + ([f"and {len(errors) - 10} more"] if len(errors) > 10 else []))


def parse(kind: type[Model], content: bytes) -> Model:
    """Raises ValueError. A field that is there twice is refused too: readers do not agree on which one counts."""
    try:
        text = content.decode("utf-8-sig")
        found = kind.model_validate_json(text)
        json.loads(text, object_pairs_hook=_once)
        return found
    except UnicodeDecodeError:
        raise ValueError("the file is not UTF-8") from None
    except ValidationError as exc:
        raise ValueError(explain(exc)) from None


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a field or key is there more than once")
    return found


def read_log(path: Path, kind: type[Model]) -> list[Model]:
    """Every entry, oldest first. Without a file there are none.

    One line that cannot be read makes all of it unusable: it could be the one that took something back.
    """
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return []
    *lines, rest = content.split(b"\n")
    if rest:
        raise ValueError(f"{path.name} ends in the middle of line {len(lines) + 1}")
    entries = []
    for number, line in enumerate(lines, 1):
        try:
            entries.append(parse(kind, line))
        except ValueError as exc:
            raise ValueError(f"{path.name}, line {number}: {exc}") from None
    return entries


def add_to_log(path: Path, entry: BaseModel) -> None:
    """For one person at a time: nothing keeps two programs from writing at once."""
    keep_private(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as file:
        file.write(entry.model_dump_json().encode() + b"\n")
        file.flush()
        os.fsync(file.fileno())
