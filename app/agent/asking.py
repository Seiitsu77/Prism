"""Questions that can be told for certain, in Chinese and English, without a model.

The rules know searches, feedback and undo, and took everything else for talk about an instruction. So "这个系列的最新电影
是哪个" was told that no condition had changed. This finds the questions among it: about a work on the list, about one
that goes by a name, about the list itself, and small talk.

A question is only recognised if every word of it is accounted for, apart from the name that it is about. Whatever is
left over ("第二部看过了吗", "悬疑和推理有什么区别") is for the parsers to judge, as before. Nothing in here can change
anything, so the worst mistake is an answer to the wrong question.
"""
from __future__ import annotations

import re
import unicodedata

from app.agent import evidence, genres
from app.agent.intents import (
    Asked,
    CompareIntent,
    DetailsIntent,
    ExplainIntent,
    IntentContext,
    IntentParser,
    KnowledgeIntent,
    LookupIntent,
    TalkIntent,
    WorkRef,
)
from app.agent.lexicon import ACTIONS, NUM, SWITCH, THEMES, UNDO, number

LONGEST = 120
_M = "\ue0f0"  # Where a work was named. Nobody types this.
_FOLD = re.compile(r"\s+")


class WithQuestions:
    """Any parser, with the certain questions answered before it. Those are read alike in every mode."""

    def __init__(self, parser: IntentParser) -> None:
        self.parser = parser

    def parse(self, message: str, context: IntentContext):
        return read(message, context) or self.parser.parse(message, context)


_ENGLISH_FRAME = re.compile(r"(?<![a-z])(?:what|which|who|how|when|where|why|is|are|was|does|did|do|can|could|the|and|or|of|about|for|to|me|my|compare|tell|show|find|between|have|i|you|it|one)(?![a-z])",
                            re.IGNORECASE)
_CHINESE_FRAME = re.compile("的|了|吗|呢|吧|什么|怎么|哪|谁|几|多少|讲讲|说说|介绍|想看|帮我|给我|来点|推荐|比较|区别")


def language(message: str, titles: tuple[str, ...] = ()) -> str:
    """The language that somebody speaks, whatever language the titles in it are in. "compare 雾港来信 and 第九码头" is English."""
    message = re.sub(r"《[^》]*》", " ", message)
    for title in titles:
        message = message.replace(title, " ")
    if re.search("[\u3400-\u9fff]", message):
        return "en" if len(_ENGLISH_FRAME.findall(message)) > 1 and not _CHINESE_FRAME.search(message) else "zh"
    return "en" if re.search("[A-Za-z]", message) else "zh"


# --- Small talk --------------------------------------------------------------------------------------------------

_SOFT = r"[啊呀哦呢嘛吧啦哈呐哇噢喔]*"
_TALK = {
    "greeting": rf"(?:(?:你好|您好|哈喽|哈啰|嗨|嘿|在吗|在不在|早上好|早安|下午好|中午好|晚上好|早|hi|hello|hey|yo)(?:there|prism)?{_SOFT})+"
                r"|good(?:morning|evening|afternoon)",
    "thanks": rf"(?:(?:好的?|ok|okay)?(?:多谢|谢谢|感谢|谢啦|谢了|辛苦|thx|thanks|thankyou|cheers)(?:你|您|了|啦|somuch|alot|verymuch)*{_SOFT})+",
    "identity": r"你(?:到底)?是(?:谁|什么|机器人|人|真人|ai)(?:吗|呀|啊)?|你叫(?:什么|啥)(?:名字)?|whoareyou|what(?:are|re)you|whatsyourname"
                r"|areyou(?:abot|arobot|human|real|anai|aperson)",
    "abilities": r"你(?:都)?(?:能|会|可以)(?:帮我)?(?:做|干)?(?:些)?(?:什么|啥|哪些(?:事)?)|(?:有|你有)(?:什么|哪些)功能|你怎么用|怎么用你|whatcanyoudo"
                 r"|howcanyouhelp(?:me)?|help",
    # What is kept is a matter of fact. It has one answer, and no model may word it.
    "privacy": r"(?:你|prism)?(?:到底|真的)?(?:会|能|是不是|有没有|会不会|能不能|不会)*(?:一直|偷偷|把)*(?:记住|记得|记录|保存|存储|存下?|收集|泄露|上传|分享)(?:下来?|了|着)?(?:我(?:们)?)?(?:刚才|刚刚|跟你|和你|之前)*(?:说|讲|聊|打)?(?:过|了)?(?:的)?"
               r"(?:话|内容|聊天(?:记录)?|对话|隐私|数据|信息|东西|个人信息|消息)(?:都|吗|么|呀|啊|呢|没有?)*"
               r"|(?:我(?:说|讲|聊|打)?(?:过)?的|我们的|这些|我)?(?:话|内容|聊天(?:记录)?|对话|隐私|数据|个人信息|消息)(?:会不会|会|是不是|都)*(?:被)?(?:你)?(?:记住|记录|保存|存|收集|泄露|上传|分享|看到)(?:下来?|了|给别人)?(?:吗|么|呀|啊|呢)*"
               r"|(?:do|will|can|are)you(?:remember|store|stor?ing|save|saving|keep|keeping|record|recording|collect|collecting|share|log)(?:what(?:i|ive)(?:say|said|type|typed|tellyou|toldyou)|(?:my|our|this|these|the)?(?:messages?|chats?|conversations?|data|words|informations?))"
               r"|(?:is|are)(?:my|our|this|these)?(?:messages?|chats?|conversations?|data)(?:being)?(?:stored|saved|recorded|kept|private|shared)|whatdoyou(?:remember|store|save|keep|know)aboutme|你(?:都)?(?:知道|记得|记住|保存)(?:了)?我(?:的)?(?:什么|哪些)(?:信息|东西|数据)?",
    "praise": rf"(?:你|这)?(?:真|太|好|很|超|挺)?(?:棒|厉害|聪明|贴心|可爱|不错|给力|赞|会推荐)(?:了|的)?{_SOFT}|(?:哈){{2,}}|good(?:job|one)|welldone"
              r"|nice|great|awesome|cool|lol|haha+",
    "ack": rf"(?:(?:嗯|哦|噢|喔|好的?|好嘞|行|知道了|明白了?|了解|收到|ok|okay|gotit|isee|alright){_SOFT})+",
    "bye": rf"(?:再见|拜拜|拜|晚安|回见|下次见|先走了|goodbye|byebye|bye|goodnight|seeyou(?:later)?){_SOFT}",
}
_TALK_WORDS = {about: re.compile(words) for about, words in _TALK.items()}
_SIGNS = re.compile(r"[^\w]+")


