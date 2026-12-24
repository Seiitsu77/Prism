"""Writes down what a parser makes of a file of messages. Nothing is carried out, stored or looked up.

    python -m tests.agent.evaluate_intents --cases cases.jsonl --out predictions.jsonl
    python -m tests.agent.evaluate_intents --cases cases.jsonl --out hybrid.jsonl --mode hybrid

Every line of the input is an object with `id`, `message` and `context`, which holds `filters`, `titles` and
`avoided`. The parser gets the message and those three. Anything else in a line is not even looked at, so
expected answers may be in the same file. Every id comes back once, in the same order:

    {"id": "a1", "intent": {"kind": "search", "themes": ["科幻"]}, "route": "rules", "reason": "complete", "elapsed_ms": 0.4}
    {"id": "a2", "error": "ValidationError"}

`rules` is what PRISM_INTENT_MODE=rules uses. `hybrid` also asks the model in the local Ollama, one message at a
time, and loads it first. If that fails there are no predictions, unless --without-model says that this is meant.
The summary at the end counts messages to which the model gave no usable answer as `unanswered`.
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
from app.agent.intents import IntentContext, intent_adapter
from app.agent.local_model import PORT, LocalModel, Unavailable
from app.agent.rules import RuleIntentParser
from app.schemas import Filters, Message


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


def predict(parser: RuleIntentParser | HybridIntentParser, case: dict[str, Any]) -> dict[str, Any]:
    try:
        message = _message.validate_python(case.get("message"))
        given = Context.model_validate(case.get("context"))
        context = IntentContext(given.filters, given.titles or (), given.avoided or ())
        start = perf_counter()
        if isinstance(parser, HybridIntentParser):
            decision = parser.decide(message, context)
            proposed, how = decision.intent, {"route": decision.route, "reason": decision.reason}
        else:
            proposed, how = parser.parse(message, context), {"route": "rules"}
        elapsed = telemetry.milliseconds(start)
        intent = intent_adapter.validate_python(proposed)
    except Exception as problem:  # The type alone, because the text of an error may quote the message.
        return {"error": type(problem).__name__}
    return {"intent": intent.model_dump(mode="json", exclude_none=True), **how, "elapsed_ms": elapsed}


def predictions(parser: RuleIntentParser | HybridIntentParser, cases: list[tuple[str, dict[str, Any]]]) -> Iterator[dict[str, Any]]:
    for name, case in cases:
        yield {"id": name, **predict(parser, case)}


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


def main(arguments: list[str] | None = None) -> None:
    options = argparse.ArgumentParser(prog="python -m tests.agent.evaluate_intents", description=__doc__.partition("\n")[0])
    options.add_argument("--cases", type=Path, required=True, help="JSONL with id, message and context")
    options.add_argument("--out", type=Path, required=True, help="where to write the predictions")
    options.add_argument("--mode", choices=("rules", "hybrid"), default="rules")
    options.add_argument("--timeout", type=int, choices=range(1, 61), default=8, metavar="SECONDS", help="like PRISM_INTENT_TIMEOUT_SECONDS")
    options.add_argument("--without-model", action="store_true", help="hybrid as it is while Ollama is not running")
    options.add_argument("--port", type=int, default=PORT, help=argparse.SUPPRESS)  # For tests.
    chosen = options.parse_args(arguments)
    if chosen.without_model and chosen.mode != "hybrid":
        options.error("--without-model needs --mode hybrid")
    if chosen.out.exists() and chosen.out.samefile(chosen.cases):
        options.error("--out would overwrite the cases")
    cases = read_cases(chosen.cases)

    parser: RuleIntentParser | HybridIntentParser = RuleIntentParser()
    if chosen.mode == "hybrid":
        model: Any = NoModel()
        if not chosen.without_model:
            model = LocalModel(chosen.timeout, port=chosen.port)
            try:
                model.load()
            except Unavailable as problem:
                raise SystemExit(f"The local model cannot be used: {problem}. Nothing was written.") from None
        parser = HybridIntentParser(model)

    lines = []
    with chosen.out.open("w", encoding="utf-8", newline="\n") as out:
        for line in predictions(parser, cases):
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
            lines.append(line)
    print(json.dumps({"mode": chosen.mode + ("-without-model" if chosen.without_model else ""), **summary(lines)}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
