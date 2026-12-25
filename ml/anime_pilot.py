"""Dry-run Anime V1 on invented catalogs, with no network, database or model."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from backend.domains.anime import AnimeRanking, GENERIC_FRACTION, STRATEGIES, VERSION
from backend.domains.media import Media, clean
from backend.domains.ranking import features, match_themes

from .adapters import ADAPTERS, BangumiArchiveAdapter
from .ingest import _rows

SNAPSHOT = "phase3b-synthetic"
SOURCES = ("synthetic", "bangumi")


def missing(count, total):
    return {"n": total, "missing": count, "rate": count / total if total else None}


def normalize(rows, source):
    """Subject-level title coverage includes records that cannot become Media."""
    if source not in SOURCES:
        raise ValueError("expected synthetic or bangumi input")
    adapter = BangumiArchiveAdapter() if source == "bangumi" else ADAPTERS[source]
    fields = ("name_cn", "name") if source == "bangumi" else ("title",)
    counts = Counter(rows=0, other_domain=0, malformed=0, missing_title=0)
    items = []
    for row in rows:
        counts["rows"] += 1
        if not isinstance(row, dict):
            counts["malformed"] += 1
            continue
        if source == "bangumi":
            anime = type(row.get("type")) is int and row["type"] == 2
        else:
            anime = str(row.get("item_key", "")).startswith("anime:")
        try:
            if anime:
                counts["anime_rows"] += 1
                if not any(isinstance(row.get(k), str) and clean(row[k]) for k in fields):
                    counts["missing_title"] += 1
            item = adapter.normalize(row, snapshot=SNAPSHOT)
        except (TypeError, ValueError, OverflowError, RecursionError):
            counts["malformed"] += 1
            continue
        if item is None or item.domain != "anime":
            counts["other_domain"] += 1
        else:
            items.append(item)
    return items, {
        "input": counts["rows"], "malformed": counts["malformed"], "other_domain": counts["other_domain"],
        "titles": missing(counts["missing_title"], counts["anime_rows"]),
        "normalized": len(items), "duplicate_rows": len(items) - len({m.item_key for m in items}),
    }


def _family(item: Media):
    return (item.source, item.family_id) if item.family_id else item.item_key


def diagnose(plan, filters, excluded):
    """Audit hard exclusions in disjoint stages, before any score or top-k."""
    themes, cap = filters["themes"], filters.get("max_episodes")
    blocked = set(excluded) | plan.liked_keys
    eligible = {}
    steps = Counter(excluded=0, theme_mismatch=0, unknown_episodes=0, over_cap=0)
    for key, item in plan.items.items():
        if key in blocked:
            steps["excluded"] += 1
        elif themes and not match_themes(item, themes):
            steps["theme_mismatch"] += 1
        elif cap is not None and not item.episodes:
            steps["unknown_episodes"] += 1
        elif cap is not None and item.episodes > cap:
            steps["over_cap"] += 1
        else:
            eligible[key] = item
    n = len(plan.items)
    families = len({_family(m) for m in eligible.values()})
    return eligible, {
        "conflicting_keys": len(plan.conflicts), "unique": n,
        "tags": missing(sum(not m.tags for m in plan.items.values()), n),
        "features": missing(n - plan.documents, n),
        "episodes": missing(sum(not m.episodes for m in plan.items.values()), n),
        "family": missing(sum(not m.family_id for m in plan.items.values()), n),
        "liked_keys": len(plan.liked_keys), "usable_likes": len(plan.support),
        "active_idf_labels": len(plan.active), **steps, "eligible": len(eligible),
        "family_slots": families, "family_repeats": len(eligible) - families,
    }


def inspect_results(plan, strategy, rows, eligible, themes):
    """Independently check membership, diversity and where each label came from."""
    violations = Counter(hard=0, duplicate=0, family=0, evidence=0)
    seen, families, trace = set(), set(), {}
    for row in rows:
        key = row["item_key"]
        violations["duplicate"] += key in seen
        seen.add(key)
        if key not in eligible:
            violations["hard"] += 1
            continue
        item = eligible[key]
        family = _family(item)
        violations["family"] += family in families
        families.add(family)
        matches = match_themes(item, themes)
        support = {}
        for label in sorted(features(item)):
            if strategy == "idf" and plan.df[label] / plan.documents >= GENERIC_FRACTION:
                continue
            keys = [k for k, labels in plan.support.items() if label in labels]
            if keys:
                support[label] = keys
        violations["evidence"] += row["evidence"] != list(matches or support)
        trace[key] = {"filter": list(matches), "likes": support}
    return {"returned": len(rows), "items": rows, "trace": trace, "violations": dict(violations)}


def compare(items, liked, *, filters, excluded, limit=5, seed="prism3b"):
    plan = AnimeRanking(items, liked, seed=seed)
    ranked = {name: plan.recommend(filters=filters, excluded=excluded, limit=limit, strategy=name)
              for name in STRATEGIES}
    eligible, stages = diagnose(plan, filters, excluded)
    return {
        "version": VERSION, "filters": filters, "seed": seed, "limit": limit, "stages": stages,
        "results": {name: inspect_results(plan, name, rows, eligible, filters["themes"])
                    for name, rows in ranked.items()},
    }


def dry_run(rows, likes, *, source, filters, excluded, limit=5, seed="prism3b"):
    items, inputs = normalize(rows, source)
    liked, history = normalize(likes, source)
    return {"source": source, "catalog": inputs, "history": history,
            **compare(items, liked, filters=filters, excluded=excluded, limit=limit, seed=seed)}


def read_rows(path, source):
    if path is not None:
        with path.open(encoding="utf-8-sig") as stream:
            for _, row in _rows(stream, source):
                yield row


def subject(key, *labels, episodes=12, family=None):
    return {"item_key": "anime:synthetic:" + key, "title": "样片 " + key, "episodes": episodes,
            "tags": list(labels), "family_id": family}


def demo():
    """All likes are outside the candidate pool; only the likes change within a pair."""
    a = subject("like-a", "动画", "奇幻")
    b = subject("like-b", "动画", "日常")
    generic = subject("generic", "动画")
    pool = [
        subject("a1", "动画", "奇幻", family="a"), subject("a2", "动画", "奇幻", family="a"),
        subject("a3", "动画", "奇幻", "秘境"),
        subject("b1", "动画", "日常", family="b"), subject("b2", "动画", "日常", family="b"),
        subject("b3", "动画", "日常", "校园"),
        subject("c", "动画", "竞技"), generic, subject("empty"),
        subject("watched", "动画", "奇幻"), subject("skipped", "动画", "日常"),
        subject("long", "动画", "奇幻", episodes=13), subject("unknown", "动画", "日常", episodes=None),
    ]
    filters = {"domain": "anime", "themes": [], "max_episodes": 12}
    excluded = ["anime:synthetic:watched", "anime:synthetic:skipped"]
    profiles = {
        "none": [], "fantasy": [a], "daily": [b],
        "three": [a, subject("like-c", "动画", "秘境"), subject("like-d", "动画", "奇幻", "秘境")],
        "mixed": [a, b], "withdrawn": [], "tagless": [subject("like-empty")],
        "generic": [subject("like-generic", "动画")],
    }
    cases = {name: dry_run(pool + [pool[0]], likes, source="synthetic", filters=filters, excluded=excluded)
             for name, likes in profiles.items()}
    # A generic-only short description competes with a longer specific match.
    contrast = [generic, subject("specific", "动画", "奇幻", "遗迹", "解谜", "迷宫"),
                subject("x", "动画", "竞速"), subject("y", "动画", "音乐"), subject("z", "动画", "校园")]
    cases["contrast"] = dry_run(contrast, [a], source="synthetic", filters=filters, excluded=[])
    archive = [
        {"type": 2, "id": 1, "name_cn": "自编甲", "tags": ["12集"], "platform": "TV"},
        {"type": 2, "id": 2, "name": "自编乙", "meta_tags": [{"name": "奇幻"}], "eps": 6},
        {"type": 2, "id": 3, "name": "自编丙", "episodes": 12},
    ]
    for name, query in (("uncapped", {"domain": "anime", "themes": []}), ("capped", filters)):
        cases[name] = dry_run(archive, [], source="bangumi", filters=query, excluded=[])
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="paired synthetic scenarios and archive coverage check")
    audit = commands.add_parser("audit", help="invented JSONL rows only")
    audit.add_argument("catalog", type=Path)
    audit.add_argument("--source", choices=SOURCES, default="synthetic")
    audit.add_argument("--likes", type=Path, help="explicitly liked subjects in the same input format")
    audit.add_argument("--max-episodes", type=int)
    audit.add_argument("--theme", action="append", default=[])
    audit.add_argument("--exclude", action="append", default=[], help="full key, e.g. watched or skipped")
    audit.add_argument("--limit", type=int, default=5)
    audit.add_argument("--seed", default="prism3b")
    args = parser.parse_args()
    if args.command == "demo":
        report = demo()
    else:
        filters = {"domain": "anime", "themes": args.theme}
        if args.max_episodes is not None:
            filters["max_episodes"] = args.max_episodes
        try:
            report = dry_run(read_rows(args.catalog, args.source), read_rows(args.likes, args.source),
                             source=args.source, filters=filters, excluded=args.exclude,
                             limit=args.limit, seed=args.seed)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
