"""Does it help the model to see what is on the screen? Both groups of the frozen cases, once each.

    python -m tests.agent.compare_context --out tests/ml/.cache/3b-run1

Everything but the context is the same: the model, the instructions, the examples, the form of the answer and the
parameters. The model gets neither the id of a case nor its group nor the expected answer. The rules do not step in
for it, so a message without an answer from the model counts as a question.

The new folder gets two files of predictions, one line per case on what the model proposed, the proposals as if
nobody had checked them, the reports of tests.ml.dialog_eval and a summary. The summary holds totals and no case.
All of it stays on this computer: `tests/ml/.cache` is not in Git.

--drill answers by a fixed table and needs no model. Its scores mean nothing.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from app.agent.intents import IntentContext
from app.agent.llm_first import LlmFirstIntentParser
from app.agent.local_model import MODEL, PORT
from app.agent.reading import MODEL_CONTEXT
from app.schemas import make_filters
from tests.agent.evaluate_intents import local_model, outcomes, predictions, read_cases, rows, summary, write_lines
from tests.agent.scripted import Scripted, drill
from tests.ml import dialog_eval

GROUPS = {"message_only": False, "with_context": True}


def group(provider: Any, cases: list[tuple[str, dict[str, Any]]], with_context: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    parser = LlmFirstIntentParser(provider, with_context=with_context, rules_without_model=False)
    # One sentence that is no case, so that the first case does not pay for reading the instructions.
    parser.decide("随便看看", IntentContext(make_filters("anime", []), ("甲", "乙")))
    details: list[dict[str, Any]] = []
    return [*predictions(parser, cases, details)], details


def scores(report: dict[str, Any]) -> dict[str, Any]:
    return {name: {key: part[key] for key in ("n", "left_correct", "right_correct", "improved", "regressed")} for name, part in report["groups"].items()}


def main(arguments: list[str] | None = None) -> dict[str, Any]:
    options = argparse.ArgumentParser(prog="python -m tests.agent.compare_context", description=__doc__.split("\n")[0])
    options.add_argument("--out", type=Path, required=True, help="a new folder")
    options.add_argument("--timeout", type=int, default=8, help="seconds for one answer, as in PRISM_INTENT_TIMEOUT")
    options.add_argument("--port", type=int, default=PORT, help="where Ollama listens on this computer")
    options.add_argument("--drill", action="store_true", help="fixed answers instead of a model")
    chosen = options.parse_args(arguments)
    if chosen.out.exists():
        options.error("--out exists already. Every run gets a folder of its own")

    cases = read_cases(dialog_eval.CASES)
    provider = Scripted(drill) if chosen.drill else local_model(chosen.timeout, chosen.port, context=MODEL_CONTEXT)
    chosen.out.mkdir(parents=True)
    result: dict[str, Any] = {"model": None if chosen.drill else MODEL, "timeout_s": chosen.timeout}
    for name, with_context in GROUPS.items():
        lines, details = group(provider, cases, with_context)
        write_lines(chosen.out / f"{name}.jsonl", lines)
        write_lines(chosen.out / f"{name}.proposals.jsonl", rows(lines, details, "proposal"))
        write_lines(chosen.out / f"{name}.details.jsonl", rows(lines, details, "diagnostics"))
        totals = summary(lines)
        result[name] = {**outcomes(details), "errors": totals["errors"], "routes": totals["routes"], **totals["all"]}
    for kind, ending in (("verified", ""), ("proposed", ".proposals")):
        report = dialog_eval.compare(dialog_eval.CASES, *(chosen.out / f"{name}{ending}.jsonl" for name in GROUPS))
        (chosen.out / f"report-{kind}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8", newline="\n")
        result[kind] = {"groups": scores(report), "wrong_write_proposals": {name: report[side]["wrong_write_proposals"] for side, name in zip(("left", "right"), GROUPS)}}
    text = json.dumps(result, ensure_ascii=False, indent=2)
    (chosen.out / "summary.json").write_text(text + "\n", "utf-8", newline="\n")
    print(text)
    return result


if __name__ == "__main__":
    main()