def small_talk(message: str) -> str | None:
    plain = _SIGNS.sub("", unicodedata.normalize("NFKC", message).casefold())
    return next((about for about, words in _TALK_WORDS.items() if words.fullmatch(plain)), None)


# --- The works on the list ---------------------------------------------------------------------------------------

_ENGLISH_NUMBERS = {word: place for place, words in enumerate((
    "first 1st one", "second 2nd two", "third 3rd three", "fourth 4th four", "fifth 5th five", "sixth 6th six", "seventh 7th seven",
    "eighth 8th eight", "ninth 9th nine", "tenth 10th ten"), 1) for word in words.split()}
_ENGLISH_ORDINALS = "|".join(word for word in _ENGLISH_NUMBERS if not word.isalpha() or word.endswith(("st", "nd", "rd", "th")))
_WORK_NOUN = r"(?:电影|动漫|动画片?|番剧?|影片|片子|片|作品)"
_NOUN = rf"(?:{_WORK_NOUN}|剧场版|系列)"
_ONE = r"(?: (?:one|movie|film|anime|show|pick|title))?"
_POINT = re.compile("|".join((
    r"《(?P<quoted>[^》]{1,100})》",
    rf"(?P<backwards>倒数)?第\s*(?P<place>{NUM})\s*[个部条项款](?:{_WORK_NOUN})?",
    rf"(?P<last>最后一?[个部条项款])(?:{_WORK_NOUN})?",
    rf"(?P<it>(?:刚才|刚刚|上面)?(?:说|提到|讲)?的?[这那](?:一)?(?:部|个(?!主题|题材|类型|风格|频道|条件|列表))(?:{_WORK_NOUN})?|[这那]片子?|(?<!其)它(?!们))",
    rf"(?<![a-z])(?:the )?(?P<english>{_ENGLISH_ORDINALS}|last){_ONE}(?![a-z])",
    r"(?<![a-z])(?:number|no\.?|#) ?(?P<counted>\d+|one|two|three|four|five|six|seven|eight|nine|ten)(?![a-z\d])",
    r"(?<![a-z])(?P<english_it>it|this(?: one| movie| film| anime)?|that(?: one| movie| film| anime)?)(?![a-z'])",
)), re.IGNORECASE)
_TWO_PLACES = re.compile(rf"第({NUM})[个部]?(?:和|跟|与|、|还是)第?({NUM})[个部]")
_IN_A_ROW = re.compile(r"第([一二三四五六七八九]{2,4})(?=[个部])")
_FIRST_FEW = re.compile(r"前(两|二|2|三|3)[部个]")
_BOTH = re.compile(rf"它们俩?|(?:这|那|他们?)(?:两|二|2|几|三|3)[部个](?:{_WORK_NOUN})?|(?<![a-z])(?:these two|those two|both|they|them|the two)(?![a-z])", re.IGNORECASE)


