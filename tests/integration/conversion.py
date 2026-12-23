"""Invented films in every form between the acquisition and the import, as the documents describe them.

Nothing here converts anything for real. `ml.catalog_5000` does, and test_converted_files.py compares both once
that module is on the same branch.
"""
import hashlib
import json

from app.agent.genres import MOVIE_GENRES
from backend.domains.media import Media, Provenance

SNAPSHOT = "wikidata-2026-12-23"
GENRES = {f"Q{900300 + number}": genre for number, genre in enumerate(MOVIE_GENRES)}  # Not the real ids.
_IDS = {genre: qid for qid, genre in GENRES.items()}


def film(number, genres=(), minutes=95, year=1999, review=()):
    """A line of the file that `app.wikidata acquire` writes."""
    qid = f"Q{900000 + number}"
    claims = {"P1476": [{"text": f"Invented {number}", "language": "en"}],
              "P577": [{"time": f"+{year}-00-00T00:00:00Z", "precision": 9}],
              "P2047": [{"amount": f"+{minutes}", "unit": "http://www.wikidata.org/entity/Q7727"}] if minutes else [],
              "P136": [{"entity-type": "item", "id": _IDS[genre], "numeric-id": int(_IDS[genre][1:])} for genre in genres]}
    return {"schema_version": 1, "item_id": qid, "referenced": {}, "entity": {
        "id": qid, "type": "item", "lastrevid": 5000 + number,
        "labels": {"zh": {"language": "zh", "value": f"自编电影 {number}"}},
        "claims": {name: [{"type": "statement", "rank": "normal", "mainsnak": {
            "snaktype": "value", "property": name, "datavalue": {"value": value}}} for value in values]
            for name, values in claims.items() if values}},
        "provenance": {"snapshot": SNAPSHOT, "retrieved_at": "2026-12-23T05:30:00Z", "license": "CC0-1.0",
                       "url": f"https://www.wikidata.org/wiki/{qid}", "revision": str(5000 + number),
                       **({"review": list(review)} if review else {})}}


def write(path, records):
    """Returns the SHA-256 of the file."""
    content = "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records).encode()
    path.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def acquire(path, films):
    digest = write(path, films)
    path.with_name(path.name + ".manifest.json").write_text(
        json.dumps({"snapshot": SNAPSHOT, "films": len(films), "sha256": digest}), "utf-8")


def vocabulary(version=4, status="verified", **changes):
    signed = {"reviewer": "invented for these tests"} if status == "verified" else {}
    return {"version": version, "P921": {}, "P136": {
        qid: {"term": genre, "status": status, "basis": "invented", **signed} for qid, genre in GENRES.items()}, **changes}


def adapter(words, program="wikidata-movie-3"):
    """How the converter signs its work with this vocabulary."""
    return f"{program}+v{words['version']}+{hashlib.sha256(json.dumps(words, sort_keys=True).encode()).hexdigest()}"


def convert(row, name):
    """The two records that a film becomes: a work, and what is shown about it."""
    claims = {prop: [claim["mainsnak"]["datavalue"]["value"] for claim in found]
              for prop, found in row["entity"]["claims"].items()}
    key, original = f"movie:wikidata:{row['item_id']}", claims["P1476"][0]["text"]
    year, source = int(claims["P577"][0]["time"][1:5]), {**row["provenance"], "adapter": name}
    work = Media(item_key=key, title=row["entity"]["labels"]["zh"]["value"], original_title=original, release_year=year,
                 genres=tuple(GENRES[qid] for qid in sorted(value["id"] for value in claims.get("P136", ()))),
                 minutes=int(claims["P2047"][0]["amount"]) if "P2047" in claims else None,
                 provenance=Provenance(SNAPSHOT)).to_database_record()
    work["provenance"] = {**source, **work["provenance"]}
    return work, {"schema_version": 1, "item_key": key, "source": "wikidata", "provenance": source,
                  "original_title": original, "original_language": None, "release_year": year}
