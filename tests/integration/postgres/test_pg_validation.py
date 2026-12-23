"""The comparison of ranking strategies: what it finds, and that it notices what is wrong. All films are invented."""
import json
import sys
from collections import Counter

import pytest

from app import telemetry
from app.personalization.strategies import Labels, Plan
from app.synthetic import FILM_GENRES, films
from backend.domains.ranking import Hit, Score
from tests.integration.ranking import TakingTurns

FILMS = 500


@pytest.fixture(scope="module")
def address(server):
    from app.db import make_engine
    from app.db.testing import temporary_database
    from app.personalization_validation import prepare
    with temporary_database(server) as url:
        engine = make_engine(url)
        prepare(engine, FILMS)
        engine.dispose()
        yield url.render_as_string(hide_password=False)


@pytest.fixture(scope="module")
def compared(address):
    from app.personalization_validation import validate
    return validate(address, {"labels": Labels, "taking_turns": TakingTurns}, rounds=2, samples=20)


def test_the_invented_films_look_like_the_real_ones():
    records = [json.loads(line) for line in films(5000)]
    assert list(films(200)) == list(films(200))
    counts = Counter(genre for record in records for genre in record["genres"])
    assert set(counts) == set(FILM_GENRES)
    assert all(abs(counts[genre] - count) < 60 + count / 20 for genre, count in FILM_GENRES.items())
    assert 450 < sum(not record["genres"] for record in records) < 640
    assert 190 < sum(record["minutes"] is None for record in records) < 310
    # Neither of them knows any of this, and it would make every ranking look better than it is.
    assert not any(record["themes"] or record["tags"] or "quality_prior" in record for record in records)


def test_both_strategies_keep_every_promise(compared):
    assert compared["passed"] is True and compared["failed"] == {"labels": [], "taking_turns": []}
    checks = [one["checks"] for one in compared["strategies"].values()]
    assert set(checks[0]) == set(checks[1]) and len(checks[0]) == 16


def test_strategies_are_described_in_the_same_way(compared):
    """Otherwise their summaries could not be compared line by line."""
    def shape(value):
        return {key: shape(inner) for key, inner in value.items()} if isinstance(value, dict) else None
    labels, turns = (one["lists"] for one in compared["strategies"].values())
    for count in ("0", "1", "3", "5"):
        assert labels[count]["lists"] == turns[count]["lists"] == 10  # Five people, twice.
        assert labels[count]["only_hidden"] == turns[count]["only_hidden"]  # Which no strategy can change.
        assert set(labels[count]) == set(turns[count]) and shape(labels[count]["ranked"]) == shape(turns[count]["ranked"])


def test_hiding_and_ranking_are_told_apart(compared):
    lists = compared["strategies"]["labels"]["lists"]
    assert (lists["0"]["changed_by_hiding"], lists["0"]["changed_by_ranking"]) == (0, 0)
    assert lists["0"]["ranked"] == lists["0"]["only_hidden"]
    assert lists["5"]["changed_by_hiding"] >= 1  # One of five people likes five films of the first page.
    assert lists["5"]["changed_by_ranking"] > 5
    # New scores alone are no new order, and with other films it is not only the order.
    assert all(lists[count]["lists_in_another_order_only"] == 0 for count in lists)
    for count in ("3", "5"):
        assert lists[count]["ranked"]["fits_the_interest"] > 0.8 > 0.4 > lists[count]["only_hidden"]["fits_the_interest"]


def test_the_comparison_shows_what_is_different_about_a_strategy(compared):
    labels, turns = (one["lists"] for one in compared["strategies"].values())
    assert labels["0"]["strategies"] == {"prior": 10} and turns["0"]["strategies"] == {"everything": 10}
    assert labels["0"]["fallbacks"] == turns["0"]["fallbacks"] == {"no_likes": 10}
    # With nothing but genres many films are equally good for `labels`. The other one gives each place a score.
    assert labels["3"]["tied_with_the_first_of_50"] > 5 and turns["3"]["tied_with_the_first_of_50"] == 1
    assert turns["3"]["ranked"]["different_scores"] == 10 and turns["3"]["ranked"]["different_genres"] > 4


def test_films_without_genre_are_reported(compared):
    assert compared["catalogue"]["without_genre"] > 20
    assert compared["strategies"]["labels"]["liked_without_genre"] == {
        "strategy": "prior", "fallback": "no_match", "same_as_only_hidden": True,
        "with_another_like": {"strategy": "labels", "fallback": None}}


def test_every_step_has_its_time(compared):
    labels, turns = (one["latency"] for one in compared["strategies"].values())
    steps = {"catalog_ms", "profile_ms", "rank_ms", "engine_ms", "total_ms", "client_ms"}
    for count in ("0", "1", "3", "5"):
        assert set(labels[count]) == steps and set(turns[count]) == steps | {"rerank_ms"}
        for step in (*labels[count].values(), *turns[count].values()):
            assert set(step) == {"p50", "p95"} and 0 <= step["p50"] <= step["p95"]


