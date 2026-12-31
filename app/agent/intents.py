"""The structured output a parser (rules now, a model later) may propose.

An intent is a suggestion. It never carries item keys, event ids or anything else that only the
backend may decide, and the orchestrator validates it before choosing a tool.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Annotated, Any, Literal, Protocol, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.agent.genres import MOVIE_GENRES
from app.agent.providers import nothing_to_check
from app.errors import Ended
from app.schemas import MAX_THEMES, AnimeFilters, Domain, FeedbackAction, MovieFilters, PositiveInt, Theme


class _Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SearchIntent(_Intent):
    kind: Literal["search"] = "search"
    domain: Domain | None = Field(default=None, description="目标频道；未提到则为空")
    themes: Annotated[tuple[Theme, ...], Field(max_length=MAX_THEMES)] | None = Field(
        default=None, description="更新后的完整主题列表；未提到则为空，空列表表示不限主题")
    max_episodes: PositiveInt | None = None
    max_minutes: PositiveInt | None = None
    drop_limit: Literal["max_episodes", "max_minutes"] | None = Field(
        default=None, description="用户要求取消的长度上限")
    avoid: Annotated[tuple[Literal[MOVIE_GENRES], ...], Field(max_length=20)] | None = Field(
        default=None, description="更新后要排除的完整电影类型列表；未提到则为空，空列表表示不排除")


class FeedbackIntent(_Intent):
    """Points at an item by position or title. With neither, the user said "this one"."""

    kind: Literal["feedback"] = "feedback"
    action: FeedbackAction
    ordinal: int | None = Field(default=None, description="一基序号；负数从末尾数起")
    title: str | None = None
    domain: Domain | None = Field(default=None, description="用户描述该作品时提到的频道")


class UndoIntent(_Intent):
    kind: Literal["undo"] = "undo"
    action: FeedbackAction | None = Field(default=None, description="用户点名要撤销的反馈类型")


class ClarifyIntent(_Intent):
    kind: Literal["clarify"] = "clarify"
    question: Annotated[str, Field(min_length=1, max_length=300)]


# The rest only reads. Whatever comes of it, the list, the conditions and the feedback stay as they are.

# What somebody can ask about one work. "same" goes on with what the last question was about: "那第三部呢".
Topic = Literal["overview", "plot", "length", "year", "people", "rating", "where", "other", "same"]
# And about works that go by a name, which may be a whole series.
SeriesTopic = Literal["latest", "order", "overview", "plot", "length", "year", "people", "rating", "where", "other"]
Name = Annotated[str, Field(min_length=1, max_length=100)]


class WorkRef(_Intent):
    """A work by its place in the list or by its name. With neither, the one that the conversation is about."""

    ordinal: int | None = Field(default=None, description="一基序号；负数从末尾数起")
    title: Name | None = None


class LookupIntent(_Intent):
    kind: Literal["lookup"] = "lookup"
    query: Name = Field(description="片名或其中一部分，照抄用户的话")
    domain: Domain | None = None


class DetailsIntent(_Intent):
    kind: Literal["details"] = "details"
    work: WorkRef
    topic: Topic = "overview"


CompareTopic = Literal["overview", "length", "year", "better"]


class CompareIntent(_Intent):
    kind: Literal["compare"] = "compare"
    works: Annotated[tuple[WorkRef, ...], Field(max_length=4)] = Field(
        default=(), description="留空表示正在谈论的那几部")
    topic: CompareTopic = "overview"


class ExplainIntent(_Intent):
    kind: Literal["explain"] = "explain"
    work: WorkRef | None = Field(default=None, description="留空表示整份列表")


class KnowledgeIntent(_Intent):
    kind: Literal["knowledge"] = "knowledge"
    topic: SeriesTopic
    subject: Name | None = Field(default=None, description="系列或作品的名字，照抄用户的话")
    work: WorkRef | None = Field(default=None, description="没有说名字，而是指着其中一部问，例如“第一部有续集吗”")
    domain: Domain | None = None


class TalkIntent(_Intent):
    kind: Literal["talk"] = "talk"
    about: Literal["greeting", "thanks", "ack", "identity", "abilities", "privacy", "praise", "bye", "feeling", "other"]


class ConfirmIntent(_Intent):
    """Feedback, or an undo, that only a model has read. Nothing is written before somebody says yes to it."""

    kind: Literal["confirm"] = "confirm"
    action: FeedbackAction | Literal["undo"]
    work: WorkRef = WorkRef()


Asked = LookupIntent | DetailsIntent | CompareIntent | ExplainIntent | KnowledgeIntent | TalkIntent
AnyIntent = SearchIntent | FeedbackIntent | UndoIntent | ClarifyIntent | ConfirmIntent | Asked
Intent = Annotated[
    Union[SearchIntent, FeedbackIntent, UndoIntent, ClarifyIntent, ConfirmIntent, LookupIntent, DetailsIntent, CompareIntent,
          ExplainIntent, KnowledgeIntent, TalkIntent], Field(discriminator="kind")
]
intent_adapter: TypeAdapter[AnyIntent] = TypeAdapter(Intent)


Titles = tuple[str, ...]


@dataclass(frozen=True)
class IntentContext:
    """All a parser gets to see besides the message: active filters and the titles on screen."""

    filters: AnimeFilters | MovieFilters
    titles: Titles = ()
    avoided: tuple[str, ...] = ()  # Genres that movies are not to have.
    focus: Titles = ()  # The titles that the last answers were about.
    # What of `titles` and of `focus` a model may be given at this moment, by its provider and its name, with "" for the
    # others. None if all of them come with the application. The parser itself goes by all of them: it runs here, and is
    # no model.
    cleared: Callable[[str, str], tuple[Titles, Titles]] | None = field(default=None, compare=False, repr=False)
    still: Callable[[], None] = field(default=nothing_to_check, compare=False, repr=False)  # For the question: see Request.

    def for_model(self, provider: Any) -> IntentContext:
        """What can be put into a question to a model, which is to be asked at once. The other titles keep their place, but
        are not told. Raises Ended if one of them may not even be shown any more."""
        if self.cleared is None or not (self.titles or self.focus):
            return self
        ask = partial(self.cleared, getattr(provider, "name", ""), getattr(provider, "model", ""))
        titles, focus = told = ask()

        def still() -> None:
            if any(before and not now for one, other in zip(told, ask()) for before, now in zip(one, other)):
                raise Ended()
        return replace(self, titles=titles, focus=tuple(filter(None, focus)), still=still if any(titles + focus) else nothing_to_check)


class IntentParser(Protocol):
    """Returns an intent or its dict form. Any exception is reported as an unavailable model."""

    def parse(self, message: str, context: IntentContext) -> _Intent | dict[str, Any]: ...
