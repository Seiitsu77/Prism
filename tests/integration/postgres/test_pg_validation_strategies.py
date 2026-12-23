"""The comparison tool with the strategies that can be chosen, and as a command. All films are invented."""
import json
import sys

import pytest

from app.personalization.strategies import STRATEGIES, Labels
from tests.integration.postgres.test_pg_validation import address  # noqa: F401


def test_the_cold_start_keeps_every_promise_and_changes_only_what_it_should(address):  # noqa: F811
    from app.personalization.strategies import LabelsWithColdStart
    from app.personalization_validation import validate
    result = validate(address, {"labels": Labels, "labels_cold_start": LabelsWithColdStart}, rounds=1, samples=0)
    assert result["passed"] is True
    labels, cold = (one["lists"] for one in result["strategies"].values())
    assert cold["0"]["strategies"] == {"cold_start": 7} and cold["0"]["fallbacks"] == {"no_likes": 7}
    assert cold["0"]["ranked"]["alike_in_genres"] < labels["0"]["ranked"]["alike_in_genres"]
    assert cold["5"]["ranked"] == labels["5"]["ranked"]
    blank = result["strategies"]["labels_cold_start"]["liked_without_genre"]
    assert (blank["strategy"], blank["fallback"]) == ("cold_start", "no_match")


def test_the_structured_ranking_keeps_every_promise(address):  # noqa: F811
    from app.personalization_validation import validate
    names = ("labels", "structured", "structured_mmr")
    result = validate(address, {name: STRATEGIES[name] for name in names}, rounds=1, samples=0)
    assert result["passed"] is True, result["failed"]
    labels, structured, mixed = (result["strategies"][name]["lists"] for name in names)
    for name, lists in (("structured", structured), ("structured_mmr", mixed)):
        assert lists["0"]["strategies"] == {"cold_start": 7} and lists["0"]["fallbacks"] == {"no_likes": 7}
        assert all(lists[count]["strategies"] == {name: 7} and not lists[count]["fallbacks"] for count in ("1", "3", "5"))
        assert all(lists[count]["ranked"]["repeated_series"] == 0 for count in lists)
        assert result["strategies"][name]["computed_again"] == {"same": sum(result["strategies"][name]["computed_again"].values())}
        # A film without a genre has a director, a year and a length, which say something here.
        assert result["strategies"][name]["liked_without_genre"]["strategy"] == name
        assert lists["3"]["tied_with_the_first_of_50"] < labels["3"]["tied_with_the_first_of_50"]
    assert structured["0"] == mixed["0"]
    assert mixed["5"]["ranked"]["alike_in_genres"] < structured["5"]["ranked"]["alike_in_genres"]


def test_the_command_writes_a_file(server, monkeypatch, tmp_path, capsys):
    from app import personalization_validation as tool
    monkeypatch.setenv("PRISM_TEST_DATABASE_URL", server)
    monkeypatch.setattr(sys, "argv", ["x", "--films", "400", "--rounds", "1", "--samples", "0",
                                      "--output", str(tmp_path / "summary.json")])
    tool.main()
    assert json.loads((tmp_path / "summary.json").read_text("utf-8"))["passed"] is True
    assert capsys.readouterr().out == ""


def test_an_existing_catalogue_is_only_used_if_nobody_else_does(server, monkeypatch, tmp_path):
    from app import personalization_validation as tool
    from app.db import make_engine
    from app.db.testing import temporary_database
    output = tmp_path / "summary.json"
    with temporary_database(server) as url:
        engine = make_engine(url)
        tool.prepare(engine, 400)
        monkeypatch.setenv("PRISM_DATABASE_URL", url.render_as_string(hide_password=False))
        monkeypatch.setattr(sys, "argv", ["x", "--existing", "--strategies", "structured", "--rounds", "1", "--samples", "0",
                                          "--output", str(output)])
        tool.main()
        found = json.loads(output.read_text("utf-8"))
        assert found["passed"] is True and found["catalogue"]["films"] == 400
        output.unlink()
        with pytest.raises(SystemExit, match="Somebody has a session"):  # The test people of the first time.
            tool.main()
        engine.dispose()
    monkeypatch.delenv("PRISM_DATABASE_URL")
    with pytest.raises(SystemExit, match="Set PRISM_DATABASE_URL"):
        tool.main()
    assert not output.exists()
