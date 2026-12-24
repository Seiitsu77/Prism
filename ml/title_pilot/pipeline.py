"""Single-worker pilot. Scratch journal only, independent of all Prism databases."""

import json
import math
import statistics
import time
from collections import Counter
from dataclasses import asdict, dataclass

from .cases import compact, digest, validate
from .models import PROMPT, SCHEMA, Pause, Throttled, configuration, parse_output, plain


@dataclass(frozen=True)
class Limits:
    rpm: int
    tpm: int
    rpd: int

    def __post_init__(self):
        if not all(type(n) is int and n > 0 for n in asdict(self).values()):
            raise ValueError("explicit positive quotas required")


class Journal:
    """One SQLite file per isolated pilot project, shared by restarts."""

    def __init__(self, db, clock=time.time, sleep=time.sleep):
        self.db, self.clock, self.sleep = db, clock, sleep
        db.executescript("""
            CREATE TABLE IF NOT EXISTS attempts(provider TEXT, ts REAL, tokens INTEGER);
            CREATE TABLE IF NOT EXISTS cooldown(provider TEXT PRIMARY KEY, until_ts REAL);
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, manifest TEXT);
            CREATE TABLE IF NOT EXISTS results(id TEXT PRIMARY KEY, payload TEXT, checksum TEXT);
        """)

    def reserve(self, provider, tokens, limits):
        if tokens > limits.tpm:
            raise Pause("input_over_tpm")
        while True:
            now = self.clock()
            attempts = self.db.execute(
                "SELECT ts, tokens FROM attempts WHERE provider=? AND ts>? ORDER BY ts",
                (provider, now - 86400)).fetchall()
            if len(attempts) >= limits.rpd:
                raise Pause("daily_limit")
            blocked = self.db.execute("SELECT until_ts FROM cooldown WHERE provider=?",
                                      (provider,)).fetchone()
            delay = max(0, blocked[0] - now) if blocked else 0
            window = [(ts, cost) for ts, cost in attempts if ts > now - 60]
            if len(window) >= limits.rpm or tokens + sum(cost for _, cost in window) > limits.tpm:
                delay = max(delay, window[0][0] + 60 - now)
            if delay > 60:
                raise Pause("retry_later")
            if delay > 0:
                self.sleep(max(delay, 0.001))
                continue
            # Charge before dispatch, even on disconnect, interruption or HTTP 429.
            with self.db:
                self.db.execute("INSERT INTO attempts VALUES (?,?,?)", (provider, now, tokens))
            return

    def generate(self, adapter, data, limits):
        # Conservative local reservation in UTF-8 bytes plus protocol overhead.
        tokens = len(compact([PROMPT, SCHEMA, data]).encode()) + 512
        for retry in range(3):
            self.reserve(adapter.provider, tokens, limits)
            start = time.perf_counter()
            try:
                candidate = parse_output(adapter.generate(data))
                kind = "abstain" if candidate is None else "suggest"
            except Throttled as exc:
                now = self.clock()
                delay = max(1, exc.seconds(now, 2 ** retry))
                if exc.daily:
                    delay = max(delay, 86400)
                with self.db:
                    self.db.execute("INSERT OR REPLACE INTO cooldown VALUES (?,?)",
                                    (adapter.provider, now + delay))
                if exc.daily:
                    raise Pause("daily_limit") from None
                if retry == 2:
                    raise Pause("rate_limited") from None
                continue
            except json.JSONDecodeError:
                kind, candidate = "invalid_json", None
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                kind, candidate = "invalid_schema", None
            return dict(decision=kind, candidate=candidate,
                        elapsed_ms=round((time.perf_counter() - start) * 1000, 3))

    def execute(self, rows, adapter, limits, snapshot, *, continue_after_check=False):
        validate(rows)
        config = configuration(adapter)
        manifest = dict(snapshot=snapshot, config=config, limits=asdict(limits),
                        sample_sha256=digest(rows),
                        inputs=[[r["case_id"], digest(r["input"])] for r in rows])
        run_id = digest(manifest)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO runs VALUES (?,?)", (run_id, compact(manifest)))
        records, status = [], "complete"
        for index, row in enumerate(rows):
            if index == 20:
                if all(r["decision"].startswith("invalid") for r in records):
                    status = "format_failed"
                    break
                if not continue_after_check or not all(r["cached"] for r in records):
                    status = "inspect_first_20"
                    break
            key, sha = manifest["inputs"][index]
            cache_id = digest([snapshot, config, key, sha])
            saved = self.db.execute("SELECT payload, checksum FROM results WHERE id=?", (cache_id,)).fetchone()
            if saved:
                entry = json.loads(saved[0])
                if digest([cache_id, entry]) != saved[1]:
                    raise ValueError("checkpoint mismatch")
            else:
                try:
                    result = self.generate(adapter, row["input"], limits)
                except Pause as exc:
                    status = str(exc)
                    break
                entry = dict(item_key=key, input_sha256=sha, **result)
                with self.db:
                    self.db.execute("INSERT INTO results VALUES (?,?,?)",
                                    (cache_id, compact(entry), digest([cache_id, entry])))
            records.append(dict(**checked_record(entry), cached=bool(saved)))
        return dict(run=run_id, status=status, manifest=manifest, records=records)


