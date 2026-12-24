"""Whether a message tells Prism to do something, or only talks about it. In Chinese, English or both.

mood.py answers this for the rules, one Chinese clause at a time, and doubt.py for anything that would be written.
This is for searches as well, and looks at the whole message. If in doubt it is no instruction.
"""
from __future__ import annotations

import re

from app.agent import evidence, mood
from app.agent.doubt import ENGLISH_UNDO, REQUEST, acts, only_shows
from app.agent.lengths import freed, lengths
from app.agent.lexicon import UNDO, en

_ENGLISH_QUESTION = re.compile(en('(?:is|are|was|were|does|do|did|has|have|am|should|will)') + r" ")
_ENGLISH_OFFER = re.compile(en(r"(?:can|could|would|will|may|might) (?:you|i|we)|any|some|how about|what about|got|what(?:'s| is"
    r"| are)(?: (?:a|the|some))? (?:good|best|great|nice|fun)|there|recommend|suggest"))
_SENTENCE = re.compile(r"[^。.!?;\n]+[。.!?;]?(?!\d)")
_FOR_EXAMPLE = re.compile(r"(?<!如果)(?<!要是)的话|比如说?|例如|譬如|如果?(?:可以|方便|行|有空)的话|不怎么|" + en("for example|for instance"))


def only_talks(text: str) -> bool:
    """Asks about an instruction, supposes, quotes or reports one, or tells not to follow it."""
    if only_shows(text):
        return True
    asked = complained = instructed = False
    for sentence in _SENTENCE.findall(text):
        if not _CHINESE.search(sentence):
            if evidence.COMPLAINT.search(sentence):
                complained = True
            elif _ENGLISH_QUESTION.match(sentence.strip()) and "?" in sentence and not _ENGLISH_OFFER.search(sentence):
                asked = True
            elif REQUEST.search(sentence):
                instructed = True
            continue
        for clause in mood.clauses(_FOR_EXAMPLE.sub("", _in_chinese(sentence))):
            if evidence.COMPLAINT.search(clause) and not re.search("怎么(?!都|全|又|老|总|还|只|没)", clause):
                complained = True
            elif mood.is_question(clause):
                asked = True
            elif REQUEST.search(clause):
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
    if UNDO.search(text) or ENGLISH_UNDO.search(text):
        return True
    clauses = evidence.SEGMENT.findall(text)
    others = [c for c in clauses if not evidence.names_item(c)]
    return len(others) < len(clauses) and (acts(text) or not any(REQUEST.search(c) for c in others))


def asks_to_watch(text: str) -> bool:
    """Whether there is any wish in it that is worth reading closely."""
    return bool(REQUEST.search(text) or evidence.channels(text) or evidence.themes(text) or lengths(text) or freed(text)
                or evidence.keeps_theme(text) or evidence.adds_theme(text) or evidence.any_theme(text))


_ASKS = re.compile(r"换|切|改成|来[点部个些一几]|整[点部个些]|推荐|推[点几一些]|找|想看|想要|只看|要看|给我|有没有|还有|" + en("show|give|find|recommend|switch|want|any"))


def wants_more_than_feedback(text: str) -> bool:
    """A wish next to the feedback, such as "第二部看过了，来点悬疑的". "换一个", "还有别的吗" and "太恐怖了" are none."""
    return any(_ASKS.search(clause) and (evidence.unsupported(clause) or evidence.themes(clause) or evidence.channels(clause) or lengths(clause)
                                         or evidence.unexplained(clause) or re.search("[a-z]", clause))
               for clause in evidence.SEGMENT.findall(text) if not (acts(clause) or evidence.names_item(clause)))
