"""A made-up Wikidata. It answers the same requests as the real one, from entries that were invented here.

Its query service is a real one: rdflib runs the queries on a graph of these entries.
"""
import copy
import json
import re
import socket
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
import rdflib

from app.wikidata.client import Answer, Client
from app.wikidata.pipeline import API, SPARQL, acquire

NOW = datetime(2027, 1, 15, 3, tzinfo=timezone.utc)
WD, WDT = "http://www.wikidata.org/entity/", "http://www.wikidata.org/prop/direct/"
PAGES = "http://wikiba.se/ontology#sitelinks"
PORNOGRAPHIC, PORNOGRAPHY, SUBGENRE = "Q185529", "Q291", "Q900092"
UNDECIDED, BELOW_UNDECIDED = ("Q2292320", "Q141693752"), "Q900093"
SHORT, TV_FILM, EPISODE, ANIMATED_SHORT = "Q24862", "Q506240", "Q21191270", "Q900090"
MINUTE, SECOND, HOUR = "Q7727", "Q11574", "Q25235"
_GRAPHS = {}


@pytest.fixture(autouse=True)
def only_this_computer(monkeypatch):
    """Whatever goes wrong here, it does not reach the real Wikidata."""
    connect = socket.socket.connect

    def guarded(self, address):
        assert address[0] in ("127.0.0.1", "::1"), f"a test tried to connect to {address}"
        return connect(self, address)
    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.delenv("PRISM_WIKIDATA_CONTACT", raising=False)


def item(qid):
    return "wikibase-item", {"type": "wikibase-entityid", "value": {
        "entity-type": "item", "id": qid, "numeric-id": int(qid[1:])}}


def day(text, precision=11):
    return "time", {"type": "time", "value": {
        "time": f"+{text}T00:00:00Z", "timezone": 0, "before": 0, "after": 0, "precision": precision,
        "calendarmodel": WD + "Q1985727"}}


def length(amount, unit=MINUTE):
    return "quantity", {"type": "quantity", "value": {"amount": f"+{amount}", "unit": WD + unit}}


def text(value, datatype="external-id"):
    return datatype, {"type": "string", "value": value}


def snak(property_, value):
    if value is None:
        return {"snaktype": "somevalue", "property": property_, "datatype": "wikibase-item"}
    return {"snaktype": "value", "property": property_, "datatype": value[0], "datavalue": value[1]}


def claim(property_, value, rank="normal", **qualifiers):
    return {"id": f"{property_}$made-up", "type": "statement", "rank": rank, "mainsnak": snak(property_, value),
            **({"qualifiers": {name: [snak(name, v)] for name, v in qualifiers.items()},
                "qualifiers-order": list(qualifiers)} if qualifiers else {}),
            "references": [{"hash": "0", "snaks": {}, "snaks-order": []}]}


def entry(qid, labels=None, claims=None, **changes):
    grouped = {}
    for one in claims or ():
        grouped.setdefault(one["mainsnak"]["property"], []).append(one)
    return {"pageid": 1, "ns": 0, "title": qid, "lastrevid": 1000 + int(qid[1:]), "modified": "2027-01-10T08:00:00Z",
            "type": "item", "id": qid,
            "labels": {code: {"language": code, "value": value} for code, value in (labels or {}).items()},
            "descriptions": {"en": {"language": "en", "value": "made up"}}, "aliases": {}, "claims": grouped,
            "sitelinks": {}, **changes}


def links(*sites):
    return {site: {"site": site, "title": "x", "badges": []} for site in sites}


def film(number, released, *extra, kind="Q11424", precision=11, labels=None, **changes):
    """A film with one release date, 90 minutes long unless `extra` says something else."""
    known = {c["mainsnak"]["property"] for c in extra}
    claims = [claim("P31", item(kind)), *([claim("P577", day(released, precision))] if released else []),
              *([] if "P2047" in known else [claim("P2047", length(90))]), *extra]
    return entry(f"Q{number}", labels if labels is not None else {"en": f"Film {number}", "ja": "映画"}, claims, **changes)


