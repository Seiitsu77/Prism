"""Whether a text that a model wrote may be shown.

`kept` returns the sentences from the beginning up to the first one that does not hold, or None if there are none.
Models tend to begin with what they were given, and to make something up once they turn to advice. A sentence is only
ever kept with everything before it, so none loses its context.

`holds` compares a text about works with what is on record: titles, numbers, people, events, genres, and claims about
somebody's taste, about the ranking or about something having been done. A sentence that tells what happens may also
hardly say anything that the record does not. All of this goes by words and forms. It finds what a model typically makes up,
and cannot prove that a sentence is true: "A deceives B" and "B deceives A" are made of the same words.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from app.agent.voice import ENGLISH_LABELS
from app.library import Work

LONGEST = {"zh": 260, "en": 640}
LONGEST_CHAT = {"zh": 90, "en": 260}
_CHINESE = re.compile("[\u3400-\u9fff]")
_QUOTED = re.compile(r"《([^《》]*)》|“([^“”]*)”|\"([^\"]*)\"|「([^「」]*)」|『([^『』]*)』")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
# Numbers in words, unless they only count the works at hand or stand for "a".
_NUMBER_WORDS = re.compile(
    r"[多少长短]一[集部季分]|[二三四五六七八九十百千万亿两半]+(?:个多?)?(?:小时|分钟|集|年|分(?!享|钟|别|明)|亿|万|季|岁|块)|百分之|(?<![a-z])(?:half|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|thirty|ninety|hundred|thousand|million)"
    r"(?: |-)(?:and a half )?(?:hours?|minutes?|episodes?|years?|seasons?|stars?|percent)", re.IGNORECASE)
_MARKUP = re.compile(r"https?:|www\.|\.com|[<>{}\[\]`|\\]|^\s*[-*#]|\*\*|\n\s*\n|\n\s*(?:[-*#]|\d+\.)", re.IGNORECASE)


def _words(chinese: str, english: str) -> re.Pattern[str]:
    return re.compile(rf"{chinese}|(?<![a-z])(?:{english})(?![a-z])", re.IGNORECASE)


# What nobody here knows about any work.
_UNKNOWABLE = _words(
    r"评分|豆瓣|票房|获奖|得奖|奖项|奥斯卡|影帝|影后|金[像鸡马]|口碑|好评|热门|大热|人气|经典|名作|佳作|神作|杰作|必看|烂片|叫好|销量|排名|全球|最新|知名|著名|导演|主演|演员|饰演|编剧|监督|声优|配乐|原声|画面(?:精|很|绝)|特效|演技|改编|原著",
    r"rated|ratings?|scores?|box office|awards?|award-winning|oscars?|imdb|acclaimed|popular|famous|beloved|classic|masterpiece|must-see|hit|blockbuster|best|greatest|director|directed|starring|stars|actors?|actress"
    r"|cast|soundtrack|visuals?|effects|adapted|adaptation|based on")
# Why something is on the list is told by the arithmetic alone, and what somebody likes by themselves alone.
_ABOUT_YOU = _words(
    r"(?<!如果)(?<!要是)(?<!假如)(?<!若)你(?:之前|以前|一直|一向|平时|总是|喜欢(?:过|的)|最爱|说过|看过|收藏|的(?:口味|偏好|喜好|品味|兴趣|历史|记录))|(?:根据|按照?|基于|符合|贴合|针对)你|为你(?:精|推|挑|定|选)|猜你|懂你|[喜爱]欢?[^，。,.!！]{0,16}的你|排(?:在|名|序)|算法|推荐(?:给你)?(?:的)?(?:理由|原因|依据)|因为你|系统",
    r"based on your|your (?:taste|history|preferences?|likes|interests?|favou?rites?)|you(?:'ve| have) (?:liked|watched|seen|enjoyed|saved)|you (?:liked|always|usually|loved|enjoyed)|because you|picked for you|for you because|algorithm|ranked|ranking|recommended because|our system")
_DONE = _words(
    r"(?:已经?|帮你|给你|为你|我(?:会|来|去|先))(?:帮你|给你|为你)?(?:收藏|记录|记下|标记|撤销|取消|更新|添加|加入|删除|换成|换好|调整|推送|下载|购买|预订)(?!着)",
    r"i(?:'ve| have|'ll| will) (?:saved?|marked?|added?|recorded?|updated?|removed?|changed?|switched?|undone|undo|noted?|booked?)")
# Words for people and events that make up a plot. Each of them has to be in the synopsis.
_PLOT = tuple(
    "父亲 母亲 爸爸 妈妈 妻子 丈夫 儿子 女儿 哥哥 弟弟 姐姐 妹妹 兄弟 姐妹 爷爷 奶奶 祖父 祖母 孩子 少年 少女 男孩 女孩 老人 恋人 情侣 前任 警察 侦探 刑警 杀手 凶手 罪犯 黑帮 医生 老师 学生 士兵 船长 船员 队长 科学家 机器人 外星人 怪物 鬼魂 幽灵 "
    "国王 公主 皇帝 死亡 死去 去世 牺牲 谋杀 杀人 杀害 尸体 命案 失踪 绑架 复仇 背叛 阴谋 真相 秘密 失忆 重生 穿越 时间循环 平行宇宙 末日 战斗 革命 婚礼 离婚 分手 葬礼 结局 反转 最终 原来 其实是 遗产 宝藏 银行 监狱 学校 医院 城堡 王国 地球 太空站 黑洞 "
    "father mother dad mom wife husband son daughter brother sister grandfather grandmother child children boy girl teenager lover lovers cop police detective killer murderer criminal gang doctor teacher student soldier captain crew scientist robot alien monster ghost king queen princess "
    "death dies died dead murder murdered corpse missing kidnapped revenge betrayal conspiracy secret secrets amnesia apocalypse battle wedding divorce funeral ending twist treasure heist bank prison school hospital castle kingdom earth wormhole".split())
# Something that was talked about before, which the model has not seen.
_BEFORE = _words(r"之前的?|上一部|上次|刚才|前面(?:那|的)", r"(?:the )?(?:previous|earlier|last) (?:one|film|movie|show)|as before")
# How a work feels, paces itself or looks. Nobody has recorded that, unless a genre or the synopsis says so.
_TONE = _words(
    r"细腻|感人|催泪|泪目|震撼|震慑|热血沸腾|燃|压抑|沉重|阴郁|紧凑|慢热|节奏|硬核|硬派|硬科幻|烧脑|唯美|诗意|浪漫|甜蜜|幽默|搞笑|诙谐|荒诞|黑色幽默|惊险|刺激|扣人心弦|引人入胜|温情|温馨|温暖|治愈|暖心|吓人|毛骨悚然|惊悚|宏大|史诗|深刻|深度|哲[思学]|人性|文艺|小众|高能|神展开|精彩|出色|优秀|惊艳|舒缓|缓慢|偏慢|偏快|快节奏|拖沓|明快|神秘感|悬念|孤独感?|激烈|场面|成本|制作|触动|共鸣|内心|外部冲突|封闭|暧昧|趣事|反差|氛围|气氛|张力|细细品味|结局|紧张感?|严肃|沉重|现实感|挑战感|探讨|反思|隐喻|象征",
    r"touching|moving|tear-?jerker|breathtaking|gripping|thrilling|suspenseful|fast-paced|slow-burn|slow-paced|pacing|gritty|epic|poetic|romantic|funny|hilarious|witty|dark humou?r|quirky|heartwarming|heartfelt|cozy|cosy|uplifting"
    r"|bittersweet|mysterious|atmospheric|moody|eerie|haunting|tense|intense|suspense|charming|sweet|unique|intriguing|compelling|reflective|quiet|wonder|resonate|character arcs?|explores?|themes? of|budget|teamwork|resilience|heart|laughs|rivalry|discovery|gentle|light-?hearted|dramatic|friendship|loss|grief|hope|scary|creepy|terrifying|profound|thought-provoking|philosophical|stunning|gorgeous|brilliant|excellent|amazing|wonderful|great|superb")
# Words that a genre does say.
_SAID_BY = {
    "喜剧": "幽默 搞笑 诙谐 laughs light-hearted lighthearted funny hilarious witty", "恋爱": "浪漫 甜蜜 romantic", "治愈": "温情 温馨 温暖 治愈 暖心 heartwarming heartfelt cozy cosy uplifting", "恐怖": "吓人 毛骨悚然 scary creepy terrifying",
    "惊悚": "惊悚 惊险 刺激 thrilling suspenseful suspense tense", "动作": "惊险 刺激 硬派 thrilling", "冒险": "惊险 刺激 thrilling", "热血": "热血沸腾 燃", "心理博弈": "烧脑 thought-provoking", "悬疑": "烧脑 悬念 神秘感 suspenseful suspense mysterious intriguing", "推理": "烧脑 mysterious",
}
_CLAIMS_PLOT = _words(r"讲述|讲的是|故事(?:讲|围绕|发生|从|里)|主角|主人公|男主|女主|剧情(?:围绕|讲|跟)|围绕着", r"follows|tells the story|the story (?:of|follows)|protagonist|hero|heroine|plot (?:follows|centers)|it's about|centers on")
_NAMES_IN_ENGLISH = re.compile(r"(?<![.!?] )(?<!^)(?<![“\"《])\b[A-Z][a-z]{2,}\b")
_FINE_NAMES = {"Prism", "English", "Chinese", "Friday", "Saturday", "Sunday", "Monday"}


# Small talk is not the place for news about the world, and nobody here could check them.
_WORLD = _words(r"预报|下雨|下雪|气温|降温|升温|晴|多云|台风|\d度|新闻|据说|听说|报道|研究表明|科学家|股市|股票|汇率|比分|总统|疫情",
                r"forecast|rain(?:y|ing)?|snow(?:y|ing)?|sunny|cloudy|temperature|degrees|news|according to|reportedly|studies|scientists|stocks?|president")

# What is kept of a conversation is no matter of taste. asking.py knows the question, and voice.py has the only answer.
_PRIVACY = _words(r"隐私|(?:我|不会|会|能)[^。！？]{0,8}(?:记住|记得|记录|保存|存储|存下|收集|泄露|上传)",
                  r"privacy|(?:i|we)(?:'ll| will| won't| don't| do not| do| can| can't| never| always| only)*(?: actually| really)? (?:remember|store|save|keep|record|collect|share|forget)")


def kept(text: str, works: Sequence[Work], lang: str, *, all_of_them: bool = False) -> str | None:
    """As much of the text as holds. `all_of_them` is for comparisons, which are none if a work is missing."""
    text, best = tidy(text, works, lang), None
    if len(text) > 4 * LONGEST[lang]:
        return None
    parts = [part for part in _SENTENCE.findall(text) if part.strip()]
    for count in range(1, len(parts) + 1):
        start = "".join(parts[:count]).strip()
        if holds(start, works, lang):
            best = start
        else:
            break
    if best and best[-1] in "；;":
        best = best[:-1] + ("。" if lang == "zh" else ".")
    return best if best and (not all_of_them or all(_plain(w.title) in _plain(best) for w in works)) else None


_SENTENCE = re.compile(r"[^。！？!?；\n]+?(?:[。！？；\n]+|[!?]+(?=\s|$)|\.(?=\s|$)|$)[”」』\"]?\s*(?:[^\w\s《“\"「『(（]+\s*(?:[。！？.!?]\s*)?)?")


def tidy(text: str, works: Sequence[Work], lang: str) -> str:
    """Titles in the marks of the language, and without the asterisks that models like to put around them."""
    text = " ".join(text.split())
    for work in works:
        name = re.escape(work.title)
        text = re.sub(rf"(?:\*{{1,2}}|《|“|\"){name}(?:\*{{1,2}}|》|”|\")", lambda _, w=work: f"《{w.title}》" if lang == "zh" else f"“{w.title}”", text)
    text = re.sub(r"([,.])([”\"])", r"\2\1", text) if lang == "en" else text
    for work in works if lang == "en" else ():
        text = re.sub(rf"[“\"]{re.escape(work.title)}[”\"]", lambda _, w=work: f"“{w.title}”", text)
    return re.sub(r"(?<=”)(?=[A-Za-z])", " ", text) if lang == "en" else text


def holds(text: str, works: Sequence[Work], lang: str) -> bool:
    return trouble(text, works, lang) is None


def trouble(text: str, works: Sequence[Work], lang: str) -> str | None:
    """What an answer about these works says that is not on record, by its kind, or None."""
    if not _is_text(text, lang, LONGEST[lang]):
        return "form"
    record = _plain(" ".join(f"{w.title} {w.synopsis or ''} {' '.join(w.labels)} {' '.join(ENGLISH_LABELS.get(n, '') for n in w.labels)}" for w in works))
    titles = {_plain(w.title) for w in works}
    named = [_plain(next(filter(None, groups), "")) for groups in _QUOTED.findall(text)]
    if any(name not in titles and name not in record for name in named) or "《" in text and not {*named} & titles:
        return "title"
    outside = _plain(_QUOTED.sub(" ", text))
    if any(number not in _numbers(works) for number in _NUMBER.findall(outside)) or _new(_NUMBER_WORDS, outside, record):
        return "number"
    if len(works) > 1 and _mixed_up(text, works):
        return "mixed_up"
    fair = record + " " + " ".join(_SAID_BY.get(name, "") for w in works for name in w.labels)
    for kind, pattern, known in (("unknowable", _UNKNOWABLE, record), ("about_you", _ABOUT_YOU, record), ("done", _DONE, record), ("before", _BEFORE, record), ("tone", _TONE, fair)):
        if _new(pattern, outside, known):
            return kind
    if any(_has(outside, word) and not _has(record, word) for word in _PLOT) or not any(w.synopsis for w in works) and _CLAIMS_PLOT.search(outside):
        return "plot"
    if _foreign_labels(outside, works):
        return "genre"
    if any(_adds(clause, record, lang) for clause in _CLAUSE.split(outside)):
        return "adds"
    if lang == "en" and any(name not in _FINE_NAMES and name.casefold() not in record for name in _NAMES_IN_ENGLISH.findall(_QUOTED.sub(" ", text))):
        return "name"
    return None


_CLAUSE = re.compile(r"[，。！？；,;!?、：:\n]+|\.(?=\s|$)|——|—|(?<=[\u4e00-\u9fff])(?:而|但)(?=是|《)")
# Advice says whom or what something suits. Its words are free, apart from those that all of the above rules out.
_ADVICE = re.compile(r"适合|合适|刚好|够|留足|稍微|愿意|沉浸|放松|放空|笑一笑|想看?|如果|要是|的话|不妨|可以|选|挑|留出|时间|晚上|夜晚|周末|午后|下午|心情|胃口|口味|(?<![a-z])(?:if|suits?|for (?:a|an|when|those|anyone|people)|good for|pick|choose|go for|try|might|may|mood|evening|afternoon|weekend|night)(?![a-z])", re.IGNORECASE)
# What says nothing by itself.
_GLUE = re.compile(
    r"讲述|讲的|讲|说的|故事|围绕|展开|关于|描绘|发生|其中|那里|这里|里面|只有|只在|只|一共|总共|片长|时长|属于|则是|则|就是|是|都是|也是|一部|一个|一位|一名|一支|一座|一封|一种|一群|一只|这部|那部|两部|两者|它们?|他们?|她们?|自己|某个|某|却|又|还|也|都|就|并且?|而且|而|但是?|不过|同样|共同点|一样|同一"
    r"|在|于|从|到|把|被|让|给|替|向|对|为|和|与|跟|及|以及|的|地|得|了|着|过|个|部|年|集|分钟|小时|类型?|标签|题材|电影|影片|片子?|动画|动漫|番剧?|作品|时候?|后|前|中|里|上|下|来|去|会|能|要|将|正|已经?|竟然?|发现|收到|就得|得就|必须|有|没有?|那些|用|由|老是|总是|总|彼此|互相|对方|人|片|剧|系|番|意外|突然|不得不|不断|开始|一直|负责|位|名|所|之|等|更|较|短|长|比|多|少|差|整整|正好"
    r"|(?<![a-z])(?:the|a|an|is|are|was|were|be|been|it|its|this|that|these|those|which|who|whom|whose|where|when|while|and|or|but|so|as|of|in|on|at|to|from|by|for|with|about|into|over|only|just|one|two|both|has|have|had|having|does|do|will|can|there|here"
    r"|he|she|they|them|his|her|their|him|story|film|movie|anime|series|show|title|runs?|running|minutes?|episodes?|long|short|shorter|longer|tagged|begins?|starts?|keeps?|gets?|finds?|discovers?|receiv\w+|together|same|also|more|than|year|after|before|every|each|whereas|named|called|own|set|must|has to|have to|end up)(?![a-z])", re.IGNORECASE)


# Words of advice that say nothing about the work.
_OCCASION = re.compile(
    r"适合|合适|刚好|正好|放松|放空|笑一笑|想看?|看|喜欢|如果|要是|的话|不妨|可以|选|挑|留出|时间|晚上|夜晚|深夜|周末|午后|下午|雨天|一段|整块|安静|静静|慢慢|轻松|心情|沉浸|进去|慢慢|追|够|稍微|预留|留足|留|陪|整段|时光|时段|若|偏爱|爱|愿意|花|熬夜|休息|饭后|睡前|不长|不会|太|口味|换换|换|一路|一点|有点|带点|点|很|比较|大概|准没错|人|观众|前者|后者|元素"
    r"|(?<![a-z])(?:if|you(?:'re|'d)?|your|like|want|need|suits?|suited|for|those|anyone|looking|something|good|fine|nice|easy|light|quiet|pick|choose|choice|take|go|try|might|may|mood|evening|afternoon|weekend|night|watch|spare|free|time|when|make|makes|making|bit|little|either|former|latter|option|fits?|unlike|it's|enjoy|relax|late|about|much|too|won't|up|up for|casual|vibes?|touch|mix|both|craving|spare|lighter|check|play|background|sink|settle|drag)(?![a-z])",
    re.IGNORECASE)


def _adds(clause: str, record: str, lang: str) -> bool:
    """Whether a clause says something that the record does not. Advice may use a few words of its own, and anything else
    hardly any: what happens in a work is for its record to tell."""
    advice = _ADVICE.search(clause) is not None
    if lang == "en":
        stems = {word[:5] for word in re.findall("[a-z']+", record)}
        return sum(word[:5] not in stems for word in re.findall("[a-z']{3,}", _OCCASION.sub(" ", _GLUE.sub(" ", clause)))) > (2 if advice else 1)
    covered = "".join(" " if any(clause[k:k + 2] in record and len(clause[k:k + 2].strip()) == 2 for k in (i - 1, i) if k >= 0) else c for i, c in enumerate(clause))
    return len(re.findall("[\u4e00-\u9fff]", _GLUE.sub(" ", _OCCASION.sub(" ", covered)))) > (6 if advice else 2)


def is_small_talk(text: str, lang: str) -> bool:
    """Whether an answer to small talk names nothing, promises nothing and claims nothing."""
    if not _is_text(text, lang, LONGEST_CHAT[lang]) or _WORLD.search(text) or _QUOTED.search(text) or _NUMBER.search(text) or _NUMBER_WORDS.search(text):
        return False
    plain = _plain(text)
    return not any(pattern.search(plain) for pattern in (_UNKNOWABLE, _ABOUT_YOU, _DONE, _PRIVACY)) and (
        lang == "zh" or all(name in _FINE_NAMES for name in _NAMES_IN_ENGLISH.findall(text)))


def _is_text(text: str, lang: str, longest: int) -> bool:
    if not 2 <= len(text) <= longest or _MARKUP.search(text) or not all(c.isprintable() or c in "\n\u200d" for c in text):
        return False
    letters = _QUOTED.sub(" ", text)
    chinese, latin = len(_CHINESE.findall(letters)), len(re.findall("[A-Za-z]", letters))
    return chinese > latin if lang == "zh" else chinese == 0 and latin > 0


def _new(pattern: re.Pattern[str], text: str, record: str) -> bool:
    return any(match[0] not in record for match in pattern.finditer(text))


def _has(text: str, word: str) -> bool:
    return word in text if not word.isascii() else re.search(rf"(?<![a-z]){word}(?![a-z])", text) is not None


def _numbers(works: Sequence[Work]) -> set[str]:
    """Whatever number is on record, and the differences between works, which are only sums."""
    known = {n for w in works for n in (w.year, w.length) if n is not None}
    values = [[w.length for w in works if w.length], [w.year for w in works if w.year]]
    known |= {abs(a - b) for group in values for a in group for b in group if a != b}
    known.add(len(works))
    return {str(n) for n in known} | {n for w in works for n in _NUMBER.findall(f"{w.title} {w.synopsis or ''}")}


_SHORTER, _LONGER = _words(r"短|少", r"shorter|fewer|less"), _words(r"(?<![不])长(?!夜|假)|多(?=了?一?点?\s*\d)|更多", r"longer|more")
_NEWER, _OLDER = _words(r"更新|新一?[点些]|晚了?\s*\d", r"newer|later"), _words(r"更[老早]|[老早]一?[点些]|早了?\s*\d", r"older|earlier")
# The other one of the two: "比《甲》短", "跟《甲》不是一路", "unlike “A”".
_THAN = re.compile(r"(?:比(?:起|那部|这部)?|[跟和与](?=[^。；]{1,60}[》”](?:比|不|相比|一样|都)))\s*[《“]([^》”]+)[》”]|(?<![a-z])(?:than|unlike|from|like)\s+“([^”]+)”", re.IGNORECASE)


def _mixed_up(text: str, works: Sequence[Work]) -> bool:
    """Whether a number stands next to the wrong work, or the longer one is called the shorter one."""
    by_title, about = {w.title: w for w in works}, works[0]
    for clause in re.split(r"[，。！？；,;!?\n]+|\.(?=\s|$)|(?<![a-z])(?:while|whereas|and|but)(?![a-z])|而(?=《)", text):
        than = next((next(filter(None, groups)) for groups in _THAN.findall(clause)), None)
        named = [title for title in by_title if title in clause and title != than]
        if len(named) == 1:
            about = by_title[named[0]]
        elif than and about.title == than:
            about = next(w for w in works if w.title != than)
        outside = _QUOTED.sub(" ", clause)
        others = [by_title[than]] if than in by_title else [w for w in works if w is not about]
        apart = {abs(a - b) for w in others for a, b in ((about.length, w.length), (about.year, w.year)) if a and b}
        if len(named) < 2 and any(int(n) not in {about.length, about.year, len(works), *apart} for n in _NUMBER.findall(outside) if n.isdigit()):
            return True
        for words, field, sign in ((_SHORTER, "length", -1), (_LONGER, "length", 1), (_NEWER, "year", 1), (_OLDER, "year", -1)):
            if words.search(outside) and (than or re.search(r"更|了\s*\d|一?[点些]|\d.{0,12}(?:er|less|more)|er(?![a-z])", outside)):
                mine, theirs = getattr(about, field), [getattr(w, field) for w in others]
                if mine is None or None in theirs or not all((mine - other) * sign > 0 for other in theirs):
                    return True
    return False


_SUBJECT = re.compile(r"([\u4e00-\u9fff]{2,6}?)(?:题材|类型的?(?:片|作品))")


def _foreign_labels(text: str, works: Sequence[Work]) -> bool:
    """A genre that none of the works has, in the form in which one says what something is: "一部恐怖片"."""
    own = {name for w in works for name in w.labels}
    if any(not any(name in words for name in own) for words in _SUBJECT.findall(text)):
        return True  # "太空生存题材" is a genre that nobody has given it.
    for name, english in ENGLISH_LABELS.items():
        if name in own:
            continue
        if re.search(rf"{name}(?:片|番|电影|动漫|题材|类型|元素|故事|标签|向(?!来|往))", text) and not any(name in w.title for w in works):
            return True
        if re.search(rf"(?<![a-z]){re.escape(english)} (?:drama |feature )?(?:film|movie|anime|story|element)", text):
            return True
    return False


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())
