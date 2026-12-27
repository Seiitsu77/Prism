"""What the user is asked or told when a message is not carried out. Shared by all modes."""
from __future__ import annotations

from app.agent import genres
from app.agent.lexicon import THEMES
from app.schemas import MAX_THEMES

HELP = "想看什么直接说就好，比如“换成电影，两小时以内”。看过的、喜欢的也可以告诉我，比如“第二个看过了”。"
NOT_UNDONE = "这次没有改动。想取消最近一次反馈的话，直接说“撤销”就好。"
NOT_RECORDED = "这次没有记录反馈。想记的话直接说，比如“第二个看过了”或“收藏第一个”。"
NOT_CHANGED = "推荐条件没有改动。想调整的话直接说，比如“换成电影”或“120分钟以内”。"
WHICH_SWITCH = "你想换成动漫还是电影？"
WHICH_ACTION = "你想对这部作品做什么？可以说“第二个看过了”“收藏第一个”或“跳过第一个”。"
TOO_MANY_THEMES = f"最多可以选 {MAX_THEMES} 个主题。这次没有改动，你想先去掉哪个主题？"
WHICH_THEME = f"你想看什么主题？目前可以选：{'、'.join(THEMES)}。"
WHICH_GENRE = f"你想看什么类型的电影？目前可以选：{'、'.join(genres.MOVIE_GENRES)}。"
WHICH_CHANNEL = "你想看动漫还是电影？"
ONLY_TWO_CHANNELS = "目前只支持动漫和电影。要看哪一个？"
ANIMATED_FILM = "动画电影还没有单独的频道。你想看动漫还是电影？"
TWO_STEPS = "咱们分两步来：先说这部怎么样，再说想换成什么。这次没有改动。"
NO_AVOIDING = "目前还不能排除某个主题。你想看什么主题？"
WHICH_TO_AVOID = f"目前可以排除这些电影类型：{'、'.join(genres.MOVIE_GENRES)}。请直接说，比如“不要恐怖片”。"

_CAN_DO = "可以按频道、主题和长度找，比如“科幻电影，120分钟以内”。"
UNCLEAR = f"这句我没太听懂，所以没有改动推荐条件。{_CAN_DO}"
CONFLICT = "这几个条件互相矛盾，所以没有改动推荐条件。只说想要的那一种就好，比如“科幻电影，120分钟以内”。"
NO_SUCH_LIMIT = "现在的推荐本来就没有这项限制，不用取消。要放宽的话，可以说“不限主题”或“不限长度”。"
WHICH_LENGTH = "多长算合适？请说一个上限，比如“12集以内”或“90分钟以内”。这次没有改动推荐条件。"
WRONG_LENGTH = "动漫按集数筛选，电影按片长筛选。可以说“12集以内的动漫”或“120分钟以内的电影”。这次没有改动推荐条件。"
WHICH_WORK = "你指的是第几个？比如“第二个看过了”。这次没有记录反馈。"
NOT_UNDERSTOOD_NOW = "这句话我现在读不了，没有记录或撤销反馈。点作品上的按钮就好，也可以等会儿再说一次。"
TOO_LONG = "这句话太长了，没有改动。只说想调整的条件就好，比如“科幻电影，120分钟以内”。"
NO_SIMILAR = f"目前还不能按某一部作品查找，也不能找与它相似的。这次没有改动推荐条件。{_CAN_DO}"
ONLY_BY_NAME = "我只能按片名找，剧情里的内容搜不到。记得片名里的哪几个字，告诉我就好；或者说说想看什么类型。"
_CANNOT_FILTER = {
    "year": "上映年份", "rating": "评分", "place": "国家或地区", "language": "语言、配音或字幕", "people": "导演或演员", "award": "奖项",
    "popularity": "热度", "source": "改编来源", "audience": "适合的年龄", "platform": "播放平台、价格或画质", "status": "是否完结",
}


def only_upper_limits(unit: str) -> str:
    return f"目前只能设置上限。最多多少{unit}？比如“{12 if unit == '集' else 120}{unit}以内”。"


def only_so_many(count: int) -> str:
    return f"当前列表只有 {count} 部。你指的是第几个？这次没有记录反馈。"


def cannot_filter(kind: str) -> str:
    if kind == "work":
        return NO_SIMILAR
    return f"目前还不能按{_CANNOT_FILTER[kind]}筛选，所以没有改动推荐条件。{_CAN_DO}"