CLASSES = [
    entry("Q11424", {"en": "film"}), entry("Q24869", {"en": "feature film"}, [claim("P279", item("Q11424"))]),
    entry("Q29168811", {"en": "animated feature film"}, [claim("P279", item("Q24869"))]),
    entry(SHORT, {"en": "short film"}, [claim("P279", item("Q11424"))]),
    entry(TV_FILM, {"en": "television film"}, [claim("P279", item("Q11424"))]),
    entry(EPISODE, {"en": "television series episode"}),
    # Two levels below short film.
    entry("Q900089", {"en": "short film by technique"}, [claim("P279", item(SHORT))]),
    entry(ANIMATED_SHORT, {"en": "animated short film"}, [claim("P279", item("Q900089"))]),
    entry(PORNOGRAPHY, {"en": "pornography"}), entry(PORNOGRAPHIC, {"en": "pornographic film"}, [claim("P279", item("Q11424"))]),
    entry("Q900091", {"en": "made-up kind of it"}, [claim("P279", item(PORNOGRAPHIC))]),
    entry(SUBGENRE, {"en": "made-up kind of that kind"}, [claim("P279", item("Q900091"))]),
    # Nobody has decided about these. What they are called here is made up.
    *(entry(qid, {"en": f"undecided {n}"}, [claim("P279", item(PORNOGRAPHIC))]) for n, qid in enumerate(UNDECIDED)),
    entry(BELOW_UNDECIDED, {"en": "kind of an undecided one"}, [claim("P279", item(UNDECIDED[0]))]),
]


