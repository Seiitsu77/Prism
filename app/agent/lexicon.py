"""Word lists and building blocks shared by the rule parser and its mood checks."""
from __future__ import annotations

import re

THEMES = (
    "心理博弈", "悬疑", "推理", "科幻", "奇幻", "冒险", "热血", "治愈", "恋爱", "喜剧",
    "日常", "校园", "运动", "音乐", "历史", "战争", "犯罪", "恐怖",
)
# Genres that only messages about movies can name. genres.py writes these characters in their place, so
# that the rules below know them there, and "动作" stays an ordinary word everywhere else.
MARKS = {"\ue001": "剧情", "\ue002": "纪录", "\ue003": "动作", "\ue004": "惊悚"}
THEME = "|".join((*THEMES, *MARKS))
DOMAIN_WORDS = {
    "anime": r"动漫|动画|新番|番剧|番(?!茄)",
    "movie": r"电影|影片",
    "other": r"游戏|电视剧|剧集|美剧|韩剧|日剧|英剧|综艺|小说|漫画",
}
DOMAIN = "|".join(DOMAIN_WORDS.values())
NAMED_DOMAIN = "|".join(f"(?P<{name}>{words})" for name, words in DOMAIN_WORDS.items())
NUM = r"(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百半]+)"

# Stands in for a title, so words inside titles are never read as instructions.
TITLE = "\ue000"

SWITCH = re.compile(
    rf"(?:换(?!掉)|切换?|转|改(?!编))(?:成|到|为|看|个|部)?[^,。;!?换切转改]{{0,10}}?(?:{NAMED_DOMAIN})")


def en(words: str) -> str:
    """English words, also right next to Chinese ones, where \\b finds no boundary."""
    return rf"(?<![a-z])(?:{words})(?![a-z])"


# "Movies", "sci-fi movies", "really good stuff": what an adjective in front of it describes.
ANY_WORK = r"(?:[a-z-]+ ){0,2}(?:movies?|films?|flicks?|anime|shows?|releases?|ones?|stuff|titles?|episodes?)"
