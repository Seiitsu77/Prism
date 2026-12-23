"""The commands of docs/agent/wikidata-import-plan.md, read from it and carried out on invented films.

A film looks like one from Wikidata here, so that the commands need no change. No real one is involved: the
database is dropped afterwards, and so is the permission that the plan records in it.
"""
import json
import re
import shlex
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import text

from app.agent.genres import MOVIE_GENRES
from tests.integration.postgres.conftest import Shop

PLAN = (Path(__file__).parents[3] / "docs/agent/wikidata-import-plan.md").read_text("utf-8")
BLOCKS = re.findall(r"^```(powershell|sql)\n(.*?)^```", PLAN, re.MULTILINE | re.DOTALL)
PYTHON = r"app\.venv\Scripts\python -m "
COMMANDS = [code.strip().removeprefix(PYTHON) for kind, code in BLOCKS if code.startswith(PYTHON)]
SNAPSHOT = "wikidata-2026-12-23"
FILES = r".\data\catalog-5000-converted"


def command(start):
    """The first command of the plan that begins like this."""
    return next(line for line in COMMANDS if line.startswith(start))


def sql(start):
    return next(code for kind, code in BLOCKS if kind == "sql" and code.startswith(start))


def film(number, genres=(), **changes):
    return {"schema_version": 1, "item_key": f"movie:wikidata:Q{900000 + number}", "title": f"自编电影 {number}",
            "genres": list(genres), "minutes": 80 + number % 60, "release_year": 1980 + number % 40,
            "provenance": {"snapshot": SNAPSHOT, "retrieved_at": "2026-12-23T05:30:00Z", "license": "CC0-1.0"}, **changes}


def shown(record):
    return {"schema_version": 1, "source": "wikidata", "item_key": record["item_key"], "original_language": "en",
            "original_title": f"Invented {record['title'][-2:]}", "provenance": record["provenance"]}


