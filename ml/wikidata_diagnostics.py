"""Offline rating coverage. The standalone CLI uses invented method IDs only."""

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
    links = entity.get("sitelinks")
    if not isinstance(links, dict) or any(
        not isinstance(v, dict) or v.get("site", k) != k for k, v in links.items()
    ):
        return None
    return sum(bool(re.fullmatch(r"[a-z]{2,3}(?:_[a-z0-9]+)*wiki|simplewiki", key))
               and key not in NON_EDITIONS for key in links)


def award_count(entity):
    found = wd.ids(entity, "P166")
    if found:
        return len(found)
    claims = wd.statements(entity, "P166")
    if claims and all(wd.obj(s.get("mainsnak")).get("snaktype") == "novalue" for s in claims):
        return 0
    return None


def score_format(raw):
    """Validate explicit scales. Do not combine or rescale scores."""
    if not isinstance(raw, str):
        return None
    match = re.fullmatch(r"([0-9]{1,6}(?:[.,][0-9]{1,6})?)\s*(%|/\s*[0-9]{1,6})", raw.strip())
    if not match:
        return None
    scale = match[2]
    denominator = 100 if scale == "%" else int(scale[1:])
    number = Decimal(match[1].replace(",", "."))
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


def qualifier_ids(statement, prop):
    """Keep conflicting IDs visible for review without attributing the rating to any."""
    entries = wd.array(wd.obj(statement.get("qualifiers")).get(prop))
    return tuple(sorted({key for s in entries if (key := wd.item_id(wd.value(s, prop)))}))


def ratings(entity, as_of, *, contexts=None, method_codes=METHODS):
    """Return film-level indicators and statement counts, with no raw ratings."""
    flags, providers, kinds = set(), set(), set()
    issues, freshness = Counter(), Counter()
    seen = set()
    groups = defaultdict(set)
    observations = []
    for statement in wd.statements(entity, "P444"):
        raw = wd.value(statement.get("mainsnak"), "P444")
        if raw is None:
            continue
        flags.add("has_statement")
        errors = set()
        provider = qualifier(statement, "P447", wd.item_id, errors)
        method = qualifier(statement, "P459", wd.item_id, errors)
        count = qualifier(statement, "P7887", votes, errors)
        # Only a P585 qualifier on this statement dates the observation.
        # Reference snaks (including P813) and envelope timestamps never do.
        point = qualifier(statement, "P585", day, errors)
        score = score_format(raw)
        kind = method_codes.get(method)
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
        if contexts is not None:
            scale = None if score is None else ("%" if score[2] else f"/{score[1]}")
            observations.append((statement, provider, method, point, kind, scale, errors))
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
    for scores in groups.values():
        if len(scores) > 1:
            issues["inconsistent_same_context"] += 1
            flags.add("ambiguous")
    for statement, provider, method, point, kind, scale, errors in observations:
        if scale and len(groups.get((provider, method, point), ())) > 1:
            errors.add("inconsistent_same_context")
        conflicts = tuple((prop, qualifier_ids(statement, prop)) for prop in ("P447", "P459")
                          if "ambiguous_" + prop in errors)
        contexts[provider, method, kind, scale, tuple(sorted(errors)), conflicts] += 1
    return flags, providers, kinds, issues, freshness


def diagnose(rows, *, snapshot, as_of):
    if not snapshot.startswith("synthetic-"):
        raise ValueError("rating diagnostics require a synthetic snapshot")
    return rating_report(rows, snapshot=snapshot, as_of=as_of, vocabulary=None, method_codes=METHODS)


def rating_report(rows, *, snapshot, as_of, vocabulary, method_codes):
    """Use explicitly chosen maps so synthetic method IDs cannot classify pilot scores."""
    counts, providers, kinds, issues, fresh = (Counter() for _ in range(5))
    by_year, by_genre = defaultdict(Counter), defaultdict(Counter)
    fields, awards, languages = Counter(), Counter(), Counter()
    contexts = Counter()
    seen = set()
    adapter = WikidataMovieAdapter(vocabulary)
    for row in rows:
        item = adapter.normalize(row, snapshot=snapshot)
        if item is None or item.item_key in seen:
            continue
        seen.add(item.item_key)
        entity = row["entity"]
        flags, sources, methods, errors, ages = ratings(
            entity, as_of, contexts=contexts, method_codes=method_codes)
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
        for counter, value in ((awards, award_count(entity)), (languages, editions(entity))):
            counter["unknown" if value is None else str(value)] += 1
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
                statement_contexts=[
                    dict(provider=provider, method=method, kind=kind, scale=scale,
                         issues=list(errors), statements=total, conflicting_ids=dict(conflicts))
                    for (provider, method, kind, scale, errors, conflicts), total in contexts.items()
                ],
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
