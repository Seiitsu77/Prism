"""Providers for tests and dry runs. None of them is a model: what they answer is written down here or in the test."""
import json

from app.agent import evidence
from app.agent.intents import FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.lengths import lengths
from app.agent.providers import Unavailable
from app.agent.reading import ANY
from app.agent.rules import RuleIntentParser
from app.schemas import make_filters

KEEP = {"channel": {"said": "", "to": "keep"}, "themes": {"names": [], "op": "keep"}, "avoid": {"names": [], "op": "keep"},
        "length": {"said": "", "op": "keep", "number": None, "unit": None}, "other": [],
        "work": {"said": "", "action": "none", "number": None}, "kind": "search", "ask": "nothing"}


def reading(kind="search", ask="nothing", *, channel=("", "keep"), themes=("keep", {}), avoid=("keep", {}), length=("", "keep", None, None),
            other=(), work=("", "none", None), **more):
    """The answer of a model. Themes are given as what was said and the theme that it stands for."""
    def named(change):
        return {"names": [{"said": said, "theme": theme} for said, theme in change[1].items()], "op": change[0]}
    return {"channel": dict(zip(("said", "to"), channel)), "themes": named(themes), "avoid": named(avoid),
            "length": dict(zip(("said", "op", "number", "unit"), length)), "other": list(other),
            "work": dict(zip(("said", "action", "number"), work)), "kind": kind, "ask": ask} | more


class Scripted:
    """Says what `answer` is: a reading, any text, an exception, or a function of the question that returns one."""

    def __init__(self, answer=None):
        self.answer = answer if answer is not None else reading()
        self.requests = []

    @property
    def questions(self):
        return [json.loads(request.question) for request in self.requests]

    def complete(self, request):
        self.requests.append(request)
        answer = self.answer(json.loads(request.question)) if callable(self.answer) else self.answer
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)


def context_of(now):
    limit = next(iter((now["limit"] or {}).values()), None)
    return IntentContext(make_filters(now["channel"], now["themes"], limit), tuple(now["titles"].values()), tuple(now["avoid"]))


def agrees(question):
    """What a model would answer that reads plain Chinese like the rules do, so that whatever has to work, works."""
    message, context = question["message"], context_of(question["now"])
    intent, text = RuleIntentParser().parse(message, context), evidence.prepare(message, context.titles)
    if isinstance(intent, UndoIntent):
        return reading("undo")
    if isinstance(intent, FeedbackIntent):
        place = context.titles.index(intent.title) + 1 if intent.title in context.titles else intent.ordinal
        return reading("feedback", work=(message, intent.action, place))
    if not isinstance(intent, SearchIntent):
        return reading("clarify", "unclear")
    said = {theme: mention.said for mention in evidence.themes(text) for theme in mention.means}

    def change(new, old):
        if new is None or {*new} == {*old} and not {*new} & {*said}:
            return "keep", {}
        if not new:
            return "clear", {message: ANY}
        kind = "add" if {*old} < {*new} else "remove" if {*new} < {*old} else "replace"
        names = {"add": {*new} - {*old}, "remove": {*old} - {*new}, "replace": {*new}}[kind]
        return kind, {said.get(name, name): name for name in names}
    themes, avoid = change(intent.themes, context.filters.themes), change(intent.avoid, context.avoided)
    if avoid[0] in ("add", "replace") and themes[0] == "clear" or themes[0] == "remove" and {*themes[1].values()} <= {*avoid[1].values()}:
        themes = "keep", {}  # Leaving a theme out takes it off the list of wishes as well.
    if avoid[0] == "remove" and {*avoid[1].values()} <= {*(intent.themes or ())}:
        avoid = "keep", {}  # And asking for one ends leaving it out.
    limit = intent.max_minutes or intent.max_episodes
    length = ("", "keep", None, None)
    if intent.drop_limit:
        length = (message, "clear", None, None)
    elif limit:
        length = (message, "at_most", limit, "minutes" if intent.max_minutes else "episodes")
        assert lengths(text)
    return reading(channel=(message, intent.domain) if intent.domain else ("", "keep"), themes=themes, avoid=avoid, length=length)


def drill(question):
    """Anything but clever, and always the same: every way that an answer can go, for trying out the export."""
    turn = sum(map(ord, question["message"])) % 6
    return [reading(), reading("clarify", "unclear"), reading("feedback", work=(question["message"][:80], "save", 1)),
            Unavailable("timeout", sent=True), '{"kind": "search"}', reading(themes=("replace", {"没有说过的话": "科幻"}))][turn]
