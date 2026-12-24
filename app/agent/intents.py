"""The structured output a parser (rules now, a model later) may propose.

An intent is a suggestion. It never carries item keys, event ids or anything else that only the
backend may decide, and the orchestrator validates it before choosing a tool.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Literal, Protocol, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.agent.genres import MOVIE_GENRES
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


Intent = Annotated[
    Union[SearchIntent, FeedbackIntent, UndoIntent, ClarifyIntent], Field(discriminator="kind")
]
intent_adapter: TypeAdapter[SearchIntent | FeedbackIntent | UndoIntent | ClarifyIntent] = TypeAdapter(Intent)


@dataclass(frozen=True)
class IntentContext:
    """All a parser gets to see besides the message: active filters and the titles on screen."""

    filters: AnimeFilters | MovieFilters
    titles: tuple[str, ...] = ()
    avoided: tuple[str, ...] = ()  # Genres that movies are not to have.


class IntentParser(Protocol):
    """Returns an intent or its dict form. Any exception is reported as an unavailable model."""

    def parse(self, message: str, context: IntentContext) -> _Intent | dict[str, Any]: ...
