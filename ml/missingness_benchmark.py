"""Offline synthetic stress test of joint missingness. No model or real ratings."""

import json
from collections import Counter
from dataclasses import dataclass

from backend.domains import recommend_from
from backend.domains.cold_start import ColdStart
from backend.domains.ranking import Score, distinct_families
from .adapters import WikidataMovieAdapter
from .wikidata import GENRES, THEMES
from .wikidata_audit import classify, signals
from .wikidata_fixture import SNAPSHOT, duration, film, year


@dataclass(frozen=True)
class Preference:
    """Illustrative soft preferences, independent of hard request constraints."""

    genre: str
    theme: str
    decade: int
    zero_impute: bool = False

    def __call__(self, item):
        features = (
            (2, self.genre in item.genres if item.genres else None),
            (1, self.theme in item.themes if item.themes else None),
            (1, item.release_year // 10 == self.decade if item.release_year else None),
            (1, item.minutes <= 105 if item.minutes else None),
        )
        observed = [(w, x) for w, x in features if x is not None]
        available = sum(w for w, _ in observed)
        total = sum(w for w, _ in features)
        matches = sum(w * x for w, x in observed)
        if self.zero_impute:
            return Score(matches / total)
        fallback = 0.5
        if not available:
            return Score(fallback)
        confidence = available / total
        return Score(confidence * (matches / available) + (1 - confidence) * fallback)


def fixtures():
    """Four copies of each profile with progressively fewer observed fields."""
    for i in range(60):
        for mask in range(4):
            claims = {}
            if mask < 3:
                claims["P136"] = [f"Q{900200 + i % 6}"]
            if mask < 2:
                claims["P577"] = [year(1970 + i // 6 % 5 * 10)]
            if mask == 0:
                claims.update(P921=[f"Q{900600 + (i * 7) % 11}"], P2047=[duration(80 + i % 51)],
                              P161=["Q911111"], P166=["Q912222"], P444=["2,5/5"])
            if i % 5 < 2:
                claims["P179"] = [f"Q{970000 + (i // 5) * 4 + mask}"]
            row = film(960000 + i * 4 + mask, **claims)
            if mask == 0:
                row["entity"]["sitelinks"] = {"enwiki": {"site": "enwiki"}}
            yield row


def evaluate():
    adapter = WikidataMovieAdapter()
    items, tiers = {}, {}
    for row in fixtures():
        item = adapter.normalize(row, snapshot=SNAPSHOT)
        items[item.item_key] = item
        tiers[item.item_key] = classify(signals(item, row))

    # All methods see identical exclusions and hard constraints. Tiers are read
    # only after ranking, to measure representation in eligible and selected sets.
    excluded = list(items)[::17]
    result = {}
    for method in ("cold", "zero", "aware"):
        for scenario in ("open", "genre", "cap", "sparse"):
            pool = [m for m in items.values() if scenario != "sparse" or not m.genres]
            shown, eligible, selected = set(), Counter(), Counter()
            violations = repeats = total_genres = 0
            for i in range(12):
                genre = GENRES[i % 6]
                filters = dict(domain="movie", themes=[genre] if scenario == "genre" else [])
                if scenario == "cap":
                    filters["max_minutes"] = 100
                cold = ColdStart(salt=f"{scenario}-{i}")
                score = Preference(genre, THEMES[i % 11], 197 + i % 5, method == "zero")

                def tie_break(ordered):
                    # Same deterministic tie breaker for both preference experiments.
                    return distinct_families(sorted(
                        ordered, key=lambda h: (-h.score.value, -cold.score(h.item).value, h.item.item_key)
                    ))

                strategies = (dict(score=cold.score, rerank=cold.rerank) if method == "cold"
                              else dict(score=score, rerank=tie_break))
                hits = recommend_from(catalog=lambda: pool, filters=filters, excluded=excluded,
                                      limit=10, **strategies)
                valid = {m.item_key for m in pool if m.item_key not in excluded
                         and (scenario != "genre" or genre in m.genres + m.themes + m.tags)
                         and (scenario != "cap" or m.minutes and m.minutes <= 100)}
                keys = [h["item_key"] for h in hits]
                if len(set(keys)) != min(10, len({items[k].family_id or k for k in valid})):
                    raise AssertionError("unexpected fill or duplicate")
                violations += len(set(keys) - valid)
                families = [items[k].family_id for k in keys if items[k].family_id]
                repeats += len(families) - len(set(families))
                eligible.update(tiers[k] for k in valid)
                selected.update(tiers[k] for k in keys)
                shown.update(keys)
                total_genres += len({g for k in keys for g in items[k].genres})
            result.setdefault(scenario, {})[method] = dict(
                eligible=eligible, selected=selected, distinct=len(shown), mean_genres=total_genres / 12,
                violations=violations, franchise_duplicates=repeats)
    return result


if __name__ == "__main__":
    print(json.dumps(evaluate(), sort_keys=True, indent=2))
