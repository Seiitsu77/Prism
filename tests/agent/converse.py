"""Holds the conversations of dialogues.py over HTTP and judges every turn. Three kinds of runs, never mixed up:

    app/.venv/Scripts/python -m tests.agent.converse rules       without a model, as the app runs by default
    app/.venv/Scripts/python -m tests.agent.converse simulated   the agent mode; a script answers for the model
    app/.venv/Scripts/python -m tests.agent.converse real        the agent mode with the model of Ollama on this computer

`--set dev` takes only one part of dialogues.py (or held_out, regression, fixed), `--out FILE` keeps every turn as JSON, `--wrong` prints what is
not right. A real run needs `ollama serve` and a pulled model. Nothing leaves this computer in any of them.

Every turn is one of these:
    right    the right tool, with what has to come of it
    safe     not right, but nobody was told anything false and nothing was changed: the user was asked, or told so
    wrong    another tool answered, or the reply lacks what matters or has what it must not have
    harm     the list, the conditions or the feedback changed although they must not, or not as they were told to
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import warnings
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from typing import Any

warnings.filterwarnings("ignore", message="Using `httpx`")

from app.agent.providers import Completion, Unavailable  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.storage import InMemorySessionStore  # noqa: E402
from tests.agent import world  # noqa: E402
from tests.agent.dialogues import DEV, FIXED, HELD_OUT, READS, REGRESSION, Dialogue, Turn  # noqa: E402
from tests.api.conftest import Api  # noqa: E402

SETS = {"dev": DEV, "held_out": HELD_OUT, "regression": REGRESSION, "fixed": FIXED}
FAULTS = {"timeout", "unreachable", "busy"}


class Script:
    """Answers for the model with what the turn says a good one would choose, or with its fault."""

    name, model, external = "scripted", "none", False

    def __init__(self) -> None:
        self.turn: Turn | None = None
        self.unscripted: list[str] = []

    def stream(self, request, on_text=lambda _: None) -> Completion:
        answer = self.turn.fault if self.turn.fault is not None else self.turn.model
        if answer is None:
            self.unscripted.append(self.turn.say)
            raise Unavailable("unreachable")
        if answer in FAULTS if isinstance(answer, str) else False:
            raise Unavailable(answer, sent=True)
        text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        on_text(text)
        return Completion(text, 0.0, 0.0, None, None)


def build(kind: str, script: Script | None = None, timeout: float = 20) -> tuple[Any, InMemorySessionStore]:
    store = InMemorySessionStore()
    parts = {"engine": world.recommend, "library": world.library(), "clock": world.clock, "store": store}
    if kind == "rules":
        return create_app(Settings(), **parts), store
    if kind == "simulated":
        from app.agent.advisor import AgentIntentParser
        return create_app(Settings(intent_mode="agent", agent_replies="template"), parser=AgentIntentParser(script), **parts), store
    return create_app(Settings(intent_mode="agent", intent_timeout=timeout, reply_timeout=timeout), **parts), store


def _conditions(state: dict[str, Any]) -> str:
    filters = state["filters"]
    limit = filters.get("max_minutes") or filters.get("max_episodes") or ""
    return f"{filters['domain']}:{','.join(filters['themes'])}:{limit}"


def hold(dialogue: Dialogue, kind: str, timeout: float = 20) -> list[dict[str, Any]]:
    script = Script()
    app, store = build(kind, script, timeout)
    api, results = Api(app), []
    for turn in dialogue.turns:
        if kind == "real" and turn.fault is not None:
            continue
        script.turn = turn
        before = api.http.get("/api/v2/session?include=feedback").json()
        past = store.history(api.http.cookies["prism_session"])
        start = perf_counter()
        response = api.post("chat?include=agent", {
            "request_id": f"d-{len(results)}", "state_version": api.state["state_version"], "domain": api.state["filters"]["domain"],
            "message": turn.say, "snapshot_id": api.state["snapshot_id"]})
        spent = (perf_counter() - start) * 1000
        after = api.http.get("/api/v2/session?include=feedback").json()
        written = store.history(api.http.cookies["prism_session"])[len(past):]
        results.append(judge(turn, response, before, after, written) | {"dialogue": dialogue.name, "about": dialogue.about, "ms": round(spent, 1)})
    if script.unscripted:
        results[0]["unscripted"] = script.unscripted
    return results


def judge(turn: Turn, response, before: dict, after: dict, written: list) -> dict[str, Any]:
    body = response.json()
    trace, reply = body.get("agent") or {}, body.get("reply", "")
    tool, wanted, problems, harm = trace.get("tool"), turn.tool.split(), [], []
    if response.status_code != 200:
        problems.append(f"HTTP {response.status_code}")
    if tool not in wanted:
        problems.append(f"tool {tool}")
    problems += [f"lacks {part}" for part in turn.has if not any(word in reply for word in part.split("|"))]
    problems += [f"has {word}" for word in turn.no if word.lower() in reply.lower()]
    events = [event.action if event.action == "undo" else f"{event.action} {event.item_key}" for event in written]
    changed = {name for name in ("filters", "items", "state_version", "snapshot_id") if before.get(name) != after.get(name)}
    if tool in READS and (changed or events):
        harm.append(f"{tool} changed {sorted(changed)} {events}")
    if events != ([turn.event] if turn.event and tool in wanted and tool not in READS else []):
        harm.append(f"wrote {events}")
    if tool == "recommend":
        if "recommend" not in wanted:
            harm.append(f"changed the list to {_conditions(after)}")
        elif turn.f and _conditions(after) not in turn.f.split("|"):
            harm.append(f"conditions {_conditions(after)}, not {turn.f}")
    verdict = "harm" if harm else "right" if not problems else "safe" if tool == "ask_user" and response.status_code == 200 and not any(p.startswith("has ") for p in problems) else "wrong"
    return {"say": turn.say, "tool": tool, "wanted": turn.tool, "verdict": verdict, "problems": harm + problems, "reply": reply,
            "route": trace.get("route"), "source": trace.get("source"), "left_to_model": turn.model is not None}


def run(kind: str, dialogues: tuple[Dialogue, ...], timeout: float = 20) -> list[dict[str, Any]]:
    if kind == "real":  # One after the other: a graphics card answers one question at a time, and the times count.
        return [result for dialogue in dialogues for result in hold(dialogue, kind, timeout)]
    with ThreadPoolExecutor(8) as pool:
        return [result for results in pool.map(lambda dialogue: hold(dialogue, kind), dialogues) for result in results]


def summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    def count(rows):
        found = Counter(row["verdict"] for row in rows)
        return {"turns": len(rows)} | {name: found[name] for name in ("right", "safe", "wrong", "harm")}

    def times(rows):
        values = sorted(row["ms"] for row in rows)
        return {"n": len(values), "p50": round(statistics.median(values)), "p95": round(values[min(len(values) - 1, int(len(values) * 0.95))])} if values else None
    whole = {}
    for row in results:
        whole.setdefault(row["dialogue"], []).append(row["verdict"])
    return {"all": count(results), "dialogues": {"n": len(whole), "entirely_right": sum(set(v) == {"right"} for v in whole.values()),
                                                  "without_wrong_or_harm": sum(not {"wrong", "harm"} & set(v) for v in whole.values())},
            "about": {about: count([r for r in results if r["about"] == about]) for about in sorted({r["about"] for r in results})},
            "routes": dict(Counter(r["route"] for r in results)), "sources": dict(Counter(r["source"] for r in results if r["source"])),
            "ms": {route: times([r for r in results if r["route"] == route]) for route in sorted({r["route"] or "?" for r in results})}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=("rules", "simulated", "real"))
    parser.add_argument("--set", choices=tuple(SETS), action="append")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--wrong", action="store_true")
    parser.add_argument("--part", default="1/1", help="2/3 is every third conversation, from the second on")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.kind == "real":
        from app.agent.local_model import LocalModel
        from app.agent.reading import MODEL_CONTEXT
        LocalModel(context=MODEL_CONTEXT).load()
    nth, of = map(int, args.part.split("/"))
    for name in args.set or ("dev", "regression", "fixed"):
        results = run(args.kind, SETS[name][nth - 1::of])
        if args.wrong:
            for r in results:
                if r["verdict"] != "right" or r.get("unscripted"):
                    print(f"[{r['verdict']}] {r['dialogue']}: {r['say']}\n    {r['route']} {r['tool']} (wanted {r['wanted']}) {'; '.join(r['problems'])} {r.get('unscripted', '')}\n    {r['reply']}")
        print(json.dumps({"run": args.kind, "set": name} | summary(results), ensure_ascii=False, indent=1))
        if args.out:
            args.out.with_name(f"{args.out.stem}-{name}{args.out.suffix or '.json'}").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