def _points(text: str, context: IntentContext) -> tuple[str, list[WorkRef]]:
    """The text with a mark in place of every work that it points at, and those works in the same order."""
    text = _TWO_PLACES.sub(r"第\1部和第\2部", text)
    # "第一二三部" is three of them, and "第十二部" is one.
    text = _IN_A_ROW.sub(lambda m: "部、".join(f"第{n}" for n in m[1]) if m[1] in "一二三四五六七八九" else m[0], text)
    text = _FIRST_FEW.sub(lambda m: "第一部、第二部" + "、第三部" * (m[1] in "三3"), text)
    known = genres.WORDS | {*THEMES}
    for title in sorted({*context.titles, *context.focus}, key=len, reverse=True):
        plain = unicodedata.normalize("NFKC", title)
        # A title that is a word as well ("日常", "Up") only counts inside 《》, as for the rules.
        if len(plain) > (5 if plain.isascii() else 1) and plain not in known:
            # "某某：续篇" is another work than 某某.
            text = re.sub(rf"(?<!《)(?<![a-zA-Z]){re.escape(plain)}(?![a-zA-Z》:：])", lambda _: f"《{title}》", text, flags=re.IGNORECASE)
    refs: list[WorkRef] = []

    def mark(match: re.Match[str]) -> str:
        found = match.groupdict()
        if found["quoted"]:
            refs.append(WorkRef(title=found["quoted"].strip()) if found["quoted"].strip() else WorkRef())
        elif found["place"]:
            value = number(found["place"])
            if value is None or value != int(value) or not 1 <= value <= 100:
                return match[0]
            refs.append(WorkRef(ordinal=-int(value) if found["backwards"] else int(value)))
        elif found["last"]:
            refs.append(WorkRef(ordinal=-1))
        elif found["english"]:
            word = found["english"].lower()
            refs.append(WorkRef(ordinal=-1 if word == "last" else _ENGLISH_NUMBERS[word]))
        elif found["counted"]:
            word = found["counted"].lower()
            refs.append(WorkRef(ordinal=int(word) if word.isdigit() else _ENGLISH_NUMBERS[word]))
        else:
            refs.append(WorkRef())
        return _M
    return _POINT.sub(mark, text), refs


# --- What is asked about a work ----------------------------------------------------------------------------------

# Cues of a question about one work, once the work itself is out of the way. The first that fits counts.
_CUES = {
    "where": r"在?哪(?:里|儿)?(?:能|可以)?(?:看到?|播)|怎么看到|where can i (?:watch|see|stream|find)",
    "people": r"(?:导演|主演|演员|监督|编剧|声优|主角|作者)(?:是|有|都有)?(?:谁|哪些人?|哪[个位]|什么人)?|(?:是)?谁(?:导演?|拍|主?演|执导|写|配音)的?"
              r"|who(?:'s| is| was)? (?:directed|made|wrote|stars?|starred|acts?|plays?|voices|the (?:director|writer|star|lead|cast))(?: in| of)?"
              r"|who(?:'s| is| was) in|directed by who",
    "rating": r"(?:豆瓣|imdb)?(?:评分|口碑|评价|分数)(?:是|有)?(?:多少|几分|怎么样|如何|高吗|好吗|高不高)?|(?:豆瓣|imdb)?(?:有|打了?)?(?:几分|多少分(?!钟))"
              r"|(?:is|was)? ?(?:any good|worth (?:watching|it|seeing)|good)|(?:what(?:'s| is) )?the (?:rating|score)(?: of| for)?|how good (?:is|was)"
              r"|好不好看|好看吗|值不值得看?|值得看?吗",
    "length": r"(?:片长|时长|集数)(?:是|有)?(?:多少|多长)?|(?:有|是|一共|总共)*(?:多长(?:时间)?|多久|多少分钟|几分钟|几个?小时|多少集|几集)"
              r"|how long(?: is| was)?|how many episodes(?: does| are in| are there in)?|(?:what(?:'s| is) )?the (?:runtime|length)(?: of)?",
    "year": r"(?:是)?(?:哪一?年|几几年)(?:上映|出|拍|播|开播)?的?|(?:上映|播出|开播)(?:时间|日期|年份)(?:是)?(?:多少|什么时候|哪年)?|(?:是)?(?:什么|啥)时候(?:上映|出|拍|播出?|开播)的?"
            r"|(?:已经)?(?:上映|播出|开播)了?(?:吗|没有?)|when (?:did|does|will|was|is)|(?:come|came) out|released?|(?:what|which) year(?: did| was| is)?|out yet",
    "plot": r"(?:主要|到底|究竟|大概)?(?:是)?(?:讲|说|演)(?:的|了|述)?(?:是)?个?(?:什么|啥)(?:故事|内容|剧情|的)?|(?:剧情|故事|内容|情节)(?:是)?(?:什么|怎样|怎么样|介绍|简介)?"
            r"|简介|关于什么的?|(?:what(?:'s| is| was) )?(?:the )?(?:plot|story|synopsis)(?: of)?|what(?:'s| is| was)?(?= .*about)|about(?: what)?",
    "other": r"(?:票房|获奖情况|奖项)(?:是|有)?(?:多少|什么|哪些)?|(?:得|获)过?(?:什么|哪些|啥)?奖(?:吗)?",
    "overview": r"(?:介绍|讲讲|说说|聊聊|科普)(?:一?下)?|怎么样|如何|咋样|是什么(?:片|类型的?)?|什么(?:类型|题材)的?|tell me (?:more )?about|describe|what(?:'s| is)?(?= .*like)|like",
}
_ASKED = {topic: re.compile(rf"(?<![a-z])(?:{cue})(?![a-z])", re.IGNORECASE) for topic, cue in _CUES.items()}
_AROUND = re.compile(
    r"第一季|请问|请|想问一?下|问一?下|想知道|我|你|知道|觉得|告诉|给|帮|能|可以|不可以|一下|下|的话|那么|那|这|到底|究竟|大概|一共|总共|主要|具体|的|是|呢|呀|啊|吗|么|嘛|吧|哦|了|有|会|来着"
    r"|(?<![a-z])(?:so|and|ok|okay|please|can|could|you|tell|me|do|know|the|a|is|was|does|did|will|of|for|in|from|have|i|to|about|at|all|hey|btw|actually|this|on|out|come|yet|then|what|whats|it)(?![a-z])",
    re.IGNORECASE)
