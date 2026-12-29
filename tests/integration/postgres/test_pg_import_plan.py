"""The commands of docs/agent/wikidata-import-plan.md, read from it and carried out on invented films.

A film looks like one from Wikidata here, so that the commands need no change. No real one is involved: the
database is dropped afterwards, and so is the permission that the plan records in it.
"""
import hashlib
import json
import re
import shlex
from collections import Counter
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest
from sqlalchemy import text

from app.agent.genres import MOVIE_GENRES
from tests.integration import conversion
from tests.integration.postgres.conftest import Shop

PLAN = (Path(__file__).parents[3] / "docs/agent/wikidata-import-plan.md").read_text("utf-8")
BLOCKS = re.findall(r"^```(powershell|sql)\n(.*?)^```", PLAN, re.MULTILINE | re.DOTALL)
PYTHON = r"app\.venv\Scripts\python -m "
COMMANDS = [code.strip().removeprefix(PYTHON) for kind, code in BLOCKS if code.startswith(PYTHON)]
CATALOG, SHOWN = "catalog.jsonl", "presentations.jsonl"


def command(start):
    """The first command of the plan that begins like this."""
    return next(line for line in COMMANDS if line.startswith(start))


def sql(start):
    return next(code for kind, code in BLOCKS if kind == "sql" and code.startswith(start))


def filled(argument, variables, path=Path):
    """An argument of a command with its variables filled in, as the system needs it that runs the tests.

    The plan is written for PowerShell. Elsewhere a backslash does not separate a folder from a file.
    """
    first, *rest = PureWindowsPath(argument).parts or [argument]
    if first in variables and rest:
        return str(path(variables[first], *rest))
    for name, value in variables.items():
        argument = argument.replace(name, value)
    return argument


