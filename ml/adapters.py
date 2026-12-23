"""Local source normalization, independent of retrieval and application state."""

import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Protocol

from backend.domains.catalog import SyntheticCatalogAdapter
from backend.domains.media import Media, Provenance, clean, labels, required

from . import wikidata as wd


def _id(value: object) -> str:
    if type(value) is int and value > 0:
        return str(value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()) and int(value) > 0:
        return str(int(value))
    raise ValueError("invalid source id")


def _optional(value: str | None) -> str | None:
    return (clean(value) or None) if value is not None else None


def _year(value: str | None) -> int | None:
    value = _optional(value)
    if value is None or value == "0000-00-00":
        return None
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("invalid date")
    try:
        return date.fromisoformat(value).year
    except ValueError:
        raise ValueError("invalid date") from None


def _names(values: list | None) -> tuple[str, ...]:
    if values is None:
        return ()
    if not isinstance(values, list):
        raise ValueError("expected array")
    return labels([v.get("name") if isinstance(v, dict) else v for v in values])


def _prior(value: float | None) -> float | None:
    if value is None:
        return None
    if type(value) not in (float, int) or not 0 <= value <= 10:
        raise ValueError("invalid ten-point score")
    return value / 10


def _title(localized: str | None, original: str | None) -> str:
    title = _optional(localized) or original
    if not title:
        raise ValueError("missing title")
    return title


class BangumiArchiveAdapter:
    """Archive subject records only. No episode count inferred from platform or tags."""

    def normalize(self, row: dict, *, snapshot: str) -> Media | None:
        if type(row.get("type")) is int and row["type"] in (1, 3, 4, 6):
            return None  # Valid archive subject outside the animation subset.
        if type(row.get("type")) is not int or row["type"] != 2:
            raise ValueError("expected animation subject")
        original = _optional(row.get("name"))
        return Media(
            item_key="anime:bangumi:" + _id(row.get("id")),
            title=_title(row.get("name_cn"), original),
            original_title=original,
            description=_optional(row.get("summary")),
            tags=_names(row.get("tags")) + _names(row.get("meta_tags")),
            release_year=_year(row.get("date")),
            quality_prior=_prior(row.get("score")),
            provenance=Provenance(snapshot),
        )


class TMDBMovieAdapter:
    """One movie details object, not a paginated search response."""

    def normalize(self, row: dict, *, snapshot: str) -> Media:
        collection = row.get("belongs_to_collection")
        family = None
        if collection is not None:
            if not isinstance(collection, dict):
                raise ValueError("invalid collection")
            family = _id(collection.get("id"))
        original = _optional(row.get("original_title"))
        return Media(
            item_key="movie:tmdb:" + _id(row.get("id")),
            title=_title(row.get("title"), original),
            original_title=original,
            description=_optional(row.get("overview")),
            genres=_names(row.get("genres")),
            studios=_names(row.get("production_companies")),
            minutes=row.get("runtime"),
            family_id=family,
            release_year=_year(row.get("release_date")),
            quality_prior=_prior(row.get("vote_average")),
            popularity=row.get("popularity"),
            rating_count=row.get("vote_count"),
            provenance=Provenance(snapshot),
        )


@dataclass(frozen=True)
class ResearchMovie:
    """A research row deliberately has no public catalog domain or ranking fields."""

    item_key: str
    title: str
    genres: tuple[str, ...]
    release_year: int | None
    provenance: Provenance

    def record(self) -> dict:
        return {"research_only": True, **asdict(self)}


class MovieLensAdapter:
    """MovieLens 32M movies.csv only. Reject user-level and joined records."""

    columns = ("movieId", "title", "genres")

    def normalize(self, row: dict, *, snapshot: str) -> ResearchMovie:
        if set(row) != set(self.columns) or not all(isinstance(v, str) for v in row.values()):
            raise ValueError("expected movies.csv columns")
        title = required(row["title"])
        suffix = re.search(r" \(([1-9][0-9]{3})\)$", title)
        genres = clean(row["genres"])
        return ResearchMovie(
            item_key="movie:movielens:" + _id(row["movieId"]),
            title=required(title[:suffix.start()]) if suffix else title,
            genres=() if genres in ("", "(no genres listed)") else labels(genres.split("|")),
            release_year=int(suffix[1]) if suffix else None,
            provenance=Provenance(snapshot),
        )


@dataclass(frozen=True)
class WikidataMovieAdapter:
    """One handoff v1 envelope. The requested ID survives Wikidata redirects."""

    vocabulary: wd.Vocabulary | None = None

    def normalize(self, row: dict, *, snapshot: str) -> Media | None:
        entity = wd.validate(row, snapshot)
        refs = row.get("referenced", {})
        original = wd.unique(wd.text(wd.obj(v).get("text")) for v in wd.values(entity, "P1476"))
        title = wd.display_title(entity, refs, original)
        if not title:
            return None
        mapping = self.vocabulary or wd.vocabulary(row)
        return Media(
            item_key="movie:wikidata:" + row["item_id"],
            title=title, original_title=original, alternative_titles=tuple(wd.aliases(entity)),
            genres=tuple(mapping.genres[k] for k in wd.ids(entity, "P136") if k in mapping.genres),
            themes=tuple(mapping.themes[k] for k in wd.ids(entity, "P921") if k in mapping.themes),
            creators=tuple(wd.names(entity, refs, "P57")),
            studios=tuple(wd.names(entity, refs, "P272")),
            release_year=min((d.year for v in wd.values(entity, "P577")
                              if (d := wd.time_parts(v))), default=None),
            minutes=max((m for v in wd.values(entity, "P2047") if (m := wd.minutes(v))), default=None),
            family_id=wd.unique(wd.ids(entity, "P179")),
            metadata_json=wd.metadata(row), provenance=Provenance(snapshot),
        )


class Adapter(Protocol):
    def normalize(self, row: dict, *, snapshot: str) -> Media | ResearchMovie | None: ...


ADAPTERS: dict[str, Adapter] = {
    "wikidata": WikidataMovieAdapter(),
    "synthetic": SyntheticCatalogAdapter(),
    "bangumi": BangumiArchiveAdapter(),
    "tmdb": TMDBMovieAdapter(),
    "movielens": MovieLensAdapter(),
}