# "那第三部呢" goes on with the last question.
_AND_THIS_ONE = re.compile(rf"(?:那么?|那要是|还有|and|(?:and |so )?(?:what|how) about)? ?{_M}(?:呢|怎么说)?[啊呀]?", re.IGNORECASE)
_TELL_ME = re.compile(r"(?:请|帮我|给我)*(?:介绍|讲讲|说说|聊聊)|(?:please |can you )?(?:tell me|describe)", re.IGNORECASE)
_AND_THAT_ONE = re.compile(r"(?:那么?|还有)?(?P<name>.{2,40}?)呢|(?:and )?(?:what|how) about (?P<title>.{2,60})", re.IGNORECASE)
_ELLIPTIC = re.compile(r"呢|(?:what|how) about|^and ", re.IGNORECASE)


def _rest(text: str) -> str:
    return "".join(re.findall(r"\w+", _AROUND.sub(" ", text)))


def _topic(text: str) -> str | None:
    """What a question with one mark or none is about, if there is nothing else in it."""
    plain = text.replace(_M, " ")
    for topic, cue in _ASKED.items():
        if cue.search(plain) and not _rest(cue.sub(" ", plain)):
            return topic
    return None


# --- Why something is on the list --------------------------------------------------------------------------------

_WHY = r"(?:为什么|为啥|为何|凭什么|怎么会|怎么想到)"
_THESE = rf"(?:这些|那些|这几[部个]|这[份个]?列表|这一?[批页]|它们|{_WORK_NOUN})"
_EXPLAIN_ONE = re.compile("|".join((
    rf"(?:那|你|请问)*{_WHY}(?:你)?(?:会|要|就|把|是|想到|给我|向我|优先|先)*(?:推荐|推|选)?(?:了|给我|的是?)*{_M}(?:会|被|给我|推荐|排|放|在|到|最|前面?|第一|这么|靠前|这里|列表|里|上|适合我|的|呢|啊|呀)*",
    rf"(?:说说|讲讲|解释一?下?|告诉我|看看)?(?:推荐|选)?(?:了)?{_M}(?:的)?(?:推荐|入选)?(?:的)?(?:理由|原因|依据)(?:是)?(?:什么|啥|呢)*",
    rf"{_M}{_WHY}(?:会|被|给我|值得|推荐|排|放|在|最|前面?|第一|适合我|这么|靠前|的|呢|啊)*",
    rf"why (?:did you |do you |are you |would you |is |was )?(?:recommend(?:ed|ing)?|suggest(?:ed|ing)?|pick(?:ed)?|cho[o]?se|show(?:n|ing)?)? ?(?:me )?{_M}"
    r"(?: (?:to me|for me|recommended|suggested|here|first|at the top|on (?:the|my) list))*",
)), re.IGNORECASE)
_EXPLAIN_NAME = re.compile(rf"(?:那|你|请问)*{_WHY}(?:你)?(?:会|要|给我|向我)*(?:推荐|选)(?:了|给我)*(?P<name>.{{2,30}}?)(?:给我|呢|啊|呀)*", re.IGNORECASE)
_EXPLAIN_LIST = re.compile("|".join((
    rf"(?:那|你|请问)*{_WHY}(?:你)?(?:会|要|给我|向我|都是?)*(?:推荐|推|选)(?:了|给我|的是?)*{_THESE}(?:给我|呢|啊|呀)*",
    rf"(?:这些|这几部|你)?(?:的)?(?:推荐|排序)(?:的)?(?:依据|理由|原因|逻辑|根据|标准)(?:是)?(?:什么|啥|呢)*",
    r"(?:你)?(?:是)?(?:根据|依据|按照?|凭)(?:什么|啥)(?:来)?(?:给我)?(?:推荐|选|排)(?:的)?(?:呢|啊)?",
    r"why (?:did you (?:recommend|pick|choose|suggest)|recommend) (?:these|those|them)|why these(?: ones| movies| films)?"
    r"|how (?:do|did) you (?:pick|choose|recommend|rank)(?: (?:these|them|things))?",
)), re.IGNORECASE)

# --- Comparing ---------------------------------------------------------------------------------------------------

