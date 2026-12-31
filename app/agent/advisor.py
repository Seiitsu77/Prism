"""The agent mode: a model chooses a tool for whatever is not certain already. PRISM_INTENT_MODE=agent

1. Questions and instructions that can be told for certain are carried out at once, without the model.
2. For the rest the model picks one tool from the table in choosing.py.
3. Its choice counts as far as the message bears it out. Changes to the list have to pass verify.py, as in the
   llm_first mode. Names and places have to stand in the message. Feedback that only the model has read is asked
   about first, and nothing is written before a yes.
4. Without an answer, or with one that does not hold up, the user is asked what the rules would have asked.

The model decides nothing about lists, scores, sessions or permissions, and it never sees an item key.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from time import perf_counter

from app import telemetry
from app.agent import asking, choosing, evidence, instruction, verify
from app.agent import questions as q
from app.agent.checks import Doubt
from app.agent.choosing import Choice
from app.agent.hybrid import Decision, HybridIntentParser
from app.agent.intents import (
    AnyIntent,
    ClarifyIntent,
    CompareIntent,
    ConfirmIntent,
    DetailsIntent,
    ExplainIntent,
    FeedbackIntent,
    IntentContext,
    KnowledgeIntent,
    LookupIntent,
    SearchIntent,
    TalkIntent,
    UndoIntent,
    WorkRef,
)
from app.agent.providers import Streaming, Unavailable
from app.agent.reading import LONGEST_MESSAGE, Channel, Length, Reading, Themes, Work
from app.agent.telling import ask

# What the rules answer for certain, however well a model reads: what no filter can do, and what contradicts itself.
_CERTAIN = frozenset({"year", "rating", "place", "language", "people", "award", "popularity", "source", "audience", "platform", "status",
                      "length", "conflict", "waived", "two_steps"})
# These send the user back to say it again. In a conversation the model's own idea of what is missing says more.
_VAGUE = (q.HELP, q.NOT_CHANGED, q.UNCLEAR)


_UNDO = re.compile(r"(?:please )?undo(?: (?:it|that|this|the last one|my last feedback))?(?: please)?[.!]*")


class _NoModel:
    def propose(self, message: str):
        raise Unavailable("off")


@dataclass(frozen=True)
class Advice(Decision):
    """A decision, and what the model had chosen. The choice quotes the message, so it is never logged."""

    choice: Choice | None = None


class AgentIntentParser:
    def __init__(self, provider: Streaming) -> None:
        self._provider = provider
        self._rules = HybridIntentParser(_NoModel())

    def parse(self, message: str, context: IntentContext) -> AnyIntent:
        start = perf_counter()
        advice = self.decide(message, context)
        telemetry.intent(advice.route, advice.reason, advice.intent.kind, telemetry.milliseconds(start), advice.model_ms,
                         proposed=advice.choice.tool if advice.choice else None)
        return advice.intent

    def decide(self, message: str, context: IntentContext) -> Advice:
        if len(message) > LONGEST_MESSAGE:
            return Advice(ClarifyIntent(question=q.TOO_LONG), "guard", "too_long")
        if question := asking.read(message, context):
            return Advice(question, "rules", "question")
        if _UNDO.fullmatch(_plain(message)):
            return Advice(UndoIntent(), "rules", "write")  # The rules only know the Chinese word, and the answers name this one.
        known = self._rules.decide(message, context)
        if _plain(message).strip("?？。.!！") in _POINTING:
            return Advice(known.intent, "rules", "question")  # "那个" says nothing that a model could read, either.
        if known.route == "rules" and known.reason != "question" or known.route == "guard" and known.reason in _CERTAIN:
            return Advice(known.intent, known.route, known.reason)
        start = perf_counter()
        try:
            answer = ask(self._provider, choosing.request(message, context.for_model(self._provider), titles=not self._provider.external), "choose")
            choice = choosing.read(answer)
        except Unavailable as problem:
            return Advice(known.intent, "fallback", str(problem), telemetry.milliseconds(start))
        spent = telemetry.milliseconds(start)
        try:
            return Advice(intent_of(choice, message, context), "model", "accepted", spent, choice)
        except Doubt as doubt:
            asked = [doubt.question, *([known.intent.question] if isinstance(known.intent, ClarifyIntent) else [])]
            return Advice(ClarifyIntent(question=next((question for question in asked if question not in _VAGUE), q.UNCLEAR)), "rejected", doubt.reason, spent, choice)


def intent_of(choice: Choice, message: str, context: IntentContext) -> AnyIntent:
    """The choice as an intent, if the message bears it out. Raises Doubt otherwise."""
    if choice.tool == "recommend":
        if _LIKE_ONE.search(message) and any(asking.is_name(name) for name in _LIKE_ONE.findall(message)):
            raise Doubt("work", q.NO_SIMILAR)
        return verify.verified(_reading(choice), message, context)
    if choice.tool in ("get_item_details", "answer_question") and _NEXT_SEASON.search(message) and len(context.focus) == 1 and not _pointed(message, context):
        return KnowledgeIntent(topic="latest", work=WorkRef())  # What is known about the first one is no answer about the second.
    if choice.tool in ("record_feedback", "undo_feedback"):
        return _write(choice, message, context)
    if choice.tool == "chat":
        return TalkIntent(about=choice.about)
    if choice.tool == "ask_user":
        raise Doubt("asked", _missing(choice.missing, context))
    if choice.tool == "search_catalog":
        if f"《{choice.title.strip()}》" not in message and _BY_CONTENT.search(message):
            raise Doubt("work", q.ONLY_BY_NAME)
        return LookupIntent(query=_said(choice.title, message))
    if choice.tool == "answer_question":
        return _knowledge(choice, message, context)
    if choice.tool == "get_item_details":
        return DetailsIntent(work=_ref(choice.work, message, context), topic=choice.topic)
    if choice.tool == "compare_items":
        pointed = _pointed(message, context)
        works = tuple(dict.fromkeys(pointed if 2 <= len(pointed) <= 4 else (_one_of(work, message, context) for work in choice.works)))
        if len(works) == 1:
            raise Doubt("work", q.UNCLEAR)
        return CompareIntent(works=works, topic=choice.topic)
    alone = choice.whole_list and not _pointed(message, context)
    return ExplainIntent(work=None if alone else _ref(choice.work, message, context))


# "某某这类的". The rules know the word 类似 for it, and this one only if there is a name in front.
_LIKE_ONE = re.compile(r"(?:推荐|来|找|想看|看|要)?(?:一下|点|些|几部|一部)?([^,，。!！?？]{2,20}?)(?:这|那)(?:一)?(?:类|种|样)(?:型)?的")


_NEXT_SEASON = re.compile(r"第[二三四五六七八九十2-9]季|(?<![a-z])(?:season (?:[2-9]|two|three|four)|(?:second|third|fourth) season)(?![a-z])", re.IGNORECASE)
# "讲邮差的那部叫什么": what happens in it, and not what it is called.
_BY_CONTENT = re.compile(r"(?:讲|说|演|关于|有关|描写).{1,30}?的?(?:那|这|哪|一)一?[部个]|(?:film|movie|anime|show|one) (?:about|where|with|in which) ", re.IGNORECASE)


def _reading(choice: choosing.Recommend) -> Reading:
    """The same without changes that claim no words of the message. That is a way of saying "keep", and verify.py sees
    to it that nothing the message does say is missing."""
    def said(change: Themes) -> Themes:
        names = [named for named in change.names if named.said.strip()]
        return Themes(op=change.op if names else "keep", names=names)

    channel = choice.channel if choice.channel.said.strip() else Channel(to="keep", said="")
    length = choice.length if choice.length.said.strip() else Length(op="keep", said="", number=None, unit=None)
    return Reading(channel=channel, themes=said(choice.themes), avoid=said(choice.avoid), length=length, other=choice.other,
                   work=Work(action="none", said="", number=None), kind="search", ask="nothing")


_NOT = re.compile(r"别(?!人)|不|没|未|(?<![a-z])(?:not|never|dont|havent|didnt|no)(?![a-z])")
_NO_APOSTROPHE = str.maketrans("", "", "'’")


def _write(choice: Choice, message: str, context: IntentContext) -> AnyIntent:
    """Never written on the word of the model alone. What the rules can read as well never gets here."""
    text, undo = evidence.prepare(message, context.titles), choice.tool == "undo_feedback"
    if instruction.only_talks(text) or instruction.wants_more_than_feedback(text):
        raise Doubt("talk", q.NOT_UNDONE if undo else q.NOT_RECORDED)
    # Models write "I've" where somebody has typed "ive".
    said, plain = (_plain(words).translate(_NO_APOSTROPHE) for words in (choice.said, message))
    if not said or said not in plain:
        raise Doubt("evidence", q.NOT_UNDONE if undo else q.NOT_RECORDED)
    if undo:
        return ConfirmIntent(action="undo")
    if choice.action != "skip" and _NOT.search(plain[:plain.find(said) + len(said)]):
        raise Doubt("talk", q.NOT_RECORDED)  # "别收藏第一部", "I haven't seen it".
    return ConfirmIntent(action=choice.action, work=_ref(choice.work, message, context))


def _knowledge(choice: choosing.AnswerQuestion, message: str, context: IntentContext) -> KnowledgeIntent | DetailsIntent:
    pointed, just_now = _pointed(message, context), _just_now(choice.subject, message, context)
    if choice.topic in ("latest", "order") and just_now and not pointed:
        return KnowledgeIntent(topic=choice.topic, work=just_now)
    if choice.subject.strip() and not just_now:
        name = _said(choice.subject, message)
        if not any(ref.title is None and _plain(name) in _POINTING for ref in pointed):
            return KnowledgeIntent(topic=choice.topic, subject=name)
    if len(pointed) > 1 or not pointed and not just_now and len(context.focus) != 1:
        raise Doubt("work", q.UNCLEAR)
    ref = pointed[0] if pointed else just_now or WorkRef()
    if choice.topic in ("latest", "order"):
        return KnowledgeIntent(topic=choice.topic, work=ref)
    return DetailsIntent(work=ref, topic=choice.topic)


_POINTING = {"它", "这部", "那部", "这个", "那个", "这片子", "it", "this", "that", "this one", "that one"}


def _pointed(message: str, context: IntentContext) -> list[WorkRef]:
    """The works that the message points at by itself, whatever the model says."""
    return asking.points(message, context)


def _just_now(title: str, message: str, context: IntentContext) -> WorkRef | None:
    """A work of the last answer that the model has written out, although the message only leaves it to be understood."""
    if _plain(title) in _plain(message):
        return None
    return next((WorkRef(title=known) for known in context.focus if _plain(known) == _plain(title)), None)


def _ref(pointer: choosing.Pointer, message: str, context: IntentContext) -> WorkRef:
    """One work, as the message has it. The model may say which of several is meant, but not name a new one."""
    pointed, title = _pointed(message, context), pointer.title.strip()
    if len(pointed) == 1 and (not title or _plain(title) not in _plain(message)):
        return pointed[0]  # There is only one that it can be, whatever the model has made of "第一部".
    if not pointed and (just_now := _just_now(title, message, context)):
        return just_now
    if title:
        name = _said(pointer.title, message)
        same = [ref for ref in pointed if ref.title and _plain(ref.title) == _plain(name)]
        return same[0] if same else WorkRef(title=name)
    if pointer.number is not None:
        meant = [ref for ref in pointed if ref.ordinal is not None and _place(ref.ordinal, context) == _place(pointer.number, context)]
        if not meant:
            raise Doubt("work", q.UNCLEAR)  # A place that the message does not give.
        return meant[0]
    if len(pointed) == 1:
        return pointed[0]
    if pointed:
        raise Doubt("work", q.UNCLEAR)
    return WorkRef()  # "It", in words that nobody here knows. Without a single work to mean, the user is asked.


def _one_of(pointer: choosing.Pointer, message: str, context: IntentContext) -> WorkRef:
    """One of several. "跟第六部比呢" names one, and leaves the one of the last answer to be understood."""
    known = _just_now(pointer.title, message, context) if pointer.number is None else None
    return known or _ref(pointer, message, context)


def _place(number: int, context: IntentContext) -> int:
    return number if number > 0 else len(context.titles) + 1 + number


def _said(words: str, message: str) -> str:
    """A name in the spelling of the message. It has to stand there, and it must not be a mere theme or wish."""
    name = words.strip().strip("《》“”\"'‘’「」").strip()
    if not name or _plain(name) not in _plain(message) or f"《{name}》" not in message and not asking.is_name(name):
        raise Doubt("evidence", q.UNCLEAR)
    return name


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _missing(what: str, context: IntentContext) -> str:
    movies = context.filters.domain == "movie"
    return {"channel": q.WHICH_CHANNEL, "theme": q.WHICH_GENRE if movies else q.WHICH_THEME, "length": q.WHICH_LENGTH, "work": q.WHICH_WORK,
            "two_steps": q.TWO_STEPS}.get(what, q.UNCLEAR)


# For the evaluation, which has to tell a search from everything else that a parser may return.
CHANGES = (SearchIntent, FeedbackIntent, UndoIntent)
