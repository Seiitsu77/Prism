"""Pydantic models for the v2 contract (contracts/README.md), and for looking up what is only shown."""
from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, field_validator

Domain = Literal["anime", "movie"]
FeedbackAction = Literal["watched", "save", "like", "skip"]
MAX_THEMES = 20

# The only places that know which length field belongs to which domain.
LIMIT_FIELD: dict[str, str] = {"anime": "max_episodes", "movie": "max_minutes"}
LENGTH_FIELD: dict[str, str] = {"anime": "episodes", "movie": "minutes"}

# PostgreSQL cannot store NUL characters, and nothing legitimate contains one.
NO_NUL = r"^[^\x00]*$"
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128, pattern=NO_NUL)]
Theme = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=NO_NUL)]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Version = Annotated[int, Field(strict=True, ge=0)]
PositiveInt = Annotated[int, Field(strict=True, gt=0)]
Limit = Annotated[int, Field(strict=True, ge=1, le=50)]
# The only films with localized titles. At most 128 characters, like every item key.
MovieKey = Annotated[str, StringConstraints(pattern=r"^movie:wikidata:Q[1-9][0-9]{0,111}$")]


class _Filters(BaseModel):
    # extra="forbid" is what keeps max_episodes out of movie filters and vice versa.
    model_config = ConfigDict(extra="forbid", frozen=True)

    themes: Annotated[tuple[Theme, ...], Field(max_length=MAX_THEMES)] = ()

    @field_validator("themes")
    @classmethod
    def _unique(cls, themes: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(themes))

    @property
    def length_limit(self) -> int | None:
        return getattr(self, LIMIT_FIELD[self.domain])  # type: ignore[attr-defined]

    def to_wire(self) -> dict[str, Any]:
        """Fresh JSON-ready dict. An unset limit is omitted, as in contracts/flow.json."""
        wire: dict[str, Any] = {"domain": self.domain, "themes": list(self.themes)}  # type: ignore[attr-defined]
        if self.length_limit is not None:
            wire[LIMIT_FIELD[wire["domain"]]] = self.length_limit
        return wire


class AnimeFilters(_Filters):
    domain: Literal["anime"]
    max_episodes: PositiveInt | None = None


class MovieFilters(_Filters):
    domain: Literal["movie"]
    max_minutes: PositiveInt | None = None


Filters = Annotated[Union[AnimeFilters, MovieFilters], Field(discriminator="domain")]
_filters_adapter: TypeAdapter[AnimeFilters | MovieFilters] = TypeAdapter(Filters)


def parse_filters(wire: dict[str, Any]) -> AnimeFilters | MovieFilters:
    """The inverse of to_wire."""
    return _filters_adapter.validate_python(wire)


def make_filters(domain: str, themes: tuple[str, ...] | list[str] = (),
                 length_limit: int | None = None) -> AnimeFilters | MovieFilters:
    data: dict[str, Any] = {"domain": domain, "themes": themes}
    if length_limit is not None:
        data[LIMIT_FIELD[domain]] = length_limit
    return parse_filters(data)


class _Item(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    score: Annotated[float, Field(allow_inf_nan=False)]
    evidence: tuple[str, ...]


class AnimeItem(_Item):
    item_key: Annotated[str, StringConstraints(max_length=128, pattern=r"^anime:[^:\s]+:\S+$")]
    episodes: PositiveInt | None = None


class MovieItem(_Item):
    item_key: Annotated[str, StringConstraints(max_length=128, pattern=r"^movie:[^:\s]+:\S+$")]
    minutes: PositiveInt | None = None


Item = Union[AnimeItem, MovieItem]
ITEM_MODEL: dict[str, type[AnimeItem] | type[MovieItem]] = {"anime": AnimeItem, "movie": MovieItem}


class _Request(BaseModel):
    # Unknown fields are rejected, so a client cannot smuggle in a user or session id.
    model_config = ConfigDict(extra="forbid", frozen=True)

    state_version: Version


class ChatRequest(_Request):
    request_id: Identifier
    domain: Domain
    message: Message
    snapshot_id: Identifier | None


class RecommendRequest(_Request):
    request_id: Identifier
    filters: Filters
    limit: Limit


class ItemFeedbackRequest(_Request):
    event_id: Identifier
    action: FeedbackAction
    item_key: Identifier
    snapshot_id: Identifier


class UndoFeedbackRequest(_Request):
    event_id: Identifier
    action: Literal["undo"]
    target_event_id: Identifier


FeedbackRequest = Annotated[
    Union[ItemFeedbackRequest, UndoFeedbackRequest], Field(discriminator="action")
]


class ActiveEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    action: FeedbackAction
    item_key: str
    title: str = Field(description="反馈时的标题；看过或跳过的作品已不在 items 中")
    state_version: int = Field(description="该反馈写入后的版本")


class FeedbackState(BaseModel):
    """The session's complete feedback. Clients replace their copy instead of merging."""

    model_config = ConfigDict(extra="forbid")

    saved_item_keys: list[str]
    liked_item_keys: list[str]
    active_events: list[ActiveEvent] = Field(description="仍有效的反馈，从旧到新")


class StateResponse(BaseModel):
    state_version: int
    snapshot_id: str | None
    filters: Filters
    items: list[Item]
    feedback: FeedbackState | None = Field(default=None, description="仅在 include=feedback 时出现")


class ChatResponse(StateResponse):
    reply: str
    event_id: str | None = Field(default=None, description="仅在写入反馈时出现")


class FeedbackResponse(StateResponse):
    event_id: str


class LookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    item_keys: Annotated[list[MovieKey], Field(min_length=1, max_length=50)]


class DisplayItem(BaseModel):
    item_key: str
    title_zh_cn: str | None = Field(description="中国大陆译名；null 表示已确认没有")
    title_en: str | None = Field(description="英文名；null 表示已确认没有")
    poster_url: None = Field(default=None, description="预留，目前总是 null")


class LookupResponse(BaseModel):
    items: list[DisplayItem] = Field(description="按首次请求的顺序；不能展示的作品不在其中")


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