_BETTER = r"(?:更|比较|最)?(?:好看?|适合我?|轻松|值得看?|推荐|精彩|长|短|新|老|早|晚)(?:一?[点些])?"
_COMPARED = re.compile("|".join((
    r"(?:有什么|有啥|有何|有哪些|的)?(?:区别|不同|差别|差异|不一样)(?:是什么|在哪(?:里|儿)?)?", r"(?:帮我)?(?:比较|对比|比一?比)(?:一?下)?", r"相比",
    rf"(?:哪|那)一?[个部](?:的)?(?:时间|片长|时长|集数|年份)?{_BETTER}", rf"比(?=.*{_BETTER})", rf"(?<=.){_BETTER}(?=[吗么])", r"(?:先看|选|看|挑|推荐)哪一?[个部]", rf"谁{_BETTER}", r"怎么选", rf"{_BETTER}(?=的是)", r"还是",
    r"(?<![a-z])(?:compare|(?:what(?:'s| is| are) )?the differences?(?: between)?|difference|versus|vs\.?|better|shorter|longer|newer|older|between|or|than"
    r"|which (?:one |of them )?(?:is|should i (?:watch|see|pick|start with)|do you (?:recommend|prefer)))(?![a-z])",
)), re.IGNORECASE)
_AGAINST = re.compile(rf"(?:[跟和与]|比起|相比(?:于)?){_M}(?:相?比|比起来)|(?:compared (?:to|with)|than|or) {_M}")
_JOINED = re.compile(r"和|跟|与|、|及|(?<![a-z])and(?![a-z])|[,，]", re.IGNORECASE)
_BY = {"length": re.compile(r"[长短]|shorter|longer"), "year": re.compile(r"[新老早晚]|newer|older"),
       "better": re.compile(r"好|值得|推荐|精彩|选|先看|better|should i|prefer", re.IGNORECASE)}
_TWO_NAMES = re.compile(
    rf"(?:帮我)?(?:比较一?下|对比一?下|比较|对比)?(?P<a>{_M}|.{{2,40}}?)(?:和|跟|与|还是| vs\.? | or | and )(?P<b>{_M}|.{{2,40}}?)(?:这?两部)?(?P<cue>(?:有什么|有啥|的)?(?:区别|不同|差别|差异)(?:是什么)?"
    rf"|哪一?[个部]{_BETTER}|(?:先看|选|看)哪一?[个部]|怎么选)", re.IGNORECASE)


def _comparison(text: str, refs: list[WorkRef], context: IntentContext) -> CompareIntent | None:
    # "哪部更短？" goes on with the works of the last answer, if there were several.
    both = _BOTH.search(text) or len(context.focus) > 1
    if len(refs) == 1 and len(context.focus) == 1 and _AGAINST.search(text):
        refs = [WorkRef(), *refs]  # "跟第六部比哪个新？": the other one is that of the last answer.
    if not (2 <= len(refs) <= 4 or both and not refs) or not (cue := _COMPARED.search(text)):
        return None
    if _rest(_JOINED.sub(" ", _COMPARED.sub(" ", _BOTH.sub(" ", text).replace(_M, " ")))):
        return None
    topic = next((topic for topic, words in _BY.items() if any(words.search(m[0]) for m in _COMPARED.finditer(text))), "overview")
    return CompareIntent(works=tuple(refs), topic=topic)


# --- Works that go by a name -------------------------------------------------------------------------------------

_LATEST = re.compile(r"最新(?:上映|推出|发行|出|一)?|最近(?:上映|推出|发行|一)|新出|(?<![a-z])(?:the )?(?:latest|newest|most recent)(?![a-z])", re.IGNORECASE)
_NEXT = re.compile(r"续集|下一?[部季]|第[二三四五六七八九十\d]+季|新作|新(?:电影|动漫|动画|番|片)|出新|(?<![a-z])(?:sequel|next (?:movie|film|season|one)|(?:another|new) (?:movie|film|season|one))(?![a-z])",
                   re.IGNORECASE)
_WHICH = r"哪一?[个部季集]?|什么|啥|叫什么|名字"
_TAIL = re.compile(
    rf"(?:的|{_NOUN}|{_WHICH}|[一这那]?[部个季集]|是|叫|呢|啊|呀|吗|么|吧|了|没有?|没|还?会?有|出|会|还|要|目前|现在|到底|究竟|什么时候|何时|上映|播出?|定档|多少|\s"
    r"|(?<![a-z])(?:movies?|films?|anime|one|season|series|franchise|called|is|was|are|there|will|be|out|coming|in|of|from|the|a|an|for|to|come|when|what's|what|which|yet)(?![a-z]))+", re.IGNORECASE)
_LEAD = re.compile(
    r"^(?:请问|请|想问一?下|问一?下|我?想(?:知道|了解)|你?知道|告诉我|说说|那么?|诶|哎|对了|话说|帮我查一?下|查一?下|(?:(?:hey|btw|so|ok|please|and|well|actually)[, ]+)?(?:(?:can|could) you tell me|do you know|i wonder|tell me)?)[,，\s]*", re.IGNORECASE)
_QUESTION = re.compile(rf"{_WHICH}|谁|几|多少|多长|多久|怎么|如何|咋样|好不好|值不值|[吗呢?]|(?<![a-z])(?:what|which|when|who|how|where|what's)(?![a-z])"
                       r"|^(?:is|will|are|does|did|was|do|can|has)(?![a-z])", re.IGNORECASE)
