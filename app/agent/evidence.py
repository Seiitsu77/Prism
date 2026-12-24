"""What a message says for certain, in Chinese, English or both.

The hybrid parser checks every proposal against this, whether it comes from the rules or from a model. Nothing
here proposes anything. A reading that is not clear is reported as unclear, which leads to a question.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.agent import genres
from app.agent.doubt import one_spelling
from app.agent.lengths import without_lengths
from app.agent.lexicon import ANY_WORK, CHAT, DOMAIN_WORDS, ITEM, KEEP_THEME, MARKS, SEARCH_FILLER, THEME, THEMES, TITLE, en

ALL_THEMES = (*THEMES, *MARKS.values())


def prepare(message: str, titles: tuple[str, ...]) -> str:
    """The message in one spelling, with a placeholder for each title."""
    text = re.sub(r"[^\S\n]+", " ", unicodedata.normalize("NFKC", message)).strip()
    text = re.sub("|".join(MARKS), "\ufffd", re.sub(r"《[^》]*》", TITLE, text.replace("’", "'")))
    for title in sorted({unicodedata.normalize("NFKC", t) for t in titles} - genres.WORDS - {*THEMES}, key=len, reverse=True):
        # "Up" and "Her" are films as well as words. Short English titles count inside 《》 only.
        if len(title) > 1 and not title.isascii():
            text = text.replace(title, TITLE)
        elif len(title) > 5:
            text = re.sub(rf"(?<!\w){re.escape(title)}(?!\w)", TITLE, text)
    return one_spelling(text)


# --- Conditions that nothing in the contract can express ---------------------------------------------------------

_YEAR_WORDS = (r"年份|年代|上映(?:时间|日期|年)?|(?:19|20)\d\d(?!\s*(?:分钟|集|部))|[零〇一二九]{4}年"
    r"|\d\d年代|[二三四五六七八九]十年代|世纪|近[几十两三五]*年|这[几两]年|(?:今|去|前|当|本)年(?:的|新|上|出|度)|新片|老片|老电影|新电影|旧片"
    r"|新出|新上|最新|较新|新一?[点些]的|老一?[点些]的|年代感|怀旧|复古"
    r"|" + en(r'(?:release|which|what|same) years?|(?:this|last|past|recent|previous|few|couple of) (?:few )?years?'
    r'|(?:this|last) decade|released?|come out|came out|newest|latest|vintage|retro'
    r'|(?:19|20)?[1-9]0s|(?:seven|eight|nine)ties|(?:new|newer|recent|modern|old|older) ' + ANY_WORK))
_RATING_WORDS = (r"评分|打分|分数|高分|低分|口碑|豆瓣|烂番茄|好评|差评|(?<![\d时])\d(?:\.\d)?\s*分(?!钟|之)|(?<![十时])[一二三四五六七八九]分(?!钟|之|钱)|星级|[\d一二三四五]颗?星(?!期)"
    r"|" + en(r'ratings?|rated|scores?|scored|imdb|(?:\d(?:\.\d)?|four|five)[- ]stars?|reviews?|reviewed|metacritic'
    r'|rotten tomatoes|acclaimed|top[- ]rated'))
_PLACES = ("国产|国内|中国|内地|大陆|港片|香港|台湾|华语|日本|日系|韩国|韩系|美国|好莱坞|英国|法国|德国|印度|泰国|欧美|欧洲|亚洲|外国|国外|哪国"
    "|chinese|japanese|korean|american|hollywood|british|french|german|indian|bollywood|thai|european|asian|foreign|spanish|italian")
_UNSUPPORTED = {
    "year": _YEAR_WORDS,
    "rating": _RATING_WORDS,
    "place": '|'.join(p for p in _PLACES.split('|') if not p.isascii()) + "|" + en('|'.join(p for p in _PLACES.split('|') if p.isascii())),
    "language": r"国语|粤语|普通话|日语|英语|韩语|中文|英文|原声|配音|字幕|" + en(r'dub(?:bed)?|sub(?:bed|s|titles?|titled)?|in english|language'),
    "people": r"导演|主演|出演|演的|编剧|演员|明星|声优|监督|拍的|执导|" + en(r'direct(?:ed|or|ors)|starring|actors?|actress(?:es)?|cast|voiced|written by'),
    "award": r"奥斯卡|获奖|得奖|奖项|金像奖|金马|金球|戛纳|" + en(r'oscars?|awards?|award-winning|cannes'),
    "popularity": r"热门|冷门|小众|热播|最火|很火|爆款|流行|榜单|排行|票房|经典|" + en(r'popular|trending|underrated|obscure|hidden gems?|blockbusters?'
        r'|famous|well-known'),
    "source": r"改编|原著|原作|真人真事|真实(?:故事|事件)|" + en(r'based on|adapt(?:ed|ations?)|true stor(?:y|ies)|remakes?|sequels?') + r"|续集|续作|翻拍",
    "audience": r"(?:适合|给|陪|带|和|跟|与)[^,。;!?]{0,4}(?:孩子|小孩|儿童|小朋友|娃)|(?:孩子|小孩|儿童|小朋友)(?:能|可以|也能|看的|向)|亲子|全家|合家欢|少儿|未成年|分级|限制级|成人(?:向|级|片)|"
        + en(r"(?:for|with|suitable for) (?:the |my |our |small |young )?(?:kids?|children)|(?:kids?|child"
        r"|children)[- ](?:friendly|movies?|films?|shows?|anime)|family[- ]friendly|pg(?:-?13)?|r-rated|adults?[- ]only"),
    "platform": r"免费|网飞|奈飞|b站|爱奇艺|腾讯视频|优酷|在线看|哪里能看|资源|画质|高清|4k|3d|" + en(r'netflix|hulu|disney\+?|prime video|crunchyroll'
        r'|free to watch|for free|free (?:movies?|films?|anime)|streaming|imax') + r"|黑白片|" + en('black[- ]and[- ]white'),
    "status": r"完结|连载|更新中|" + en(r'finished airing|completed|ongoing|airing'),
}
_CONDITIONS = {name: re.compile(words) for name, words in _UNSUPPORTED.items()}
_LIMIT_WORD = r"(?:的?(?:高低|好坏|新旧|早晚|先后|是谁|限制|要求|条件|限定|门槛))?"
# "不限年份" and "any year" set nothing, so there is nothing to refuse. "不看评分低的" does not get here.
_END = r"(?=\s*(?:$|[,。;.!?~\n了吧啊呀]|也|都|就|但|and |but ))"
_NO_FILTER = (r"(?:上映)?年份|年代|上映(?:时间|日期)|评分|分数|打分|口碑|国家|国别|地区|产地|语言|导演|主演|演员|编剧|声优|明星|奖项|获奖|热度|名气"
    r"|平台|画质|清晰度|新旧|新老")
# "不看字幕" may refuse subtitles, and "取消配音" too, so these take the clearer words only.
_NO_FILTER_MORE = rf"{_NO_FILTER}|配音|字幕|原声|(?:是否|有没有)(?:完结|获奖|得奖)|完结(?:与否|没完结)|(?:连载|完结)(?:还是|或者?|和|、)?(?:连载|完结)"
# "年份和评分都不限"
_AND = "(?:和|、|及|与|或|跟)"
_NO_FILTERS, _NO_FILTERS_MORE = (rf"(?:{names})(?:{_AND}?(?:{names}))*" for names in (_NO_FILTER, _NO_FILTER_MORE))
_FILTER = "(?:主题|题材|类型|片长|时长|集数|长度)"  # What there is a filter for is for the parser to waive.
_NO_FILTER_EN = r"(?:the )?(?:release )?(?:years?|decades?|ratings?|scores?|country|language|directors?|actors?|cast|awards?|platform)"
_WHICHEVER = (r"(?:(?:哪一?年|哪个?年代|哪一?国|哪个?(?:国家|地区|平台|导演|演员))(?:上映|出|拍|产)?|(?:什么|啥)(?:年份|年代|国家|地区|语言|平台|时候(?:上映|出|拍))"
    r"|谁(?:导演|导|拍|主演|演))的?(?:片子?|电影|动漫)?")
_BOTH_SORTS = r"(?:新片?(?:和|、|跟)?[老旧]片?|[老旧]片?(?:和|、|跟)?新片?|热门(?:和|、|跟)?冷门|冷门(?:和|、|跟)?热门|国产(?:和|、|跟)?(?:进口|国外|外国))的?"
_ALL_THE_SAME = r"(?:不限|不拘|不论|不挑|随意|随便|无所谓|都行|都可以|都可|都好|都无所谓|都没关系|都一样|不重要|不管|没关系|没要求|没有要求|不作要求|不做要求)"
_WAIVED = re.compile(
    rf"(?i)(?:不限制?|不管|不用管|别管|不看|不在乎|不在意|不挑|不拘|不论|无论|无所谓|取消|去掉|不要限制|别限制|不考虑)(?:什么|啥)?{_NO_FILTERS}{_LIMIT_WORD}{_END}"
        rf"|(?:不限制?|不管|不挑|不拘|不论|无论|不在乎|不在意|无所谓)(?:{_NO_FILTERS_MORE}|是?{_WHICHEVER}|{_BOTH_SORTS})(?:{_END}|(?=的))"
        rf"|{_NO_FILTERS_MORE}{_LIMIT_WORD}(?:都?{_ALL_THE_SAME}|高低都行|高低都可以)"
        rf"|(?:{_WHICHEVER}|{_BOTH_SORTS}){_ALL_THE_SAME}"
        rf"|(?<=不限){_NO_FILTERS_MORE}{_AND}(?={_FILTER})|{_NO_FILTERS_MORE}{_AND}(?={_FILTER}都?{_ALL_THE_SAME})"
        rf"|(?<=不限{_FILTER}){_AND}{_NO_FILTERS_MORE}|(?<={_FILTER}){_AND}{_NO_FILTERS_MORE}(?=都?{_ALL_THE_SAME})"
        r"|" + en("(?:any|no matter|regardless of|(?:do not|don.?t) care about|never mind|no) " + _NO_FILTER_EN) + r"(?: (?:limits?|requirements?))?(?: is (?:fine"
        rf"|ok|okay))?{_END}"
        r"|" + en(_NO_FILTER_EN) + r" (?:does not|doesn.?t|do not|don.?t) matter")


def without_waived(text: str) -> tuple[str, bool]:
    """The text without the conditions that the user says do not matter, and whether there were any."""
    # What a title says is no condition, so 《…》 stays as it is.
    parts = [(part, 0) if part.startswith("《") else _WAIVED.subn("", part)
             for part in re.split("(《[^》]*》)", unicodedata.normalize("NFKC", text))]
    if not any(count for _, count in parts):
        return text, False
    return re.sub(r"^[\s,;.。、]+|[\s,;、]+$", "", "".join(part for part, _ in parts)), True


def unsupported(text: str) -> str | None:
    """The first kind of condition that cannot be searched for."""
    found = {name: match.start() for name, words in _CONDITIONS.items() if (match := words.search(text))}
    if _LIKE_A_WORK.search(text):
        found["work"] = 0
    return min(found, key=found.__getitem__, default=None)


_ENGLISH_ITEM = re.compile("|".join((
    en("(?:the |number )?(?:first|second|third|fourth|fifth|last|1st|2nd|3rd|4th|5th) (?:one|movie|film|anime|show|title|item)"),
    en("the (?:first|second|third|fourth|fifth|last)") + r"(?=\s*(?:$|[,.!?]))",
    en("(?:this|that) (?:one|movie|film)|number (?:one|two|three|four|five)"), r"#\s*\d")))


def names_item(text: str) -> bool:
    """One of the works on screen, or a title."""
    text = _KEPT.sub(" ", text)  # "还是这个味儿" is about none of them.
    return bool(TITLE in text or ITEM.search(text) or _ENGLISH_ITEM.search(text))


_WORK = rf"(?:{TITLE}|{ITEM.pattern}|{_ENGLISH_ITEM.pattern})"
_LIKE_A_WORK = re.compile(
    rf"(?:像|类似|跟|和|接近){_WORK}[^,。;!?]*?(?:一样|差不多|类似|相似|那样|那种|同类|的)|像{_WORK}|{_WORK}(?:那样|那种|同款|的同类)"
        r"|" + en('like|similar to|same as') + rf" (?:the )?{_WORK}|(?:想看|找一?下?|搜一?下?|播放){_WORK}|" + en('watch|find|play|search(?: for)?') + rf" {_WORK}")

# --- Channels ----------------------------------------------------------------------------------------------------

CHANNELS = {
    "anime": rf"{DOMAIN_WORDS['anime']}|" + en('animes?|cartoons?|animated (?:series|shows?)'),
    "movie": rf"{DOMAIN_WORDS['movie']}|" + en('movies?|films?|flicks?'),
    # "Mind games" are a theme. "Show" and "series" alone may be anime.
    "other": rf"{DOMAIN_WORDS['other']}|连续剧|网剧|剧(?=集)|动态漫|舞台剧|短视频|播客|"
        + en(r"(?<!mind )(?<!mind-)(?:video ?)?games?|tv|television|sitcoms?|dramas? series|[kj]-?dramas?|novels?|books?"
        r"|mangas?|comics?|podcasts?|(?<!anime )(?<!animated )series|musicals? on stage"),
}
_CHANNEL = re.compile("|".join(f"(?P<{name}>{words})" for name, words in CHANNELS.items()))
_BOTH_AT_ONCE = re.compile(r"(?:动画|动漫)(?:大)?(?:电影|影片)|剧场版|" + en('anime|animated|cartoon') + r" " + en('movies?|films?|flicks?'))
# "把动漫换成电影", "from anime to movies": the first one is what they leave.
_LEFT_BEHIND = re.compile(r"\s*(?:频道)?\s*(?:->|→|换成?|改成?|切换?到?|转到?|" + en('to|into') + rf")\s*(?:看|个|部|the)?\s*(?={'|'.join(CHANNELS.values())})")

# --- Themes ------------------------------------------------------------------------------------------------------

# Every theme that an English word may stand for. A proposal has to name one of them.
_ENGLISH_THEMES = {
    r"sci-?fi|science[- ]fiction": "科幻",
    r"comed(?:y|ies)|comedic|funny|funnier|hilarious|humou?r(?:ous)?": "喜剧",
    r"romances?|romantic|love stor(?:y|ies)": "恋爱",
    r"rom-?coms?|romantic comed(?:y|ies)": "恋爱 喜剧",
    r"horrors?": "恐怖",
    r"scary|scarier|creepy|spooky|frightening": "恐怖 惊悚",
    r"myster(?:y|ies)|whodunn?its?": "悬疑 推理",
    r"suspense|suspenseful": "悬疑 惊悚",
    r"detectives?": "推理 悬疑 犯罪",
    r"fantas(?:y|ies)": "奇幻",
    r"adventures?|adventurous": "冒险",
    r"wars?|military": "战争",
    r"(?<!watch )(?<!viewing )histor(?:y|ical)|period pieces?": "历史",
    r"crimes?|gangsters?|heists?": "犯罪",
    r"thrillers?": "惊悚 悬疑 心理博弈",
    r"mind[- ]games?|psychological": "心理博弈 悬疑 惊悚",
    r"action|actions": "动作 热血",
    r"documentar(?:y|ies)|docs": "纪录",
    r"dramas?": "剧情",
    r"music|musicals?": "音乐",
    r"sports?": "运动",
    r"high[- ]school|school[- ](?:life|days|anime|stor(?:y|ies)|romances?|comed(?:y|ies)|themed?)|campus": "校园",
    r"slice[- ]of[- ]life": "日常",
    r"heartwarming|cozy|cosy|wholesome|healing": "治愈",
}
ENGLISH_THEME = {re.compile(en(words)): frozenset(themes.split()) for words, themes in _ENGLISH_THEMES.items()}
_CHINESE_THEME = re.compile(THEME)

# --- For and against ---------------------------------------------------------------------------------------------

_MORE_OR_LESS = r"(?!超|多于|长于|大于|高于|少于|低于|小于|短于|多过|到|限|管|错|同|如|过)"
_AGAINST = (rf"(?:(?:不要|不想|不能|不|别(?!的)){_MORE_OR_LESS}(?:想|看|用|喜欢|感兴趣|感冒|爱|含|带)?|没有?|无(?!所谓)|非(?!常)|除了?|排除|去掉|去除|屏蔽|过滤|避开|讨厌|受不了|拒绝"
    r"|[腻烦够]了?|算了|免了|退散|" + en(
                r"(?:no|not|nothing|none)(?! (?:(?:go|run|be|last) )?(?:(?:more|longer|less|fewer|shorter|greater|over) than|over"
                    r"|above|under|beyond|exceed))|without|never|except|excluding|exclude|excludes|avoid|avoiding|hate|dislike|minus"
                    r"|sick of|tired of|bored of|bored with"
                    r"|enough|instead of|rather than|other than|anything but|cut|drop|remove|skip|ban|leave out|rule out|over with"
                    r"|done with|cannot") + ")")
_AGAINST_ANY = re.compile(_AGAINST + "|[- ]free(?![a-z])")
_BETWEEN = (r"(?:\s|要|想|看|再|给我|推荐|来点?|放|有|任何|什么|太|那么|这么|的|那种|这种|片|是|" + en(
    r"any|more|the|too|so|that|those|these|this|much|many|into|in the mood for|want|show|me|give|recommend|watch|watching|see|of|a"
        r"|an|anything|stuff|really|very|to") + r")*")
_JUST_BEFORE = re.compile(_AGAINST + _BETWEEN + "$")
_JUST_AFTER = re.compile(r"(?:片子?|类型?|题材|的)*(?:就?不要(?=\s*(?:$|[了吧啊呀哈哦]))|就?不看|不想看|不行|(?:没有?|没什么|没啥|不感|无)兴趣|不感冒|就?算了|就?免了|除外|退散|[看听]?[腻烦够]了"
    r"|之外|以外| (?:is|are) (?:out|a no)| free(?![a-z])|-free(?![a-z]))")
_WANTED_AFTER = re.compile(r"(?:片子?|类型?|题材|的)*(?:就?[要行]|可以|都行|没问题)(?=\s*(?:$|[的了吧啊呀]))")
SEGMENT = re.compile(r"(?:[^,。;.!?\n]|(?<=\d)\.(?=\d))+")

FOR, AGAINST, EITHER = "for", "against", "either"


@dataclass(frozen=True)
class Mention:
    means: frozenset[str]  # Any of these. Only English words leave a choice.
    side: str  # EITHER if something in the same breath is refused, and it is not certain what.
    said: str = ""


def side(text: str, start: int, end: int) -> str:
    """Whether these words are asked for or refused."""
    segment = next(s for s in SEGMENT.finditer(text + " ") if s.end() >= end or s.end() > start)
    before, after = text[segment.start():start], text[end:segment.end()]
    if (just_before := _JUST_BEFORE.search(before)) or _JUST_AFTER.match(after):
        # "不是不想看恐怖片" and "恐怖不要不行" refuse a refusal.
        rest = before[:just_before.start()] if just_before else before
        # In "恐怖不要喜剧要" the refusal is for the one before it.
        return EITHER if just_before and (_AGAINST_ANY.search(rest) or _WANTED_AFTER.match(after)) else AGAINST
    if _AGAINST_ANY.search(segment[0]):
        return EITHER
    # "No horror, romance or war": a bare list may go on with what was refused.
    bare = not re.search(r"\w", _LISTED.sub("", segment[0]))
    return EITHER if bare and _AGAINST_ANY.search(text[:segment.start()]) else FOR


_LISTED = re.compile("|".join([THEME, *map(en, _ENGLISH_THEMES), en("or|and|please|pls"), "[和或与及、跟片类的]"]))


def themes(text: str) -> list[Mention]:
    """The themes that the message names in so many words."""
    text = _without_background(text)
    marked = genres.mark(text)
    found = [Mention(frozenset(genres.named(m[0])), side(marked, *m.span()), genres.named(m[0])[0]) for m in _CHINESE_THEME.finditer(marked)]
    taken: list[tuple[int, int]] = []
    for words, means in sorted(ENGLISH_THEME.items(), key=lambda entry: -len(entry[0].pattern)):
        for match in words.finditer(text):
            if not any(start < match.end() and match.start() < end for start, end in taken):
                found.append(Mention(means, side(text, *match.span()), match[0]))
                taken.append(match.span())
    return found


@dataclass(frozen=True)
class Words:
    side: str | None  # None if they are not in the message.
    means: frozenset[str] = frozenset()  # What they mean for certain, if anything.
    beside_the_point: bool = False  # They name a channel, or what somebody has seen enough of.


def quoted(text: str, said: str) -> Words:
    """What to make of words that somebody claims to have found in the message."""
    said = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", said)).strip().casefold().replace("’", "'")
    if not re.search(r"\w", said):
        return Words(None)
    found = re.search(rf"(?<![a-z]){re.escape(said)}(?![a-z])" if said.isascii() else re.escape(said), text)
    if not found:
        # 战争 is what "打仗" says, so the name of a theme will do for it.
        same = [mention for mention in themes(text) if said in mention.means]
        sides = {mention.side for mention in same}
        return Words(sides.pop() if len(sides) == 1 else EITHER, frozenset().union(*(m.means for m in same))) if same else Words(None)
    negated = _AGAINST_ANY.match(said)
    names_channel = not re.search(r"\w", _CHANNEL.sub("", said[negated.end():] if negated else said))
    return Words(AGAINST if negated else side(text, *found.span()),
                 frozenset().union(*(mention.means for mention in themes(said))),
                 names_channel or not _without_background(text)[slice(*found.span())].strip())


def for_model(text: str) -> str:
    return text.replace(TITLE, "《…》")


_HAD_ENOUGH = re.compile(r"[^,。;.!?\n]*?(?:看(?:过|了)?(?:太|很|好|这么|那么)多|看多了|太多)[^,。;.!?\n]*?(?:了|(?=来|换|想|给|[,。;.!?\n]|$))"
    r"|[^,。;.!?\n]*?看[^,。;.!?\n]{0,6}?(?:累|腻|烦|够|吐|厌)了?"
    r"|[^,。;.!?\n]*?" + en(r"too (?:many|much)|so (?:many|much)|(?:watched|seen) (?:a lot|lots|plenty|all)") + r"[^,。;.!?\n]*")
COMPLAINT = re.compile(r"为什么|为啥|怎么(?:都|全|又|老|总|还|只|没)|" + en(r"why"))


def _without_background(text: str) -> str:
    """ "为什么都是动漫？换成电影" and "看过太多动漫了，换成电影" ask for one channel, not for two."""
    text = SEGMENT.sub(lambda s: " " * len(s[0]) if COMPLAINT.search(s[0]) else s[0], text)
    return _HAD_ENOUGH.sub(lambda s: " " * len(s[0]), text)


def channels(text: str) -> dict[str, str]:
    """Each channel that the message names, and whether it is asked for. The last mention counts."""
    found, text = {}, _without_background(text)
    for match in _CHANNEL.finditer(text):
        found[match.lastgroup] = AGAINST if _LEFT_BEHIND.match(text, match.end()) else side(text, *match.span())
    return found


def is_animated_film(text: str) -> bool:
    return bool(_BOTH_AT_ONCE.search(text))


def may_mean_films(text: str) -> bool:
    """ "鬼片" and "片子" are films to most people, but not to everybody."""
    return bool(re.search(r"片(?!长|段|头|尾|单|刻)", text))


# "除了恐怖片还想看喜剧": with horror films, or without?
_BESIDES = re.compile(r"除(?!非)[了去开]?[^。;!?\n]*[还也]|" + en("besides|apart from|aside from|on the other hand") + "|" + en("except") + ".*" + en("also|too|as well"))


def is_ambiguous(text: str) -> bool:
    return bool(_BESIDES.search(text))


# --- Keeping, adding, any ----------------------------------------------------------------------------------------

_KEPT = re.compile(rf"{KEEP_THEME.pattern}|(?:同样|一样|相同|差不多|[这那][种个])的?(?:感觉|调调|味道|味儿?|口味|氛围|路子|调性|风格|类型|题材|主题)|(?:别的"
    r"|其[他它余]的?)(?:条件|要求)?(?:都|就|也)?(?:不变|不动|照旧|一样|别动)|(?:感觉|调调|口味|氛围)(?:不变|一样|照旧|差不多)|照旧|保持(?:不变|原样)|"
    + en(r"same (?:\w+ )?(?:vibes?|mood|genres?|themes?|styles?|kinds?|types?|feel(?:ing)?|thing|sort)|similar"
    r"|more (?:of|like) (?:this|these|that|those)|like (?:this|these|those)"
    r"|keep (?:the|this|that|my) (?:genres?|themes?|vibe|mood|style)"))
_ADDED = re.compile(r"再加|加上|加点|加些|加个|加入|混[点些一]|掺|还要|也要|同时|外加|带点|带些|" + en(r"also|add|adding|(?<=, )plus|as well|on top of"
    r"|with (?:a bit|some|a touch|a little) of|mix(?:ed)? in") + r"|(?<![a-z])too(?=\s*(?:$|[,.!?]))")
_ANY_THEME = re.compile(r"(?:不限|取消|去掉|不管|不挑|什么|任何|随便|随便什么|啥)(?:主题|题材|类型|风格)(?:都行|都可以|都成|限制)?|(?:主题|题材|类型|风格)(?:不限|随意|随便|都行|都可以|无所谓|不挑)|"
    + en(r"(?:any|whatever|no particular|no specific|all) (?:genres?|themes?|kind|type|style)|(?:genres?"
    r"|themes?) do(?:es)? not matter"
    r"|(?:drop|remove|clear|forget) (?:the|all|my) (?:genres?|themes?)"))
_BROWSE = re.compile(r"随便|推荐|看[点些]什么|还有|换一[批些]|别的|" + en(r"something(?: else)?|anything|recommend(?:ations?)?|suggest(?:ions?)?"
    r"|surprise me|more"))


def keeps_theme(text: str) -> bool:
    return bool(_KEPT.search(text))


def adds_theme(text: str) -> bool:
    return bool(_ADDED.search(text))


def any_theme(text: str) -> bool:
    return bool(_ANY_THEME.search(text))


def browses(text: str) -> bool:
    return bool(_BROWSE.search(text))


# --- What is left when all of this is taken away ------------------------------------------------------------------

_ENGLISH_FILLER = re.compile(en(
    r"show|give|find|finish|get|got|switch|change|make|turn|set|go|recommend|suggest|want|wanna|would|watch|watching|look|looking"
        r"|see|need|search|play|pick|try|put|keep|have|has|let's|lets|let|do|feel like|in the mood|how about|what about"
        r"|me|my|i|i'd|i'll|i'm|im|you|your|we|us|it|its|it's|that's|that|which|there|here|this|these|those|them|one|ones|something"
        r"|anything|stuff|some|any|a|an|the|to|into|for|of|on|in|about|with|and|or|but|then|so|instead|from|back"
        r"|can|could|will|may|might|be|is|are|was|if possible|if you (?:can|have)|please|pls|plz|thanks|thank you|thx|hey|hi|hello|ok"
        r"|okay|yes|yeah|well|maybe|just|only|now|tonight|today|tomorrow|this (?:evening|weekend)|again|next"
        r"|good|great|nice|best|cool|awesome|decent|really|very|actually|love|like|limit|limits|length|long|runtime|genres?|themes?"
        r"|channels?|section|list|minutes?|hours?|episodes?|each|max|time"))
_PRAISE = re.compile(r"(?:十分|非常|超级?|特别|很|挺|最|比较|够|越看越)*(?:精彩|好看|过瘾|上头|带劲|不错|好玩|给力|棒|赞)")
_PICKING = re.compile("[挑选整搞推](?:一|几|个|部|点|些)[部个批些点]?|[一几][批波些]")
_COMPANY = re.compile(r"孩子[他她]?[爸妈]|(?:(?:我|他|她|咱)们?)?(?:跟|和|陪|给|带)?(?:我)?(?:爸妈?|妈妈?|爸爸|父母|家人|朋友们?|女朋友|男朋友|对象|老婆|老公|室友|同事|同学"
    r"|闺蜜)(?:一起|一块儿?)?"
    r"|" + en("(?:(?:with|for) )?(?:my|our|the|some) (?:friends?|family|mom|mum|mother|dad|father|parents|wife"
    "|husband|girlfriend|boyfriend|partner|sister|brother|roommates?|date|crew)(?: and (?:i|me))?"))
_WHOLE_REFUSAL = re.compile(rf"{_AGAINST}{_BETWEEN}(?={_CHINESE_THEME.pattern}|{'|'.join(w.pattern for w in ENGLISH_THEME)}|"
    + "|".join(CHANNELS.values()) + rf")|对?(?:{_CHINESE_THEME.pattern})(?:{_JUST_AFTER.pattern})")


_TOO_LONG = re.compile("太[长短久]了")  # Said about what is on screen. The limit that follows says what is wanted instead.


def unexplained(text: str) -> str:
    """The words that nothing in this module accounts for. Somebody has to interpret those."""
    text = genres.mark(without_lengths(_without_background(text)))
    for known in (_KEPT, _ANY_THEME, _WHOLE_REFUSAL, _LEFT_BEHIND, _CHANNEL, *ENGLISH_THEME, _ADDED):
        text = known.sub(" ", text)
    for known in (_CHINESE_THEME, CHAT, _TOO_LONG, _PRAISE, _PICKING, _COMPANY, ITEM, _ENGLISH_ITEM, _ENGLISH_FILLER, SEARCH_FILLER):
        text = known.sub(" ", text)
    return " ".join(re.findall(r"[\w《》…]+", text))
