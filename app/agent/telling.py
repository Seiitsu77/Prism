"""Lets a model word answers that change nothing, and only shows what holds up. docs/agent/phase5-agent.md

What happens in a work is only ever told in the words of its record. The model does not even get to see the synopsis:
those that did turned "should have left the city" into "should not leave the city", and no check by words finds that.
It writes what goes next to it: when a work suits, and what sets it apart from another one, from tags, year and length.

It gets what the tools have found, and never the session. grounding.py goes through what it writes, and the templates
in voice.py say the same without it. What a model may not word, whatever it can do: why something is on the list, how
far an answer reaches, and anything that has been changed.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import replace
from time import perf_counter
from typing import Any

from app import telemetry
from app.agent import grounding, prompts, voice
from app.agent.providers import Request, Streaming, Unavailable
from app.knowledge import Facts
from app.library import Work

logger = logging.getLogger("prism.agent")

MOST_TOKENS = 260
_TASKS = {
    "advice": "The person is just being shown the title, the tags, the length and the synopsis. Add one sentence, two at the most: for which mood or evening this work suits. Do not say what it is about.",
    "compare": "Say which of these works suits which mood or how much time. Name each of them.",
    "liked": "The person is just being shown the title and the synopsis of \"work\", and has said that they like \"liked\". Add one or two sentences: for which mood or evening \"work\" suits, and what the two have in common or where they differ. Do not say what they are about.",
}


def _example(task: str, lang: str, answer: str, **facts: Any) -> tuple[str, str]:
    return _json({"task": _TASKS[task], "reply_in": _language(lang), "facts": facts}), answer


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _language(lang: str) -> str:
    return "Chinese" if lang == "zh" else "English"


def _film(title: str, year: int, minutes: int, *tags: str) -> dict[str, Any]:
    return {"title": title, "kind": "film", "year": year, "tags": tags, "minutes": minutes}


_CLOCK, _BUS = _film("钟表匠的雨季", 2013, 93, "奇幻", "剧情"), _film("末班车有风", 2019, 121, "喜剧")
_LAMP, _DINER = _film("Harbor Lamp", 2011, 110, "mystery"), _film("Paper Moon Diner", 2020, 84, "comedy")
# Invented, like everything that the tests know. They show how far an answer goes.
EXAMPLES = {"zh": (
    _example("advice", "zh", "想看点奇幻的晚上，放它正合适，93 分钟也不用熬夜 🌧️", work=_CLOCK),
    _example("compare", "zh", "想换换口味、来点奇幻的，就选《钟表匠的雨季》，93 分钟也不长。想笑一笑就选《末班车有风》，不过要 121 分钟，得多留点时间。", works=[_CLOCK, _BUS]),
    _example("liked", "zh", "跟《末班车有风》不是一路：那部是喜剧，这部是奇幻加剧情，想换换口味的晚上可以试试。它还短了 28 分钟。", work=_CLOCK, liked=_BUS),
), "en": (
    _example("advice", "en", "A good one for a night when you're in the mood for a mystery, as long as you have 110 minutes to spare.", work=_LAMP),
    _example("compare", "en", "In the mood for a mystery? Take “Harbor Lamp”. “Paper Moon Diner” is the comedy, and at 84 minutes it's 26 minutes shorter.", works=[_LAMP, _DINER]),
    _example("liked", "en", "Nothing like “Paper Moon Diner”: that one's a comedy, this one's a mystery, and it runs 26 minutes longer. Pick it for an evening when you're up for a puzzle.", work=_LAMP, liked=_DINER),
)}


def ask(provider: Streaming, request: Request, purpose: str) -> str:
    """One question to a model, with a line in the log about what it took."""
    start = perf_counter()
    try:
        answer = provider.stream(request)
    except Unavailable as problem:
        telemetry.model_call(purpose, provider.name, provider.model, str(problem), telemetry.milliseconds(start))
        raise
    telemetry.model_call(purpose, provider.name, provider.model, "OK", telemetry.milliseconds(start), answer.first_ms, answer.input_tokens, answer.output_tokens)
    return answer.text


_LEAKED = re.compile(r"钟表匠|末班车|harbor lamp|paper moon", re.IGNORECASE)


class ModelComposer:
    def __init__(self, provider: Streaming) -> None:
        if provider.external:
            raise ValueError("records of the catalogue may only go to a model on this computer")
        self._provider = provider

    def compose(self, facts: Facts, lang: str) -> str | None:
        """An answer about works. Short facts, such as a length, need no model, and neither do a synopsis on its own and
        what is not known."""
        if not _cleared(*facts.works):
            return None
        if facts.outcome != "found" or facts.statement or not all(work.labels for work in facts.works):
            return None
        if facts.tool == "compare_items" and facts.topic in ("overview", "better"):
            return self._write("compare", {"works": [_known(work, lang) for work in facts.works]}, facts.works, lang)
        return None

    def advice(self, work: Work, liked: Work | None, lang: str) -> str | None:
        """When a work suits, to go after what is on record. This has no part in the order of the list."""
        if not work.labels or not _cleared(work, *([liked] if liked else [])):
            return None
        if liked and liked.labels:
            return self._write("liked", {"work": _known(work, lang), "liked": _known(liked, lang)}, (work, liked), lang)
        return self._write("advice", {"work": _known(work, lang)}, (work,), lang)

    def chat(self, message: str, lang: str) -> str | None:
        question = _json({"message": message, "reply_in": _language(lang)})
        text = self._ask(prompts.CHAT, question, "chat", lang)
        return text if text and grounding.is_small_talk(text, lang) else self._refused("chat", text)

    def _write(self, task: str, known: dict[str, Any], works: tuple[Work, ...], lang: str) -> str | None:
        works = tuple(replace(work, synopsis=None) for work in works)  # So that a word about the plot counts as made up.
        question = _json({"task": _TASKS[task], "reply_in": _language(lang), "facts": known})
        text = self._ask(prompts.ANSWER, question, "answer", lang)
        # Small models sometimes go on about the works of the examples.
        leaked = text and _LEAKED.search(text) and not _LEAKED.search(question)
        fine = grounding.kept(text, works, lang, all_of_them=task == "compare") if text and not leaked else None
        return fine or self._refused("answer", text)

    def _ask(self, prompt: str, question: str, purpose: str, lang: str) -> str | None:
        system = f"{prompts.load(prompts.PERSONA)}\n\n{prompts.load(prompt)}"
        try:
            return ask(self._provider, Request(system, EXAMPLES[lang] if prompt == prompts.ANSWER else (), question, None, MOST_TOKENS, varied=True), purpose).strip()
        except Unavailable:
            return None

    @staticmethod
    def _refused(purpose: str, text: str | None) -> None:
        if text is not None:
            logger.info("The model's %s was not shown, because it did not hold up", purpose)


def _cleared(*works: Work) -> bool:
    """Whether a model may be given what _known() tells about these.

    Only for works that come with the application. For those of the catalogue somebody would have to allow it, and
    app/catalog/model_use.py only knows decisions about titles: none about years, tags or lengths. Without those there
    is nothing to word, so the templates do it.
    """
    return all(work.origin.catalog is None for work in works)


def _known(work: Work, lang: str) -> dict[str, Any]:
    """What a model gets to know about a work. No key, no synopsis, and nothing that may not be shown."""
    known = {"title": work.title, "kind": "film" if work.domain == "movie" else "anime", "year": work.year,
             "tags": [name if lang == "zh" else voice.ENGLISH_LABELS.get(name, name) for name in work.labels],
             "minutes" if work.domain == "movie" else "episodes": work.length}
    return {name: value for name, value in known.items() if value}
