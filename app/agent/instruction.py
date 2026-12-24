"""Whether a message tells Prism to do something, or only talks about it. In Chinese, English or both.

mood.py answers this for the rules, one Chinese clause at a time. This looks at the whole message, and knows
quotation marks, templates, reported speech and English. If in doubt it is no instruction.
"""
from __future__ import annotations

import re

from app.agent import evidence, mood
from app.agent.lengths import freed, lengths
from app.agent.lexicon import en
from app.agent.rules import ACTIONS, UNDO, UNWATCHED

_QUOTED = re.compile(r"“([^”]*)”?|\"([^\"]*)\"?|「([^」]*)」?|『([^』]*)』?|‘([^’]*)’?|`+([^`]*)`*|(?<![a-z\d])'([^']*)'(?![a-z])")
_ENGLISH_ACTION = re.compile(en(r"save|saved|bookmark|favou?rite|watched|seen|skip|skipped|like|liked|love|loved|mark|undo|revert|dislike"))
_ENGLISH_UNDO = re.compile(en(r"undo|revert|take (?:that|it) back"))
_REQUEST = re.compile(r"换|切|改成|(?<!好)看(?![过完了])|来[点部个些一]|整[点部个些]|搞[点部个些]|推荐|找|想要|给我|求|安利|有没有|有[啥什]|" + en('show|give|find|get|switch'
    '|change|make|recommend|suggest|want|wanna|watch|look|looking|need|search|play|go|in the mood|feel like|feeling|how about'
    '|what about|got any|any|something|id like|love to|bring|pick|try|let.s|lets'))
_TEMPLATE = re.compile(r"(?:他|她|朋友|同学|同事|家人|老婆|老公|人家|有人|别人)们?(?:都|刚才|刚)?(?:让|叫|问|写|发)|模板|范例|示例|例句|例子|样例|台词|原文|原话|文案|写着|写道|写的是|字样"
    r"|[这那]句话?|[这那]几个字|翻译|复述|转述|引用|照抄|输入框|按钮|歌词|标题[是叫为]|提示词|举例|打个比方|假装|造句|测试"
    + "|" + en(r"templates?|(?<!for )examples?|e\.?g|translate[sd]?|translation|quot(?:e|es|ed|ing)|phrase"
    r"|sentence|button|prompt|placeholder|label|says|said|told|typed|types|wrote|reads|pretend|imagine"
    r"|suppose|supposing|assume|assuming|hypothetical(?:ly)?"
    r"|(?<!i )mean|means|meaning|(?:just|only|merely) (?:asking|wondering|curious|testing|kidding|joking)"
    r"|wondering|wonder|asks?|asked|kidding|joking"))
_ENGLISH_TALK = re.compile(en(
    r"what if|as if|(?<!matter )(?<!care )how (?!about)[a-z]+|what (?:does|do|did|happens|would|will|was|were)|what(?:'s| is"
        r"| are) (?!(?:(?:a|an|the|some|your) )?(?:good|best|great|nice|fun|top|cool|worth))|when (?:does|do|did|will|would)|who|whose"
        r"|which (?:one|is|are)|would (?:it|that|you say)"
        r"|(?:if|unless|in case) (?!possible|you (?:can|could|have|got|don.t mind)|there|any|not too much|so)[a-z']+|(?:do not|never"
        r"|no need to|stop|not asking you to|without) (?:switch|chang|updat|touch|reset|search|modify|apply|do|sav|mark|record|undo"
        r"|run|execut)[a-z]*"))
_ENGLISH_QUESTION = re.compile(en('(?:is|are|was|were|does|do|did|has|have|am|should|will)') + r" ")
_ENGLISH_OFFER = re.compile(en(r"(?:can|could|would|will|may|might) (?:you|i|we)|any|some|how about|what about|got|what(?:'s| is"
    r"| are)(?: (?:a|the|some))? (?:good|best|great|nice|fun)|there|recommend|suggest"))
_SENTENCE = re.compile(r"[^。.!?;\n]+[。.!?;]?(?!\d)")
_FOR_EXAMPLE = re.compile(r"(?<!如果)(?<!要是)的话|比如说?|例如|譬如|如果?(?:可以|方便|行|有空)的话|不怎么|" + en("for example|for instance"))


def quotes_a_command(text: str) -> bool:
    """Something in quotation marks that would be an instruction without them."""
    for match in _QUOTED.finditer(text):
        words = next((g for g in match.groups() if g), "")
        if _acts(words) or _REQUEST.search(words):
            return True
    return False


def _acts(words: str) -> bool:
    return any(cue.search(words) for cue in ACTIONS.values()) or bool(
        UNWATCHED.search(words) or UNDO.search(words) or _ENGLISH_ACTION.search(words) or _ENGLISH_UNDO.search(words))


