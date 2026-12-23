"""Reply templates. They only state filters, counts and titles that the engine returned."""
from __future__ import annotations

from app.schemas import AnimeFilters, Item, MovieFilters

DOMAIN_NAME = {"anime": "动漫", "movie": "电影"}
LIMIT_NAME = {"anime": ("集数", "集"), "movie": ("片长", "分钟")}
ACTION_NAME = {"watched": "看过", "save": "收藏", "like": "喜欢", "skip": "跳过"}
_DONE = {
    "watched": "已标记看过。", "save": "已收藏。", "like": "已记下你喜欢这部。",
    "skip": "已跳过。", "undo": "已撤销。",
}
_COUNTS = dict(enumerate("两三四五六七八九十", start=2))


def found(filters: AnimeFilters | MovieFilters, items: tuple[Item, ...], avoided: tuple[str, ...] = ()) -> str:
    if not items:
        return nothing_found(filters, avoided)
    # Said every time, because nothing else in the answer shows that something is left out.
    without = f"已排除{'、'.join(avoided)}。" if avoided and filters.domain == "movie" else ""
    if len(items) == 1:
        return f"{without}试试《{items[0].title}》。"
    count = _COUNTS.get(len(items), f" {len(items)} ")
    return f"{without}找到{count}部{DOMAIN_NAME[filters.domain]}。"


def nothing_found(filters: AnimeFilters | MovieFilters, avoided: tuple[str, ...] = ()) -> str:
    """Asks which of the limits actually in force to relax."""
    name, unit = LIMIT_NAME[filters.domain]
    options = []
    if filters.length_limit is not None:
        options.append(f"{name}上限（最多 {filters.length_limit} {unit}，可以说“不限{name}”）")
    if filters.themes:
        options.append(f"主题（{'、'.join(filters.themes)}，可以说“不限主题”）")
    if avoided and filters.domain == "movie":
        options.append(f"排除的类型（{'、'.join(avoided)}，可以说“取消排除”）")
    if not options:
        return f"暂时没有其他{DOMAIN_NAME[filters.domain]}可推荐。可以换个频道，或说“撤销”取消最近一次反馈。"
    return f"没有符合条件的{DOMAIN_NAME[filters.domain]}。要放宽{'，还是'.join(options)}？"


def recorded(action: str, filters: AnimeFilters | MovieFilters, items: tuple[Item, ...],
             avoided: tuple[str, ...] = ()) -> str:
    return _DONE[action] + ("" if items else nothing_found(filters, avoided))
