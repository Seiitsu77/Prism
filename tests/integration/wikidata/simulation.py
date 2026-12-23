"""The run for the first catalogue, at its full size, with a made-up Wikidata on this computer. No network.

    app\\.venv\\Scripts\\python -m tests.integration.wikidata.simulation

It runs the real command three times in processes of their own: once undisturbed, once with one request in ten going
wrong and the process killed eight times, and once with too few well-known films. Then it compares the files of the
first two. It takes two or three minutes and 3 GB in a temporary folder, which it deletes. It is not a test that pytest
collects. How many candidates there are, how large an entry is and how much is filled in follows what the pilot of 500
films found. The time that a real server would need does not."""
import bisect
import gzip
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from collections import Counter
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app.wikidata import __main__ as command
from app.wikidata import pipeline
from tests.integration.wikidata.conftest import CLASSES, UNDECIDED, claim, entry, film, item, length, links, text

PLAN = Path(pipeline.__file__).with_name("plans") / "catalog-5000.json"
# Candidates by the least number of pages, for 1950-1959 to 2020-2026.
CANDIDATES = {
    30: (414, 233, 252, 367, 617, 898, 686, 409),
    10: (1665, 1281, 1930, 2633, 2420, 2347, 3991, 2293),
    3: (7739, 7934, 9554, 7213, 8706, 14605, 17138, 4481),
    0: (6746, 11433, 13441, 17455, 16133, 25070, 41106, 21152),
}
TOO_FEW = (414, 120, 90, 367, 617, 200, 300, 200)  # Of these 2,308, a run may take at most 1,845.
MOST_PAGES = {30: 90, 10: 29, 3: 9, 0: 2}
BYTES = {30: 131_000, 10: 60_000, 3: 25_000, 0: 8_000}
CAST = {30: 24, 10: 12, 3: 7, 0: 3}
FIRST, PEOPLE, GENRES, SUBJECTS, LANGUAGES, SENSITIVE = 10_000_000, 5_000_000, 4_000_000, 4_100_000, 3_000_000, 2_000_001
MADE_UP_CLASSES = {one["id"]: one for one in CLASSES}


