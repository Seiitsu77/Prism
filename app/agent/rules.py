"""Fixed Chinese intent parser for Phase 1. Deterministic, offline, and biased towards asking.

Finding a keyword is never enough to act on it:

- Feedback and undo write events, so the whole clause around the keyword must be understood. Any
  word outside a short list of fillers ("别", "怎么", "朋友", "快") turns it into a question.
- Search terms count only in clauses that instruct. Questions, suppositions and refusals are set
  aside first (see mood.py), and what a refusal covers is never read as a wish.

Whatever the contract cannot express (lower bounds, two items at once, dislikes, other media) is
also a question, not a guess.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.agent import genres, mood
from app.agent.doubt import is_doubtful_write, one_spelling
from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.lexicon import ACTIONS, DOMAIN, MARKS, NAMED_DOMAIN, NUM, SWITCH, THEME, THEMES, TITLE, UNDO, UNWATCHED
from app.schemas import LIMIT_FIELD

HELP = "我可以按频道、主题和长度推荐，也能记录反馈。比如“换成电影，两小时以内”或“第二个看过了”。"
NOT_UNDONE = "“撤销”会取消最近一次反馈，比如误标的“看过”。这次没有改动，需要时请直接说“撤销”。"
NOT_RECORDED = "这次没有记录反馈。要记录的话请直接说，比如“第二个看过了”或“收藏第一个”。"
NOT_CHANGED = "这次没有改动推荐条件。要调整的话请直接说，比如“换成电影”或“120分钟以内”。"
WHICH_ACTION = "你想对这部作品做什么？可以说“第二个看过了”“收藏第一个”或“跳过第一个”。"
WHICH_THEME = f"你想看什么主题？目前可以选：{'、'.join(THEMES)}。"
WHICH_GENRE = f"你想看什么类型的电影？目前可以选：{'、'.join(genres.MOVIE_GENRES)}。"
WHICH_CHANNEL = "你想看动漫还是电影？"
ONLY_TWO_CHANNELS = "目前只支持动漫和电影。要看哪一个？"
ANIMATED_FILM = "动画电影还没有单独的频道。你想看动漫还是电影？"
TWO_STEPS = "请分两步告诉我：先反馈这部作品，再调整推荐条件。"
NO_AVOIDING = "目前还不能排除某个主题。你想看什么主题？"
WHICH_TO_AVOID = f"目前可以排除这些电影类型：{'、'.join(genres.MOVIE_GENRES)}。请直接说，比如“不要恐怖片”。"

_MENTION = re.compile(NAMED_DOMAIN)

# Actions
# "刚才撤销了" and "撤销的操作" report an undo. "把刚才的撤销了" asks for one.
_ALREADY_UNDONE = re.compile(r"撤[销消回]的|^(?!.*[把将]).*撤[销消回]了(?!吧)")
_MARKING = re.compile(r"标|记|设")
_WANTING = re.compile(r"想|要|得")

# References
_ORDINAL = re.compile(rf"(倒数)?第({NUM})[个部条项款]")
_LAST = re.compile(r"最后一?[个部条项款]")
_MANY = re.compile(rf"(?<!最)[前后]{NUM}[个部条项款]|都|全部|所有|[很好]多|不少(?!于)")
_DEICTIC = re.compile(r"[这那](?:部|个(?!主题|题材|类型|风格|频道))|(?<!其)它")
ITEM = re.compile("|".join(p.pattern for p in (_ORDINAL, _LAST, _DEICTIC)))  # One of the works on screen.


def _words(text: str) -> str:
    return "|".join(sorted(map(re.escape, text.split()), key=len, reverse=True))


_COMMON = """
    我 我们 请 麻烦 帮 帮我 给 给我 把 将 想 要 需要 是 就 先 再 又 也 刚 刚刚 刚才 之前 这 那 个 部 次 条 的 了 掉 下
    一下 吧 啊 呀 啦 哦 嘛 嗯 哈 好 好的 谢谢 它 标记 记录 状态
