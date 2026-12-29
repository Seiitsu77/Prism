"""Internal synthetic evidence for backend review. Never forward this object to a model."""

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass

from .media import split_key
from .ranking import match_themes
from .semantic_v3 import Slate
from .structured import NEAR_MINUTES, NEAR_YEARS

VERSION = "recommendation-evidence-3"
DIMENSIONS = frozenset({"theme", "setting", "mood", "pacing", "relationship", "narrative"})
_ORIGINS = {"fact": "recorded", "extracted": "text_supported", "inferred": "uncertain"}


@dataclass(frozen=True)
class Annotation:
    """One reviewed primary value per dimension. A locator identifies the supporting record/span."""

    item_key: str
    snapshot: str
    dimension: str
    value: str
    origin: str
    locator: str
    method_version: str

    def __post_init__(self):
        if (split_key(self.item_key)[:2] != ("movie", "synthetic")
                or not self.snapshot.startswith("synthetic-") or self.dimension not in DIMENSIONS
                or self.origin not in _ORIGINS or any(not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", code)
                                                      for code in (self.value, self.locator, self.method_version))):
            raise ValueError("expected synthetic evidence codes")


def _comparisons(item, ref, by_key):
    for dimension in sorted(DIMENSIONS):
        a = by_key.get((item.item_key, dimension))
        b = by_key.get((ref.item_key, dimension))
        if not a or not b:
            continue
        yield {
            "dimension": dimension, "relation": "shared" if a.value == b.value else "different",
            "use": "display_only", "candidate": asdict(a), "reference": asdict(b),
            "confidence": [_ORIGINS[a.origin], _ORIGINS[b.origin]],
        }


def _matches(item, ref, detail):
    if not detail.has_substantive_match:
        return {}
    result = {}
    for name in ("genres", "creators", "studios"):
        if getattr(detail.parts, name):
            result[name] = sorted(set(getattr(item, name)).intersection(getattr(ref, name)))
    if detail.parts.family:
        result["family_id"] = item.family_id
    for field, part, threshold in (("release_year", detail.parts.year, NEAR_YEARS),
                                   ("minutes", detail.parts.minutes, NEAR_MINUTES)):
        a, b = getattr(item, field), getattr(ref, field)
        if part and abs(a - b) <= threshold:
            result[field] = [a, b]
    return result


def project(
    slate: Slate, *, snapshot: str, allowed_keys: frozenset[str], active_likes: frozenset[str],
    annotations: Iterable[Annotation] = (),
) -> list[dict]:
    """Pass only currently cleared annotations and keys. A stale slate requires a fresh request."""
    involved = set(slate.likes).union(d.item.item_key for d in slate.decisions)
    if (not isinstance(active_likes, frozenset) or active_likes != slate.likes.keys()
            or not isinstance(allowed_keys, frozenset) or not involved.issubset(allowed_keys)
            or any(m.provenance.snapshot != snapshot for m in slate.likes.values())
            or any(d.item.provenance.snapshot != snapshot for d in slate.decisions)):
        raise ValueError("revalidate the slate")
    by_key = {}
    for fact in annotations:
        if fact.snapshot != snapshot:
            raise ValueError("stale annotation")
        if fact.item_key in involved and by_key.setdefault((fact.item_key, fact.dimension), fact) != fact:
            raise ValueError("conflicting primary annotations")

    result = []
    for rank, decision in enumerate(slate.decisions, 1):
        item = decision.item
        factors = []
        refs = set()
        detail = decision.structured
        if detail and detail.reference_key:
            key = detail.reference_key
            ref = slate.likes[key]
            # Repetition is a maximum across shared genres, counting all distinct active likes.
            sources = {g: sorted(k for k, m in slate.likes.items() if g in m.genres)
                       for g in detail.evidence}
            factors.append({
                "channel": "structured", "reference_key": key, "origin": "fact", "use": "ranking",
                "contributions": {k: v * (1 - decision.share) for k, v in detail.positive.items()},
                "repetition_sources": sources, "shared": _matches(item, ref, detail),
                "confidence": "observed_fields_only",
            })
            if detail.has_substantive_match:
                refs.add(key)
        pair = decision.neighbour
        if pair:
            channel = slate.strategy.split("+")[-1]
            factors.append({
                "channel": channel, "reference_key": pair.reference_key, "origin": "computed",
                "use": "ranking", "space": slate.space, "cosine": pair.cosine,
                "contributions": {"cosine": decision.share * pair.cosine},
                "confidence": "similarity_only",
            })
            refs.add(pair.reference_key)
        comparisons = [c for key in sorted(refs) for c in _comparisons(item, slate.likes[key], by_key)]
        cold = slate.selection == "cold-start-1"
        result.append({
            "version": VERSION, "item_key": item.item_key, "source": item.source, "snapshot": snapshot,
            "filters": {"themes": list(slate.filters["themes"]),
                        "matched": list(match_themes(item, slate.filters["themes"])),
                        "max_minutes": slate.filters.get("max_minutes"), "minutes": item.minutes,
                        "avoided": list(slate.avoided)},
            "ranking": {"strategy": slate.strategy, "space": slate.space,
                        "requested_share": slate.requested_share, "effective_share": decision.share,
                        "relevance": decision.relevance, "factors": factors},
            "selection": {"method": slate.selection, "rank": rank, "mmr_penalty": decision.penalty,
                          "family_id": item.family_id,
                          "exploration": {"genres": list(item.genres),
                                          "decade": item.release_year // 10 * 10 if item.release_year else None}
                          if cold else None},
            "comparisons": comparisons,
        })
    return result
