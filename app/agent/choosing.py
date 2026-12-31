"""The tools that a model may choose from in the agent mode, and the form of its choice. docs/agent/phase5-agent.md

A choice names one tool of a fixed table and fills in fixed fields. There is no place in it for an item key, an event,
an address, a query language, code or text to show. Nothing in it has been checked yet: advisor.py does that, and what
the tools are allowed to do is decided in tools.py and nowhere else.
"""
from __future__ import annotations

import json
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.agent import prompts, reading
from app.agent.intents import CompareTopic, IntentContext
from app.agent.local_model import from_json
from app.agent.providers import Request, ToolSpec, Unavailable
from app.agent.reading import Channel, Length, Said, Themes

MOST_TOKENS = 420
_Title = Annotated[str, Field(max_length=100)]


class _Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Pointer(_Choice):
    number: Annotated[int, Field(ge=-50, le=100)] | None
    title: _Title


class Recommend(_Choice):
    tool: Literal["recommend"]
    channel: Channel
    themes: Themes
    avoid: Themes
    length: Length
    other: Annotated[list[Annotated[str, Field(max_length=100)]], Field(max_length=5)]


class RecordFeedback(_Choice):
    tool: Literal["record_feedback"]
    action: Literal["watched", "save", "like", "skip"]
    work: Pointer
    said: Said


class UndoFeedback(_Choice):
    tool: Literal["undo_feedback"]
    said: Said


class SearchCatalog(_Choice):
    tool: Literal["search_catalog"]
    title: _Title


class GetItemDetails(_Choice):
    tool: Literal["get_item_details"]
    work: Pointer
    topic: Literal["overview", "plot", "length", "year", "people", "rating", "where", "other"]


class CompareItems(_Choice):
    tool: Literal["compare_items"]
    works: Annotated[list[Pointer], Field(max_length=4)]
    topic: CompareTopic


class ExplainRecommendation(_Choice):
    tool: Literal["explain_recommendation"]
    work: Pointer
    whole_list: bool


class AnswerQuestion(_Choice):
    tool: Literal["answer_question"]
    topic: Literal["latest", "order", "overview", "plot", "length", "year", "people", "rating", "where", "other"]
    subject: _Title


class Chat(_Choice):
    tool: Literal["chat"]
    about: Literal["greeting", "thanks", "identity", "abilities", "praise", "bye", "feeling", "other"]


class AskUser(_Choice):
    tool: Literal["ask_user"]
    missing: Literal["channel", "theme", "length", "work", "two_steps", "unclear"]


Choice = Union[Recommend, RecordFeedback, UndoFeedback, SearchCatalog, GetItemDetails, CompareItems, ExplainRecommendation, AnswerQuestion, Chat, AskUser]
_choice: TypeAdapter[Choice] = TypeAdapter(Annotated[Choice, Field(discriminator="tool")])


def _object(**fields: Any) -> dict[str, Any]:
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def _text(most: int) -> dict[str, Any]:
    return {"type": "string", "maxLength": most}


_FIELDS = reading.SCHEMA["properties"]
_POINTER = _object(number={"type": ["integer", "null"]}, title=_text(100))
_TOPICS = ["overview", "plot", "length", "year", "people", "rating", "where", "other"]
# The same as the models above, in the plain form that grammars and function declarations are made of.
TOOLS = (
    ToolSpec("recommend", "find works by channel, theme and length, or change what the list asks for and leaves out, including \"no horror\" and \"more like that genre\". "
             "Whatever the message does not mention is \"keep\" with empty words. themes.op: \"replace\" for a wish, \"add\" if it comes on top, \"remove\", or \"clear\" with the theme \"any\" if any will do. "
             "avoid.op: \"add\" for what is refused, \"remove\" if it may come back. length.op: \"at_most\", \"less_than\", \"clear\", or \"unsupported\" for lower bounds, ranges and vague lengths. "
             "other: demands that have no field, such as year, country, rating, director, subject. Moods and reasons are none.",
             _object(channel=_FIELDS["channel"], themes=_FIELDS["themes"], avoid=_FIELDS["avoid"], length=_FIELDS["length"], other=_FIELDS["other"])),
    ToolSpec("record_feedback", "the person says that they themselves have seen, want to save, like, or want to skip one work.",
             _object(action={"enum": ["watched", "save", "like", "skip"]}, work=_POINTER, said=_text(80))),
    ToolSpec("undo_feedback", "the person takes back what they recorded last.", _object(said=_text(80))),
    ToolSpec("search_catalog", "look for a work in the catalogue by its title. Not for themes or moods.", _object(title=_text(100))),
    ToolSpec("get_item_details", "a question about one work that is on the list or was just talked about. topic: plot, length, year (also whether it is out), people (director, cast), rating (is it good), "
             "where (to watch it), other, or overview.", _object(work=_POINTER, topic={"enum": _TOPICS})),
    ToolSpec("compare_items", "how two to four works differ, or which one to choose. An empty list means the works that were just talked about.",
             _object(works={"type": "array", "maxItems": 4, "items": _POINTER}, topic={"enum": ["overview", "length", "year", "better"]})),
    ToolSpec("explain_recommendation", "why one work, or the whole list, was recommended.", _object(work=_POINTER, whole_list={"type": "boolean"})),
    ToolSpec("answer_question", "a question about a film, an anime or a series that the message names, listed or not. topic \"latest\": the newest part, a sequel. \"order\": which part to watch first, how many there are.",
             _object(topic={"enum": ["latest", "order", *_TOPICS]}, subject=_text(100))),
    ToolSpec("chat", "talk that asks for nothing to watch.", _object(about={"enum": ["greeting", "thanks", "identity", "abilities", "praise", "bye", "feeling", "other"]})),
    ToolSpec("ask_user", "the wish cannot be carried out without one more thing. \"two_steps\": it wants two different things done.",
             _object(missing={"enum": ["channel", "theme", "length", "work", "two_steps", "unclear"]})),
)
NAMES = tuple(spec.name for spec in TOOLS)


