"""Pydantic models for the v2 contract (contracts/README.md), and for what docs/agent/phase4-api-proposal.md adds."""
from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Discriminator, Field, StringConstraints, Tag, TypeAdapter, field_validator

Domain = Literal["anime", "movie"]
Locale = Literal["zh-CN", "en"]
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


# Titles in the language of the page. A session keeps it, so leaving it out changes nothing. A session that never
# named one is served as before.
ChosenLocale = Annotated[Locale | None, Field(description="可选。展示语言，之后的列表沿用；响应带 display 才表示生效")]


class ChatRequest(_Request):
    request_id: Identifier
    domain: Domain
    message: Message
    snapshot_id: Identifier | None
    locale: ChosenLocale = None


class RecommendRequest(_Request):
    request_id: Identifier
    filters: Filters
    limit: Limit
    locale: ChosenLocale = None


class ItemFeedbackRequest(_Request):
    event_id: Identifier
    action: FeedbackAction
    item_key: Identifier
    snapshot_id: Identifier


class SearchLikeRequest(_Request):
    """A like for something that a search found and no list has shown. No other feedback can be given that way."""

    event_id: Identifier
    action: Literal["like"]
    item_key: Identifier
    search_id: Identifier


class UndoFeedbackRequest(_Request):
    event_id: Identifier
    action: Literal["undo"]
    target_event_id: Identifier


def _variant(body: Any) -> str | None:
    """By the action, except that `search_id` says where a like comes from. Naming a list as well is refused then."""
    if isinstance(body, SearchLikeRequest) or isinstance(body, dict) and "search_id" in body:
        return "search"
    action = body.get("action") if isinstance(body, dict) else getattr(body, "action", None)
    return action if isinstance(action, str) else None


FeedbackRequest = Annotated[
    Union[Annotated[ItemFeedbackRequest, Tag("watched")], Annotated[ItemFeedbackRequest, Tag("save")],
          Annotated[ItemFeedbackRequest, Tag("like")], Annotated[ItemFeedbackRequest, Tag("skip")],
          Annotated[SearchLikeRequest, Tag("search")], Annotated[UndoFeedbackRequest, Tag("undo")]],
    Discriminator(_variant),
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


class DisplayState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    locale: Locale
    policy: str = Field(description="片名和可展示范围的规则版本")


class StateResponse(BaseModel):
    state_version: int
    snapshot_id: str | None
    filters: Filters
    items: list[Item]
    display: DisplayState | None = Field(default=None, description="仅在这份列表按展示语言生成时出现")
    feedback: FeedbackState | None = Field(default=None, description="仅在 include=feedback 时出现")


class CatalogLookup(BaseModel):
    query: str
    domain: Domain


class ChatResponse(StateResponse):
    reply: str
    catalog_search: CatalogLookup | None = Field(default=None, description="仅在这句话是按片名找作品时出现，可以直接用来调用 /search")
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


Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=NO_NUL)]


class Refinement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    theme: Theme | None = None
    year: Annotated[int, Field(strict=True, ge=1, le=9999)] | None = None
    max_length: PositiveInt | None = Field(default=None, description="电影按分钟，动漫按集。没有长度资料的作品不算符合")


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    query: Query
    domain: Domain
    locale: Locale
    limit: Annotated[int, Field(strict=True, ge=1, le=20)]
    cursor: Annotated[str, StringConstraints(min_length=1, max_length=300, pattern=r"^[A-Za-z0-9_-]+$")] | None = None
    refine: Refinement | None = Field(default=None, description="可选。在片名匹配的结果里再筛选；给出时（哪怕为空对象）附带 facets")


class SearchItem(BaseModel):
    item_key: str
    title: str
    release_year: int | None
    episodes: int | None = Field(default=None, description="仅动漫")
    minutes: int | None = Field(default=None, description="仅电影")


class Facets(BaseModel):
    themes: list[str] = Field(description="片名匹配的全部作品有哪些主题，不受 refine 影响")
    years: list[int] = Field(description="同上，年份由新到旧")
    total: int = Field(description="符合 refine 的作品总数，不只这一页")


class SearchResponse(BaseModel):
    search_id: str | None = Field(description="喜欢其中一部时要带上的凭据；没有结果时为 null")
    expires_in: int | None = Field(description="凭据的有效秒数")
    items: list[SearchItem] = Field(description="完全匹配在前，其次是开头匹配，再次是包含")
    next_cursor: str | None = Field(description="还有更多结果时用它取下一页")
    facets: Facets | None = Field(default=None, description="仅在请求带 refine 时出现")


class ExplanationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    snapshot_id: Identifier
    item_key: Identifier


class Reference(BaseModel):
    item_key: str
    title: str


class EvidenceField(BaseModel):
    field: Literal["genres", "labels", "creators", "studios", "series", "release_year", "minutes", "decade", "themes",
                   "max_minutes", "max_episodes", "avoided"]
    values: list[str | int] = Field(description="可以展示的内容；只知道有共同点而没有可展示的内容时为空")


class Comparison(BaseModel):
    pick_only: list[str] = Field(description="只有推荐的这部才有的类型")
    liked_only: list[str] = Field(description="只有喜欢的那部才有的类型")
    minutes_delta: int | None = Field(description="推荐的这部比那部长多少分钟，短则为负")


class Reason(BaseModel):
    kind: Literal["preference", "filters", "exploration", "diversity"]
    reference: Reference | None = Field(description="仅 preference：用户喜欢的那一部。没有可展示的片名时为 null")
    evidence: list[EvidenceField]
    comparison: Comparison | None = Field(default=None, description="仅在 include=comparison 且是电影时出现。只作对照，没有参与排序")


class Viewing(BaseModel):
    text: str
    source: Literal["model", "template"] = Field(description="剧情一律引用简介原文；model 表示后面的建议由模型措辞并通过了核对")


class Prose(BaseModel):
    ranking: str = Field(description="为什么在列表里。由模板按 reasons 写成，模型不参与")
    viewing: Viewing | None = Field(description="观影建议。来自作品资料，没有参与排序，界面上要与 ranking 分开展示")
    version: str = Field(description="措辞与提示词的版本")


class ExplanationResponse(BaseModel):
    snapshot_id: str
    item_key: str
    category: Literal["preference", "exploration", "filters", "none"] = Field(description="最主要的一类；none 表示依据不足")
    reasons: list[Reason]
    prose: Prose | None = Field(default=None, description="仅在 include=prose 时出现。用模型措辞时可能要几秒，适合用户点开时再请求")


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
