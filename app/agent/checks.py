"""Checks on what a message asks for, whichever parser has read it. Each raises Doubt, and then nothing changes."""
from __future__ import annotations

import unicodedata

from app.agent import evidence, instruction
from app.agent.doubt import is_doubtful_write, one_spelling, only_shows
from app.agent.evidence import AGAINST, FOR
from app.agent.intents import FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.lengths import freed as freed_in
from app.agent.lengths import is_vague_length
from app.agent.lengths import lengths as lengths_in
from app.agent.lexicon import TITLE
from app.agent.questions import (
    ANIMATED_FILM,
    CONFLICT,
    NOT_RECORDED,
    NOT_UNDONE,
    ONLY_TWO_CHANNELS,
    TOO_MANY_THEMES,
    TWO_STEPS,
    UNCLEAR,
    WHICH_CHANNEL,
    WHICH_LENGTH,
    WRONG_LENGTH,
    cannot_filter,
    only_upper_limits,
)
from app.schemas import LIMIT_FIELD, MAX_THEMES


class Doubt(Exception):
    """Raised by any check to stop and ask."""

    def __init__(self, reason: str, question: str) -> None:
        super().__init__(reason)
        self.reason, self.question = reason, question


def check_theme_count(themes: tuple[str, ...] | None) -> None:
    """Check the complete edit, after duplicates and removals, before constructing SearchIntent."""
    if themes and len(themes) > MAX_THEMES:
        raise Doubt("form", TOO_MANY_THEMES)


def check_write(text: str, intent: FeedbackIntent | UndoIntent) -> None:
    """The rules leave out clauses that they do not know. Next to a write, those have to be harmless."""
    if isinstance(intent, FeedbackIntent) and intent.title:
        # evidence.prepare leaves short English titles in place, and "Up" is no word to wonder about here.
        text = text.replace(one_spelling(unicodedata.normalize("NFKC", intent.title)), TITLE)
    if not only_shows(text) and instruction.wants_more_than_feedback(text):
        raise Doubt("two_steps", TWO_STEPS)
    if is_doubtful_write(text):
        raise Doubt("talk", NOT_UNDONE if isinstance(intent, UndoIntent) else NOT_RECORDED)


def check_supported(text: str) -> None:
    """Years, ratings, countries, people and the like, which no filter can express."""
    if kind := evidence.unsupported(text):
        raise Doubt(kind, cannot_filter(kind))


def check_bounds(text: str) -> None:
    """Lower bounds, ranges and rough lengths. There are upper limits only."""
    lengths = lengths_in(text)
    if len(lengths) > 1 or lengths and lengths[0].limit is None:
        raise Doubt("length", only_upper_limits("集" if lengths[0].unit == "max_episodes" else "分钟"))


def check_complete(intent: SearchIntent, text: str, context: IntentContext) -> None:
    """Whether the search leaves out a length, a channel or an English theme that the message names."""
    limits = {name: value for name in LIMIT_FIELD.values() if (value := getattr(intent, name)) is not None}
    if limits != {length.unit: length.limit for length in lengths_in(text)}:
        raise Doubt("length", UNCLEAR)
    target = intent.domain or context.filters.domain
    channels = evidence.channels(text)
    possible = {name for name, side in channels.items() if side != AGAINST}
    if channels.get(target) == AGAINST or possible and target not in possible:
        raise Doubt("channel", ONLY_TWO_CHANNELS if possible == {"other"} else WHICH_CHANNEL)
    # The rules read Chinese themes only, and would leave out the first half of "funny 的电影".
    known = {*(intent.themes or ()), *(intent.avoid or ()), *context.filters.themes, *context.avoided}
    if any(mention.said.isascii() and not mention.means & known for mention in evidence.themes(text)):
        raise Doubt("theme", UNCLEAR)


def check_possible(text: str) -> None:
    """Refuses what nobody has to interpret to know that it cannot be done."""
    check_supported(text)
    if evidence.is_animated_film(text):
        raise Doubt("channel", ANIMATED_FILM)
    if evidence.is_ambiguous(text):
        raise Doubt("ambiguous", UNCLEAR)
    channels = evidence.channels(text)
    if channels.get("other", AGAINST) != AGAINST:
        raise Doubt("channel", ONLY_TWO_CHANNELS)
    if channels.get("anime") == channels.get("movie") == FOR:
        raise Doubt("channel", WHICH_CHANNEL)
    lengths, freed = lengths_in(text), freed_in(text)
    if lengths and freed:
        raise Doubt("conflict", CONFLICT)
    check_bounds(text)
    if is_vague_length(text):
        raise Doubt("length", WHICH_LENGTH)
    themes = evidence.themes(text)
    wanted = [m.means for m in themes if m.side == FOR]
    if wanted and evidence.any_theme(text) or any(len(m.means) == 1 and m.means in wanted for m in themes if m.side == AGAINST):
        raise Doubt("conflict", CONFLICT)


def check_search(intent: SearchIntent, text: str, context: IntentContext) -> None:
    """What a finished search has to agree with, whoever proposed it."""
    check_complete(intent, text, context)
    target = intent.domain or context.filters.domain
    misplaced = any(getattr(intent, name) is not None for name in LIMIT_FIELD.values() if name != LIMIT_FIELD[target])
    if misplaced or intent.drop_limit not in (None, LIMIT_FIELD[target]) and not intent.domain:
        raise Doubt("length", WRONG_LENGTH)