_WISH = re.compile(r"想看|来[点部个几一]|推荐|给我|找|只看|要看|(?<![a-z])(?:show|give|recommend|find|want|watch)(?![a-z])", re.IGNORECASE)

_S = rf"(?P<s>{_M}|.{{2,60}}?)"
_OF = rf"(?:这部|那部)?{_NOUN}?(?:的)?"
_NAMED = {
    "order": rf"{_S}(?:系列)?(?:的)?(?:{_WORK_NOUN})?(?:的)?(?:观看|观影)?(?:顺序|先后)(?:是)?(?:什么|怎么样|怎样)?|{_S}(?:系列)?(?:应该|要|该)?(?:先看哪一?部|从哪一?部(?:开始)?看起?|按什么顺序看|怎么看)"
             rf"|{_S}(?:系列)?(?:一共|总共)?(?:有|出了?)(?:多少|几)部(?:{_WORK_NOUN})?|(?:in )?what order should i (?:watch|see) {_S}(?: in)?|how many {_S} (?:movies|films|seasons) are there",
    "where": rf"{_S}{_OF}(?:在)?哪(?:里|儿)?(?:能|可以)?(?:看到?|播)|哪(?:里|儿)?(?:能|可以)看(?:到)?{_S}|where can i (?:watch|see|stream|find) {_S}",
    "people": rf"{_S}{_OF}(?:导演|主演|演员|监督|编剧|声优|主角)(?:是|有|都有)?(?:谁|哪些人?|哪[个位]|什么人)|{_S}{_OF}(?:是)?谁(?:导演?|拍|主?演|执导|写|配音)的?"
              rf"|谁(?:导演?|拍|主?演|执导|写)(?:了|的)?{_S}|who (?:directed|made|wrote|stars in|starred in|is in|plays in|voices) {_S}|who(?:'s| is| was) the (?:director|writer|star|lead|cast) (?:of|in) {_S}",
    "rating": rf"{_S}{_OF}(?:豆瓣)?(?:评分|口碑|评价)(?:是|有)?(?:多少|几分|怎么样|如何|高吗|好吗|高不高)|{_S}{_OF}(?:好看吗|好不好看|值得看?吗|值不值得看?)|(?:is|was) {_S} (?:any good|good|worth (?:watching|it|seeing))"
              rf"|how good is {_S}|what(?:'s| is) the (?:rating|score) (?:of|for) {_S}",
    "length": rf"{_S}{_OF}(?:有|是|一共|总共)*(?:多长(?:时间)?|多少分钟|几分钟|几个?小时|多少集|几集)|{_S}{_OF}(?:片长|时长|集数)(?:是|有)?(?:多少|多长)|how long is {_S}|how many episodes (?:does {_S} have|are (?:there )?in {_S})"
              rf"|what(?:'s| is) the (?:runtime|length) of {_S}",
    "year": rf"{_S}{_OF}(?:是)?(?:哪一?年|几几年|什么时候|啥时候|何时)(?:会|能|才)?(?:上映|出|拍|播出?|开播|首播|发行)*(?:的|了)?|{_S}{_OF}(?:已经)?(?:上映|播出|开播)了?(?:吗|没有?)"
            rf"|when (?:did|does|will|was|is|were) {_S} (?:come out|coming out|released?|be released|air|premiere|out)|(?:what|which) year (?:did {_S} come out|was {_S} (?:released|made)|is {_S} from)|is {_S} out(?: yet)?",
    "plot": rf"{_S}{_OF}(?:主要|到底|究竟|大概)?(?:是)?(?:讲|说|演)(?:的|了|述)?(?:是)?个?(?:什么|啥)(?:故事|内容|剧情|的)?|{_S}{_OF}(?:剧情|故事|内容|情节)(?:是)?(?:什么|怎样|介绍|简介)|{_S}{_OF}简介"
            rf"|what(?:'s| is| was) {_S} about|what happens in {_S}|what(?:'s| is) the (?:plot|story) of {_S}",
    "other": rf"{_S}{_OF}(?:票房|获奖情况)(?:是|有)?(?:多少|什么|哪些|怎么样)?|{_S}{_OF}(?:得|获)过?(?:什么|哪些|啥)奖",
    "overview": rf"(?:介绍一?下?|讲讲|科普一?下?){_S}{_OF}|tell me (?:more )?about {_S}|{_S}(?:这部|那部){_NOUN}?(?:怎么样|如何)",
}
_NAMED["latest"] = rf"(?:is|will) there (?:be )?(?:a |another )?(?:new )?{_S} (?:movie|film|season|sequel)"
_ABOUT = {topic: re.compile(re.sub(r"\(\?P<s>", lambda _, count=iter(range(20)): f"(?P<s{next(count)}>", words), re.IGNORECASE)
          for topic, words in _NAMED.items()}