class FakeWikidata:
    def __init__(self, *entries):
        self.entries = {e["id"]: e for e in (*CLASSES, *entries)}
        self.redirects, self.deleted = {}, set()  # As the API sees it. The query service is always a bit behind.
        self.key_by = "asked"  # How the API reports a redirect: "asked", "target" or "bare".
        self.left_out = lambda ids: ()  # Entries that would make an answer too large.
        self.widest = 1000  # The most years that the query service manages before its time runs out.
        self.spent = 0.0  # Every answer takes a quarter of a second.
        self.faults = {}  # What happens instead of an answer, by the number of the request.
        self.asked = []
        self.slept = []

    def merge(self, old, new):
        self.redirects[old] = new

    def send(self, url, headers, timeout):
        self.asked.append(url)
        self.headers = headers
        self.spent += 0.25
        if fault := self.faults.pop(len(self.asked), None):
            fault = fault() if callable(fault) else fault
            if isinstance(fault, BaseException):
                raise fault
            return fault
        params = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
        years = re.findall(r'\?date (?:>=|<) "(\d{4})', params.get("query", ""))
        if years and int(years[1]) - int(years[0]) > self.widest:
            return Answer(500, {}, b"java.util.concurrent.TimeoutException")
        found = {API: self._api, SPARQL: self._query}[url.partition("?")[0]](params)
        return Answer(200, {}, json.dumps(found).encode())

    def client(self, **options):
        options = {"send": self.send, "sleep": self.slept.append, "clock": lambda: sum(self.slept) + self.spent,
                   "jitter": lambda: 0.0, **options}
        return Client("Test/1 (https://prism.test)", **options)

    def run(self, selection, output, *, now=lambda: NOW, **options):
        return acquire(selection, output, self.client(**options), now=now)

    def batches(self):
        """The ids in each request for films."""
        asked = [parse_qs(urlsplit(url).query) for url in self.asked if url.startswith(API)]
        return [params["ids"][0].split("|") for params in asked if "sitelinks" in params["props"][0]]

    def ids_asked_for(self):
        return [qid for batch in self.batches() for qid in batch]

    def queries(self):
        """The first and the last year of each query for candidates."""
        asked = [parse_qs(urlsplit(url).query)["query"][0] for url in self.asked if url.startswith(SPARQL)]
        found = [re.findall(r'\?date (?:>=|<) "(\d{4})', query) for query in asked]
        return [(int(years[0]), int(years[1]) - 1) for years in found if years]

    def _api(self, params):
        assert (params["action"], params["format"], params["maxlag"], params["redirects"]) == (
            "wbgetentities", "json", "5", "yes")
        ids, props = (params[name].split("|") for name in ("ids", "props"))
        languages = params["languages"].split("|") if "languages" in params else None
        assert 1 <= len(ids) <= 50 and len(set(ids)) == len(ids)
        found = {}
        for qid in ids:
            if qid in self.left_out(ids):
                continue
            target = self.redirects.get(qid, qid)
            if qid in self.deleted or target not in self.entries:
                found[qid] = {"id": qid, "missing": ""}
                continue
            full = copy.deepcopy(self.entries[target])
            answer = {name: full[name] for name in ("type", "id")}
            if "info" in props:
                answer |= {name: full[name] for name in ("pageid", "ns", "title", "lastrevid", "modified")}
            for name in ("labels", "aliases", "descriptions"):
                if name in props:
                    answer[name] = {
                        code: v for code, v in full[name].items() if languages is None or code in languages} or []
            for name in ("claims", "sitelinks"):
                if name in props:
                    answer[name] = full[name] or []
            if target != qid and self.key_by != "bare":
                answer["redirects"] = {"from": qid, "to": target}
            found[qid if self.key_by == "asked" else target] = answer
        return {"entities": found, "success": 1}

    def _query(self, params):
        # The same entries always give the same results, and rdflib takes a while.
        about = {qid: ({name: e["claims"].get(name) for name in ("P31", "P279", "P577")}, len(e["sitelinks"]))
                 for qid, e in self.entries.items()}
        graph, results = _GRAPHS.setdefault(json.dumps(about, sort_keys=True), (rdflib.Graph(), {}))
        if not len(graph):
            for qid, (claims, pages) in about.items():
                graph.add((rdflib.URIRef(WD + qid), rdflib.URIRef(PAGES), rdflib.Literal(pages)))
                for name, some in claims.items():
                    best = [c for c in some or () if c["rank"] == "preferred"] or [
                        c for c in some or () if c["rank"] == "normal"]
                    for value in (c["mainsnak"]["datavalue"]["value"] for c in best if "datavalue" in c["mainsnak"]):
                        if not isinstance(value, dict):
                            continue
                        graph.add((rdflib.URIRef(WD + qid), rdflib.URIRef(WDT + name), rdflib.URIRef(WD + value["id"])
                                   if "id" in value else rdflib.Literal(value["time"][1:].replace("-00", "-01"),
                                                                        datatype=rdflib.XSD.dateTime)))
        query = params["query"]
        if query not in results:
            results[query] = json.loads(graph.query(query).serialize(format="json"))
        return results[query]


@pytest.fixture
def world():
    """Films of three decades. Every seventh has something that rules it out, by the last digit of the year."""
    films, number = [], 1000
    for decade, amount in ((1980, 70), (1990, 130), (2000, 90)):
        for n in range(amount):
            number += 7
            films.append(film(number, f"{decade + n % 10}-0{1 + n % 9}-15", claim("P57", item(f"Q{90000 + n % 60}")),
                              claim("P364", item("Q80001")), claim("P136", item(f"Q{70000 + n % 5}"))))
    people = [entry(f"Q{90000 + n}", {"mul": f"Person {n}"}) for n in range(60)]
    genres = [entry(f"Q{70000 + n}", {"zh": f"类型{n}"}) for n in range(5)]
    language = entry("Q80001", {"en": "English"}, [claim("P305", text("en")), claim("P218", text("en")),
                                                   claim("P1", text("not needed"))])
    return FakeWikidata(*films, *people, *genres, language)


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def shares(manifest):
    return {name: tally["films"] for name, tally in manifest["report"]["strata"].items()}


def decades(path):
    years = [int(re.match(r"\+(\d{4})", row["entity"]["claims"]["P577"][0]["mainsnak"]["datavalue"]["value"]["time"])[1])
             for row in rows(path)]
    return dict(Counter(year // 10 * 10 for year in years))
