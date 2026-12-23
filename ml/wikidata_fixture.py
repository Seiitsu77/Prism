"""Invented contract examples. No Wikidata requests or production mappings."""

import json

SNAPSHOT = "synthetic-wikidata-v1"


def snak(prop, v):
    if isinstance(v, str) and v.startswith("Q"):
        v = {"entity-type": "item", "id": v, "numeric-id": int(v[1:])}
    kind = "string"
    if isinstance(v, dict):
        kind = next((t for k, t in (("id", "wikibase-entityid"), ("amount", "quantity"),
                                     ("time", "time"), ("text", "monolingualtext")) if k in v))
    return dict(snaktype="value", property=prop, datavalue=dict(type=kind, value=v))


def claim(prop, v, rank="normal", **qualifiers):
    return dict(type="statement", rank=rank, mainsnak=snak(prop, v),
                qualifiers={k: [snak(k, entry) for entry in vs] for k, vs in qualifiers.items()})


def film(number, **claims):
    key = "Q" + str(number)
    return dict(schema_version=1, item_id=key, referenced={},
                provenance=dict(snapshot=SNAPSHOT, retrieved_at="2026-12-20T00:00:00Z",
                                revision=str(number), license="synthetic"),
                entity=dict(id=key, type="item", labels={"zh": {"language": "zh", "value": f"纸城{number}"}},
                            claims={k: [claim(k, v) for v in vs] for k, vs in claims.items()}))


def year(y):
    return {"time": f"+{y:04d}-00-00T00:00:00Z", "precision": 9}


def duration(minutes):
    return {"amount": f"+{minutes}", "unit": "http://www.wikidata.org/entity/Q7727"}


def samples():
    recent = {"time": "+2026-10-20T00:00:00Z", "precision": 11}
    old = {"time": "+2022-02-10T00:00:00Z", "precision": 11}
    a = film(910001, P136=["Q900200", "Q900200"], P921=["Q900600"], P577=[year(2019)],
             P2047=[duration(98)], P1476=[{"text": "Paper City", "language": "en"}],
             P179=["Q920001"], P57=["Q920002"], P161=["Q920003"], P272=["Q920004"],
             P364=["Q920005"], P166=["Q920006", "Q920006"], P345=["tt0000001"])
    a["referenced"] = {
        "Q920002": {"labels": {"mul": {"value": "云舟"}}},
        "Q920004": {"labels": {"zh": {"value": "纸城工作室"}}},
        "Q920005": {"claims": {"P305": [claim("P305", "en")]}},
    }
    a["entity"]["sitelinks"] = {k: {"site": k} for k in ("zhwiki", "enwiki", "commonswiki")}
    a["entity"]["claims"]["P444"] = [
        claim("P444", "7.5/10", P447=["Q930001"], P459=["Q900700"],
              P7887=[{"amount": "+35", "unit": "1"}], P585=[recent]),
        claim("P444", "88%", P447=["Q930002"], P459=["Q900702"], P585=[old])]
    yield a
    b = film(910002, P136=["Q900202", "Q999900"], P577=[year(2019)])
    b["entity"]["claims"]["P444"] = [
        claim("P444", v, P447=["Q930002"], P459=["Q900701"], P585=[recent])
        for v in ("70/100", "70/100", "71/100")]
    yield b
    yield film(910003, P136=["Q900206"], P577=[year(2023)])
    d = film(910004, P136=["Q900206", "Q999900"])
    d["entity"]["claims"]["P444"] = [
        claim("P444", "3/5", P447=["Q930001"], P459=["Q900700"],
              P7887=[{"amount": "+0", "unit": "1"}])]
    yield d
    yield film(910005, P444=["9", "too high"], P136=["Q900200"])
    yield film(910006)
    skipped = film(910007)
    skipped["entity"]["labels"] = {}
    yield skipped


if __name__ == "__main__":
    for row in samples():
        print(json.dumps(row, sort_keys=True, allow_nan=False))