def checked_record(record):
    """Old checkpoints may predate Plain validation. Keep their checksums intact."""
    try:
        if record["decision"] == "suggest":
            plain(record["candidate"])
        elif record["candidate"] is not None:
            raise ValueError("unexpected candidate")
    except ValueError:
        return dict(record, decision="invalid_schema", candidate=None)
    return record


def review(result):
    if result["status"] not in ("complete", "inspect_first_20"):
        raise ValueError("incomplete pilot")
    manifest = result["manifest"]
    config = manifest["config"]
    items = [dict(item_key=r["item_key"], decision=r["decision"], candidate=r["candidate"],
                  review_status="pending") for r in map(checked_record, result["records"])
             if r["decision"] in ("suggest", "abstain")]
    return dict(schema_version=1, source="wikidata", snapshot=manifest["snapshot"],
                **{k: config[k] for k in ("candidate_provider", "model", "model_version", "prompt_version")},
                items=items)


def summary(result, rows, *, verified=None):
    """Keep manually checked references separate, never credit abstentions."""
    if digest(rows) != result["manifest"]["sample_sha256"]:
        raise ValueError("different sample")
    verified = verified or {}
    if not verified.keys() <= {r["case_id"] for r in rows} or any(
            not isinstance(v, list) or not v or not all(isinstance(s, str) and s.strip() for s in v)
            for v in verified.values()):
        raise ValueError("invalid independent reference set")
    groups = {name: Counter() for name in ("reference", "manual", "unlabelled")}
    times = []
    for case, record in zip(rows, result["records"]):
        answers = verified.get(case["case_id"], case["accepted"])
        group = "manual" if case["case_id"] in verified else "reference" if answers else "unlabelled"
        counts = groups[group]
        counts["n"] += 1
        counts[record["decision"]] += 1
        if answers and record["decision"] == "suggest" and record["candidate"] in answers:
            counts["matches"] += 1
        if not record["cached"]:
            times.append(record["elapsed_ms"])
    for name, counts in groups.items():
        n, answered = counts["n"], counts["suggest"]
        counts["coverage"] = answered / n if n else None
        counts["invalid_json_rate"] = counts["invalid_json"] / n if n else None
        counts["invalid_schema_rate"] = counts["invalid_schema"] / n if n else None
        if name != "unlabelled":
            counts["exact"] = counts["matches"] / n if n else None
            counts["answered_exact"] = counts["matches"] / answered if answered else None
    warm = sorted(times[1:])
    return dict(status=result["status"], run=result["run"], groups=groups,
                new_requests_completed=len(times), first_ms=times[0] if times else None,
                warm_p50_ms=statistics.median(warm) if warm else None,
                warm_p95_ms=warm[math.ceil(0.95 * len(warm)) - 1] if warm else None)
