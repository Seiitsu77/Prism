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
# Restarting at every digit repeats the same failed unit search on each suffix.
NUM = r"(?:(?<!\d)\d+(?:\.\d+)?|[零一二两三四五六七八九十百半]+)"

# Stands in for a title, so words inside titles are never read as instructions.
TITLE = "\ue000"

SWITCH = re.compile(
    rf"(?:换(?!掉)|切换?|转|改(?!编))(?:成|到|为|看|个|部)?[^,。;!?换切转改]{{0,10}}?(?:{NAMED_DOMAIN})")


# Feedback, and taking it back.
ACTIONS = {
    "watched": re.compile(r"(?:看过|看完|已看)(?!的)|(?<![不想])看了(?!看|一下|一半|一点|一些|几)"),
    "save": re.compile(r"收藏|存一下|存起来|稍后看|加入片单"),
    "like": re.compile(r"喜欢|爱看|点赞"),
    "skip": re.compile(r"跳过|略过|(?<!要)不想看|(?<!要)不看|不感兴趣|没兴趣"),
}
UNWATCHED = re.compile(r"(?:没有?|未)看")
UNDO = re.compile(r"撤[销消回]|[标点按]错")


def en(words: str) -> str:
    """English words, also right next to Chinese ones, where \\b finds no boundary."""
    return rf"(?<![a-z])(?:{words})(?![a-z])"


# "Movies", "sci-fi movies", "really good stuff": what an adjective in front of it describes.
ANY_WORK = r"(?:[a-z-]+ ){0,2}(?:movies?|films?|flicks?|anime|shows?|releases?|ones?|stuff|titles?|episodes?)"


def any_of(text: str) -> str:
    return "|".join(sorted(map(re.escape, text.split()), key=len, reverse=True))


# References to the works on screen
ORDINAL = re.compile(rf"(倒数)?第({NUM})[个部条项款]")
LAST = re.compile(r"最后一?[个部条项款]")
DEICTIC = re.compile(r"[这那](?:部|个(?!主题|题材|类型|风格|频道))|(?<!其)它")
ITEM = re.compile("|".join(p.pattern for p in (ORDINAL, LAST, DEICTIC)))  # One of the works on screen.

COMMON = """
    我 我们 请 麻烦 帮 帮我 给 给我 把 将 想 要 需要 是 就 先 再 又 也 刚 刚刚 刚才 之前 这 那 个 部 次 条 的 了 掉 下
    一下 吧 啊 呀 啦 哦 嘛 嗯 哈 好 好的 谢谢 它 标记 记录 状态
"""
KEEP_THEME = re.compile(r"同类型?|类似|(?:同样|一样|相同)的?(?:主题|题材|类型|风格)|(?:主题|题材|类型|风格)(?:不变|一样|照旧)|[这那]一?类型?")

# The longest cue touching the number wins, so 不超过 (at most) is not read as 超过 (more than).
BEFORE = {
    "最多": "max", "至多": "max", "不超过": "max", "不要超过": "max", "别超过": "max", "不多于": "max",
    "不大于": "max", "控制在": "max", "放宽到": "max", "<=": "max", "≤": "max",
    "少于": "below", "低于": "below", "小于": "below", "短于": "below", "不到": "below", "<": "below",
    "至少": "min", "最少": "min", "起码": "min", "不少于": "min", "不低于": "min", "不短于": "min",
    "超过": "min", "多于": "min", "大于": "min", "长于": "min", ">": "min", ">=": "min", "≥": "min",
}
AFTER = {
    "以内": "max", "之内": "max", "内": "max", "以下": "max", "及以下": "max", "封顶": "max",
    "以上": "min", "及以上": "min", "起": "min", "左右": "about", "上下": "about",
}
# What may stand next to a search without asking for anything else. Not in here, on purpose: words that refuse.
SEARCH_FILLER = re.compile(rf"{NUM}[部个款种]|" + any_of(COMMON + """
    看 看看 来 来点 来部 来个 来些 推荐 找 找找 搜 搜索 有 有没有 吗 呢 么 呗 哈 哎 诶 唉 嗨 喂 你 您 你们 能 能不能 可以 可不可以
    行 行不行 会 随便 随意 那 那么 那就 还 还有 还是 和 或 或者 跟 与 及 以及 并 且 并且 而且 而 而是 但 但是 不过 然后 换 换成 换到 换个 换部
    换为 改 改成 改看 切 切换 切到 转 转到 成 到 为 从 频道 类 类型 型 题材 主题 风格 片 片子 作品 只 只看 只要 只想 都 都行 都可以 好看 不错
    精彩 今晚 今天 今夜 晚上 现在 周末 明天 更多 别的 其他 其它 另外 继续 接着 试试 几 几部 几个 一些 一点 点 些 长度 时长 片长 集数 时间
    控制 最好 尽量 希望 打算 准备 喜欢 爱看 里 里面 这样 这种 那种 这类 那类 一类 之类 限制 要求 比如 例如 如果 方便 的话 不如 而已 就行 就好"""))
CHAT = re.compile("没什么好看的?|没啥好看的?|没意思|心情不好|不好意思|(?:看)?[腻烦够]了|(?:为什么|为啥|怎么)(?:都|全|又|老|总)是?")


def number(text: str) -> float | None:
    """Arabic or simple Chinese numerals up to the hundreds. None when it is a range like 二三十."""
    if text[0].isdigit():
        return float(text)
    if text == "半":
        return 0.5
    digits = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2}
    total, pending, last_unit = 0, None, 1
    for char in text:
        if char in digits:
            if pending:
                return None
            pending = digits[char]
            if char == "零":
                pending, last_unit = None, 1
        elif char in "十百":
            last_unit = 10 if char == "十" else 100
            total += (1 if pending is None else pending) * last_unit
            pending = None
        else:
            return None
    # 一百二 is 120, 一百零二 is 102.
    return float(total + (pending or 0) * (10 if last_unit == 100 else 1))