"""
_FEEDBACK_FILLER = re.compile(
    rf"(?:好?几|{NUM})[遍次回]|(?:好?几|{NUM})(?:年|个?月|天|周)多?以?前"
    r"|[和跟陪](?:女|男)?(?:朋友|家人|同学|室友|老婆|老公|爸妈|孩子)(?:一起|一块)?|"
    + _words(_COMMON + """
    咱 已 已经 早 早就 以前 上周 昨天 昨晚 今天 前天 去年 小时候 其实 确实 的确 真的 实在 完全 过 对 标成 标为 标 记为 记成
    记 设为 设成 成 为 作 加入 加到 加 放进 放到 放入 进 到 添加 列表 片单 夹 还 还是 很 挺 非常 特别 超级 超 最 比较 蛮
    十分 更 太 有点 有些 条 款 项 作品 片子 片 剧 起来 暂时 得 完"""))
_PLACE = re.compile(r"在(?:电影院|影院|家里?|网上|飞机上)")
_UNDO_FILLER = re.compile(_words(_COMMON + """
    上一 上次 上 最近 一 前面 前 步 反馈 操作 动作 快 赶紧 赶快 不小心 手滑 回来 回去 对不起"""))

# Search terms
KEEP_THEME = re.compile(r"同类型?|类似|(?:同样|一样|相同)的?(?:主题|题材|类型|风格)|(?:主题|题材|类型|风格)(?:不变|一样|照旧)|[这那]一?类型?")
_ANY_THEME = re.compile(r"(?:不限|取消|去掉)(?:主题|题材|类型)|(?:主题|题材|类型)(?:不限|随意|都行|都可以|无所谓)")
_THEME_WORD = re.compile(THEME)
_THEME_LIKE = re.compile(r"类|题材|主题|风格")
_ADD_THEME = re.compile(r"再加|加上|加点|还要|也要|同时")
_BARE_THEMES = re.compile(rf"(?:{THEME}|[和、或跟与及的类片])+")

_EPISODES = re.compile(rf"({NUM})\s*[集话]")
_DURATION = re.compile(rf"({NUM})\s*个?(半)?\s*(?:小时|钟头)(半)?(?:\s*({NUM})\s*分钟?)?|({NUM})\s*分钟")
_DROP_LIMIT = {
    "max_episodes": re.compile(r"(?:不限|取消|去掉)集数|集数(?:不限|随意|都行|无所谓)"),
    "max_minutes": re.compile(r"(?:不限|取消|去掉)(?:时长|片长)|(?:时长|片长)(?:不限|随意|都行|无所谓)"),
}
_DROP_ANY_LIMIT = re.compile(r"(?:不限|取消|去掉)长度|长度(?:不限|随意|都行|无所谓)")
_LIMITS = (_EPISODES, _DURATION, *_DROP_LIMIT.values(), _DROP_ANY_LIMIT)
_MARK = re.compile("|".join(MARKS))
_SIGNALS = (_MENTION, _THEME_WORD, _THEME_LIKE, KEEP_THEME, *_LIMITS)

# Refusals. The lookaheads keep idioms and bounds: 不限, 不超过, 不到, 不错, 不太长, 不如.
_NOT = (
    r"(?:(?<![特区类性级分个差告鉴])别(?!的|超|多于|长于|太?[长多久])"
    r"|(?<!要)不(?!限|要?超|要?多|要?大于|要?长于|少于|低于|短于|到|变|错|同|管|论|过|仅|只|止|拘|一样|好意思|如|然|妨"
    r"|(?:要|用)?太?[长久])|没有?(?=想|要|让|叫|说|打算|兴趣|意思|必要)|无需|无须|勿|甭|禁止|停止|拒绝|讨厌|厌恶|反感|受不了"
    r"|(?<![恐哪可])怕|除[了去开]|去掉(?!集数|时长|片长|长度|主题|题材|类型)|非(?!常)|算了|[看听]?[腻烦够]了)"
)
# No word here may start another one. A single way to split the text keeps matching linear.
_HELPER_WORDS = """
    再 想 要 用 需要 必 太 是 能 可以 会 愿意 打算 希望 喜欢 爱 考虑 给 我 帮 跟 替 把 让 叫 你 许 准 该 应该 得 说
    一定 继续 看 推荐 来 放 找 换 切 改 转 成 到 选 加 上 只 光 总是 老是 都 有 掉 了
