"""What a run did, in numbers. Goes into the manifest, for every stratum on its own and for the file as a whole."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.wikidata.groups import band_name, within
from app.wikidata.selection import VISIBILITY, first_year, has_chinese_label, known, wikipedias

# Title, length, genre, subject, director, cast, series, award, language, IMDb id, score, number of ratings.
FIELDS = ("P1476", "P2047", "P136", "P921", "P57", "P161", "P179", "P166", "P364", "P345", "P444", "P7887")


@dataclass
class Tally:
    """Of one stratum. Whatever was looked at was taken, set aside for a person to look at, or rejected."""
    candidates: int = 0
    quota: int | None = None  # What it was to supply. The others of its group make up for what it could not.
    looked_at: int = 0
    films: int = 0
    set_aside: int = 0
    rejected: dict[str, int] = field(default_factory=dict)


@dataclass
class Report:
    films: int = 0
    candidates: int = 0
    fetched: int = 0  # Entries of films that were asked for. Those that were not looked at were not needed.
    looked_at: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    strata: dict[str, Tally] = field(default_factory=dict)
    # Of the films in the file: how many have such a title, a known value, so many Wikipedia articles, and how
    # many were first released in each decade.
    titles: dict[str, int] = field(default_factory=dict)
    fields: dict[str, int] = field(default_factory=dict)
    wikipedias: dict[str, int] = field(default_factory=dict)
    decades: dict[str, int] = field(default_factory=dict)
    # Of the groups that got fewer films than planned: how many are missing.
    shortages: dict[str, int] = field(default_factory=dict)
    # Subjects and genres without an English name, which could not be compared with the sensitive words.
    unchecked_topics: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    # Merged into another entry since: the id that is kept, and the one that it leads to.
    redirected: dict[str, str] = field(default_factory=dict)
    # The same film as another one in the file, so it has no line of its own.
    duplicates: dict[str, str] = field(default_factory=dict)
    # Left out because of these classes or genres.
    pornographic: dict[str, list[str]] = field(default_factory=dict)
    # Left out because of these, which somebody still has to look at. Each of them may turn out to be harmless.
    pending_classification: dict[str, list[str]] = field(default_factory=dict)
    # In the file, and to be looked at by a person before the public sees them, because of these.
    review: dict[str, list[str]] = field(default_factory=dict)

    def describe(self, entity: dict[str, Any], as_of: date) -> None:
        """Counts one more film of the file."""
        self.films += 1
        labels, claims = entity["labels"], entity["claims"]
        titles = {"chinese": has_chinese_label(entity), "english": "en" in labels, "any_label": bool(labels),
                  "none": not labels and not known(claims.get("P1476", ()))}
        # How many ratings there are is usually said about a score, not about the film.
        ratings = [snak for claim in claims.get("P444", ()) if claim.get("rank") != "deprecated"
                   for snak in (claim.get("qualifiers") or {}).get("P7887", ())]
        filled = [name for name in FIELDS if known(claims.get(name, ())) or name == "P7887" and ratings]
        try:
            year = first_year(entity, as_of)
        except (KeyError, TypeError, ValueError, AttributeError):  # Only possible in a film of an earlier file.
            year = None
        for counts, names in (
            (self.titles, [name for name, there in titles.items() if there]), (self.fields, filled),
            (self.wikipedias, [band_name(band) for band in VISIBILITY if within(wikipedias(entity), band)]),
            (self.decades, ["unknown" if year is None else f"{year // 10 * 10}s"]),
        ):
            for name in names:
                counts[name] = counts.get(name, 0) + 1

    def finish(self) -> None:
        for tally in self.strata.values():
            self.looked_at += tally.looked_at
            for problem, number in tally.rejected.items():
                self.rejected[problem] = self.rejected.get(problem, 0) + number
