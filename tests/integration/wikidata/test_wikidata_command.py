"""The command line. Nothing here leaves this computer."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import pytest

from app.wikidata import __main__ as command
from app.wikidata.client import Answer
from app.wikidata.pipeline import Paths
from tests.integration.wikidata.conftest import FakeWikidata, claim, entry, film, item, links, rows, shares

YEARS = ("--years", "1980-1989", "--years", "2000")
CONTACT = ("--contact", "https://prism.test/contact")


@pytest.fixture
def run(world, monkeypatch, capsys):
    """The command with the made-up Wikidata behind it: exit code, what it printed, and the messages."""
    real = command.Client
    monkeypatch.setattr(command, "Client", lambda agent, **options: real(
        agent, **{**options, "send": world.send, "sleep": world.slept.append, "clock": lambda: sum(world.slept)}))

    def start(*args):
        try:
            code = command.main([str(arg) for arg in args])
        except SystemExit as exc:
            code = exc.code
        out, err = capsys.readouterr()
        return code, json.loads(out) if code == 0 else out, err
    return start


@pytest.fixture
def today(monkeypatch):
    def on(day):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2027, 1, day, 23, 30, tzinfo=timezone.utc)
        monkeypatch.setattr(command, "datetime", Clock)
    on(15)
    return on


def test_a_file_from_start_to_finish(run, world, tmp_path):
    output = tmp_path / "new" / "films.jsonl"
    code, report, messages = run("acquire", output, "--count", 9, *YEARS, *CONTACT, "--seed", "x")
    assert (code, report["films"], len(rows(output))) == (0, 9, 9)
    assert report["requests"]["total"] == len(world.asked) and "log" not in report["requests"]
    assert shares(report) == {"1980-1989": 5, "2000-2000": 4}
    assert world.headers["User-Agent"].startswith("PrismCatalogBot/1.0 (https://prism.test/contact) Python-urllib/")
    assert "classes: Q11424 film" in messages and "prism.test" not in messages
    manifest = json.loads((tmp_path / "new" / "films.jsonl.manifest.json").read_bytes())
    assert len(manifest["requests"].pop("log")) == len(world.asked)
    assert run("verify", output)[:2] == (0, manifest)
    code, _, _ = run("acquire", output, "--count", 9, *YEARS, *CONTACT)
    assert "exists already" in code


def test_a_dry_run_asks_nobody_and_writes_nothing(run, world, tmp_path):
    code, plan, _ = run("acquire", tmp_path / "new" / "films.jsonl", "--dry-run", "--count", 120, "--years", "1990-1999")
    assert (code, plan["dry_run"], world.asked, list(tmp_path.iterdir())) == (0, True, [], [])
    assert plan["user_agent"] == "not possible yet: --contact is missing"
    assert plan["at_least_requests"]["query.wikidata.org"] == 2 and plan["at_least_requests"]["www.wikidata.org"] == 4
    assert plan["strata"] == ["1990-1999"]
    assert "SELECT DISTINCT ?item ?number" in plan["first_query"] and '"1990-01-01T00:00:00Z"' in plan["first_query"]
    assert plan["selection"]["years"] == [[1990, 1999]]


def test_the_defaults_are_500_films_of_all_decades(run, today, tmp_path):
    _, plan, _ = run("acquire", tmp_path / "films.jsonl", "--dry-run")
    chosen = plan["selection"]
    assert (chosen["count"], chosen["snapshot"], chosen["min_minutes"]) == (500, "wikidata-2027-01-15", 40)
    assert chosen["years"] == [*([y, y + 9] for y in range(1950, 2020, 10)), [2020, 2027]]
    assert plan["at_least_requests"]["query.wikidata.org"] == 9  # One for each decade, and one about the classes.
    assert (chosen["require_chinese"], chosen["require_properties"], chosen["pornographic"]) == (False, [], ["Q185529", "Q291"])
    assert (chosen["include"], chosen["exclude"]) == (["Q11424", "Q24869", "Q29168811"], ["Q24862", "Q506240", "Q21191270"])


@pytest.mark.parametrize("args, message", [
    ((), "Wikimedia asks for a way to contact"), (("--contact", ""), "Wikimedia asks for a way to contact"),
    (("--contact", "somebody"), "--contact: expected"), (("--contact", "https://prism.test\r\nX: 1"), "--contact: expected"),
    (("--contact", "https://prism.test/)x"), "--contact: expected"), ((*CONTACT, "--user-agent", "Prism"), "--user-agent: expected"),
    ((*CONTACT, "--user-agent", "Mozilla/5.0 (X)"), "--user-agent: expected"), ((*CONTACT, "--interval", "0"), "--interval of at least"),
    ((*CONTACT, "--interval", "nan"), "--interval of at least"), ((*CONTACT, "--attempts", "0"), "--attempts of at least"),
    ((*CONTACT, "--count", "0"), "count: expected"), ((*CONTACT, "--years", "1999-1990"), "years: expected"),
    ((*CONTACT, "--snapshot", "mal-1"), "snapshot: expected"), ((*CONTACT, "--include-class", "film"), "include: expected"),
    ((*CONTACT, "--visibility", "5-2"), "visibility: expected"), ((*CONTACT, "--visibility", "0-5", "3-"), "visibility: expected"),
])
def test_mistakes_are_named_before_anybody_is_asked(run, world, tmp_path, args, message):
    code, _, _ = run("acquire", tmp_path / "films.jsonl", *args)
    assert message in code and code.startswith("Nothing was fetched")
    assert (world.asked, list(tmp_path.iterdir())) == ([], [])


def test_the_contact_can_come_from_the_environment(run, world, tmp_path, monkeypatch):
    monkeypatch.setenv("PRISM_WIKIDATA_CONTACT", "team@prism.test")
    assert run("acquire", tmp_path / "films.jsonl", "--count", 1, "--years", "1990")[0] == 0
    assert "(team@prism.test)" in world.headers["User-Agent"]


def test_a_stopped_run_says_how_to_go_on_and_keeps_its_day(run, world, today, tmp_path):
    output, args = tmp_path / "films.jsonl", ("--count", 9, *YEARS, *CONTACT)
    world.faults = {8: Answer(403, {}, b"")}
    code, _, messages = run("acquire", output, *args)
    assert (code, output.exists()) == (1, False)
    assert "HTTP 403" in messages and "Nothing is finished" in messages and "The same command goes on from there" in messages
    today(16)
    assert run("acquire", output, *args, "--dry-run")[1]["resumes_run_of"] == "2027-01-15"
    code, _, messages = run("acquire", output, "--count", 10, *YEARS, *CONTACT)
    assert code == 1 and "different settings (count)" in messages
    assert run("acquire", output, *args)[1]["snapshot"] == "wikidata-2027-01-15"
    assert len(world.asked) == len(set(world.asked)) + 1


def test_an_interrupted_run_says_so(run, world, tmp_path):
    world.faults = {3: KeyboardInterrupt}
    code, _, messages = run("acquire", tmp_path / "films.jsonl", "--count", 9, *YEARS, *CONTACT)
    assert code == 130 and "Interrupted" in messages and not (tmp_path / "films.jsonl").exists()


def test_an_earlier_file_can_be_refreshed_or_extended(run, world, tmp_path):
    first, again, more = (tmp_path / f"{name}.jsonl" for name in ("first", "again", "more"))
    run("acquire", first, "--count", 9, *YEARS, *CONTACT)
    ids = [row["item_id"] for row in rows(first)]
    world.asked = []
    assert run("acquire", again, "--previous", first, *CONTACT)[0] == 0
    assert [row["item_id"] for row in rows(again)] == ids and world.queries() == []
    assert run("acquire", more, "--previous", first, "--count", 20, *YEARS, *CONTACT)[0] == 0
    assert [row["item_id"] for row in rows(more)][:9] == ids and len(rows(more)) == 20
    # A part of the file would make the other films disappear without a word.
    first.write_bytes(b"".join(first.read_bytes().splitlines(keepends=True)[:-1]))
    assert "first.jsonl is not usable: 8 films, not 9" in run("acquire", tmp_path / "x", "--previous", first, *CONTACT)[0]
    more.with_name("more.jsonl.manifest.json").unlink()
    assert "Failed: " in run("acquire", tmp_path / "x", "--previous", more, *CONTACT)[0]


@pytest.mark.parametrize("given, strata", [
    ((), ["0 pages", "1-2 pages", "3-9 pages", "10-29 pages", "30+ pages"]), (("4-", "0", "1-3"), ["0 pages", "1-3 pages", "4+ pages"])])
def test_the_visibility_strata(run, tmp_path, given, strata):
    _, plan, _ = run("acquire", tmp_path / "films.jsonl", "--dry-run", "--count", 250, "--visibility", *given)
    assert plan["strata"] == strata and "wikibase:sitelinks ?pages" in plan["first_query"]
    assert run("acquire", tmp_path / "films.jsonl", "--dry-run", "--visibility", "few")[0] == 2


def test_a_second_sample_without_the_films_of_the_first(run, world, tmp_path):
    """The two cohorts of the pilot, on a small scale."""
    first, second, third = (tmp_path / f"{name}.jsonl" for name in ("first", "second", "third"))
    assert run("acquire", first, "--count", 30, *YEARS, *CONTACT)[0] == 0
    world.asked = []
    args = ("acquire", second, "--count", 30, *YEARS, "--visibility", "0", *CONTACT, "--not-in", first)
    assert "seed: expected another one than that of" in run(*args)[0] and world.asked == []
    code, report, _ = run(*args, "--seed", 2)
    assert (code, report["selection"]["avoid"], shares(report)) == (0, 30, {"0 pages": 30})
    ids = [{row["item_id"] for row in rows(path)} for path in (first, second)]
    assert not ids[0] & ids[1] and not ids[0] & set(world.ids_asked_for())
    code, both, _ = run("verify", first, second)
    assert (code, both) == (0, {"films": 60, "in_more_than_one_file": 0, "files": {str(first): 30, str(second): 30}})
    assert run("acquire", third, "--count", 60, *YEARS, *CONTACT, "--seed", 3)[0] == 0
    code, _, _ = run("verify", second, third)
    assert code.startswith("Not usable: Q") and code.endswith(f"is in {second} and in {third}")
    assert "is in" in run("verify", first, first)[0]
    first.write_bytes(first.read_bytes()[:-1])
    assert "first.jsonl is not usable" in run("acquire", tmp_path / "x", *YEARS, "--not-in", first, "--seed", 4, *CONTACT)[0]


@pytest.fixture
def plan(tmp_path):
    """Written like the one in app/wikidata/plans, with fewer films."""
    def write(decided, films=6):
        path = tmp_path / "plan.json"
        path.write_text(json.dumps({"uniform_percent": 40, "cap_percent": 75, "groups": [
            {"pages": "4-", "films": films}, {"pages": "1-3", "films": 4, "eligibility": {"decided": decided, "all_of": ["P57"]}}]}), "utf-8")
        return path
    return write


@pytest.fixture
def known(world):
    """Twenty films with one page and twenty with five. A quarter of them has a sensitive subject."""
    films = [film(100 + n, f"{1980 + n}-05-05", claim("P57", item("Q90001")), claim("P921", item(f"Q{70000 + (n % 4 == 0)}")),
                  sitelinks=links(*(f"x{k}wiki" for k in range(1 + 4 * (n % 2))))) for n in range(40)]
    small = FakeWikidata(*films, entry("Q90001", {"en": "x"}), entry("Q70001", {"en": "suicide"}), entry("Q70000", {"en": "sea"}))
    world.entries = small.entries
    return world


def test_a_plan_from_start_to_finish(run, known, plan, tmp_path):
    output = tmp_path / "films.jsonl"
    code, report, messages = run("acquire", output, "--plan", plan(True), *CONTACT)
    assert (code, report["films"], len(rows(output)), report["report"]["shortages"]) == (0, 10, 10, {}) and "Shortage" not in messages
    aside = Paths(output).review.output
    assert report["review_file"]["films"] == len(rows(aside)) > 0
    code, both, _ = run("verify", output, aside)
    assert (code, both["films"], both["in_more_than_one_file"]) == (0, 10 + len(rows(aside)), 0)
    assert run("verify", aside)[1]["review_of"] == "films.jsonl"
    # Another sample can do without both of them.
    code, _, _ = run("acquire", tmp_path / "next.jsonl", "--plan", plan(True, 5), *CONTACT, "--seed", 2, "--not-in", output, aside)
    assert code == 0 and run("verify", output, aside, tmp_path / "next.jsonl")[0] == 0


def test_a_shortage_is_said_aloud(run, known, plan, tmp_path):
    code, report, messages = run("acquire", tmp_path / "films.jsonl", "--plan", plan(True, 60), *CONTACT)
    assert code == 0 and report["report"]["shortages"] == {"4+ pages": 60 - report["report"]["films"] + 4}
    assert f"Shortage: {report['report']['shortages']['4+ pages']} films fewer than planned with 4+ pages" in messages


def test_a_proposed_rule_can_be_looked_at_but_not_used(run, known, plan, tmp_path):
    path = plan(False)
    code, shown, _ = run("acquire", tmp_path / "films.jsonl", "--plan", path, "--dry-run")
    assert (code, shown["undecided_rules"], shown["selection"]["count"]) == (0, ["1-3 pages"], 10)
    assert (shown["selection"]["uniform_percent"], shown["selection"]["cap_percent"]) == (40, 75)
    assert shown["for_review"].endswith("films.review.jsonl") and len(shown["strata"]) == 16
    assert shown["at_least_requests"]["www.wikidata.org"] == 3 and "?pages" in shown["first_query"]
    code, _, _ = run("acquire", tmp_path / "films.jsonl", "--plan", path, *CONTACT)
    assert "the rule for 1-3 pages in" in code and "is only a proposal" in code
    assert known.asked == [] and [found.name for found in tmp_path.iterdir()] == ["plan.json"]


@pytest.mark.parametrize("args", [("--count", 5), ("--visibility",), ("--visibility", "0-5"), ("--previous", "x.jsonl")])
def test_a_plan_decides_alone_how_many_films_of_which_kind(run, known, plan, tmp_path, args):
    code, _, _ = run("acquire", tmp_path / "films.jsonl", "--plan", plan(True), *CONTACT, *args)
    assert "Leave out --count, --visibility and --previous" in code and known.asked == []


def test_the_plan_of_the_first_catalogue_cannot_be_used_before_its_rule_is_decided(run, world, today, tmp_path):
    """Once it is, change this together with docs/agent/catalog-5000-plan.md."""
    args = ("acquire", tmp_path / "films.jsonl", "--plan", "app/wikidata/plans/catalog-5000.json", *CONTACT)
    code, shown, _ = run(*args, "--dry-run")
    assert (code, shown["undecided_rules"], shown["selection"]["count"], len(shown["strata"])) == (0, ["3-9 pages"], 5000, 24)
    assert shown["at_least_requests"]["query.wikidata.org"] == 9 and shown["at_least_requests"]["www.wikidata.org"] == 101
    assert "is only a proposal" in run(*args)[0] and world.asked == []


def test_a_plan_that_cannot_be_read_is_named(run, world, tmp_path):
    (tmp_path / "plan.json").write_text("{", "utf-8")
    assert "plan.json is not a usable plan" in run("acquire", tmp_path / "x", "--plan", tmp_path / "plan.json", *CONTACT)[0]
    assert "Failed: " in run("acquire", tmp_path / "x", "--plan", tmp_path / "none.json", *CONTACT)[0] and world.asked == []


def test_verify_names_the_problem(run, tmp_path):
    output = tmp_path / "films.jsonl"
    run("acquire", output, "--count", 9, *YEARS, *CONTACT)
    output.write_bytes(output.read_bytes()[:-1])
    assert run("verify", output)[0] == "Not usable: line 9 is not a complete line"
    assert "Failed: " in run("verify", tmp_path / "nothing.jsonl")[0]


def test_it_needs_nothing_but_python(tmp_path):
    """No package, no database, and not the API either. -S leaves out everything that was installed."""
    code = ("import sys, app.wikidata.__main__ as c; c.main(sys.argv[1:]); "
            "print(sorted(m for m in sys.modules if m.startswith('app.') and not m.startswith('app.wikidata')), file=sys.stderr)")
    done = subprocess.run([sys.executable, "-S", "-c", code, "acquire", str(tmp_path / "f.jsonl"), "--dry-run"],
                          capture_output=True, text=True, env={**os.environ, "PYTHONPATH": os.getcwd()})
    assert done.returncode == 0, done.stderr
    assert done.stderr.strip() == "['app.files']"
