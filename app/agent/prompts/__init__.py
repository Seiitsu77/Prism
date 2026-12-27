"""The words that go to a model, each in a file of its own with a version in its name.

Editing a version that is in use would change what the model does without anybody noticing, so a test keeps the
digest of every one. New words get a new file.
"""
from __future__ import annotations

from functools import cache
from pathlib import Path

PERSONA = "persona-1"  # Who is talking. Goes in front of every text that a model writes for people.
CHOOSE = "choose-1"  # How to pick a tool.
ANSWER = "answer-1"  # How to word an answer about works.
CHAT = "chat-1"  # How to answer small talk.


def check() -> None:
    """Called at the start, so that a file which was not deployed is noticed then and not by the first person."""
    for name in (PERSONA, CHOOSE, ANSWER, CHAT):
        load(name)


@cache
def load(name: str) -> str:
    return (Path(__file__).parent / f"{name}.md").read_text(encoding="utf-8").strip()