""".split()
_HELPERS = f"(?:{'|'.join(_HELPER_WORDS)})*"
_WISH = rf"而是|但|想[看要找]|换[成到]|改[成看]|来[点部个]|推荐|给我|只[想要看]|[要看](?=点|部|{DOMAIN}|{THEME})"
_REFUSAL = re.compile(rf"{_NOT}{_HELPERS}(?P<object>.*?)(?={_WISH}|$)")
_DOUBLE_REFUSAL = re.compile(rf"{_NOT}{_HELPERS}{_NOT}")
_BESIDES = re.compile(r"除[了去开].*[还也]")
_EXAMPLE = re.compile(r"^(?:比如|例如|譬如)说?")
_COMMAND = re.compile(rf"{_WISH}|不限|随便|找")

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
SEARCH_FILLER = re.compile(rf"{NUM}[部个款种]|" + _words(_COMMON + """
    看 看看 来 来点 来部 来个 来些 推荐 找 找找 搜 搜索 有 有没有 吗 呢 么 呗 哈 哎 诶 唉 嗨 喂 你 您 你们 能 能不能 可以 可不可以
    行 行不行 会 随便 随意 那 那么 那就 还 还有 还是 和 或 或者 跟 与 及 以及 并 且 并且 而且 而 而是 但 但是 不过 然后 换 换成 换到 换个 换部
    换为 改 改成 改看 切 切换 切到 转 转到 成 到 为 从 频道 类 类型 型 题材 主题 风格 片 片子 作品 只 只看 只要 只想 都 都行 都可以 好看 不错
    精彩 今晚 今天 今夜 晚上 现在 周末 明天 更多 别的 其他 其它 另外 继续 接着 试试 几 几部 几个 一些 一点 点 些 长度 时长 片长 集数 时间
    控制 最好 尽量 希望 打算 准备 喜欢 爱看 里 里面 这样 这种 那种 这类 那类 一类 之类 限制 要求 比如 例如 如果 方便 的话 不如 而已 就行 就好"""))
CHAT = re.compile("没什么好看的?|没啥好看的?|没意思|心情不好|不好意思|(?:看)?[腻烦够]了|(?:为什么|为啥|怎么)(?:都|全|又|老|总)是?")
_THEME_WORDS = re.compile(rf"(?:{THEME})(?:类型?|型|片子?|题材|主题|风格|向|元素|系)?")
_LENGTH_WORDS = re.compile(
    rf"(?:{_words(' '.join(BEFORE))})?\s*看?\s*(?:{_EPISODES.pattern}|{_DURATION.pattern})\s*(?:{_words(' '.join(AFTER))})?")
_REFUSING = re.compile(rf"{_NOT}{_HELPERS}")
_BROWSE = re.compile(r"(?:请|帮我|给我)?(?:随便(?:推荐|来)?|推荐|来)(?:几部|一部|一些|点|一下)?(?:看看)?吧?")


def only_upper_limits(unit: str) -> str:
    return f"目前只能设置上限。最多多少{unit}？比如“{12 if unit == '集' else 120}{unit}以内”。"


class _Ask(Exception):
    """Raised anywhere in parsing to stop and ask the user."""


@dataclass(frozen=True)
class _Reference:
    ordinal: int | None = None
    title: str | None = None


class RuleIntentParser:
    def parse(self, message: str, context: IntentContext) -> SearchIntent | FeedbackIntent | UndoIntent | ClarifyIntent:
        intent = self.read(message, context)
        if isinstance(intent, (FeedbackIntent, UndoIntent)) and is_doubtful_write(one_spelling(_prepare(message, context)[1])):
            return ClarifyIntent(question=NOT_UNDONE if isinstance(intent, UndoIntent) else NOT_RECORDED)
        return intent

    def read(self, message: str, context: IntentContext) -> SearchIntent | FeedbackIntent | UndoIntent | ClarifyIntent:
        """What the Chinese in it says. "he said 收藏第二部" and a command in quotation marks look like feedback here."""
        try:
            on_movies = context.filters.domain == "movie"
            titles, text = _prepare(message, context)
            if undo := _undo(text):
                return undo
            marked = genres.mark(text)
            return (_feedback(marked if on_movies else text, titles, on_movies)
                    or (_search(marked, context, True) if _is_about_movies(marked, context)
                        else _search(text, context, False)))
        except _Ask as question:
            return ClarifyIntent(question=str(question))


def _prepare(message: str, context: IntentContext) -> tuple[list[str], str]:
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", message)).strip()
    words = genres.WORDS if context.filters.domain == "movie" else frozenset(THEMES)
    titles, text = _extract_titles(text, context.titles, words)
    return titles, _MARK.sub("\ufffd", text)  # Nobody types these, but nobody may smuggle them in either.


def leftovers(message: str, context: IntentContext) -> str:
    """The words of a search that the rules pass over, such as "2015年之后" in "2015年之后的电影".

    `parse` acts on what it knows and ignores the rest. This tells whether there was a rest.
    """
    text = _prepare(message, context)[1]
    marked = genres.mark(text)
    movies = _is_about_movies(marked, context)
    rest = []
    for clause in mood.clauses(marked if movies else text):
        if movies:
            clause = genres.rewrite(genres.allowed(clause, context.avoided)[0])
        for known in (CHAT, *_DROP_LIMIT.values(), _DROP_ANY_LIMIT, _ANY_THEME, KEEP_THEME, _LENGTH_WORDS, _MENTION, _THEME_WORDS,
                      _ADD_THEME, _REFUSING):
            clause = known.sub(" ", clause)
        rest += re.findall(r"\w+", SEARCH_FILLER.sub(" ", clause))
    return " ".join(rest)


def _undo(text: str) -> UndoIntent | None:
    if not UNDO.search(text):
        return None
    if _points_at_item(text) or _has_signal(text):
        raise _Ask("我可以撤销最近一次反馈。需要的话，请只说“撤销”。")
    named: set[str] = set()
    seen_undo = False
    for clause in mood.clauses(text):
        if UNDO.search(clause):
            seen_undo = True
            if _ALREADY_UNDONE.search(clause):
                raise _Ask(NOT_UNDONE)
            rest = UNDO.sub(" ", clause)
            # "撤销刚才的收藏" names the event it expects to undo.
            for name in _actions(rest):
                named.add(name)
                rest = ACTIONS[name].sub(" ", rest)
            if _is_unclear(rest, _UNDO_FILLER):
                raise _Ask(NOT_UNDONE)
        elif mood.is_question(clause) or mood.refuses_write(clause) or _actions(clause):
            raise _Ask(NOT_UNDONE)
        elif seen_undo and mood.takes_back(clause):
            raise _Ask(NOT_UNDONE)  # "撤销，算了" drops the undo. "算了，撤销吧" asks for it.
    if len(named) > 1:
        raise _Ask(NOT_UNDONE)
    return UndoIntent(action=named.pop() if named else None)


def _feedback(text: str, titles: list[str], on_movies: bool) -> FeedbackIntent | None:
    references = [_Reference(title=t) for t in titles] + _ordinals(text)
    # "恐怖片都不想看" is about a genre, not about everything on screen.
    whole_genre = on_movies and _THEME_WORD.search(text) and not re.search("[这那]", text)
    explicit = bool(references or _DEICTIC.search(text) or _MANY.search(text) and not whole_genre)
    actions, unwatched = _actions(text), UNWATCHED.search(text)
    if not actions and not unwatched:
        return None
    if not explicit and _has_signal(text):
        return None  # "喜欢悬疑类电影" describes what to look for, not an item on screen.
    if unwatched:
        raise _Ask("我没法直接记录这种说法。可以说“第二个跳过”，或用“撤销”取消最近一次反馈。")
    if len(actions) > 1:
        raise _Ask("一次只能记录一种反馈。请先告诉我最重要的一项，比如“第二个看过了”。")
    if len(references) > 1 or _MANY.search(text):
        raise _Ask("一次只能处理一部作品。请告诉我先处理第几个。")
    [action] = actions
    for clause in mood.clauses(text):
        if ACTIONS[action].search(clause):
            if not _states(clause, action):
                raise _Ask(NOT_RECORDED)
        elif mood.is_question(clause) and not mood.is_follow_up(clause):
            raise _Ask(NOT_RECORDED)
        elif mood.refuses_write(clause) or mood.takes_back(clause):
            raise _Ask(NOT_RECORDED)
    if SWITCH.search(text) or any(p.search(text) for p in _LIMITS):
        raise _Ask(TWO_STEPS)
    reference = references[0] if references else _Reference()
    return FeedbackIntent(action=action, ordinal=reference.ordinal, title=reference.title,
                          domain=_mentioned_domain(text))


def _states(clause: str, action: str) -> bool:
    """Whether the clause says exactly "this item, this action" and nothing else."""
    if action == "watched" and _WANTING.search(clause) and not _MARKING.search(clause):
        return False  # "想看完第二个" has not happened yet.
    rest = clause
    for known in (_PLACE, _ORDINAL, _LAST, *_LIMITS, ACTIONS[action], _MENTION, _THEME_WORD):
        rest = known.sub(" ", rest)
    return not _is_unclear(rest, _FEEDBACK_FILLER)


def _is_unclear(rest: str, filler: re.Pattern[str]) -> bool:
    """Words are left that nobody accounted for. A question mark counts, emoji and quotes do not."""
    return bool(re.search(r"[\w?]", filler.sub(" ", rest)))


def _actions(text: str) -> list[str]:
    return [name for name, cue in ACTIONS.items() if cue.search(text)]


def _extract_titles(text: str, on_screen: tuple[str, ...], words: frozenset[str]) -> tuple[list[str], str]:
    """Titles in the text, and the text with a placeholder where each one stood."""
    found = [t.strip() for t in re.findall(r"《([^》]+)》", text)]
    text = re.sub(r"《[^》]*》", TITLE, text)
    for title in sorted(set(on_screen), key=len, reverse=True):
        plain = unicodedata.normalize("NFKC", title)
        # A title that is also a theme word ("日常") only counts inside 《》.
        if len(plain) > 1 and plain not in words and plain in text:
            found.append(plain)
            text = text.replace(plain, TITLE)
    return list(dict.fromkeys(found)), text


def _ordinals(text: str) -> list[_Reference]:
    references = []
    for backwards, digits in _ORDINAL.findall(text):
        value = number(digits)
        if value is None or value != int(value) or value < 1:
            raise _Ask("没听清是第几个，请再说一次，比如“第二个看过了”。")
        references.append(_Reference(ordinal=-int(value) if backwards else int(value)))
    if _LAST.search(text):
        references.append(_Reference(ordinal=-1))
    return list(dict.fromkeys(references))


def _points_at_item(text: str) -> bool:
    return bool(TITLE in text or _ORDINAL.search(text) or _LAST.search(text))


def _has_signal(text: str) -> bool:
    return any(p.search(text) for p in _SIGNALS)


def _mentioned_domain(text: str) -> str | None:
    names = {m.lastgroup for m in _MENTION.finditer(text)} - {"other"}
    return names.pop() if len(names) == 1 else None


def _is_about_movies(marked: str, context: IntentContext) -> bool:
    """Whether the message leads to movies, or stays with them. Only then does it get their genres."""
    try:
        domain = _target_domain(_split_wishes(marked, True, context.avoided).wanted)
    except _Ask:
        domain = _mentioned_domain(marked)
    return (domain or context.filters.domain) == "movie"


@dataclass(frozen=True)
class _Wishes:
    wanted: str
    refused: str
    allowed: frozenset[str] = frozenset()  # Genres that were ruled out, and may be shown again.


def _search(text: str, context: IntentContext, movies: bool) -> SearchIntent:
    """With `movies`, `text` is marked (see genres.py) and genres can be ruled out."""
    wishes = _split_wishes(text, movies, context.avoided)
    wanted, refused = wishes.wanted, wishes.refused
    refused_themes, refused_domains = _refusals(refused, movies)
    domain = _target_domain(wanted)
    active = domain or context.filters.domain
    if domain is None and active in refused_domains:
        raise _Ask("你想换成动漫还是电影？")
    avoidable = refused_themes & set(genres.MOVIE_GENRES) if movies else set()
    themes = _themes(wanted, context.filters.themes, refused_themes, avoidable, movies)
    intent = SearchIntent(
        domain=domain,
        themes=themes,
        avoid=_avoided(text, wishes, context, avoidable, themes or ()) if movies else None,
        max_episodes=_limit(wanted, _EPISODES, lambda m: number(m[1]), "集"),
        max_minutes=_limit(wanted, _DURATION, _minutes, "分钟"),
        drop_limit=_dropped_limit(wanted, active),
    )
    if intent == SearchIntent() and not KEEP_THEME.search(wanted) \
            and not any(_BROWSE.fullmatch(c) for c in wanted.split(",")):
        raise _Ask(NOT_CHANGED if refused_domains else HELP)
    return intent


def _avoided(text: str, wishes: _Wishes, context: IntentContext, refused: set[str], wanted: tuple[str, ...]
             ) -> tuple[str, ...] | None:
    """The full updated list of genres to leave out, or None when the message leaves it alone."""
    # "不限主题" is about the themes that are asked for, and about these only if there are none.
    everything = bool(_ANY_THEME.search(wishes.wanted) and context.avoided and not context.filters.themes)
    # "去掉恐怖" only takes back the filter, if that is what there is.
    refused = refused - (genres.dropped(text) & set(context.filters.themes))
    if not (everything or refused or wishes.allowed or set(wanted) & set(context.avoided)):
        return None
    before = () if everything else context.avoided
    again = wishes.allowed | set(wanted)
    return tuple(g for g in genres.MOVIE_GENRES if g in refused or g in before and g not in again)


def _split_wishes(text: str, movies: bool, avoided: tuple[str, ...] = ()) -> _Wishes:
    """What the user asks for and what they refuse, leaving out clauses that do neither."""
    wanted: list[str] = []
    refused: list[str] = []
    allowed: set[str] = set()
    questioned = about_item = after_refusal = False
    for clause in mood.clauses(text):
        if _COMMAND.search(",".join(wanted)):
            clause = _EXAMPLE.sub("", clause)  # "推荐点电影，比如悬疑的" narrows the request.
        signal = _has_signal(clause)
        if mood.is_question(clause):
            # "怎么 换成电影" and "换成电影，可以吗": the question is about the neighbouring clause.
            if not signal and (mood.is_meta(clause) or _has_signal(",".join(wanted))):
                raise _Ask(NOT_CHANGED)
            questioned |= signal
            continue
        if movies:
            clause, again = genres.allowed(clause, avoided)
            allowed |= again
            clause = genres.rewrite(clause)
            if genres.is_grumble(clause):
                raise _Ask(WHICH_TO_AVOID)
            signal = _has_signal(clause)
        if mood.is_dangling_refusal(clause) and not signal:
            raise _Ask(NOT_CHANGED)
        if _describes_item(clause):
            about_item = True
            continue
        if after_refusal and _BARE_THEMES.fullmatch(clause):
            raise _Ask(WHICH_GENRE if movies else WHICH_THEME)  # "不要恐怖 悬疑" may refuse both.
        kept, dropped = _split_refusals(clause, movies)
        wanted.append(kept)
        refused.append(dropped)
        after_refusal = bool(_THEME_WORD.search(dropped))
    wish = ",".join(wanted)
    if questioned and not (_COMMAND.search(wish) and _has_signal(wish)):
        raise _Ask(NOT_CHANGED)
    if about_item and not _has_signal(wish + ",".join(refused)):
        raise _Ask(WHICH_ACTION)
    return _Wishes(wish, ",".join(refused), frozenset(allowed))


def _describes_item(clause: str) -> bool:
    """ "第二部电影不错" and "我看过很多悬疑电影" mention search terms without asking for anything."""
    if _points_at_item(clause):
        return True
    if mood.requests_content(clause):
        return False
    return bool(_DEICTIC.search(clause) or {"watched", "save"} & set(_actions(clause)))


def _split_refusals(clause: str, movies: bool) -> tuple[str, str]:
    if _DOUBLE_REFUSAL.search(clause) or _BESIDES.search(clause) or movies and genres.is_tolerated(clause):
        raise _Ask(NOT_CHANGED)
    wanted, refused, end = "", "", 0
    for match in _REFUSAL.finditer(clause):
        before, target = clause[end:match.start()], match["object"]
        if movies and _THEME_WORD.search(before + target) and (
                match[0].startswith("没") and "兴趣" not in match[0] and "意思" not in match[0]
                or not _has_signal(target) and not genres.is_complete(target)):
            # "我没让你推荐恐怖片" is a complaint, and "恐怖片不要太血腥" rules out something else than the genre.
            raise _Ask(WHICH_TO_AVOID)
        if _has_signal(target):
            wanted += before
            refused += target + " "
        else:
            if match.end() < len(clause) and mood.is_order_not_to(match[0]):
                raise _Ask(NOT_CHANGED)  # "别擅自换成动漫": unknown words between the refusal and its target.
            refused += before + " "  # "悬疑的不要" refuses what came before it.
        end = match.end()
    return wanted + clause[end:], refused


def _refusals(refused: str, movies: bool) -> tuple[set[str], set[str]]:
    if any(p.search(refused) for p in _LIMITS):
        raise _Ask("你想怎么调整长度？可以说“120分钟以内”“12集以内”或“不限片长”。")
    themes = set(genres.named(refused))
    if not themes and _THEME_LIKE.search(refused):
        raise _Ask(WHICH_GENRE if movies else WHICH_THEME)
    if movies:
        if both := genres.compound(refused):
            raise _Ask(f"你想排除{'、'.join(both)}中的哪一种？都不要的话，可以说“不要{'和'.join(both)}”。")
        for part in re.split("[ ,]", refused):
            if _THEME_WORD.search(part):
                if {m.lastgroup for m in _MENTION.finditer(part)} - {"movie"}:
                    raise _Ask(NOT_CHANGED)  # "不要恐怖动漫" says nothing about movies.
                refused = refused.replace(part, " ")  # "不要恐怖电影" does not refuse movies.
    return themes, {m.lastgroup for m in _MENTION.finditer(refused)}


def _target_domain(text: str) -> str | None:
    if re.search(r"(?:动画|动漫)(?:大)?电影|剧场版", text):
        raise _Ask(ANIMATED_FILM)
    switches = [m.lastgroup for m in SWITCH.finditer(text)]
    if switches:
        names = {switches[-1]}
    else:
        names = {m.lastgroup for m in _MENTION.finditer(text)}
        if len(names) > 1:
            names.discard("other")
    if names == {"other"}:
        raise _Ask(ONLY_TWO_CHANNELS)
    if len(names) > 1:
        raise _Ask(WHICH_CHANNEL)
    return names.pop() if names else None


def _themes(text: str, current: tuple[str, ...], refused: set[str], avoidable: set[str], movies: bool
            ) -> tuple[str, ...] | None:
    """The full updated theme list, or None when the message leaves themes alone."""
    if refused - set(current) - avoidable:
        raise _Ask(WHICH_TO_AVOID if movies else NO_AVOIDING)
    if _ANY_THEME.search(text):
        return ()
    wanted = tuple(dict.fromkeys(genres.named(text)))
    if wanted:
        kept = current if _ADD_THEME.search(text) else ()
        return tuple(t for t in dict.fromkeys(kept + wanted) if t not in refused)
    if refused & set(current) or refused and not movies:
        return tuple(t for t in current if t not in refused)
    if _THEME_LIKE.search(KEEP_THEME.sub(" ", text)):
        raise _Ask(f"我还不认识这个类型。{WHICH_GENRE}" if movies else f"我还不认识这个主题。{WHICH_THEME}")
    return None


def _dropped_limit(text: str, domain: str) -> str | None:
    for name, cue in _DROP_LIMIT.items():
        if cue.search(text):
            return name
    return LIMIT_FIELD[domain] if _DROP_ANY_LIMIT.search(text) else None


def _limit(text: str, pattern: re.Pattern[str], read, unit: str) -> int | None:
    matches = list(pattern.finditer(text))
    if not matches:
        return None
    question = only_upper_limits(unit)
    if len(matches) > 1:
        raise _Ask(question)
    match, value = matches[0], read(matches[0])
    before = text[:match.start()].rstrip().removesuffix("看").rstrip()
    after = text[match.end():].lstrip()
    cues = {
        kind for kind in (
            _longest((c for c in BEFORE if before.endswith(c)), BEFORE),
            _longest((c for c in AFTER if after.startswith(c)), AFTER),
        ) if kind
    }
    if value is None or len(cues) != 1 or not cues <= {"max", "below"}:
        raise _Ask(question)
    # "少于 12 集" leaves at most 11. A fractional bound rounds down so it is never exceeded.
    whole = int(value)
    bound = whole - 1 if cues == {"below"} and whole == value else whole
    if bound < 1:
        raise _Ask(question)
    return bound


def _longest(cues, kinds: dict[str, str]) -> str | None:
    cue = max(cues, key=len, default=None)
    return kinds[cue] if cue else None


def _minutes(match: re.Match[str]) -> float | None:
    hours, half_before, half_after, extra, only_minutes = match.groups()
    if only_minutes:
        return number(only_minutes)
    base, more = number(hours), number(extra) if extra else 0
    if base is None or more is None:
        return None
    return base * 60 + (30 if half_before or half_after else 0) + more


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
