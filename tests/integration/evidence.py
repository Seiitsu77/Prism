"""Which liked film a structured score rests on, found out without asking the recommendation module.

Tries each film alone, with what the others contribute left as it is. Too slow for the service, and good enough to
check the module's own answer, or to stand in for it where the module is still so old that it has no place for one.
"""
from collections import namedtuple
from copy import copy

from backend.domains import structured
from backend.domains.structured import Explanation, StructuredTaste

from app.personalization.strategies import KNOWN_EVIDENCE

# Not whether its version is known here: a new one has to be met as it is, and not hidden behind this.
ANSWERS = "reference_key" in Explanation._fields


def winner(taste, liked, item, explain=StructuredTaste.explain):
    found = explain(taste, item)
    for media in sorted(liked, key=lambda media: media.item_key):  # The order in which it breaks ties.
        alone = copy(taste)
        alone.interests = StructuredTaste([media]).interests
        if found.relevance and explain(alone, item)[:3] == found[:3]:
            return media.item_key
    return None


def stand_in(monkeypatch):
    """Lets an old module answer like the newer ones. Never touches one that answers by itself."""
    if ANSWERS:
        return
    named = namedtuple("Named", (*Explanation._fields, "reference_key"))
    start, explain = StructuredTaste.__init__, StructuredTaste.explain

    def remember(self, liked):
        self.liked = tuple(liked)
        start(self, self.liked)

    monkeypatch.setattr(StructuredTaste, "__init__", remember)
    monkeypatch.setattr(StructuredTaste, "explain", lambda self, item: named(
        *explain(self, item), winner(self, self.liked, item, explain)))
    monkeypatch.setattr(structured, "EVIDENCE_VERSION", KNOWN_EVIDENCE[-1], raising=False)
