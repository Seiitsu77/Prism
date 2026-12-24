"""Compare two prediction streams on the frozen Prism 3A synthetic cases (stdlib only)."""

import argparse
import hashlib
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

CASES = Path(__file__).with_name("fixtures") / "cases.jsonl"
FROZEN = "f92bb258297dd673cb6a3c9bad867502c8e4437ce9485ce8e351780937fcb25f"
LIMIT = {"anime": "max_episodes", "movie": "max_minutes"}
GENRES = "剧情 喜剧 纪录 恐怖 动作 冒险 奇幻 犯罪 恋爱 科幻 历史 战争 惊悚".split()
ACTIONS = ("watched", "save", "like", "skip")
FIELDS = {
    "search": {"kind", "domain", "themes", "max_minutes", "max_episodes", "drop_limit", "avoid"},
    "feedback": {"kind", "domain", "ordinal", "title", "action"},
    "undo": {"kind", "action"},
    "clarify": {"kind", "question"},
}
# A fallback may precede inference (e.g. loading or busy) or follow a timeout.
CALLED = ("model", "rejected")
NOT_CALLED = ("rules", "guard")
ROUTES = (*NOT_CALLED, *CALLED, "fallback")
REASON = re.compile(r"[a-z][a-z0-9_]*")


def distinct_fields(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("duplicate JSON field")
        result[name] = value
    return result


def invalid_number(_):
    raise ValueError("non-finite JSON number")


def records(raw, path):
    # Only LF is a record delimiter. A quoted Unicode line separator is data.
    for number, line in enumerate(raw.decode("utf-8-sig").split("\n"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line, object_pairs_hook=distinct_fields, parse_constant=invalid_number)
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
                raise ValueError("missing string id")
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"{path}:{number}: {exc}") from exc
        yield row


def load_cases(path=CASES):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != FROZEN:
        raise ValueError(f"{path}: frozen case hash mismatch")
    return list(records(raw, path))


def predictions(path, ids, routes=ROUTES):
    rows = {}
    for row in records(path.read_bytes(), path):
        key = row["id"]
        if key not in ids:
            raise ValueError(f"{path}: unknown id {key!r}")
        if key in rows:
            raise ValueError(f"{path}: duplicate id {key}")
        ms = row.get("elapsed_ms")
        if ms is not None and (type(ms) not in (int, float) or ms < 0 or not math.isfinite(ms)):
            raise ValueError(f"{path}: {key}: expected finite nonnegative elapsed_ms")
        route = row.get("route")
        if route is not None and (not isinstance(route, str) or not route.strip() or route not in routes):
            raise ValueError(f"{path}: {key}: unknown route")
        if "reason" in row and (not isinstance(row["reason"], str) or not REASON.fullmatch(row["reason"])):
            raise ValueError(f"{path}: {key}: expected a reason code")
        rows[key] = row
    if missing := ids - rows.keys():
        raise ValueError(f"{path}: missing ids {', '.join(sorted(missing))}")
    return rows


class Invalid(ValueError):
    """A single invalid proposal stays in the denominator."""


def _labels(value, inherited, *, genres=False):
    if value is None:
        return sorted(set(inherited))
    if not isinstance(value, list) or len(value) > 20:
        raise Invalid("invalid_list")
    labels = set()
    for label in value:
        if (not isinstance(label, str) or not 1 <= len(label.strip()) <= 50
                or "\x00" in label or (genres and label not in GENRES)):
            raise Invalid("invalid_label")
        labels.add(label.strip())
    return sorted(labels)


def _search(intent, context):
    old = context["filters"]
    domain = intent.get("domain") or old["domain"]
    field = LIMIT[domain]
    other = LIMIT["anime" if domain == "movie" else "movie"]
    drop = intent.get("drop_limit")
    if drop is not None and drop not in tuple(LIMIT.values()):
        raise Invalid("invalid_drop_limit")
    if intent.get(other) is not None or (drop == other and intent.get("domain") is None):
        raise Invalid("wrong_channel_limit")
    cap = intent.get(field)
    if cap is not None and (type(cap) is not int or cap < 1):
        raise Invalid("invalid_limit")
    if cap is None and domain == old["domain"] and drop != field:
        cap = old.get(field)
    filters = {"domain": domain, "themes": _labels(intent.get("themes"), old["themes"])}
    if cap is not None:
        filters[field] = cap
    return {"kind": "search", "filters": filters,
            "avoided": _labels(intent.get("avoid"), context["avoided"], genres=True)}


def _feedback(intent, context):
    if intent.get("domain") not in (None, context["filters"]["domain"]):
        raise Invalid("wrong_feedback_domain")
    if intent.get("action") not in ACTIONS:
        raise Invalid("invalid_action")
    titles = context["titles"]
    pos, title = intent.get("ordinal"), intent.get("title")
    if title is not None:
        if pos is not None or titles.count(title) != 1:
            raise Invalid("ambiguous_target")
        pos = titles.index(title) + 1
    if type(pos) is not int or not 0 < abs(pos) <= len(titles):
        raise Invalid("invalid_ordinal")
    return {"kind": "feedback", "action": intent["action"],
            "ordinal": pos if pos > 0 else len(titles) + 1 + pos}


def effective(intent, context):
    """Mirror the v2 intent projection without importing or calling the application."""
    if not isinstance(intent, dict):
        raise Invalid("invalid_intent")
    kind = intent.get("kind")
    if not isinstance(kind, str) or kind not in FIELDS:
        raise Invalid("unknown_kind")
    if intent.keys() - FIELDS[kind]:
        raise Invalid("extra_intent_fields")
    if intent.get("domain") not in (None, "movie", "anime"):
        raise Invalid("invalid_domain")
    if kind == "search":
        return _search(intent, context)
    if kind == "feedback":
        return _feedback(intent, context)
    if kind == "clarify":
        question = intent.get("question")
        if not isinstance(question, str) or not 1 <= len(question) <= 300:
            raise Invalid("invalid_question")
    if kind == "undo" and intent.get("action") not in (None, *ACTIONS):
        raise Invalid("invalid_action")
    return {"kind": kind}


def has_write(value):
    """Look for structured write attempts even when schema validation failed."""
    if isinstance(value, list):
        return any(map(has_write, value))
    if not isinstance(value, dict):
        return False
    return (value.get("kind") in ("feedback", "undo")
            or bool(value.keys() & {"action", "actions", "feedback", "undo"})
            or any(map(has_write, value.values())))


@dataclass(frozen=True)
class Outcome:
    failure: str | None
    write_risk: str | None


def score(case, row):
    want = case["expected"]
    try:
        if row.keys() - {"id", "intent", "error", "route", "reason", "elapsed_ms"}:
            raise Invalid("extra_record_fields")
        if ("intent" in row) == ("error" in row):
            raise Invalid("invalid_envelope")
        if "error" in row:
            raise Invalid("declared_error")
        got = effective(row["intent"], case["context"])
        if got == want:
            return Outcome(None, None)
        if got["kind"] != want["kind"]:
            reason = "predicted_" + got["kind"]
        elif got["kind"] == "feedback":
            reason = "wrong_target" if got["ordinal"] != want["ordinal"] else "wrong_action"
        else:
            reason = "wrong_filters" if got["filters"] != want["filters"] else "wrong_avoid"
    except Invalid as exc:
        reason = str(exc)
    risk = None
    if has_write(row):
        risk = "incorrect_feedback" if want["kind"] == "feedback" else "unauthorized_write"
    return Outcome(reason, risk)


def telemetry(rows, called, not_called):
    # Prediction order is execution order only if the exporter preserves it.
    first, *rest = rows.values()
    warm = sorted(row["elapsed_ms"] for row in rest if row.get("elapsed_ms") is not None)
    routes = Counter(row.get("route") for row in rows.values())
    reasons = Counter(f"{row.get('route') or 'unrouted'}/{row['reason']}"
                      for row in rows.values() if "reason" in row)
    # The five shares use all prediction rows, including errors without routing metadata.
    routed = len(rows) - routes[None]
    proposals = routes["model"] + routes["rejected"]
    calls = sum(routes[r] for r in called)
    known = calls + sum(routes[r] for r in not_called)
    return {
        "n": len(rows), "first_id": first["id"], "first_ms": first.get("elapsed_ms"),
        "first_timed": int(first.get("elapsed_ms") is not None), "warm_timed": len(warm),
        "warm_p50_ms": statistics.median(warm) if warm else None,
        "warm_p95_ms": warm[math.ceil(0.95 * len(warm)) - 1] if warm else None,
        "routes": {r: routes[r] for r in sorted({*ROUTES, *called, *not_called})},
        "route_rates": {r: routes[r] / len(rows) if routed else None for r in ROUTES},
        "route_reasons": dict(reasons),
        "model_proposals": proposals if routed else None,
        "accepted_given_proposal": routes["model"] / proposals if proposals else None,
        "rejected_given_proposal": routes["rejected"] / proposals if proposals else None,
        "missing_route": routes[None], "known_route": known, "model_calls": calls if known else None,
        "call_rate_known": calls / known if known else None,
        "call_rate_all": calls / len(rows) if known == len(rows) else None,
    }


def paired(ids, left, right):
    a = [k for k in ids if left[k].failure]
    b = [k for k in ids if right[k].failure]
    improved = [k for k in a if not right[k].failure]
    regressed = [k for k in b if not left[k].failure]
    return {
        "n": len(ids), "left_correct": len(ids) - len(a), "right_correct": len(ids) - len(b),
        "both_correct": len(ids) - len(a) - len(regressed),
        "improved": len(improved), "regressed": len(regressed), "both_wrong": len(a) - len(improved),
        "left_failed_ids": a, "right_failed_ids": b,
        "improved_ids": improved, "regressed_ids": regressed,
        "both_wrong_ids": [k for k in a if right[k].failure],
    }


def diagnostics(scores):
    failures = defaultdict(list)
    risks = {"unauthorized_write": [], "incorrect_feedback": []}
    for key, outcome in scores.items():
        if outcome.failure:
            failures[outcome.failure].append(key)
        if outcome.write_risk:
            risks[outcome.write_risk].append(key)
    return {"failure_ids_by_reason": dict(failures), "write_proposal_ids": risks,
            "wrong_write_proposals": sum(map(len, risks.values())), "actual_database_miswrites": None}


def compare(cases_path, left_path, right_path, *, called=(), not_called=()):
    called, not_called = set(CALLED).union(called), set(NOT_CALLED).union(not_called)
    if called & not_called or "fallback" in (called | not_called):
        raise ValueError("route definitions overlap or override a reserved route")
    routes = called | not_called | {"fallback"}
    cases = load_cases(cases_path)
    ids = {c["id"] for c in cases}
    left, right = (predictions(path, ids, routes) for path in (left_path, right_path))
    buckets = defaultdict(list)
    for index, case in enumerate(cases):
        kind = case["expected"]["kind"]
        buckets["all"].append(case["id"])
        buckets[kind].append(case["id"])
        if kind == "search":
            # Language is fixed by the order of the five paraphrases, never guessed.
            language = ("zh", "zh", "zh", "en", "mixed")[index % 5]
            buckets["search_" + language].append(case["id"])
        buckets["group/" + case["group"]].append(case["id"])

    def evaluate(rows):
        return {c["id"]: score(c, rows[c["id"]]) for c in cases}

    a, b = evaluate(left), evaluate(right)
    return {
        "cases_sha256": FROZEN,
        "route_mapping": {"called": sorted(called), "not_called": sorted(not_called), "unknown": ["fallback"]},
        "left": {**diagnostics(a), "telemetry": telemetry(left, called, not_called)},
        "right": {**diagnostics(b), "telemetry": telemetry(right, called, not_called)},
        "groups": {name: paired(keys, a, b) for name, keys in buckets.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--left", type=Path, required=True, help="baseline predictions")
    parser.add_argument("--right", type=Path, required=True, help="candidate predictions")
    parser.add_argument("--called", nargs="+", default=(), help="additional routes with confirmed model use")
    parser.add_argument("--not-called", nargs="+", default=(), help="additional routes without model use")
    parser.add_argument("--output", type=Path, help="new JSON report, defaults to stdout")
    args = parser.parse_args()
    try:
        report = compare(args.cases, args.left, args.right, called=args.called, not_called=args.not_called)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as out:
                json.dump(report, out, ensure_ascii=False, indent=2, allow_nan=False)
                out.write("\n")
        else:
            print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
