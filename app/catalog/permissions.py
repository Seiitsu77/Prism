"""What each source may be used for. docs/agent/source-permissions.md explains the policy.

Being able to fetch data says nothing about what may be done with it. Every use is a decision of its
own, made by a person and recorded with its basis. Without one the answer is no, and what a record
says about its own licence never counts.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import Connection, Engine, insert, text

from app.catalog.records import not_cleared, research_only
from app.db.connection import reading
from app.db.tables import source_permissions

# train and image are only recorded: nothing here trains a model or shows a picture.
USES = ("store", "display", "embed", "redistribute", "train", "image")
# What the application does with a source, and what has to be allowed for it.
NEEDS = {
    "imported": ("store",),
    "served": ("store", "display"),
    "semantic": ("embed",),
    "exportable": ("embed", "redistribute"),
    "vectors": ("embed",),
    "presentations": ("store", "display"),
    "titles": ("store", "display"),
}

_LATEST = """
    SELECT DISTINCT ON (source, use) *, valid_until < CAST(now() AT TIME ZONE 'UTC' AS date) AS ended
      FROM source_permissions ORDER BY source, use, decision DESC"""

_IN_USE = """
    WITH served AS (
        SELECT split_part(item_key, ':', 2) AS source, count(*) AS served,
               count(*) FILTER (WHERE semantic_fields <> '{}') AS semantic,
               count(*) FILTER (WHERE semantic_export) AS exportable
          FROM catalog_entries WHERE to_revision IS NULL GROUP BY 1
    ), imported AS (SELECT source, count(*) AS imported FROM media_items GROUP BY 1
    ), vectors AS (SELECT split_part(item_key, ':', 2) AS source, count(*) AS vectors FROM media_embeddings GROUP BY 1
    ), presentations AS (SELECT source, count(*) AS presentations FROM media_presentations GROUP BY 1
    ), titles AS (SELECT source, count(DISTINCT item_key) AS titles FROM localized_titles GROUP BY 1
    )
    SELECT source, coalesce(imported, 0) AS imported, coalesce(served, 0) AS served, coalesce(semantic, 0) AS semantic,
           coalesce(exportable, 0) AS exportable, coalesce(vectors, 0) AS vectors,
           coalesce(presentations, 0) AS presentations, coalesce(titles, 0) AS titles
      FROM (SELECT DISTINCT source FROM source_permissions) decided
      FULL JOIN imported USING (source) FULL JOIN served USING (source)
      FULL JOIN vectors USING (source) FULL JOIN presentations USING (source)
      FULL JOIN titles USING (source)
     ORDER BY source"""


class NotPermitted(ValueError):
    """Names the source, the use and the reason."""


@dataclass(frozen=True)
class Terms:
    """Where the decision can be checked, and under which conditions it holds."""
    terms_url: str | None = None
    terms_dated: date | None = None
    valid_until: date | None = None  # The last day.
    max_age_days: int | None = None  # How long data may be kept.
    notice: str | None = None  # What has to be shown, word for word.


class Permissions:
    """The decisions as of now. While `hold` is true, nobody can add one before the transaction ends.

    So take this before any other lock: whatever is written afterwards was allowed when it was committed.
    """

    def __init__(self, db: Connection, *, hold: bool = True) -> None:
        if hold:
            db.execute(text("LOCK TABLE source_permissions IN SHARE MODE"))
        self.latest = {(row.source, row.use): row for row in db.execute(text(_LATEST))}

    def problem(self, source: str, *uses: str) -> str | None:
        """Why the source may not be used in all of these ways, or None."""
        for use in uses:
            if reason := self._why_not(source, use):
                return f"{source} has no permission for {use!r}: {reason}"
        return None

    def require(self, source: str, *uses: str) -> None:
        if problem := self.problem(source, *uses):
            raise NotPermitted(problem)

    def _why_not(self, source: str, use: str) -> str | None:
        row = self.latest.get((source, use))
        if row is None:
            return "nobody has decided about it"
        if not row.allowed:
            return "it was denied"
        if row.ended:
            return f"it ended on {row.valid_until}"
        # Conditions that nothing takes care of yet. Going ahead anyway would break them.
        if row.max_age_days is not None:
            return f"data may be kept for {row.max_age_days} days, and nothing removes it in time yet"
        if row.notice is not None:
            return "it requires a notice, and nothing shows it yet"
        return None


def decide(engine: Engine, source: str, uses: Sequence[str], *, allowed: bool, basis: str, decided_by: str,
           terms: Terms = Terms()) -> dict[str, Any]:
    """Records a decision for each use, unless the current one is the same. Earlier ones stay on record.

    Denying a use stops what is asked for from now on. It neither withdraws nor deletes anything, so
    look at `not_permitted` in the answer: that is what is still there.
    """
    _check(source, uses, allowed, basis, decided_by, terms)
    values = {"allowed": allowed, "basis": basis, "decided_by": decided_by, **asdict(terms)}
    with engine.begin() as db:
        # One decision at a time, and none while something is being written that depends on it.
        db.execute(text("LOCK TABLE source_permissions IN SHARE ROW EXCLUSIVE MODE"))
        latest = Permissions(db, hold=False).latest
        new = [use for use in dict.fromkeys(uses)
               if (row := latest.get((source, use))) is None or {name: getattr(row, name) for name in values} != values]
        if new:
            db.execute(insert(source_permissions), [{"source": source, "use": use, **values} for use in new])
    found = next(found for found in overview(engine) if found["source"] == source)
    return {"recorded": new, "unchanged": [use for use in dict.fromkeys(uses) if use not in new], **found}


def overview(engine: Engine) -> list[dict[str, Any]]:
    """For every source: what is allowed, what there is of it, and what of that has no permission (any more)."""
    with reading(engine) as db:
        permissions, rows = Permissions(db, hold=False), db.execute(text(_IN_USE)).all()
    report = []
    for row in rows:
        in_use = {name: getattr(row, name) for name in NEEDS}
        report.append({
            "source": row.source,
            "uses": {use: _describe(permissions, row.source, use) for use in USES},
            "in_use": in_use,
            "not_permitted": {name: problem for name, uses in NEEDS.items()
                              if in_use[name] and (problem := permissions.problem(row.source, *uses))}})
    return report


def _describe(permissions: Permissions, source: str, use: str) -> dict[str, Any]:
    row = permissions.latest.get((source, use))
    if row is None:
        return {"allowed": False, "reason": "nobody has decided about it"}
    reason = permissions._why_not(source, use)
    stated = {name: getattr(row, name) for name in ("basis", "decided_by", *Terms.__dataclass_fields__)}
    return {"allowed": reason is None, **({"reason": reason} if reason else {}),
            "decided_at": row.created_at.isoformat(),
            **{name: value.isoformat() if isinstance(value, date) else value
               for name, value in stated.items() if value is not None}}


def _check(source: str, uses: Sequence[str], allowed: bool, basis: str, decided_by: str, terms: Terms) -> None:
    if not re.fullmatch(r"[a-z0-9_-]+", source):
        raise ValueError("a source is written as in an item key: a-z, 0-9, _ and -")
    if not uses or not set(uses) <= set(USES):
        raise ValueError(f"name at least one of these uses: {', '.join(USES)}")
    if not (basis.strip() and decided_by.strip()):
        raise ValueError("say on what basis, and who decided it")
    if terms.terms_url is not None and not re.fullmatch(r"https?://\S+", terms.terms_url):
        raise ValueError("terms_url must be a web address")
    if not allowed:
        if (terms.valid_until, terms.max_age_days, terms.notice) != (None, None, None):
            raise ValueError("only a permission can have conditions")
        return
    if research_only({"source": source}, None):
        raise ValueError(f"{source} is licensed for research only")
    if not_cleared({"source": source}):
        raise ValueError(f"{source} is not used, which only a change of app/catalog/records.py can alter")
    if terms.valid_until is not None and terms.valid_until < datetime.now(timezone.utc).date():
        raise ValueError("valid_until is in the past")
    if terms.max_age_days is not None and terms.max_age_days < 1:
        raise ValueError("max_age_days must be at least 1")
    if terms.notice is not None and not terms.notice.strip():
        raise ValueError("the notice is empty")