# --- Examples ----------------------------------------------------------------------------------------------------

def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _asked(message: str, now: dict[str, Any], *talking_about: str) -> str:
    return _json({"message": message, "now": now, "talking_about": talking_about})


def _recommend(**changes: Any) -> str:
    named = {side: {"op": change[0], "names": [{"said": said, "theme": theme} for said, theme in change[1].items()]}
             for side, change in ((side, changes.get(side, ("keep", {}))) for side in ("themes", "avoid"))}
    said, to = changes.get("channel", ("", "keep"))
    return _json({"tool": "recommend", "channel": {"to": to, "said": said}, **named,
                  "length": dict(zip(("said", "op", "number", "unit"), changes.get("length", ("", "keep", None, None)))), "other": changes.get("other", ())})


def _picked(tool: str, **fields: Any) -> str:
    return _json({"tool": tool, **fields})


def _at(number: int | None = None, title: str = "") -> dict[str, Any]:
    return {"number": number, "title": title}


_FILMS = reading._now("movie", ("历史",), ("恐怖",), ("灯塔看守人", "第四码头", "纸飞机"), max_minutes=110)
_ANIME = reading._now("anime", ("推理",), (), ("雾中来信", "半夏"))
EXAMPLES = (
    (_asked("上班好累，整点能笑出声的番，十集以内", _FILMS),
     _recommend(channel=("番", "anime"), themes=("replace", {"能笑出声": "喜剧"}), length=("十集以内", "at_most", 10, "episodes"))),
    (_asked("沙丘有没有出新的呀", _FILMS), _picked("answer_question", topic="latest", subject="沙丘")),
    (_asked("最后那部主要讲个啥", _FILMS), _picked("get_item_details", work=_at(-1), topic="plot")),
    (_asked("战争题材可以放回来了", reading._now("movie", ("历史",), ("战争",), ("灯塔看守人",))), _recommend(avoid=("remove", {"战争题材可以放回来": "战争"}))),
    (_asked("那它有多少集来着", _ANIME, "半夏"), _picked("get_item_details", work=_at(), topic="length")),
    (_asked("I watched the second one with my sister last week", _FILMS), _picked("record_feedback", action="watched", work=_at(2), said="I watched the second one")),
    (_asked("灯塔看守人跟纸飞机我该先看哪个", _FILMS), _picked("compare_items", works=[_at(None, "灯塔看守人"), _at(None, "纸飞机")], topic="better")),
    (_asked("片子里有没有一部叫小城故事的", _ANIME), _picked("search_catalog", title="小城故事")),
    (_asked("凭啥把第四码头放这儿啊", _FILMS), _picked("explain_recommendation", work=_at(None, "第四码头"), whole_list=False)),
    (_asked("面试又没过，唉", _ANIME), _picked("chat", about="feeling")),
    (_asked("nah, that last click was a mistake", _FILMS), _picked("undo_feedback", said="that last click was a mistake")),
    (_asked("里面再带点甜甜的就好了", _ANIME), _recommend(themes=("add", {"甜甜的": "恋爱"}))),
    (_asked("把第一部收了，再换一批推理的", _FILMS), _picked("ask_user", missing="two_steps")),
    (_asked("有没有看完一晚上不敢关灯的那种", _FILMS), _recommend(themes=("replace", {"看完一晚上不敢关灯": "恐怖"}))),
    (_asked("明天会下雨吗", _FILMS), _picked("chat", about="other")),
)


def request(message: str, context: IntentContext, *, titles: bool = True) -> Request:
    """`titles` is off for a provider that is not on this computer: nobody has allowed those to leave it."""
    if not titles:
        context = IntentContext(context.filters, (), context.avoided)
    question = _asked(message, reading.now(context), *map(reading.shown, context.focus))
    return Request(prompts.load(prompts.CHOOSE), EXAMPLES, question, None, MOST_TOKENS, TOOLS, still=context.still)


def read(answer: str) -> Choice:
    try:
        return _choice.validate_python(from_json(answer))
    except (ValueError, TypeError, RecursionError):  # Validation errors quote the message, so nothing of them is kept.
        raise Unavailable("invalid", sent=True) from None
