"""Explicit, read-only check of the 2.4C review documents. No ranking or catalog writes."""

import argparse
import json
from collections import Counter
from pathlib import Path

from ml.pilot_quality import verify
from ml.wikidata import ids
from ml.wikidata_cohorts import read_cohort

DOCS = Path(__file__).resolve().parents[2] / "docs" / "ml"


def entries(filename):
    for line in (DOCS / filename).read_text(encoding="utf-8").splitlines():
        if line.startswith("| Q"):
            fields = [cell.strip() for cell in line.strip("|").split("|")]
            if fields[0][1:].isdigit():
                yield fields


def check_tables():
    data = json.loads((DOCS / "pilot_quality/vocabulary.json").read_text(encoding="utf-8"))
    genres = list(entries("genre_review.md"))
    topics = list(entries("topic_review.md"))
    top = sorted((r for r in data if r["property"] == "P136"),
                 key=lambda r: (-r["A_active"] - r["B_active"], r["qid"]))[:20]
    assert [r[0] for r in genres] == [r["qid"] for r in top]
    assert Counter(r[-1] for r in genres) == {"批准": 12, "修订": 5, "暂缓": 3}
    observed = {(r["property"], r["qid"]): r for r in data}
    assert len({r[0] for r in topics}) == len(topics)
    assert {r[0] for r in topics} == (
        {r["qid"] for r in data if r["property"] == "P921"} | {"Q349", "Q638", "Q198"}
    )
    for prop, rows in (("P136", genres), ("P921", topics)):
        for row in rows:
            key = prop, row[0]
            if key not in observed:
                assert prop == "P921" and row[2:4] == ["0", "0"] and row[-1].startswith("暂缓")
                continue
            source = observed[key]
            assert row[1] in source["labels"]["en"], key
            if len(row) == 10:
                assert all(row) and row[5] in ("高", "中", "低") and row[9] in ("批准", "修订", "暂缓")
                counts = row[7:9]
                label = row[4]
            else:
                assert prop == "P921" and len(row) == 5
                counts = row[3:5]
                label = row[2]
            assert list(map(int, counts)) == [source["A_active"], source["B_active"]], key
            local = [s for code, names in source["labels"].items() if code.startswith("zh") for s in names]
            if prop == "P136":
                assert any(name in label for name in local), key
            else:
                assert label in (local or ["—"]), key
    return genres, topics


def check_coverage(directory):
    genres, topics = check_tables()
    verify(directory)
    recommended = {r[0] for r in genres if r[-1] == "批准"}
    revised = {r[0] for r in genres if r[-1] == "修订"}
    topic_candidates = [r[0] for r in topics if len(r) == 10 and r[-1] == "修订"]
    assert len(topic_candidates) == 12
    scenarios = {
        "P136": [{r[0] for r in genres[:3]}, {r[0] for r in genres[:5]}, recommended,
                 recommended | {"Q2484376"}, recommended | revised, {r[0] for r in genres}],
        "P921": [set(topic_candidates[:6]), set(topic_candidates[6:]), set(topic_candidates)],
    }
    expected = {
        "years": {"P136": [137, 154, 168, 169, 170, 174], "P921": [3, 3, 6]},
        "visibility": {"P136": [129, 157, 175, 180, 181, 184], "P921": [12, 5, 17]},
    }
    for name, totals in expected.items():
        rows, _, _ = read_cohort(directory / f"pilot-{name}.jsonl", visibility=name == "visibility")
        for prop, groups in scenarios.items():
            films = [set(ids(row["entity"], prop)) for row in rows]
            counts = [sum(not keys.isdisjoint(group) for keys in films) for group in groups]
            assert counts == totals[prop], (name, prop, counts)
            print(name, prop, counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    check_coverage(parser.parse_args().directory)