def test_the_summary_is_plain_json_without_a_film(compared):
    written = json.dumps(compared, ensure_ascii=False)
    assert json.loads(written) == compared and compared["schema"] == "prism-personalization-validation/1"
    assert "movie:" not in written and "合成" not in written


class Backwards(Labels):
    """The ten films that everybody sees, the last one first."""

    def plan(self, context):
        def rerank(ordered):
            for place, hit in enumerate([*ordered[9::-1], *ordered[10:]]):
                yield Hit(hit.item, Score(1 / (1 + place), hit.score.evidence))
        return Plan(lambda item: Score(0), lambda shown: "labels", rerank)


def test_another_order_is_not_mistaken_for_other_films(address):
    from app.personalization_validation import validate
    result = validate(address, {"labels": Backwards}, rounds=1, samples=0)
    assert result["passed"] is True
    for found in result["strategies"]["labels"]["lists"].values():
        assert (found["changed_by_ranking"], found["lists_in_another_order_only"], found["lists"]) == (0, 5, 5)


def test_the_cold_start_keeps_every_promise_and_changes_only_what_it_should(address):
    from app.personalization.strategies import LabelsWithColdStart
    from app.personalization_validation import validate
    result = validate(address, {"labels": Labels, "labels_cold_start": LabelsWithColdStart}, rounds=1, samples=0)
    assert result["passed"] is True
    labels, cold = (one["lists"] for one in result["strategies"].values())
    assert cold["0"]["strategies"] == {"cold_start": 5} and cold["0"]["fallbacks"] == {"no_likes": 5}
    assert cold["0"]["ranked"]["alike_in_genres"] < labels["0"]["ranked"]["alike_in_genres"]
    assert cold["5"]["ranked"] == labels["5"]["ranked"]
    blank = result["strategies"]["labels_cold_start"]["liked_without_genre"]
    assert (blank["strategy"], blank["fallback"]) == ("cold_start", "no_match")


# What it has to notice


class Remembers(Labels):
    """Counts the likes of everybody it ever ranked for."""

    def __init__(self):
        super().__init__()
        object.__setattr__(self, "genres", Counter())

    def plan(self, context):
        self.genres.update(genre for media in context.liked for genre in media.genres)
        now = dict(self.genres)
        return Plan(lambda item: Score(sum(now.get(genre, 0) for genre in item.genres) / 1e6), lambda shown: "labels")


class Talks(Labels):
    def plan(self, context):
        telemetry.note(why=[genre for media in context.liked for genre in media.genres])
        return super().plan(context)


@pytest.mark.parametrize("build, broken", [
    (Remembers, {"asking_again_changes_nothing", "undo_brings_back_the_list_from_before", "likes_of_others_do_not_matter",
                 "nobody_gets_the_list_of_somebody_else", "past_lists_can_be_computed_again"}),
    (Talks, {"the_log_names_no_film_genre_or_session"}),
])
def test_a_strategy_that_breaks_a_promise_is_found(address, build, broken):
    from app.personalization_validation import validate
    result = validate(address, {"labels": build}, rounds=1, samples=0)
    assert result["passed"] is False and broken <= {*result["failed"]["labels"]}
    assert build is Remembers or broken == {*result["failed"]["labels"]}


def test_an_application_that_shows_liked_films_is_found(address, monkeypatch):
    from app import main
    from app.personalization_validation import validate
    exclusions = main.Exclusions
    monkeypatch.setattr(main, "Exclusions", lambda ttl, clock, liked: exclusions(ttl, clock, liked=False))
    result = validate(address, {"labels": Labels}, rounds=1, samples=0)
    assert "liked_films_are_hidden" in result["failed"]["labels"]
    # What is recorded says that likes hide nothing, so these lists can still be computed again.
    assert result["strategies"]["labels"]["checks"]["past_lists_can_be_computed_again"] is True


def test_a_strategy_has_to_be_given_under_its_own_name(address):
    from app.personalization_validation import validate
    with pytest.raises(ValueError, match="have another name: new"):
        validate(address, {"new": TakingTurns})


def test_the_command_writes_a_file(server, monkeypatch, tmp_path, capsys):
    from app import personalization_validation as tool
    monkeypatch.setenv("PRISM_TEST_DATABASE_URL", server)
    monkeypatch.setattr(sys, "argv", ["x", "--films", "400", "--rounds", "1", "--samples", "0",
                                      "--output", str(tmp_path / "summary.json")])
    tool.main()
    assert json.loads((tmp_path / "summary.json").read_text("utf-8"))["passed"] is True
    assert capsys.readouterr().out == ""
