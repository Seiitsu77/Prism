"""Writes down what a parser makes of a file of messages. Nothing is carried out, stored or looked up.

    python -m tests.agent.evaluate_intents --cases cases.jsonl --out predictions.jsonl
    python -m tests.agent.evaluate_intents --cases cases.jsonl --out hybrid.jsonl --mode hybrid

Every line of the input is an object with `id`, `message` and `context`, which holds `filters`, `titles` and
`avoided`. The parser gets the message and those three. Anything else in a line is not even looked at, so
expected answers may be in the same file. Every id comes back once, in the same order:

    {"id": "a1", "intent": {"kind": "search", "themes": ["科幻"]}, "route": "rules", "reason": "complete", "elapsed_ms": 0.4}
    {"id": "a2", "error": "ValidationError"}

    python -m tests.agent.evaluate_intents --cases cases.jsonl --out with.jsonl --mode llm_first --diagnostics with.details.jsonl

`rules` is what PRISM_INTENT_MODE=rules uses. `hybrid` also asks the model in the local Ollama, one message at a
time, and loads it first. If that fails there are no predictions, unless --without-model says that this is meant.
The summary at the end counts messages to which the model gave no usable answer as `unanswered`.

`llm_first` asks the model about every message, together with the context, or without it for --without-context. Here
the rules never step in for the model, unlike in the application: a message without an answer is a question. What
the model proposed goes to files of their own, because the predictions only hold what the checks left of it:

    --diagnostics  whether the model was asked, what it proposed, and what became of that
    --proposals    the proposals as if nobody had checked them, in the form of predictions

--drill answers by a fixed table instead of a model. It is for trying out the export, and its scores mean nothing.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from statistics import quantiles
from time import perf_counter
from typing import Any

from pydantic import BaseModel, ConfigDict, TypeAdapter

from app import telemetry
from app.agent.hybrid import HybridIntentParser
from app.agent.checks import Doubt
from app.agent.intents import ClarifyIntent, IntentContext, intent_adapter
from app.agent.llm_first import Judgement, LlmFirstIntentParser
from app.agent.local_model import PORT, LocalModel, Unavailable
from app.agent.questions import UNCLEAR
from app.agent.reading import MODEL_CONTEXT
from app.agent.rules import RuleIntentParser
from app.agent.verify import meant
from app.schemas import Filters, Message
from tests.agent.scripted import Scripted, drill

Parser = RuleIntentParser | HybridIntentParser | LlmFirstIntentParser


class Context(BaseModel):
    model_config = ConfigDict(extra="ignore")

    filters: Filters
    titles: tuple[str, ...] | None = None
    avoided: tuple[str, ...] | None = None


_message = TypeAdapter(Message)


class NoModel:
    def propose(self, message: str) -> Any:
        raise Unavailable("off")


def read_cases(path: Path) -> list[tuple[str, dict[str, Any]]]:
    """All lines, each with an id of its own. Without one a prediction could not be told from another."""
    cases = {}
    for number, line in enumerate(path.read_text("utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            case = json.loads(line)
        except ValueError:
            raise SystemExit(f"Line {number} is not JSON.") from None
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]:
            raise SystemExit(f"Line {number} has no id.")
        if case["id"] in cases:
            raise SystemExit(f"Line {number} repeats an id.")
        cases[case["id"]] = case
    return list(cases.items())


def predict(parser: Parser, case: dict[str, Any], details: dict[str, Any] | None = None) -> dict[str, Any]:
    """What to write down for one case. `details` is filled with what a model proposed."""
    try:
        message = _message.validate_python(case.get("message"))
        given = Context.model_validate(case.get("context"))
        context = IntentContext(given.filters, given.titles or (), given.avoided or ())
        start = perf_counter()
        if isinstance(parser, RuleIntentParser):
            proposed, how = parser.parse(message, context), {"route": "rules"}
        else:
            decision = parser.decide(message, context)
            proposed, how = decision.intent, {"route": decision.route, "reason": decision.reason}
        elapsed = telemetry.milliseconds(start)
        intent = intent_adapter.validate_python(proposed)
        if details is not None and isinstance(parser, LlmFirstIntentParser):
            details.update(_details(decision, context, elapsed))
    except Exception as problem:  # The type alone, because the text of an error may quote the message.
        return {"error": type(problem).__name__}
    return {"intent": intent.model_dump(mode="json", exclude_none=True), **how, "elapsed_ms": elapsed}


def _details(judgement: Judgement, context: IntentContext, elapsed: float) -> dict[str, Any]:
    """Three things apart: whether the model was asked, what it proposed, and what became of it. Nothing is ever written here."""
    proposal = judgement.proposal
    outcome = {"model": "accepted", "rejected": "asked_back" if judgement.reason == "asked" else "rejected",
               "fallback": "fallback", "guard": "not_asked"}[judgement.route]
    raw: dict[str, Any] = {"intent": ClarifyIntent(question=UNCLEAR).model_dump(mode="json"), "route": judgement.route, "reason": judgement.reason}
    if proposal:
        try:
            raw = {"intent": meant(proposal, context).model_dump(mode="json", exclude_none=True), "route": "model", "reason": "proposed"}
        except Doubt as doubt:
            raw = {"error": f"no_such_operation_{doubt.reason}", "route": "model", "reason": "proposed"}
    return {"diagnostics": {"asked": judgement.asked, "outcome": outcome, "reason": judgement.reason, "proposed": proposal.kind if proposal else None,
                            "kind": judgement.intent.kind, "reading": proposal.model_dump(mode="json") if proposal else None},
            "proposal": {**raw, "elapsed_ms": elapsed}}


def predictions(parser: Parser, cases: list[tuple[str, dict[str, Any]]], details: list[dict[str, Any]] | None = None) -> Iterator[dict[str, Any]]:
    for name, case in cases:
        found: dict[str, Any] = {}
        line = {"id": name, **predict(parser, case, found)}
        if details is not None:
            details.append(found)
        yield line


def summary(lines: list[dict[str, Any]]) -> dict[str, Any]:
    def middle(times: list[float]) -> dict[str, float]:
        cuts = quantiles(times, n=20, method="inclusive") if len(times) > 1 else times * 19
        return {"p50_ms": round(cuts[9], 1), "p95_ms": round(cuts[18], 1), "max_ms": round(max(times), 1)}

    times = [line["elapsed_ms"] for line in lines if "error" not in line]
    asked = [line["elapsed_ms"] for line in lines if line.get("route") in ("model", "rejected")]
    return {"cases": len(lines), "errors": len(lines) - len(times), "kinds": Counter(line["intent"]["kind"] for line in lines if "intent" in line),
            "unanswered": sum(line.get("route") == "fallback" for line in lines),
            "routes": Counter(f"{line['route']}/{line['reason']}" if "reason" in line else line["route"] for line in lines if "route" in line),
            **({"all": middle(times)} if times else {}), **({"with_model": middle(asked)} if asked else {})}


def outcomes(details: list[dict[str, Any]]) -> dict[str, Any]:
    """How many questions went to the model, and what came of them. Proposed writes are counted before the checks."""
    rows = [row["diagnostics"] for row in details if row]
    writes = [row for row in rows if row["proposed"] in ("feedback", "undo")]
    return {"asked": sum(row["asked"] for row in rows), "proposals": sum(row["proposed"] is not None for row in rows),
            **{name: sum(row["outcome"] == name for row in rows) for name in ("accepted", "asked_back", "rejected", "fallback", "not_asked")},
            "proposed_writes": len(writes), "proposed_writes_accepted": sum(row["outcome"] == "accepted" for row in writes)}


def local_model(timeout: int, port: int, **options: Any) -> LocalModel:
    """The model, loaded. There are no predictions without it."""
    model = LocalModel(timeout, port=port, **options)
    try:
        model.load()
    except Unavailable as problem:
        raise SystemExit(f"The local model cannot be used: {problem}. Nothing was written.") from None
    return model


def write_lines(path: Path, lines: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), "utf-8", newline="\n")


def rows(lines: list[dict[str, Any]], details: list[dict[str, Any]], part: str) -> list[dict[str, Any]]:
    """The `diagnostics` or the `proposal` of every case. One that could not be read has none, and keeps its place."""
    return [{"id": line["id"], **found.get(part, {"error": line.get("error")})} for line, found in zip(lines, details, strict=True)]


def main(arguments: list[str] | None = None) -> None:
    options = argparse.ArgumentParser(prog="python -m tests.agent.evaluate_intents", description=__doc__.partition("\n")[0])
    options.add_argument("--cases", type=Path, required=True, help="JSONL with id, message and context")
    options.add_argument("--out", type=Path, required=True, help="where to write the predictions")
    options.add_argument("--mode", choices=("rules", "hybrid", "llm_first"), default="rules")
    options.add_argument("--timeout", type=int, choices=range(1, 61), default=8, metavar="SECONDS", help="like PRISM_INTENT_TIMEOUT_SECONDS")
    options.add_argument("--without-model", action="store_true", help="hybrid as it is while Ollama is not running")
    options.add_argument("--without-context", action="store_true", help="llm_first with nothing but the message")
    options.add_argument("--drill", action="store_true", help="llm_first with fixed answers instead of a model")
    options.add_argument("--diagnostics", type=Path, help="llm_first: where to write what the model proposed, and what became of it")
    options.add_argument("--proposals", type=Path, help="llm_first: where to write the proposals as unchecked predictions")
    options.add_argument("--port", type=int, default=PORT, help=argparse.SUPPRESS)  # For tests.
    chosen = options.parse_args(arguments)
    if chosen.without_model and chosen.mode != "hybrid":
        options.error("--without-model needs --mode hybrid")
    if chosen.mode != "llm_first" and (chosen.without_context or chosen.drill or chosen.diagnostics or chosen.proposals):
        options.error("--without-context, --drill, --diagnostics and --proposals need --mode llm_first")
    files = [path.resolve() for path in (chosen.cases, chosen.out, chosen.diagnostics, chosen.proposals) if path]
    if len(files) != len({*files}) or chosen.out.exists() and chosen.out.samefile(chosen.cases):
        options.error("--out would overwrite the cases, or two files are the same")
    cases = read_cases(chosen.cases)

    parser: Parser = RuleIntentParser()
    if chosen.mode == "hybrid":
        parser = HybridIntentParser(NoModel() if chosen.without_model else local_model(chosen.timeout, chosen.port))
    elif chosen.mode == "llm_first":
        provider: Any = Scripted(drill) if chosen.drill else local_model(chosen.timeout, chosen.port, context=MODEL_CONTEXT)
        parser = LlmFirstIntentParser(provider, with_context=not chosen.without_context, rules_without_model=False)

    details: list[dict[str, Any]] = []
    lines = [*predictions(parser, cases, details)]
    write_lines(chosen.out, lines)
    for path, part in ((chosen.diagnostics, "diagnostics"), (chosen.proposals, "proposal")):
        if path:
            write_lines(path, rows(lines, details, part))
    name = chosen.mode + "-without-model" * chosen.without_model + "-without-context" * chosen.without_context + "-drill" * chosen.drill
    print(json.dumps({"mode": name, **summary(lines), **({"model": outcomes(details)} if chosen.mode == "llm_first" else {})}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