class World:
    """Everything about a film follows from its number, so that nothing has to be kept."""

    def __init__(self, candidates):
        self.films = [(low, decade) for low, sizes in candidates.items() for decade, size in enumerate(sizes) for _ in range(size)]
        random.Random(11).shuffle(self.films)
        self.by_decade = [[FIRST + n for n, (_, d) in enumerate(self.films) if d == decade] for decade in range(8)]
        self.noise = random.Random(5).randbytes(1 << 20).hex()

    def year(self, n):
        decade = self.films[n - FIRST][1]
        return 1950 + 10 * decade + zlib.crc32(b"%d" % n) % (10 if decade < 7 else 6)

    def pages(self, n):
        low = self.films[n - FIRST][0]
        return low + zlib.crc32(b"pages %d" % n) % (MOST_PAGES[low] - low + 1)

    @lru_cache(100)  # noqa: B019 - there is one world per process
    def film(self, n):
        low, draw = self.films[n - FIRST][0], random.Random(n)
        known, claims = low >= 10, []

        def some(chance, property_, first, spread, amount=1):
            """Few are named often and many rarely."""
            if draw.random() < chance:
                claims.extend(claim(property_, item(f"Q{first + int(draw.paretovariate(.6) * 20) % spread}")) for _ in range(amount))

        some(.99 if known else .93, "P136", GENRES, 900, draw.choice((1, 1, 2, 3)))
        some(1 if known else .97, "P57", PEOPLE, 900_000)
        some(.97 if known else .85, "P161", PEOPLE, 900_000, int(draw.expovariate(1 / CAST[low])) + 1)
        some(.8, "P272", PEOPLE, 900_000, max(1, low // 6))
        some({30: .58, 10: .28}.get(low, .06), "P921", SUBJECTS, 3000, 2)
        some(.98, "P364", LANGUAGES, 140)
        for chance, *extra in ((.045 if known else .02, "P921", item(f"Q{SENSITIVE}")), (.003 if known else .02, "P136", item("Q900092")),
                               (.002, "P136", item(UNDECIDED[n % 2])), (.002 if known else .02, "P2047", length(12))):
            if draw.random() < chance:
                claims.append(claim(*extra))
        # Two of three characters repeat, like the structure of real entries, so that it compresses about as well.
        size = int(BYTES[low] * draw.uniform(.55, 1.45))
        start = draw.randrange(len(self.noise) - size)
        claims += [claim("P9000", text(self.noise[start + k:start + k + 90] + "/entity/statement/reference/property/value/P813P248P854" * 5, "string"))
                   for k in range(0, size, 700)]
        labels = {"en": f"Film {n}", **({"zh": "片名"} if draw.random() < .8 else {}), **{f"l{letter}": f"Film {n}" for letter in "abcdefgh"}}
        return film(n, f"{self.year(n)}-0{draw.randint(1, 9)}-11", *claims, labels=labels, sitelinks=links(*(f"x{k}wiki" for k in range(self.pages(n)))))

    def entry(self, qid):
        n = int(qid[1:])
        if qid in MADE_UP_CLASSES:
            return MADE_UP_CLASSES[qid]
        if n >= FIRST:
            return {"id": qid, "missing": ""} if zlib.crc32(qid.encode()) % 1000 < 2 else self.film(n)
        if n == SENSITIVE:
            return entry(qid, {"en": "suicide"})
        is_language = LANGUAGES <= n < GENRES
        return entry(qid, {"en": f"Name {n}", "zh": f"名称{n}", "mul": f"Name {n}"}, [claim("P305", text("en"))] if is_language else [])

    def entries(self, ids, props):
        def wanted(name):
            return name in ("id", "type") or name in props or "info" in props and name in ("lastrevid", "modified")
        found = {qid: self.entry(qid) for qid in ids}
        return {"entities": {qid: one if "missing" in one else {name: v for name, v in one.items() if wanted(name)} for qid, one in found.items()}}

    def query(self, sparql, *, too_much):
        """None if it is more than the server can do. That the queries mean what they should is for the tests to show."""
        if "P279*" in sparql:
            above = {qid: [x["mainsnak"]["datavalue"]["value"]["id"] for x in one["claims"].get("P279", ())] for qid, one in MADE_UP_CLASSES.items()}

            def all_above(qid):
                return {qid}.union(*map(all_above, above.get(qid, ())))
            roots = re.findall(r"wd:(Q\d+)", sparql)
            rows = [{"item": uri(qid), "root": uri(root)} for qid in above for root in all_above(qid) if root in roots]
        else:
            first, end, after, limit = (int(re.search(pattern, sparql)[1]) for pattern in (
                r'>= "(\d{4})', r'\?date < "(\d{4})', r"\?number > (\d+)", r"LIMIT (\d+)"))
            if too_much and first >= 1980 and end - first > 5:
                return None
            ids = [n for decade in range((first - 1950) // 10, (end - 1 - 1950) // 10 + 1) for n in self.by_decade[decade] if first <= self.year(n) < end]
            rows = [{"item": uri(f"Q{n}"), "pages": {"value": str(self.pages(n))}} for n in sorted(ids)[bisect.bisect_right(sorted(ids), after):][:limit]]
        return {"results": {"bindings": rows}}


def uri(qid):
    return {"value": f"http://www.wikidata.org/entity/{qid}"}


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, world, faulty):
        super().__init__(("127.0.0.1", 0), Handler)
        self.world, self.faulty, self.draw, self.lock, self.seen = world, faulty, random.Random(7), threading.Lock(), Counter()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):  # A process that was killed hangs up. Anything else is a mistake here.
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", cut=False, **headers):
        self.send_response(status)
        for name, value in {**headers, "Content-Length": len(body)}.items():
            self.send_header(name.replace("_", "-"), str(value))
        self.end_headers()
        self.wfile.write(body[:len(body) // 2] if cut else body)

    def do_GET(self):
        server, asked = self.server, {name: values[0] for name, values in parse_qs(urlsplit(self.path).query).items()}
        kind = "queries" if "query" in asked else "films" if "sitelinks" in asked["props"] else "names"
        with server.lock:
            server.seen.update(("requests", kind))
            luck = server.draw.random() if server.faulty else 1
        if luck < .06:
            return self.reply(*((429,) if luck < .03 else (503,)), **({"Retry_After": 0} if luck < .03 else {}))
        found = (server.world.query(asked["query"], too_much=server.faulty) if kind == "queries"
                 else server.world.entries(asked["ids"].split("|"), asked["props"].split("|")))
        if found is None:
            return self.reply(500)
        self.reply(200, gzip.compress(json.dumps(found).encode(), 1), cut=luck < .1, Content_Encoding="gzip")


def acquire(port, *args):
    """The real command, only with other addresses and without the pauses. It runs in a process of its own."""
    pipeline.API, pipeline.SPARQL = f"http://127.0.0.1:{port}/api", f"http://127.0.0.1:{port}/sparql"
    client = command.Client
    command.Client = lambda agent, **options: client(agent, **{**options, "sleep": lambda seconds: None})
    code = command.main(list(args))
    print(f"peak memory: {peak_memory()}", file=sys.stderr)
    return code


def peak_memory():
    """In MB."""
    if os.name != "nt":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD), ("peak", ctypes.c_size_t), *((f"other{n}", ctypes.c_size_t) for n in range(7))]
    counters, kernel = Counters(cb=ctypes.sizeof(Counters)), ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
    kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return counters.peak >> 20


def size(path):
    try:
        return path.stat().st_size
    except OSError:
        return 0


def scenario(name, folder):
    """Prints what came of it."""
    folder.mkdir()
    server = Server(World({**CANDIDATES, 30: TOO_FEW} if name == "scarce" else CANDIDATES), faulty=name == "broken")
    output = folder / "films.jsonl"
    paths = pipeline.Paths(output, groups=True)
    args = [sys.executable, "-m", __spec__.name, "acquire", str(server.server_port), "acquire", str(output), "--plan", str(PLAN),
            "--seed", "catalog-5000", "--contact", "https://prism.test/contact", "--snapshot", "wikidata-simulated"]
    seen, unfinished = server.seen, paths.unfinished
    kills = {"in the first query": lambda: seen["requests"] >= 2, "between the queries": lambda: seen["queries"] >= 9,
             "among the first films": lambda: seen["films"] >= 5, "halfway through the films": lambda: seen["films"] >= 60,
             "after the first names": lambda: seen["names"] >= 40, "among the last names": lambda: seen["names"] >= 90,
             "while writing": lambda: size(unfinished) > 100_000_000, "while writing again": lambda: size(unfinished) > 300_000_000}
    for moment, has_come in kills.items() if name == "broken" else ():
        process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while process.poll() is None and not has_come():
            time.sleep(.003)
        finished = process.poll() is not None
        process.kill()
        process.wait()
        if finished or output.exists() or paths.review.output.exists():
            raise SystemExit(f"broken: the process ended before it could be killed {moment}, or left a file")
    started, most, done = time.monotonic(), [0], threading.Event()

    def watch():
        while not done.wait(.05):
            most[0] = max(most[0], sum(map(size, folder.iterdir())))
    threading.Thread(target=watch, daemon=True).start()
    process = subprocess.run(args, capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
    done.set()
    if process.returncode:
        raise SystemExit(f"{name}: exit code {process.returncode}\n{process.stderr[-3000:]}")
    manifest = pipeline.verify(output)
    review, report, requests = pipeline.verify(paths.review.output), manifest["report"], manifest["requests"]
    if problems := [*examine(output, paths.review.output, report["strata"]), *(["the checkpoint is still there"] if paths.checkpoint.exists() else [])]:
        raise SystemExit(f"{name}: {', '.join(problems)}")
    print(json.dumps({name: {
        "films": manifest["films"], "for_review": review["films"], "shortages": report["shortages"], "candidates": report["candidates"],
        "fetched": report["fetched"], "rejected": report["rejected"], "quotas_met": sum(s["films"] == s["quota"] for s in report["strata"].values()),
        "requests": requests["total"], "failed": requests["failed"], "answers": Counter(e["what"].split()[0] for e in requests["log"] if not e["problem"]),
        "server_saw": seen["requests"], "killed": len(kills) if name == "broken" else 0, "megabytes": {
            "download": requests["bytes"] // 10**6, "files": (manifest["bytes"] + review["bytes"]) // 10**6, "most_on_disk": most[0] // 10**6,
            "most_memory": int(re.search(r"peak memory: (\d+)", process.stderr)[1])},
        "seconds_of_the_last_process": round(time.monotonic() - started)}}, ensure_ascii=False, indent=1))


def examine(output, review, strata):
    """What is wrong with the two files. It says on its own what was decided, and uses neither the plan nor the
    program, so that a mistake in either of them shows."""
    problems, ids, cells = set(), [], Counter()
    for path, aside in ((output, False), (review, True)):
        with path.open(encoding="utf-8") as lines:
            for row in map(json.loads, lines):
                claims, pages = row["entity"]["claims"], len(row["entity"]["sitelinks"])
                known = {name for name, some in claims.items() if any(c["mainsnak"]["snaktype"] == "value" and c["rank"] != "deprecated" for c in some)}
                named = people(claims, "P31", "P136", "P921")
                group = "30+" if pages >= 30 else "10-29" if pages >= 10 else "3-9"
                decade = int(claims["P577"][0]["mainsnak"]["datavalue"]["value"]["time"][1:4]) * 10
                ids.append(row["item_id"])
                for problem, wrong in (
                    ("a film has too few pages", pages < 3),
                    ("a little-known film lacks what it needs", group == "3-9" and not (
                        "P577" in known and known & {"P136", "P921"}
                        and len(known & {"P136", "P921", "P57", "P272", "P161", "P179", "P577", "P2047", "P364"}) >= 5)),
                    ("a film that should be left out is there", bool(named & {*UNDECIDED, "Q900092"})),
                    ("a film is in the wrong file", (f"Q{SENSITIVE}" in named) != aside or ("review" in row["provenance"]) != aside),
                    # Somebody may also have directed the film, and is named for that.
                    ("the name of somebody in the cast was fetched", bool(
                        (people(claims, "P161") - people(claims, "P57", "P272")) & row["referenced"].keys())),
                ):
                    if wrong:
                        problems.add(problem)
                if not aside:
                    cells[f"{group} pages, {decade}-{min(decade + 9, 2026)}"] += 1
    if len(ids) != len(set(ids)):
        problems.add("a film is there twice")
    if cells != {name: one["films"] for name, one in strata.items()}:
        problems.add("the manifest counts other films than there are")
    if any(one["films"] * 100 > one["candidates"] * 80 for one in strata.values()):
        problems.add("a stratum gave more than it may")
    return sorted(problems)


def people(claims, *names):
    return {c["mainsnak"]["datavalue"]["value"]["id"] for name in names for c in claims.get(name, ())}


def same_films(one, other):
    """Whether two files are equal, apart from when each film was asked for."""
    def content(path):
        with path.open(encoding="utf-8") as lines:
            for row in map(json.loads, lines):
                del row["provenance"]["retrieved_at"]
                yield row
    return all(a == b for a, b in zip(content(one), content(other), strict=True))


def main():
    folder = Path(tempfile.mkdtemp(prefix="prism-simulation-"))
    try:
        running = [subprocess.Popen([sys.executable, "-m", __spec__.name, "scenario", name, str(folder / name)]) for name in ("whole", "broken", "scarce")]
        if any([process.wait() for process in running]):
            return 1
        same = all(same_films(folder / "whole" / name, folder / "broken" / name) for name in ("films.jsonl", "films.review.jsonl"))
        print("The interrupted run gave the same films as the undisturbed one:", same)
        return 0 if same else 1
    finally:
        shutil.rmtree(folder)


if __name__ == "__main__":
    if sys.argv[1:2] == ["acquire"]:
        raise SystemExit(acquire(*sys.argv[2:]))
    if sys.argv[1:2] == ["scenario"]:
        raise SystemExit(scenario(sys.argv[2], Path(sys.argv[3])))
    raise SystemExit(main())
