"""The fixed cases of the 6B trial. Films, plots and labels are all invented, and none of it is data of the service.

phase6b_films.json and phase6b_s3_ranked.json are copies of what the task gives, value for value. For every other state
`run_trial` asks the recommendation module of one commit, loaded beside ours by tests/integration/pinned.py. It stands in
for ml.phase6b_trial.run_trial, only arranges the calls as the task describes them, and ranks nothing itself.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HERE = Path(__file__).parent
_GIVEN = json.loads((_HERE / "phase6b_films.json").read_text(encoding="utf-8"))

SNAPSHOT, INITIAL = _GIVEN["snapshot"], _GIVEN["initial"]
GENRES = ("mystery", "thriller")
METHOD, SPACE, SHARE = "editorial-6b-v1", "trial-narrative-v1", 0.5
REFERENCE = "f2"  # Never a candidate.
VECTORS = {"payoff": (1, 0), "chase": (0, 1)}


@dataclass(frozen=True)
class Record:
    id: str
    zh: str
    en: str
    year: int
    minutes: int
    pacing: str | None  # From here on by the invented editorial desk, and only as long as that is permitted.
    narrative: str | None
    premise_zh: str | None
    premise_en: str | None

    @property
    def key(self) -> str:
        return key(self.id)


def key(code: str) -> str:
    return f"movie:synthetic:{code}"


FILMS: Mapping[str, Record] = {row[0]: Record(**dict(zip(_GIVEN["columns"], row, strict=True))) for row in _GIVEN["films"]}


def state(**changes: Any) -> dict[str, Any]:
    return {**INITIAL, "liked": [*INITIAL["liked"]], **changes}


STATES = {
    "S0": state(),
    "S1": state(tonight=True),
    "S2": state(taste=True),
    "S3": state(taste=True, tonight=True),
    "S4": state(taste=True, tonight=True, evidence=False),
    "S5": state(taste=True, evidence=False),
}
ORDERS = {"S0": ["b1", "b2", "b3", "b5"], "S1": ["b2", "b3"], "S2": ["b1", "b3", "b2", "b5"], "S3": ["b3", "b2"], "S4": [],
          "S5": ["b1", "b2", "b3", "b5"]}  # As the task has them. Only for comparison: nothing that ranks or writes may read this.


def s3_ranked() -> dict[str, Any]:
    return json.loads((_HERE / "phase6b_s3_ranked.json").read_text(encoding="utf-8"))


def run_trial(parts: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, Any]:
    """`parts` is what pinned.load gives."""
    media, v3, evidence = parts["media"], parts["semantic_v3"], parts["evidence_v3"]
    known = {one.id: media.Media(item_key=one.key, title=one.en, provenance=media.Provenance(SNAPSHOT), genres=GENRES, release_year=one.year, minutes=one.minutes)
             for one in FILMS.values()}
    shown = state["evidence"]
    marks = [evidence.Annotation(one.key, SNAPSHOT, dimension, value, "fact", f"{one.id}.{dimension}", METHOD)
             for one in FILMS.values() for dimension in ("pacing", "narrative") if shown and (value := getattr(one, dimension))]
    channel = None
    if state["taste"] and shown and REFERENCE in state["liked"]:
        channel = v3.ExactVectors(SNAPSHOT, SPACE, "semantic", {one.key: VECTORS[one.narrative] for one in FILMS.values() if one.narrative})
    catalog = [known[one.id] for one in FILMS.values() if one.id != REFERENCE and (not state["tonight"] or shown and one.pacing == "fast")]
    filters = {"domain": "movie", "themes": [], **({"max_minutes": state["max_minutes"]} if state["max_minutes"] else {})}
    slate = v3.experiment(catalog=catalog, snapshot=SNAPSHOT, liked=[known[code] for code in state["liked"]], excluded=[], limit=10, channel=channel,
                          share=SHARE if channel else 0, diversify=False, filters=filters)
    rows = evidence.project(slate, snapshot=SNAPSHOT, allowed_keys=frozenset(one.key for one in FILMS.values()), active_likes=frozenset(slate.likes), annotations=marks)
    ranked = {"snapshot": SNAPSHOT, "order": [row["item_key"].rpartition(":")[2] for row in rows], "likes": sorted(slate.likes), "rows": rows}
    return json.loads(json.dumps(ranked, allow_nan=False))  # Plain data, as another process would send it.