_LOOK_UP = re.compile(
    rf"(?:请|麻烦)?(?:帮我|给我|替我)?(?:找一?找|找一?下|找到|搜一?搜|搜一?下|搜索|搜|查一?下|查查|查找|检索|找)\s*(?:片名)?[:：]?(?:{_WORK_NOUN})?(?P<a>.+?)(?:的)?(?P<noun>{_NOUN})?(?:的)?[吧吗呢]*"
    rf"|(?:你们?|片库|库里?|这里|这儿)(?:里面?|中)?(?:有没有|有)(?P<b>.+?)(?:这[部个])?(?P<noun2>{_NOUN})?(?:吗|没有?|么)?"
    rf"|有没有(?P<c>.+?)(?:这[部个])(?P<noun3>{_NOUN})?|有(?P<d>{_M})吗?|(?P<e>{_M})(?P<noun4>{_NOUN})?(?:有吗|有没有)?"
    r"|(?:please )?(?:search(?: for)?|look up|look for|find(?: me)?|do you have)\s+(?P<f>.+?)(?: (?P<noun5>movies?|films?|anime|series))?", re.IGNORECASE)
_NOT_A_NAME = re.compile(
    r"什么|怎么|哪|谁|吗|为什么|多少|撤|收藏|跳过|喜欢|看过|没看|想看|推荐|频道|列表|筛选|条件|主题|类型|题材|风格|限制|类似|差不多|反馈|按钮|以内|以下|以上|分钟|小时|[,，。;；!！?？]|^[这那我你他她它][们个部]?$|^第[一二三四五六七八九十\d]+[季部集]$|^(?:最近|最新|近期|今年|去年|明年|目前|现在)|^新(?:的|片|番|电影|动漫|动画|作|出|上映)|最多|最少|至少|不超过"
    r"|(?<![a-z])(?:something|anything|some|any|my|me|you|like|similar|more|list|genre)(?![a-z])", re.IGNORECASE)
# How a wish starts rather than a name: "点搞笑的", "长一点的", "最好看的". Some names do, too ("长安某某", "想见某某"), so
# this only counts where nothing else says that a name is meant.
_WISHES = re.compile(r"[点些个部不想短长要最]")
# "找找轻松的电影" is about a mood. A film may still be called one of these, inside 《》.
_MOODS = re.compile(r"轻松|放松|解压|感人|催泪|搞笑|温馨|温暖|刺激|烧脑|甜|虐心|有趣|无聊|下饭|适合|简单|经典|口碑|(?<![a-z])(?:relaxing|light|fun|exciting|short|long)(?![a-z])", re.IGNORECASE)
_THIS_FILM = re.compile(rf"(?:你们?|片库|库里?|这里)?(?:里面?|中)?有没有(?P<name>.+?)这[部个](?P<noun>{_NOUN})?[啊呀呢吗]*")
_DOMAINS = {"movie": re.compile(r"电影|影片|(?<![a-z])(?:movies?|films?)(?![a-z])", re.IGNORECASE),
            "anime": re.compile(r"动漫|动画|番|(?<![a-z])anime(?![a-z])", re.IGNORECASE)}


def _domain(text: str) -> str | None:
    named = [domain for domain, words in _DOMAINS.items() if words.search(text)]
    return named[0] if len(named) == 1 else None


def _name(words: str | None, refs: list[WorkRef], *, strict: bool = False) -> str | None:
    """The name in these words, or None if they are none. Quoted ones are taken as they are."""
    if words is None:
        return None
    words = words.strip(" \t\"“”'‘’「」『』:：")
    if words == _M:
        return refs[0].title if len(refs) == 1 else None
    words = re.sub(r"^the (?=\w)", "", re.sub(rf"^(?:{_WORK_NOUN})(?={_M})", "", words), flags=re.IGNORECASE)
    if _M in words or not words.isprintable() or not 2 <= len(words) <= 60 or _NOT_A_NAME.search(words):
        return None
    text = evidence.prepare(words, ())
    # Words that all belong to searches, such as "科幻" or "好看的", are no name.
    if not evidence.unexplained(text) or strict and (_WISHES.match(words) or _MOODS.search(words) or evidence.unsupported(text) or evidence.themes(text) or re.match(NUM, words) and len(words) < 4):
        return None
    return words


def _series(topic: str, words: str, text: str, refs: list[WorkRef], *, strict: bool = False) -> KnowledgeIntent | None:
    """About what goes by this name. "第一部有续集吗" and "它的观看顺序" point at a work of the series instead."""
    domain = _domain(text.replace(words, " "))
    if topic in ("latest", "order") and words == _M and len(refs) == 1 and refs[0].title is None:
        return KnowledgeIntent(topic=topic, work=refs[0], domain=domain)
    name = _name(words, refs, strict=strict)
    return KnowledgeIntent(topic=topic, subject=name, domain=domain) if name else None


def _latest(text: str, refs: list[WorkRef]) -> KnowledgeIntent | None:
    match = _LATEST.search(text) or _NEXT.search(text)
    if not match:
        return None
    before, after = text[:match.start()], text[match.end():]
    subject = [part for part in (_TAIL.sub(" ", " " + side + " ").strip() for side in (before, after)) if part]
    if len(subject) != 1 or not _QUESTION.search(text) and _WISH.search(text):
        return None
    # The words that are left have to stand in one piece, or something in between has been passed over.
    [words] = subject
    return _series("latest", words, text, refs, strict=not _QUESTION.search(text)) if words in text else None


