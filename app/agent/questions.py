"""What the user is asked or told when a message is not carried out. Shared by all modes."""
from __future__ import annotations

from app.agent import genres
from app.agent.lexicon import THEMES
from app.schemas import MAX_THEMES

HELP = "我可以按频道、主题和长度推荐，也能记录反馈。比如“换成电影，两小时以内”或“第二个看过了”。"
NOT_UNDONE = "“撤销”会取消最近一次反馈，比如误标的“看过”。这次没有改动，需要时请直接说“撤销”。"
NOT_RECORDED = "这次没有记录反馈。要记录的话请直接说，比如“第二个看过了”或“收藏第一个”。"
NOT_CHANGED = "这次没有改动推荐条件。要调整的话请直接说，比如“换成电影”或“120分钟以内”。"
WHICH_SWITCH = "你想换成动漫还是电影？"
WHICH_ACTION = "你想对这部作品做什么？可以说“第二个看过了”“收藏第一个”或“跳过第一个”。"
TOO_MANY_THEMES = f"最多可以选 {MAX_THEMES} 个主题。这次没有改动，你想先去掉哪个主题？"
WHICH_THEME = f"你想看什么主题？目前可以选：{'、'.join(THEMES)}。"
WHICH_GENRE = f"你想看什么类型的电影？目前可以选：{'、'.join(genres.MOVIE_GENRES)}。"
WHICH_CHANNEL = "你想看动漫还是电影？"
ONLY_TWO_CHANNELS = "目前只支持动漫和电影。要看哪一个？"
ANIMATED_FILM = "动画电影还没有单独的频道。你想看动漫还是电影？"
TWO_STEPS = "请分两步告诉我：先反馈这部作品，再调整推荐条件。"
NO_AVOIDING = "目前还不能排除某个主题。你想看什么主题？"
WHICH_TO_AVOID = f"目前可以排除这些电影类型：{'、'.join(genres.MOVIE_GENRES)}。请直接说，比如“不要恐怖片”。"

_CAN_DO = "可以按频道、主题和长度找，比如“科幻电影，120分钟以内”。"
UNCLEAR = f"这句话我没有完全听懂，所以没有改动推荐条件。{_CAN_DO}"
CONFLICT = "这几个条件互相矛盾，所以没有改动推荐条件。请只说想要的那一种，比如“科幻电影，120分钟以内”。"
NO_SUCH_LIMIT = "现在的推荐本来就没有这项限制，不用取消。要放宽的话，可以说“不限主题”或“不限长度”。"
WHICH_LENGTH = "多长算合适？请说一个上限，比如“12集以内”或“90分钟以内”。这次没有改动推荐条件。"
WRONG_LENGTH = "动漫按集数筛选，电影按片长筛选。可以说“12集以内的动漫”或“120分钟以内的电影”。这次没有改动推荐条件。"
WHICH_WORK = "你指的是第几个？比如“第二个看过了”。这次没有记录反馈。"
NOT_UNDERSTOOD_NOW = "现在读不了这句话，所以没有记录或撤销反馈。可以点作品上的按钮，或者稍后再说一次。"
TOO_LONG = "这句话太长了，所以没有改动。请只说要调整的条件，比如“科幻电影，120分钟以内”。"
NO_SIMILAR = f"目前还不能按某一部作品查找，也不能找与它相似的。这次没有改动推荐条件。{_CAN_DO}"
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
