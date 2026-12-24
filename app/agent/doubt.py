"""Whether words around a feedback or an undo could turn it into something else. Both modes ask before they write.

mood.py looks at one Chinese clause at a time. This looks at the whole message, and knows quotation marks,
templates, reported speech and English. If in doubt nothing is recorded, and the user is asked.
"""
from __future__ import annotations

import re

from app.agent.lexicon import ACTIONS, UNDO, UNWATCHED, en

_QUOTED = re.compile(r"“([^”]*)”?|\"([^\"]*)\"?|「([^」]*)」?|『([^』]*)』?|‘([^’]*)’?|`+([^`]*)`*|(?<![a-z\d])'([^']*)'(?![a-z])")
_ENGLISH_ACTION = re.compile(en(r"save|saved|bookmark|favou?rite|watched|seen|skip|skipped|like|liked|love|loved|mark|undo|revert|dislike"))
ENGLISH_UNDO = re.compile(en(r"undo|revert|take (?:that|it) back"))
REQUEST = re.compile(r"换|切|改成|(?<!好)看(?![过完了])|来[点部个些一]|整[点部个些]|搞[点部个些]|推荐|找|想要|给我|求|安利|有没有|有[啥什]|" + en('show|give|find|get|switch'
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


def one_spelling(text: str) -> str:
    """One way to write "not", so that "don't go over" and "no horror" need no patterns of their own."""
    return re.sub(r"(?<=[a-z])n't(?![a-z])|(?<=\bdo)nt(?![a-z])", " not", text.replace("’", "'").casefold())


def quotes_a_command(text: str) -> bool:
    """Something in quotation marks that would be an instruction without them."""
    for match in _QUOTED.finditer(text):
        words = next((g for g in match.groups() if g), "")
        if acts(words) or REQUEST.search(words):
            return True
    return False


def acts(words: str) -> bool:
    return any(cue.search(words) for cue in ACTIONS.values()) or bool(
        UNWATCHED.search(words) or UNDO.search(words) or _ENGLISH_ACTION.search(words) or ENGLISH_UNDO.search(words))


# Next to feedback only these may stand in English. Anything else might turn it into something else.
_HARMLESS = re.compile(en(
    # Others only as company: "my friend 看过第二部" is not about the user.
    r"with (?:(?:my|the|a|some) )?(?:friends?|family|wife|husband|girlfriend|boyfriend)|thank you"
    r"|i've|(?:it|that)'s|ok|okay|please|pls|plz|thanks|thx|yes|yeah|yep|yup|hey|hi|hello|btw|lol|haha|well|oh|so|and|then|now|already|just"
    r"|again|actually|really|very|totally|finally|sure|asap|right (?:now|away)|prism|bro|dude|much|a lot"
    r"|the|a|this|that|one|it|my|me|i|ive|we|to|for|in|on|as|of|is|was|movie|movies|film|films|anime|show|list|watchlist"
    r"|favou?rites?|last|night|week|weekend|month|year|yesterday|today|before"
    r"|save|saved|watched|seen|finished|skip|skipped|like|liked|love|loved|mark|marked|add|added|good|great|nice|cool|awesome"
    r"|amazing|boring|bad|fun|first|second|third|cinema|theater|home|netflix"
    r"|omg|wow|yay|xd|super|pretty|best|ever|masterpiece|excellent|perfect|fantastic|brilliant|wonderful|beautiful|lovely|hilarious"
    r"|funny|scary|sad|awful|terrible|classic|worth it|enjoyed|but"
    r"|no thanks|not (?:bad|good|great|for me)"))
# "I want to 收藏第二部" asks for it now. "I want to 看完第二部" has not happened yet.
_TO_COME = re.compile(en(r"(?:can|could) you|help me|(?:i|we) (?:just |really |also )?(?:want to|wanna|would like to)|(?:i|we)'d like to"
    r"|for later|tonight"))


def only_shows(text: str) -> bool:
    """Quotes, reports, supposes or explains an instruction."""
    return bool(quotes_a_command(text) or _TEMPLATE.search(text) or _ENGLISH_TALK.search(text))


def is_doubtful_write(text: str) -> bool:
    """Whether words that the rules do not know could turn a feedback into something else."""
    if only_shows(text):
        return True
    if not ACTIONS["watched"].search(text):
        text = _TO_COME.sub(" ", text)
    return bool(re.search("[a-z]{2,}", _HARMLESS.sub(" ", text)))