def _named(text: str, refs: list[WorkRef]) -> KnowledgeIntent | None:
    for topic, pattern in _ABOUT.items():
        if match := pattern.fullmatch(text):
            if found := _series(topic, next(value for value in match.groupdict().values() if value), text, refs):
                return found
    return None


def _lookup(text: str, refs: list[WorkRef]) -> LookupIntent | None:
    if not (match := _LOOK_UP.fullmatch(text)):
        return None
    groups = match.groupdict()
    words = next(groups[name] for name in "abcdef" if groups[name])
    if name := _name(words, refs, strict=True):
        return LookupIntent(query=name, domain=_domain(text.replace(words, " ")))
    return None


def points(message: str, context: IntentContext) -> list[WorkRef]:
    """The works that a message points at, in its order: places on the list, titles that are known, and "it"."""
    return _points(_FOLD.sub(" ", unicodedata.normalize("NFKC", message)), context)[1]


def is_name(words: str) -> bool:
    """Whether this can be the name of a work, and is not just a genre, a mood or a wish."""
    return _name(words, [], strict=True) is not None


def _two_names(text: str, refs: list[WorkRef]) -> CompareIntent | None:
    """"甲和乙有什么区别", with a name that is neither quoted nor on the list. Two genres are no two works."""
    if not (match := _TWO_NAMES.fullmatch(_LEAD.sub("", text, count=1))) or sum(match[side] == _M for side in "ab") != len(refs):
        return None
    pointed = iter(refs)
    works = [next(pointed) if match[side] == _M else (name := _name(match[side], [], strict=True)) and WorkRef(title=name) for side in "ab"]
    if None in works:
        return None
    return CompareIntent(works=tuple(works), topic=next((topic for topic, words in _BY.items() if words.search(match["cue"])), "overview"))


# --- All together ------------------------------------------------------------------------------------------------

_CLAUSE = re.compile(r"[。!！;；\n~～]+|[,，](?=\s*\S)|\.(?=\s|$)")
_ACTS = re.compile("|".join([UNDO.pattern, SWITCH.pattern.replace("(?P<", "(?P<x_")]))


def read(message: str, context: IntentContext) -> Asked | None:
    """The question in this message, or None if there is none for certain."""
    if len(message) > LONGEST:
        return None
    if about := small_talk(message):
        return TalkIntent(about=about)
    text = _FOLD.sub(" ", unicodedata.normalize("NFKC", message).replace("’", "'")).strip()
    if any(title == text for title in context.titles):
        return None  # A title on its own. The rules ask what to do with it.
    if (match := _THIS_FILM.fullmatch(text.rstrip("?？ "))) and (name := _name(match["name"].strip("《》"), [], strict=True)):
        return LookupIntent(query=name, domain=_domain(match["noun"] or ""))
    text, refs = _points(text, context)
    # "谢谢，那第二部讲什么" and "嗯，它多长": what comes before the question must not say anything of its own.
    parts = [part.strip() for part in _CLAUSE.split(text) if part.strip()]
    while len(parts) > 1 and _M not in parts[0] and (small_talk(parts[0]) or not _rest(re.sub(r"诶|哎|欸", "", parts[0]))):
        parts.pop(0)
    whole = ",".join(parts).rstrip("?？ ").strip()
    asked = text.rstrip().endswith(("?", "？")) or bool(_QUESTION.search(whole))
    if not whole or any(cue.search(whole) for name, cue in ACTIONS.items()) or _ACTS.search(whole):
        return None
    if intent := _comparison(whole, refs, context) or _two_names(whole, refs):
        return intent
    if len(parts) > 1:
        return None
    if len(refs) == 1:
        if _EXPLAIN_ONE.fullmatch(whole):
            return ExplainIntent(work=refs[0])
        if _AND_THIS_ONE.fullmatch(whole) and _ELLIPTIC.search(whole):
            return DetailsIntent(work=refs[0], topic="same")
        if topic := _topic(whole):
            told = _TELL_ME.match(whole)
            return DetailsIntent(work=refs[0], topic="overview" if told and topic == "plot" else topic) if asked or told or topic == "overview" else None
    if not refs and _EXPLAIN_LIST.fullmatch(whole):
        return ExplainIntent()
    if not refs and (match := _EXPLAIN_NAME.fullmatch(whole)) and (name := _name(match["name"], refs, strict=True)):
        return ExplainIntent(work=WorkRef(title=name))
    whole = _LEAD.sub("", whole, count=1).strip()
    if not refs and context.focus and asked and (topic := _topic(whole)):
        return DetailsIntent(work=WorkRef(), topic=topic)  # "多长？", after an answer about one work.
    if context.focus and (match := _AND_THAT_ONE.fullmatch(whole)) and (name := _name(match["name"] or match["title"], refs, strict=True)):
        return DetailsIntent(work=WorkRef(title=name), topic="same")
    if len(refs) <= 1:
        return _latest(whole, refs) or _named(whole, refs) or _lookup(whole, refs)
    return None
