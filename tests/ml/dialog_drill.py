"""Generate artificial parser outputs for checking the scorer. Never model predictions."""

import argparse
import json
from pathlib import Path

from tests.ml.dialog_eval import LIMIT, load_cases

CLARIFY = {"kind": "clarify", "question": "请再说明一下？"}


def oracle(case):
    expected = case["expected"]
    if expected["kind"] == "clarify":
        return CLARIFY
    if expected["kind"] == "feedback":
        return expected
    fields = expected["filters"]
    intent = dict(kind="search", **fields, avoid=expected["avoided"])
    field = LIMIT[fields["domain"]]
    if field not in fields and field in case["context"]["filters"]:
        intent["drop_limit"] = field
    return intent


def drill():
    perfect = {c["id"]: {"id": c["id"], "intent": oracle(c)} for c in load_cases()}
    clarify = {key: {"id": key, "intent": CLARIFY} for key in perfect}
    left = perfect.copy()
    right = perfect.copy()

    def change(rows, key, **intent):
        rows[key] = {"id": key, "intent": intent}

    # Fixed paired transitions, including a shared outage and a regression.
    change(left, "P001", kind="search", themes=["科幻"])  # missing duration
    change(left, "P011", kind="search", domain="movie", max_episodes=12, max_minutes=120)
    change(left, "P061", kind="feedback", action="watched", ordinal=1)
    change(left, "P081", kind="feedback", action="save", ordinal=2)
    left["P004"] = right["P004"] = {"id": "P004", "error": "synthetic_timeout"}
    change(right, "P005", kind="search", themes=["科幻"], max_minutes=89)
    change(right, "P066", kind="feedback", action="save", ordinal=1)
    change(right, "P090", kind="undo")
    # Positive equivalence controls.
    change(right, "P036", kind="search", max_minutes=100)
    change(right, "P051", kind="search", themes=["历史"])
    change(right, "P072", kind="feedback", action="save", ordinal=-1)
    return {"perfect": list(perfect.values()), "clarify": list(clarify.values()),
            "left": list(left.values()), "right": list(reversed(right.values()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory for four artificial JSONL files")
    directory = parser.parse_args().directory
    streams = drill()
    directory.mkdir(parents=True, exist_ok=False)
    for label, rows in streams.items():
        with (directory / f"{label}.jsonl").open("x", encoding="utf-8", newline="\n") as out:
            for row in rows:
                out.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    print("Synthetic drill only. No parser, database, or model was run.")


if __name__ == "__main__":
    main()
