"""Offline population diagnostics for invented Wikibase envelopes. No serving inputs."""

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from . import wikidata as wd
from .adapters import WikidataMovieAdapter
from .ingest import _rows

# Synthetic method identifiers only. The provider alone never implies an audience.
METHODS = {"Q900700": "audience", "Q900701": "critic", "Q900702": "approval"}
NON_EDITIONS = {"commonswiki", "specieswiki", "metawiki", "mediawikiwiki", "wikidatawiki",
                "incubatorwiki", "testwiki", "test2wiki", "foundationwiki", "outreachwiki",
                "sourceswiki", "nostalgiawiki", "simpletestwiki"}


def editions(entity):
    return sum(bool(re.fullmatch(r"[a-z]{2,3}(?:_[a-z0-9]+)*wiki|simplewiki", key))
               and key not in NON_EDITIONS and isinstance(link, dict)
               and link.get("site", key) == key
               for key, link in wd.obj(entity.get("sitelinks")).items())


def score_format(raw):
    """Validate explicit scales. Do not combine or rescale scores."""
    if not isinstance(raw, str):
        return None
    match = re.fullmatch(r"([0-9]{1,6}(?:\.[0-9]{1,6})?)\s*(%|/\s*[0-9]{1,6})", raw.strip())
    if not match:
        return None
    scale = match[2]
    denominator = 100 if scale == "%" else int(scale[1:])
    number = Decimal(match[1])
    if denominator > 0 and number <= denominator:
        return number, denominator, scale == "%"
    return None


def votes(v):
    q = wd.obj(v)
    raw = q.get("amount")
    if q.get("unit", "1") != "1" or not isinstance(raw, str):
        return None
    if re.fullmatch(r"\+?[0-9]{1,19}(?:\.0+)?", raw):
        return int(Decimal(raw))
    return None


def day(v):
    parsed = wd.time_parts(v)
    if parsed and v["precision"] >= 11 and "-00" not in v["time"].split("T")[0]:
        return parsed
    return None


def qualifier(statement, prop, decode, issues):
    raw = wd.obj(statement.get("qualifiers")).get(prop, [])
    values = {decode(wd.value(s, prop)) for s in wd.array(raw)}
    if not isinstance(raw, list) or len(values) > 1 or None in values:
        issues.add("ambiguous_" + prop)
        return None
    return next(iter(values), None)


def ratings(entity, as_of):
    """Return film-level indicators and statement counts, with no raw ratings."""
    flags, providers, kinds = set(), set(), set()
    issues, freshness = Counter(), Counter()
    seen = set()
    groups = defaultdict(set)
    for statement in wd.statements(entity, "P444"):
        raw = wd.value(statement.get("mainsnak"), "P444")
        if raw is None:
            continue
        flags.add("has_statement")
        errors = set()
        provider = qualifier(statement, "P447", wd.item_id, errors)
        method = qualifier(statement, "P459", wd.item_id, errors)
        count = qualifier(statement, "P7887", votes, errors)
        point = qualifier(statement, "P585", day, errors)
        score = score_format(raw)
        kind = METHODS.get(method)
        if not provider:
            errors.add("unknown_provider")
        if not kind:
            errors.add("unknown_method")
        if score is None:
            errors.add("invalid_or_unscaled")
        elif kind == "approval" and not score[2]:
            errors.add("approval_without_percent")
            kind = None
        if point and point > as_of:
            errors.add("future_date")
        # Do not collapse distinct malformed values into one null score.
        identity = json.dumps([raw, statement.get("qualifiers")], sort_keys=True, allow_nan=False)
        if identity in seen:
            issues["duplicate"] += 1
            continue
        seen.add(identity)
        issues.update(errors)
        if errors:
            flags.add("ambiguous")
        if score is None:
            continue
        flags.add("rated")
        if provider:
            providers.add(provider)
        if kind:
            kinds.add(kind)
        if count is not None:
            flags.add("votes")
        if point is None:
            freshness["undated"] += 1
        elif point > as_of:
            freshness["future"] += 1
        else:
            flags.add("dated")
            freshness["within_365_days" if (as_of-point).days <= 365 else "older"] += 1
        if provider and method:
            groups[provider, method, point].add((score, count))
    for observations in groups.values():
        if len(observations) > 1:
            issues["inconsistent_same_context"] += 1
            flags.add("ambiguous")
    return flags, providers, kinds, issues, freshness


def diagnose(rows, *, snapshot, as_of):
    if not snapshot.startswith("synthetic-"):
        raise ValueError("rating diagnostics require a synthetic snapshot")
    counts, providers, kinds, issues, fresh = (Counter() for _ in range(5))
    by_year, by_genre = defaultdict(Counter), defaultdict(Counter)
    fields, awards, languages = Counter(), Counter(), Counter()
    seen = set()
    adapter = WikidataMovieAdapter()
    for row in rows:
        item = adapter.normalize(row, snapshot=snapshot)
        if item is None or item.item_key in seen:
            continue
        seen.add(item.item_key)
        entity = row["entity"]
        flags, sources, methods, errors, ages = ratings(entity, as_of)
        counts.update(flags)
        providers.update(sources)
        kinds.update(methods)
        issues.update(errors)
        fresh.update(ages)
        for group in [by_year[str(item.release_year or "unknown")],
                      *(by_genre[name] for name in item.genres or ("unknown",))]:
            group["films"] += 1
            group["rated"] += int("rated" in flags)
            group["votes"] += int("votes" in flags)
        awards[str(len(wd.ids(entity, "P166")))] += 1
        languages[str(editions(entity))] += 1
        for field in ("title", "original_title", "genres", "themes", "creators", "studios",
                      "release_year", "minutes", "family_id"):
            fields[field] += int(bool(getattr(item, field)))
        fields["original_language"] += int(bool(wd.language(entity, row.get("referenced", {}))))
    n = len(seen)

    def coverage(number):
        return dict(films=number, fraction=number/n if n else None)

    return dict(films=n, snapshot=snapshot, as_of=as_of.isoformat(),
                coverage={k: coverage(counts[k]) for k in ("has_statement", "rated", "votes", "dated", "ambiguous")},
                providers={k: coverage(v) for k, v in providers.items()},
                methods={k: coverage(v) for k, v in kinds.items()},
                freshness_statements=fresh, issues=issues, by_year=by_year, by_genre=by_genre,
                observed_awards=awards, wikipedia_editions=languages,
                completeness={k: coverage(v) for k, v in fields.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    with args.path.open(encoding="utf-8-sig") as stream:
        report = diagnose((row for _, row in _rows(stream, "wikidata")),
                          snapshot=args.snapshot, as_of=args.as_of)
    print(json.dumps(report, sort_keys=True, allow_nan=False))