# Every genre alone and with the next one, and films about which little is known.
ACQUIRED = [conversion.film(n, {MOVIE_GENRES[n % 13], MOVIE_GENRES[(n + n // 13) % 13]}, 80 + n) for n in range(39)]
ACQUIRED += [conversion.film(39), conversion.film(40, ["剧情"], minutes=None)]
SIGNED = conversion.vocabulary()


def converted(films, words=SIGNED):
    return map(list, zip(*(conversion.convert(film, conversion.adapter(words)) for film in films)))


FILMS, CARDS = converted(ACQUIRED)
MARKED, MARKED_CARDS = converted(
    [conversion.film(number, ["恐怖"], review=["P921 Q900601 invented"]) for number in (91, 92)])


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
        conversion.write(self.folder / name, records)

    def hand_over(self, films, cards, words=SIGNED):
        """What the recommendation module leaves, and the digests that come with it."""
        self.write(CATALOG, films)
        self.write(SHOWN, cards)
        self.write("signed.json", [words])
        self.variables = {"$converted": str(self.folder), "$signed": str(self.folder / "signed.json"),
                          "$catalogSha": self.digest(CATALOG), "$shownSha": self.digest(SHOWN)}

    def digest(self, name):
        return hashlib.sha256((self.folder / name).read_bytes()).hexdigest().upper()  # As PowerShell writes it.

    def run(self, line, *more):
        """Carries out a command of the plan, on the invented files. Returns its exit code and report."""
        from alembic.config import main as alembic

        from app.catalog.__main__ import main as catalog
        from app.db.__main__ import main as database
        from app.wikidata.__main__ import main as wikidata
        module, *args = [part.strip('"') for part in shlex.split(line, posix=False)]
        args = [filled(arg, self.variables) for arg in args]
        assert not any("$" in arg for arg in args)
        args = [str(self.folder / arg.rpartition("\\")[2]) if arg.startswith(".\\data\\") else arg for arg in args]
        self.capsys.readouterr()
        if module == "alembic":
            return alembic(argv=args), None
        main = {"app.catalog": catalog, "app.db": database, "app.wikidata": wikidata}[module]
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


@pytest.mark.parametrize("path, folder, file", [
    (PurePosixPath, "/tmp/pytest-of-someone/a folder", "/tmp/pytest-of-someone/a folder/catalog.jsonl"),
    (PureWindowsPath, r"C:\Temp\a folder", r"C:\Temp\a folder\catalog.jsonl")])
def test_the_paths_of_the_plan_work_on_every_system(path, folder, file):
    variables = {"$converted": folder, "$signed": folder + "/signed.json", "$catalogSha": "AB12"}
    assert filled(r"$converted\catalog.jsonl", variables, path) == file
    # Everything else stays as it is, but for the variables.
    for argument, expected in (("$converted", folder), ("$signed", folder + "/signed.json"), ("", ""),
                               ("SHA-256 $catalogSha", "SHA-256 AB12"), ("app/alembic.ini",) * 2,
                               ("https://www.wikidata.org/wiki/Wikidata:Licensing",) * 2):
        assert filled(argument, variables, path) == expected


def test_no_path_of_the_plan_keeps_a_backslash_on_linux():
    paths = [part for line in COMMANDS for part in shlex.split(line, posix=False) if part.startswith("$converted\\")]
    assert len(paths) >= 2 and not any("\\" in filled(part, {"$converted": "/tmp/a"}, PurePosixPath) for part in paths)


@pytest.fixture
def operator(outdated, tmp_path, monkeypatch, capsys):
    operator = Operator(outdated, tmp_path, monkeypatch, capsys)
    conversion.acquire(tmp_path / "catalog-5000.jsonl", ACQUIRED)
    conversion.acquire(tmp_path / "catalog-5000.review.jsonl", [conversion.film(91, ["恐怖"], review=["invented"])])
    operator.hand_over(FILMS, CARDS)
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

    # The files, before any database is involved.
    assert operator.run(command("app.wikidata verify"))[1]["films"] == len(FILMS) + 1
    code, checked = operator.run(command("app.catalog verify-converted"))
    assert (code, checked["usable"], checked["films"], checked["vocabulary"]) == (0, True, len(FILMS), 4)

    # Nothing works before the upgrade, and nothing gets in without a permission.
    with pytest.raises(SystemExit, match="at 0005, expected 0008"):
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
    assert tuple(found) == (len(FILMS), 0, 0, 1, checked["without_genre"], checked["without_length"])
    tally = Counter(genre for f in FILMS for genre in f["genres"])
    assert dict(map(tuple, operator.sql(sql("SELECT genre, count(*)")))) == tally == checked["genres"]
    assert set(tally) == set(MOVIE_GENRES)

    # Approved. No other use of it is allowed.
    operator.refuses(command("app.db approve --source") + " --semantic-fields title", "no permission for 'embed'")
    code, report = operator.run(command("app.db approve --source"))
    assert (code, report["added"], report["refused"]) == (0, len(FILMS), [])
    revision = report["revision"]
    basis = operator.sql("SELECT basis FROM catalog_revisions ORDER BY revision DESC LIMIT 1")[0][0]
    assert operator.digest(CATALOG) in basis  # Which files these works came from can always be found out.
    assert operator.run(command("app.db withdraw --source demo"))[1]["withdrawn"] == 3
    code, report = operator.run(command("app.db import-presentations"))
    assert (code, report["inserted"], report["rejected"]) == (0, len(FILMS), [])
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
    assert before.json()["reply"].startswith("恐怖已经避开了。")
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
                             ("app.db import-presentations", len(FILMS))):
        code, report = operator.run(command(start))
        assert (code, report["unchanged"]) == (0, unchanged)
        assert not (report.get("inserted") or report.get("added") or report["updated"])
    assert operator.run(command("app.db catalog"))[1]["revision"] == revision + 1

    # A film that was taken down on its own stays down when the whole batch comes back.
    operator.run(f"app.db withdraw --item {first} --basis b")
    code, report = operator.run(command("app.db withdraw --source wikidata"))
    assert report["withdrawn"] == len(FILMS) - 1
    assert api.chat("随便来几部").json()["reply"].startswith("电影频道现在没有可以展示的作品")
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
    known = ("app.wikidata verify", "ml.catalog_5000 convert", "app.catalog verify-converted", "alembic", "uvicorn", "app.db ")
    assert len(COMMANDS) >= 15 and all(line.startswith(known) for line in COMMANDS)
    # Only these two uses, and nothing that would skip the review.
    assert not re.search(r"--(use [^-]*(embed|redistribute|train|image)|semantic-fields|allow-export|approve)",
                         "\n".join(COMMANDS))
    assert "review" not in "\n".join(line for line in COMMANDS if not line.startswith("app.wikidata verify"))
    # Only a signed vocabulary, only through the command that checks it, and only files that were checked.
    assert not re.search(r"ml\.ingest|--vocabulary (?!\$signed )|wikidata_vocabulary", "\n".join(COMMANDS))
    assert "--signed $signed " in command("ml.catalog_5000 convert")
    assert re.search(r'^\$signed = "\.\\ml\\catalog_5000_approved_v4\.json"; \$converted = ', PLAN, re.MULTILINE)
    assert re.findall(r'^\$(\w+Sha) = "[0-9a-f]{64}"$', PLAN, re.MULTILINE) == ["catalogSha", "shownSha"]
    assert [bool(re.search(rf"\\{name} --sha256 \${sha} --strict$", command(start))) for start, name, sha in (
        ("app.db import ", CATALOG, "catalogSha"), ("app.db import-presentations", SHOWN, "shownSha"))] == [True, True]


@pytest.fixture
def ready(shop, tmp_path, monkeypatch, capsys):
    """A database of its own for each step that goes wrong, with every permission there is."""
    operator = Operator(shop.url, tmp_path, monkeypatch, capsys)
    conversion.acquire(tmp_path / "catalog-5000.jsonl", ACQUIRED)
    operator.hand_over(FILMS, CARDS)
    yield operator
    for app in operator.apps:
        app.state.database.dispose()
    operator.engine.dispose()


IMPORT, APPROVE, SHOW = (command(f"app.db {start}") for start in ("import ", "approve --source", "import-presentations"))


def test_marked_films_cannot_get_in_with_the_others(ready, browser):
    ready.hand_over([*FILMS, *MARKED], [*CARDS, *MARKED_CARDS])
    code, report = ready.run(command("app.catalog verify-converted"))  # Which is where the plan says to stop.
    assert code == 1 and report["problems"][f"{CATALOG}: is marked for review"]["count"] == 2
    assert ready.run(IMPORT)[1]["inserted"] == len(FILMS) + 2
    assert ready.sql(sql("SELECT count(*) AS films"))[0].marked == 2  # And here once more.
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
        ready.hand_over([*FILMS, MARKED[0] | {"source": None, "external_id": None} | wrong], CARDS)
        code, report = ready.run(IMPORT)
        assert (code, report["written"], len(report["rejected"])) == (1, False, 1)
    assert ready.count() == {}


def test_a_file_that_changed_after_it_was_checked_is_not_imported(ready):
    good = {name: (ready.folder / name).read_bytes() for name in (CATALOG, SHOWN)}
    assert ready.run(command("app.catalog verify-converted"))[0] == 0
    for line, name in ((IMPORT, CATALOG), (SHOW, SHOWN)):
        (ready.folder / name).write_bytes(good[name].replace(b"1999", b"1998", 1))  # Valid, but not the same.
        with pytest.raises(SystemExit, match=f"^Nothing was written: .*{name} has another SHA-256: [0-9a-f]{{64}}$"):
            ready.run(line)
        assert ready.count() == ({} if name == CATALOG else {"wikidata": (len(FILMS), 0, 0)})
        (ready.folder / name).write_bytes(good[name])
        assert ready.run(line)[1]["inserted"] == len(FILMS)


def test_a_newer_vocabulary_and_back_to_the_one_before(ready, browser):
    """The next version calls some films something else. Everybody keeps the old works until those are approved."""
    for line in (IMPORT, APPROVE, SHOW):
        ready.run(line)
    api = browser(ready.boot())
    horror = {"domain": "movie", "themes": ["恐怖"]}
    before = api.recommend(horror, limit=50)
    api.feedback("save", keys(before)[0])

    words = conversion.vocabulary(5)
    ids = {genre: qid for qid, genre in conversion.GENRES.items()}
    swapped = conversion.GENRES | {ids["恐怖"]: "惊悚", ids["惊悚"]: "恐怖"}
    for qid, genre in swapped.items():
        words["P136"][qid]["term"] = genre
    works, cards = converted(ACQUIRED, words)
    other = {"恐怖": "惊悚", "惊悚": "恐怖"}
    for work in works:
        work["genres"] = [other.get(genre, genre) for genre in work["genres"]]
    relabelled = {work["item_key"] for work in works if "恐怖" in work["genres"]}

    for films, shown, vocabulary, listed in ((works, cards, words, relabelled), (FILMS, CARDS, SIGNED, set(keys(before)))):
        served = keys(api.recommend(horror, limit=50))
        ready.hand_over(films, shown, vocabulary)
        assert ready.run(command("app.catalog verify-converted"))[1]["vocabulary"] == vocabulary["version"]
        code, report = ready.run(IMPORT)
        assert (code, report["inserted"], report["updated"]) == (0, 0, len(FILMS))  # All say which vocabulary it was.
        assert keys(api.recommend(horror, limit=50)) == served
        code, report = ready.run(APPROVE)
        assert (code, report["added"], report["updated"]) == (0, 0, len(FILMS))
        assert set(keys(api.recommend(horror, limit=50))) == listed != set(served)
        code, report = ready.run(SHOW)
        assert (code, report["inserted"], report["updated"]) == (0, 0, len(FILMS))
        assert ready.sql(sql("SELECT count(*) AS films"))[0].adapters == 1
    assert keys(api.recommend(horror, limit=50)) == keys(before)
    state = api.http.get("/api/v2/session?include=feedback").json()
    assert state["feedback"]["saved_item_keys"] == keys(before)[:1]


def test_other_sources_are_left_alone(ready, browser):
    """Also if they have the same films, under keys of their own."""
    others = [f | {"item_key": f["item_key"].replace("wikidata", "other"), "source": "other"} for f in FILMS[:13]]
    ready.publish(*others)
    ready.write("other.jsonl", [card | {"item_key": f["item_key"], "source": "other"} for f, card in zip(others, CARDS)])
    assert ready.run("app.db import-presentations $converted\\other.jsonl")[1]["inserted"] == 13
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
