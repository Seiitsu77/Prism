"""The model reads every message first, and sees what is on the screen. PRISM_INTENT_MODE=llm_first

No rule decides beforehand what a message is about. What the model has read then has to pass verify.py, and feedback
has to be found by the rules on their own as well. Three things are kept apart: the reading (what the model
proposes), the intent (what is left of it after the checks), and the write, which only app/service.py does.

Without an answer from the model the rules may still carry out a search that they understand to the last word.
They never record feedback in its place. The buttons for that do not come through here.
"""
from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

from app import telemetry
from app.agent import reading as readings
from app.agent import verify
from app.agent.checks import Doubt
from app.agent.hybrid import Decision, HybridIntentParser, Intent
from app.agent.intents import ClarifyIntent, IntentContext, SearchIntent
from app.agent.providers import Provider, Unavailable
from app.agent.questions import NOT_UNDERSTOOD_NOW, TOO_LONG, UNCLEAR
from app.agent.reading import Reading


class _NoModel:
    def propose(self, message: str):
        raise Unavailable("off")


@dataclass(frozen=True)
class Judgement(Decision):
    """A decision, and what the model had proposed. The proposal quotes the message, so it is never logged."""

    proposal: Reading | None = None
    asked: bool = False  # Whether a question was sent to the model.


class LlmFirstIntentParser:
    """`with_context` and `rules_without_model` are for comparisons. The application leaves both as they are."""

    def __init__(self, provider: Provider, *, with_context: bool = True, rules_without_model: bool = True) -> None:
        self._provider = provider
        self._with_context = with_context
        self._rules = HybridIntentParser(_NoModel()) if rules_without_model else None

    def parse(self, message: str, context: IntentContext) -> Intent:
        start = perf_counter()
        judgement = self.decide(message, context)
        telemetry.intent(judgement.route, judgement.reason, judgement.intent.kind, telemetry.milliseconds(start), judgement.model_ms,
                         proposed=judgement.proposal.kind if judgement.proposal else None)
        return judgement.intent

    def decide(self, message: str, context: IntentContext) -> Judgement:
        if len(message) > readings.LONGEST_MESSAGE:
            return Judgement(ClarifyIntent(question=TOO_LONG), "guard", "too_long")
        start = perf_counter()
        try:
            proposal = readings.read(self._provider.complete(readings.request(message, context.for_model(self._provider) if self._with_context else None)))
        except Unavailable as problem:
            return Judgement(self._without_model(message, context), "fallback", str(problem), telemetry.milliseconds(start), asked=problem.sent)
        spent = telemetry.milliseconds(start)
        try:
            return Judgement(verify.verified(proposal, message, context), "model", "accepted", spent, proposal, True)
        except Doubt as doubt:
            return Judgement(ClarifyIntent(question=doubt.question), "rejected", doubt.reason, spent, proposal, True)

    def _without_model(self, message: str, context: IntentContext) -> Intent:
        if self._rules is None:
            return ClarifyIntent(question=UNCLEAR)
        intent = self._rules.decide(message, context).intent
        return intent if isinstance(intent, (SearchIntent, ClarifyIntent)) else ClarifyIntent(question=NOT_UNDERSTOOD_NOW)