# Every genre alone and with the next one, and films about which little is known.
FILMS = [film(n, {MOVIE_GENRES[n % 13], MOVIE_GENRES[(n + n // 13) % 13]}) for n in range(39)]
FILMS += [film(39), film(40, ["剧情"], minutes=None)]
MARKED = [film(number, ["恐怖"], provenance=FILMS[0]["provenance"] | {"review": ["P921 Q900601 invented"]})
          for number in (91, 92)]


@pytest.fixture(scope="module")
def outdated(server):
    """A database as it is before the upgrade, with invented works of another source in it."""
    from alembic import command as alembic

    from app.db import alembic_config
    from app.db.testing import temporary_database
    with temporary_database(server, migrate=False) as url:
        alembic.upgrade(alembic_config(url), "0005")
        yield url


class Operator(Shop):
    def __init__(self, url, folder, monkeypatch, capsys):
        super().__init__(url)
        self.folder, self.capsys = folder, capsys
        monkeypatch.setenv("PRISM_DATABASE_URL", url.render_as_string(hide_password=False))

    def write(self, name, records):
        (self.folder / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), "utf-8")

    def run(self, line, *more):
        """Carries out a command of the plan, on the invented files. Returns its exit code and report."""
        from alembic.config import main as alembic

        from app.db.__main__ import main
        module, *args = [part.strip('"') for part in shlex.split(line, posix=False)]
        args = [str(self.folder / arg.rpartition("\\")[2]) if arg.startswith(FILES) else arg for arg in args]
        self.capsys.readouterr()
        if module == "alembic":
            return alembic(argv=args), None
        assert module == "app.db"
        code, answer = main([*args, *more]), self.capsys.readouterr().out
        return code, json.loads(answer) if answer.startswith(("{", "[")) else answer.strip()

    def refuses(self, line, problem):
        from app.catalog.permissions import NotPermitted  # What the command reports in one line.
        with pytest.raises(SystemExit) as stopped:
            self.run(line)
        assert re.search(problem, str(stopped.value)) and isinstance(stopped.value.__context__, NotPermitted)

    def count(self):
        """Imported, served, and with something to show, for each source."""
        return {row.source: (row.imported, row.served, row.shown) for row in self.sql("""
            SELECT m.source, count(*) AS imported, count(e.item_key) AS served, count(p.item_key) AS shown
              FROM media_items m LEFT JOIN catalog_entries e ON e.item_key = m.item_key AND e.to_revision IS NULL
              LEFT JOIN media_presentations p ON p.item_key = m.item_key GROUP BY m.source""")}


@pytest.fixture
def operator(outdated, tmp_path, monkeypatch, capsys):
    operator = Operator(outdated, tmp_path, monkeypatch, capsys)
    operator.write("catalog.jsonl", FILMS)
    operator.write("presentations.jsonl", [shown(f) for f in FILMS[:-2]])
    yield operator
    for app in operator.apps:
        app.state.database.dispose()
    operator.engine.dispose()


def keys(response):
    assert response.status_code == 200, response.text
    return [item["item_key"] for item in response.json()["items"]]


def test_the_plan_from_the_first_permission_to_a_restart_and_back(operator, browser):
    from app.db.__main__ import main
    genres = {f["item_key"]: set(f["genres"]) for f in FILMS}

    # Nothing works before the upgrade, and nothing gets in without a permission.
    with pytest.raises(SystemExit, match="at 0005, expected 0006"):
        main(["check"])
    assert operator.run(command("alembic"))[0] is None
    assert operator.run(command("app.db check")) == (0, "Database is ready.")
    assert operator.run("app.db seed")[0] == 0
    operator.refuses(command("app.db import "), "wikidata has no permission for 'store': nobody has decided")
    assert "wikidata" not in operator.count()

    code, report = operator.run(command("app.db allow"))
    assert (code, report["recorded"], report["not_permitted"]) == (0, ["store", "display"], {})
    assert [use for use, found in report["uses"].items() if found["allowed"]] == ["store", "display"]
    assert operator.run(command("app.db allow"))[1]["recorded"] == []

    # Imported, and still not recommended.
    code, report = operator.run(command("app.db import "))
    assert (code, report["inserted"], report["rejected"], report["approval"]) == (0, len(FILMS), [], None)
    assert operator.count()["wikidata"] == (len(FILMS), 0, 0)
    api = browser(operator.boot())
    assert all(key.startswith("movie:demo:") for key in keys(api.recommend({"domain": "movie", "themes": []}, limit=50)))

    [found] = operator.sql(sql("SELECT count(*) AS films"))
    assert tuple(found) == (len(FILMS), 0, 0, 1, 1)
    tally = Counter(genre for f in FILMS for genre in f["genres"])
    assert dict(map(tuple, operator.sql(sql("SELECT genre, count(*)")))) == tally and set(tally) == set(MOVIE_GENRES)

    # Approved. No other use of it is allowed.
    operator.refuses(command("app.db approve --source") + " --semantic-fields title", "no permission for 'embed'")
    code, report = operator.run(command("app.db approve --source"))
    assert (code, report["added"], report["refused"]) == (0, len(FILMS), [])
    revision = report["revision"]
    assert operator.run(command("app.db withdraw --source demo"))[1]["withdrawn"] == 3
    code, report = operator.run(command("app.db import-presentations"))
    assert (code, report["inserted"], report["rejected"]) == (0, len(FILMS) - 2, [])
    code, report = operator.run(command("app.db permissions"))
    assert (code, [found["not_permitted"] for found in report]) == (0, [{}, {}])

    # Step 10, by the same application that was already running.
    for genre in MOVIE_GENRES:
        found = keys(api.recommend({"domain": "movie", "themes": [genre]}, limit=50))
        assert set(found) == {key for key, own in genres.items() if genre in own}
        assert keys(api.chat(f"想看{genre}片")) == found
    romance = api.chat("想看爱情片")
    assert romance.json()["filters"]["themes"] == ["恋爱"] and keys(romance)
    limited = api.chat("不限主题，两小时以内").json()["items"]
    assert limited and all(item["minutes"] and item["minutes"] <= 120 for item in limited)
    api.recommend({"domain": "movie", "themes": []}, limit=50)
    before = api.chat("不要恐怖片")
    assert before.json()["reply"].startswith("已排除恐怖。")
    # Also without the one whose genres nobody knows.
    assert set(keys(before)) == {key for key, own in genres.items() if own and "恐怖" not in own}

    first, second, third, *_ = keys(before)
    api.feedback("watched", first)
    api.feedback("save", second)
    skipped = api.feedback("skip", third)
    assert not {first, third} & set(keys(skipped)) and second in keys(skipped)
    after = api.undo(skipped.json()["event_id"])
    assert keys(after) == [key for key in keys(before) if key != first]

    # Another process, the same browser.
    api = browser(operator.boot(), api)
    state = api.http.get("/api/v2/session?include=feedback").json()
    assert (state["items"], state["feedback"]["saved_item_keys"]) == (after.json()["items"], [second])
    assert keys(api.chat("随便来几部")) == keys(after)

    # Everything once more changes nothing.
    for start, unchanged in (("app.db import ", len(FILMS)), ("app.db approve --source", len(FILMS)),
                             ("app.db import-presentations", len(FILMS) - 2)):
        code, report = operator.run(command(start))
        assert (code, report["unchanged"]) == (0, unchanged)
        assert not (report.get("inserted") or report.get("added") or report["updated"])
    assert operator.run(command("app.db catalog"))[1]["revision"] == revision + 1

    # A film that was taken down on its own stays down when the whole batch comes back.
    operator.run(f"app.db withdraw --item {first} --basis b")
    code, report = operator.run(command("app.db withdraw --source wikidata"))
    assert report["withdrawn"] == len(FILMS) - 1
    assert api.chat("随便来几部").json()["reply"].startswith("没有符合条件的电影。")
    assert len(operator.run(command("app.db approve --source"))[1]["refused"]) == len(FILMS)
    undo = command("app.db approve --withdrawn-in").replace("--withdrawn-in 2 ", f"--withdrawn-in {report['revision']} ")
    code, report = operator.run(undo)
    assert (code, report["added"], report["refused"]) == (0, len(FILMS) - 1, [])
    assert keys(api.chat("随便来几部")) == keys(after)
    with pytest.raises(SystemExit, match="withdrew nothing that is still withdrawn"):
        operator.run(undo)

    # Removed for good, but only what came from there.
    demo = operator.count()["demo"]
    with operator.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        for statement in sql("BEGIN;").split(";"):
            if statement.strip():
                db.execute(text(statement))
    assert operator.count() == {"demo": demo}
    assert operator.sql("SELECT count(*) FROM media_presentations")[0][0] == 0
    api = browser(operator.boot(), api)
    assert keys(api.chat("随便来几部")) == []
    assert api.http.get("/api/v2/session?include=feedback").json()["feedback"]["saved_item_keys"] == [second]
    assert operator.run(command("app.db deny"))[0] == 0
    operator.refuses(command("app.db import "), "it was denied")


def test_every_command_of_the_plan_is_a_known_one():
    known = ("app.wikidata verify", "ml.ingest wikidata", "alembic", "uvicorn", "app.db ")
    assert len(COMMANDS) >= 15 and all(line.startswith(known) for line in COMMANDS)
    # Only these two uses, and nothing that would skip the review.
    assert not re.search(r"--(use [^-]*(embed|redistribute|train|image)|semantic-fields|allow-export|approve)",
                         "\n".join(COMMANDS))
    assert "review" not in "\n".join(line for line in COMMANDS if not line.startswith("app.wikidata verify"))


@pytest.fixture
def ready(shop, tmp_path, monkeypatch, capsys):
    """A database of its own for each step that goes wrong, with every permission there is."""
    operator = Operator(shop.url, tmp_path, monkeypatch, capsys)
    operator.write("catalog.jsonl", FILMS)
    operator.write("presentations.jsonl", [shown(f) for f in FILMS])
    yield operator
    for app in operator.apps:
        app.state.database.dispose()
    operator.engine.dispose()


IMPORT, APPROVE, SHOW = (command(f"app.db {start}") for start in ("import ", "approve --source", "import-presentations"))


def test_marked_films_cannot_get_in_with_the_others(ready, browser):
    ready.write("catalog.jsonl", [*FILMS, *MARKED])
    ready.write("presentations.jsonl", [shown(f) for f in (*FILMS, *MARKED)])
    assert ready.run(IMPORT)[1]["inserted"] == len(FILMS) + 2
    assert ready.sql(sql("SELECT count(*) AS films"))[0].marked == 2  # Which is where the plan says to stop.
    marked = {f["item_key"] for f in MARKED}
    code, report = ready.run(APPROVE)
    assert (code, report["added"], {r["item_key"] for r in report["refused"]}) == (1, len(FILMS), marked)
    assert ready.run(SHOW)[0] == 0  # Being stored does not mean being shown.
    code, report = ready.run(IMPORT, "--approve", "b")
    assert code == 1 and {r["item_key"] for r in report["approval"]["refused"]} == marked
    api = browser(ready.boot())
    assert not marked & set(keys(api.recommend({"domain": "movie", "themes": ["恐怖"]}, limit=50)))


@pytest.mark.parametrize("line, table", [(IMPORT, "media_items"), (IMPORT, "media_sources"),
                                         (APPROVE, "catalog_entries"), (SHOW, "media_presentations")])
def test_a_step_that_fails_half_way_writes_nothing_and_can_be_repeated(ready, line, table):
    """The last film makes the database fail, after all the others were written."""
    if line != IMPORT:
        ready.run(IMPORT)
    before = ready.count(), ready.sql("SELECT * FROM catalog_revisions ORDER BY revision")
    ready.sql(f"""CREATE FUNCTION fail() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
                  IF NEW.item_key = '{FILMS[-1]["item_key"]}' THEN RAISE EXCEPTION 'disk full'; END IF;
                  RETURN NEW; END $$""")
    ready.sql(f"CREATE TRIGGER fail BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION fail()")
    try:
        with pytest.raises(SystemExit, match="Nothing was written: disk full"):
            ready.run(line)
        assert (ready.count(), ready.sql("SELECT * FROM catalog_revisions ORDER BY revision")) == before
        assert ready.sql("SELECT count(*) FROM media_sources")[0][0] == before[0].get("wikidata", (0,))[0]
    finally:
        ready.sql("DROP FUNCTION fail CASCADE")
    code, report = ready.run(line)
    assert (code, report.get("inserted", report.get("added"))) == (0, len(FILMS))


def test_one_bad_line_stops_the_whole_file(ready):
    for wrong in ({"minutes": 0}, {"poster_url": "https://example.invalid"}, {"item_key": "movie:movielens:1"}):
        ready.write("catalog.jsonl", [*FILMS, film(95, **wrong)])
        code, report = ready.run(IMPORT)
        assert (code, report["written"], len(report["rejected"])) == (1, False, 1)
    assert ready.count() == {}


def test_other_sources_are_left_alone(ready, browser):
    """Also if they have the same films, under keys of their own."""
    others = [f | {"item_key": f["item_key"].replace("wikidata", "other")} for f in FILMS[:13]]
    ready.publish(*others)
    ready.write("other.jsonl", [shown(f) | {"source": "other"} for f in others])
    assert ready.run(f"{SHOW.rpartition(' .')[0]} {FILES}\\other.jsonl")[1]["inserted"] == 13
    for line in (IMPORT, APPROVE, SHOW):
        assert ready.run(line)[0] == 0
    api = browser(ready.boot())
    everything = keys(api.recommend({"domain": "movie", "themes": ["恐怖"]}, limit=50))
    assert {key.split(":")[1] for key in everything} == {"other", "wikidata"}

    ready.run(command("app.db withdraw --source wikidata"))
    assert ready.count() == {"wikidata": (len(FILMS), 0, len(FILMS)), "other": (13, 13, 13)}
    left = keys(api.recommend({"domain": "movie", "themes": ["恐怖"]}, limit=50))
    assert left == [key for key in everything if ":other:" in key]
    assert ready.run("app.db remove-presentations --source wikidata")[1]["removed"] == len(FILMS)
    assert ready.count() == {"wikidata": (len(FILMS), 0, 0), "other": (13, 13, 13)}
