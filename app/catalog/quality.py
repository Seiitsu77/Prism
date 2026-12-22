"""How fit the catalogue is for semantic use: which metadata there is, what was cleared, what is stale.

Counts only. No title, text, key or reviewer's remark gets into the report, so it can be passed on.
docs/agent/metadata-readiness.md explains the numbers.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from backend.domains.media import TEXT_FIELDS
from sqlalchemy import Connection, Engine, func, select, text

from app.catalog.embeddings import coverage_in
from app.catalog.media import REPRESENTATION, check_representation
from app.catalog.texts import ApprovedText, approved_texts
from app.db.connection import reading
from app.db.tables import catalog_revisions

# Those that can be part of a text come first. If the recommendation module adds one, it moves there.
FIELDS = tuple(dict.fromkeys((*TEXT_FIELDS, "creators", "studios", "platforms", "release_year", "family_id", "relations",
                              "episodes", "minutes", "quality_prior", "popularity", "rating_count", "metadata_json")))
_NOT_FOR = {"episodes": ("movie", "game"), "minutes": ("game",)}
_NAMES = frozenset({"title", "original_title", "alternative_titles"})
_PERCENTILES = (10, 50, 90, 99)

# Of `relations`, only those with a known type and target count. item_key is never empty, so it counts the items.
_PRESENT = text("""
    SELECT i.state, i.domain, i.source, f.name, count(*) AS items
      FROM (SELECT 'imported' AS state, m.domain, m.source, to_jsonb(m) || jsonb_build_object(
                   'relations', EXISTS (SELECT FROM media_relations r WHERE r.from_item_key = m.item_key)) AS record
              FROM media_items m
             UNION ALL
            SELECT 'approved', e.domain, e.record ->> 'source', e.record
              FROM catalog_entries e WHERE e.to_revision IS NULL) i
     CROSS JOIN LATERAL jsonb_each(i.record) AS f (name, value)
     WHERE f.value NOT IN ('null', '[]', '{}', 'false')
     GROUP BY i.state, i.domain, i.source, f.name""")


class _Texts:
    """What the approved texts of one source, or of all, look like."""

    def __init__(self) -> None:
        self.status: Counter[str] = Counter()
        self.cleared: Counter[str] = Counter()
        self.used: Counter[str] = Counter()
        self.hashes: Counter[tuple[str, str]] = Counter()  # By domain, because searches never cross domains.
        self.lengths: list[int] = []
        self.names_only = self.exportable = 0

    def add(self, found: ApprovedText) -> None:
        self.status[found.status] += 1
        if found.media is None:
            return
        cleared = found.media.provenance.semantic_fields
        self.cleared.update(cleared)
        if found.status != "usable":
            return
        used = {name for name in cleared if getattr(found.media, name)}
        self.used.update(used)
        self.hashes[found.media.domain, found.content_hash] += 1
        self.lengths.append(len(found.media.semantic_text))
        self.names_only += used <= _NAMES
        self.exportable += found.exportable

    def report(self, shared: Counter[tuple[str, str]]) -> dict[str, Any]:
        usable = self.status["usable"]
        return {**{name: self.status[name] for name in ("usable", "no_field_cleared", "empty", "outdated_approval",
                                                        "research_only")},
                "exportable": self.exportable, "names_only": self.names_only,
                # Nothing in them says what the work is like.
                "insufficient": self.status.total() - usable + self.names_only,
                "duplicates": sum(count for key, count in self.hashes.items() if shared[key] > 1),
                "characters": _distribution(self.lengths)}


def quality(engine: Engine) -> dict[str, Any]:
    """Everything is read at one moment, so the parts of the report fit together."""
    try:
        check_representation()
        current = True
    except ValueError:
        current = False
    with reading(engine) as db:
        revision = db.scalar(select(func.max(catalog_revisions.c.revision)))
        present = _present(db)
        groups, total = {key: _Texts() for key in present}, _Texts()
        for found in approved_texts(db):
            groups[tuple(found.item_key.split(":")[:2])].add(found)
            total.add(found)
        vectors = coverage_in(db)
    return {"catalog_revision": revision, "representation_version": REPRESENTATION, "representation_is_current": current,
            "total": {**_items(sum(present.values(), Counter())), "texts": total.report(total.hashes)},
            "groups": [{"domain": domain, "source": source, **_items(present[domain, source]),
                        "fields": _fields(domain, present[domain, source], group), "texts": group.report(total.hashes)}
                       for (domain, source), group in groups.items()],
            "vectors": [asdict(found) for found in vectors]}


def _present(db: Connection) -> dict[tuple[str, str], Counter[tuple[str, str]]]:
    """For each domain and source: how many (imported or approved) items have a value in which field."""
    found: dict[tuple[str, str], Counter[tuple[str, str]]] = {}
    for row in sorted(db.execute(_PRESENT).all()):
        found.setdefault((row.domain, row.source), Counter())[row.state, row.name] = row.items
    return found


def _items(present: Counter[tuple[str, str]]) -> dict[str, int]:
    return {state: present[state, "item_key"] for state in ("imported", "approved")}


def _fields(domain: str, present: Counter[tuple[str, str]], texts: _Texts) -> dict[str, dict[str, int]]:
    """Fields that make no sense in a domain are left out, because they are not missing there."""
    return {name: {"imported": present["imported", name], "approved": present["approved", name],
                   **({"cleared": texts.cleared[name], "used": texts.used[name]} if name in TEXT_FIELDS else {})}
            for name in FIELDS if domain not in _NOT_FOR.get(name, ())}


def _distribution(lengths: Sequence[int]) -> dict[str, int] | None:
    if not lengths:
        return None
    ordered = sorted(lengths)
    return {"min": ordered[0], "max": ordered[-1],
            **{f"p{share}": ordered[-(-len(ordered) * share // 100) - 1] for share in _PERCENTILES}}


def render(report: dict[str, Any]) -> str:
    """The same numbers for people. ASCII only, because not every Windows console can print more."""
    total = report["total"]
    lines = [f"Catalogue revision {report['catalog_revision']}: {total['imported']} items imported, "
             f"{total['approved']} approved. Texts as in {report['representation_version']}."]
    if not report["representation_is_current"]:
        lines.append("WARNING: the code writes texts in another way now. See app/catalog/media.py.")
    if total["texts"]["outdated_approval"]:
        lines.append(f"WARNING: {total['texts']['outdated_approval']} approved texts are outdated. Approve these items again.")
    for group in report["groups"]:
        imported, approved = group["imported"], group["approved"]
        lines += ["", f"{group['domain']} from {group['source']}: {imported} imported, {approved} approved", "",
                  f"  {'field':20}{'imported':>16}{'approved':>16}{'cleared':>16}{'in the text':>16}"]
        for name, count in group["fields"].items():
            cells = [_share(count["imported"], imported), _share(count["approved"], approved),
                     *(_share(count[key], approved) if key in count else "-" for key in ("cleared", "used"))]
            lines.append(f"  {name:20}" + "".join(f"{cell:>16}" for cell in cells))
        lines += ["", *_describe(group["texts"], approved)]
    if len(report["groups"]) > 1:
        lines += ["", "All sources", "", *_describe(total["texts"], total["approved"])]
    lines += ["", "Vectors" if report["vectors"] else "Vectors: none"]
    for found in report["vectors"]:
        space = found["space"]
        lines.append(f"  {space['model']} {space['version']}, {space['dimension']} dimensions, {found['domain']} from "
                     f"{found['source']}: {_share(found['current'], found['approved'])} of {found['approved']} approved "
                     f"items can be found, {found['stale']} stale, {found['missing']} missing, "
                     f"{found['without_text']} without text, {found['revoked']} revoked")
    return "\n".join(lines).encode("ascii", "backslashreplace").decode()


def _describe(texts: dict[str, Any], approved: int) -> list[str]:
    rows = [("usable text", "usable"), ("  may be exported", "exportable"), ("  names only", "names_only"),
            ("  same as another item's", "duplicates"), ("no field cleared", "no_field_cleared"),
            ("cleared fields are empty", "empty"), ("approval outdated", "outdated_approval"),
            ("research only", "research_only"), ("insufficient information", "insufficient")]
    lines = [f"  {label:36}{_share(texts[name], approved):>16}" for label, name in rows]
    if spread := texts["characters"]:
        lines.append("  characters: " + ", ".join(f"{name} {spread[name]}" for name in
                                                  ("min", *(f"p{share}" for share in _PERCENTILES), "max")))
    return lines


def _share(count: int, of: int) -> str:
    return f"{count} ({100 * count / of:.0f}%)" if of else str(count)