def only_talks(text: str) -> bool:
    """Asks about an instruction, supposes, quotes or reports one, or tells not to follow it."""
    if quotes_a_command(text) or _TEMPLATE.search(text) or _ENGLISH_TALK.search(text):
        return True
    asked = complained = instructed = False
    for sentence in _SENTENCE.findall(text):
        if not _CHINESE.search(sentence):
            if evidence.COMPLAINT.search(sentence):
                complained = True
            elif _ENGLISH_QUESTION.match(sentence.strip()) and "?" in sentence and not _ENGLISH_OFFER.search(sentence):
                asked = True
            elif _REQUEST.search(sentence):
                instructed = True
            continue
        for clause in mood.clauses(_FOR_EXAMPLE.sub("", _in_chinese(sentence))):
            if evidence.COMPLAINT.search(clause) and not re.search("怎么(?!都|全|又|老|总|还|只|没)", clause):
                complained = True
            elif mood.is_question(clause):
                asked = True
            elif _REQUEST.search(clause):
                instructed = True
    return asked or complained and not instructed


_CHINESE = re.compile("[\u4e00-\u9fff]")


def _in_chinese(sentence: str) -> str:
    """With the English names of channels and themes in Chinese, so that "有 funny 的 movie 吗" reads as the wish it is."""
    for words, name in ((evidence.CHANNELS["anime"], "动漫"), (evidence.CHANNELS["movie"], "电影"),
                        *((words.pattern, min(means)) for words, means in evidence.ENGLISH_THEME.items())):
        sentence = re.sub(words, name, sentence)
    return re.sub(r"(?<=[\u4e00-\u9fff]) (?=[\u4e00-\u9fff?])", "", sentence)


def is_about_an_item(text: str) -> bool:
    """Feedback, or anything else about one of the works on screen that no wish follows. Search is no answer to that."""
    if UNDO.search(text) or _ENGLISH_UNDO.search(text):
        return True
    clauses = evidence.SEGMENT.findall(text)
    others = [c for c in clauses if not evidence.names_item(c)]
    return len(others) < len(clauses) and (_acts(text) or not any(_REQUEST.search(c) for c in others))


def asks_to_watch(text: str) -> bool:
    """Whether there is any wish in it that is worth reading closely."""
    return bool(_REQUEST.search(text) or evidence.channels(text) or evidence.themes(text) or lengths(text) or freed(text)
                or evidence.keeps_theme(text) or evidence.adds_theme(text) or evidence.any_theme(text))


# Next to feedback only these may stand in English. Anything else might turn it into something else.
_HARMLESS = re.compile(en(
    r"ok|okay|please|pls|plz|thanks|thank|thx|you|yes|yeah|yep|yup|hey|hi|hello|btw|lol|haha|well|oh|so|and|then|now|already|just"
        r"|again|actually|really|very|totally|finally"
        r"|the|a|this|that|one|it|my|me|i|i've|ive|we|to|for|in|on|as|of|is|was|movie|movies|film|films|anime|show|list|watchlist"
        r"|favou?rites?|last|night|week|weekend|month|year|yesterday|today|tonight|before"
        r"|save|saved|watched|seen|finished|skip|skipped|like|liked|love|loved|mark|marked|add|added|good|great|nice|cool|awesome"
        r"|amazing|boring|bad|fun|first|second|third|with|friends?|family|wife|husband|girlfriend|boyfriend|cinema|theater|home|netflix"))


def is_doubtful_write(text: str) -> bool:
    """Whether words that the rules do not know could turn a feedback into something else."""
    if quotes_a_command(text) or _TEMPLATE.search(text) or _ENGLISH_TALK.search(text) or re.search(en("not|no|never|if|maybe"
        "|perhaps|might"), text):
        return True
    return bool(re.search("[a-z]{2,}", _HARMLESS.sub(" ", text)))


_ASKS = re.compile(r"换|切|改成|来[点部个些一几]|整[点部个些]|推荐|推[点几一些]|找|想看|想要|只看|要看|给我|有没有|还有|" + en("show|give|find|recommend|switch|want|any"))


def wants_more_than_feedback(text: str) -> bool:
    """A wish next to the feedback, such as "第二部看过了，来点悬疑的". "换一个", "还有别的吗" and "太恐怖了" are none."""
    return any(_ASKS.search(clause) and (evidence.unsupported(clause) or evidence.themes(clause) or evidence.channels(clause) or lengths(clause)
                                         or evidence.unexplained(clause) or re.search("[a-z]", clause))
               for clause in evidence.SEGMENT.findall(text) if not (_acts(clause) or evidence.names_item(clause)))
