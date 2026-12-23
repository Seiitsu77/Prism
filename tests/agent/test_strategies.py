"""How a ranking strategy is plugged in, and what it cannot get around."""
import json
import math
from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace

import pytest

from app import telemetry
from app.catalog.serving import Candidates
from app.config import PERSONALIZATION, Settings
from app.engine.adapter import EngineAdapter, ServingIdentity
from app.errors import EngineUnavailable
from app.main import create_app
from app.personalization.engine import PersonalizedEngine
from app.personalization.replay import strategy_of
from app.personalization.strategies import STRATEGIES, Labels, Plan, check
from app.schemas import parse_filters
from app.session import Signals
from backend.domains.media import Media, Provenance
from backend.domains.ranking import Hit, Score
from tests.integration.ranking import Shortest, TakingTurns

MOVIES = {"domain": "movie", "themes": []}


def film(name, **details):
    return Media(item_key=f"movie:synthetic:{name}", title=name, provenance=Provenance("fixture-1"), **details)


FILMS = [film("m1", genres=("科幻",), minutes=120), film("m2", genres=("科幻",), minutes=90),
         film("m3", genres=("喜剧",), minutes=100), film("m4", genres=("科幻", "喜剧"), minutes=80),
         film("m5", minutes=70), film("m6", genres=("战争",), minutes=60)]


class Shelf:
    """A catalogue that offers everything, whatever the filters say, so that others have to check them."""

    def candidates(self, domain, *, excluded=(), named=(), **_):
        return Candidates(3, [m for m in FILMS if m.item_key not in excluded], [m for m in FILMS if m.item_key in named])


class Scripted:
    """A strategy that does what the test says."""

    def __init__(self, *, score=lambda item: Score(0.5), rests_on=lambda shown: "scripted", rerank=None, plan=True):
        self.name, self.versions = "scripted", {"scripted": "scripted-1", "other": "scripted-1+other"}
        self.plan_, self.seen = Plan(score, rests_on, rerank) if plan else None, []

    def plan(self, context):
        self.seen.append(context)
        return self.plan_


def ask(strategy, *liked, limit=10, **filters):
    keys = tuple(f"movie:synthetic:{name}" for name in liked)
    adapter = EngineAdapter(PersonalizedEngine(Shelf(), strategy=strategy), ServingIdentity("domains", "prior-1"),
                            personal=True, over_catalog=True)
    return adapter.recommend(parse_filters({**MOVIES, **filters}), limit, keys, Signals(keys))


def names(ranked):
    return [item.title for item in ranked.items]


@pytest.fixture
def lines(caplog):
    caplog.set_level("INFO", "prism.metrics")

    def read():
        found = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
        caplog.clear()
        return found
    return read


# Choosing one


def test_every_setting_has_a_strategy_and_the_other_way_round():
    assert {"off", *STRATEGIES} == set(PERSONALIZATION) and PERSONALIZATION[0] == Settings().personalization == "off"
    for name, build in STRATEGIES.items():
        assert check(build()).name == name


def test_without_a_strategy_the_labels_rank_as_before():
    engine = PersonalizedEngine(Shelf())
    assert engine.revision == "personalization=labels"
    assert ask(None, "m1") == ask(Labels(), "m1") and ask(Labels(), "m1").identity.model_version == "prior-1+taste-2"


def test_a_strategy_ranks_and_is_named():
    assert PersonalizedEngine(Shelf(), strategy=Shortest()).revision == "personalization=shortest"
    ranked = ask(Shortest(), "m1")
    assert names(ranked) == ["m6", "m5", "m4", "m2", "m3"] and ranked.identity.model_version == "prior-1+shortest-1"
    assert names(ask(TakingTurns(), "m1", limit=2)) == ["m2", "m4"]


def test_a_strategy_needs_personalisation():
    for settings in (Settings(), Settings(engine="domains")):
        with pytest.raises(ValueError, match="has no effect without personalisation"):
            create_app(settings, strategy=Shortest())
    on = Settings(engine="domains", catalog="postgres", personalization="labels", database_url="postgresql://h/d")
    with pytest.raises(ValueError, match="has no effect without personalisation"):
        create_app(on, engine=lambda **_: [], strategy=Shortest())
    create_app(on, strategy=Shortest())


@pytest.mark.parametrize("changes, message", [
    ({"name": "prior", "versions": {"prior": "x-1"}}, "not 'off' or 'prior'"),
    ({"name": "off", "versions": {"off": "x-1"}}, "not 'off' or 'prior'"),
    ({"versions": {"scripted": "x-1", "prior": "x-2"}}, "not 'off' or 'prior'"),
    ({"name": "Neu; DROP", "versions": {"Neu; DROP": "x-1"}}, "needs names"),
    ({"versions": {"scripted": "x-1", "喜欢科幻": "x-2"}}, "needs names"),
    ({"versions": {"other": "x-1"}}, "has no version for 'scripted'"),
    ({"versions": {"scripted": ""}}, "needs versions"),
    ({"versions": {"scripted": "x;personalization=off"}}, "needs versions"),
])
def test_what_is_recorded_about_a_strategy_is_checked_at_the_start(changes, message):
    strategy = Scripted()
    vars(strategy).update(changes)
    with pytest.raises(ValueError, match=message):
        PersonalizedEngine(Shelf(), strategy=strategy)


@pytest.mark.parametrize("revision, name", [
    ("skip_ttl_seconds=86400", "off"), (None, "off"), ("skip_ttl_seconds=1;liked=hidden;personalization=labels", "labels"),
    ('liked=hidden;personalization=semantic;embedding=["m;personalization=x", "1", 3]', "semantic"),
    ("personalization=taking_turns", "taking_turns")])
def test_a_list_names_the_strategy_that_made_it(revision, name):
    assert strategy_of(revision) == name


# What a strategy learns


def test_a_strategy_learns_what_somebody_likes_and_nothing_about_who_they_are():
    strategy = Scripted()
    ask(strategy, "m3", "m1", "gone")
    [context] = strategy.seen
    assert [m.title for m in context.liked] == ["m3", "m1"]  # The most recent first, and only what is approved.
    assert {m.title for m in context.candidates} == {"m2", "m4", "m5", "m6"}  # What is liked is hidden already.
    assert (context.domain, context.profile.unavailable, context.taste.support, context.near) == ("movie", 1, 2, {})
    assert set(vars(context)) == {"domain", "profile", "taste", "liked", "candidates", "near"}
    with pytest.raises(FrozenInstanceError):
        context.liked = ()


def test_new_users_are_a_question_for_the_strategy(lines):
    """`labels` has nothing to say about them. Another strategy may, but then it is no secret."""
    def logged(strategy, *liked):
        with telemetry.request("test"):
            ranked = ask(strategy, *liked)
        [line] = lines()
        return ranked.identity.model_version, line["strategy"], line["fallback"]
    assert logged(Labels()) == ("prior-1", "prior", "no_likes")
    assert logged(TakingTurns()) == ("prior-1+turns-1+everything", "everything", "no_likes")
    assert logged(TakingTurns(), "m1") == ("prior-1+turns-1", "taking_turns", None)
    assert logged(Shortest()) == ("prior-1+shortest-1", "shortest", None)
    assert logged(Scripted(plan=False), "m1") == ("prior-1", "prior", "no_match")
    assert logged(Scripted(rests_on=lambda shown: None), "gone") == ("prior-1", "prior", "likes_unavailable")


def test_a_list_that_rests_on_nothing_is_the_one_that_everybody_gets():
    """Also its scores, which mean something else in the strategy."""
    nothing = ask(Scripted(score=lambda item: Score(len(item.title) / 10), rests_on=lambda shown: None), "m1")
    assert nothing == ask(Scripted(plan=False), "m1") and {item.score for item in nothing.items} == {0}
    empty = ask(Scripted(rerank=lambda ordered: []), "m1")
    assert names(empty) == ["m2", "m3", "m4", "m5", "m6"] and empty.identity.model_version == "prior-1"


# What a strategy cannot do


def test_the_conditions_apply_whatever_the_strategy_says():
    everything = lambda ordered: (Hit(hit.item, Score(1 / (n + 1), hit.score.evidence)) for n, hit in enumerate(ordered))  # noqa: E731
    for rerank in (None, everything):
        ranked = ask(Scripted(rerank=rerank), "m2", themes=["科幻"], max_minutes=100)
        assert names(ranked) == ["m4"]


def raised(*_):
    raise RuntimeError("a bug")


HIDDEN, STRANGER = FILMS[0], film("m2", genres=("科幻",), minutes=90)


@pytest.mark.parametrize("how", [
    pytest.param({"score": lambda item: Score(math.nan)}, id="no number"),
    pytest.param({"score": raised}, id="score fails"),
    pytest.param({"rests_on": raised}, id="reason fails"),
    pytest.param({"rests_on": lambda shown: "unheard of"}, id="reason without a version"),
    pytest.param({"rerank": raised}, id="rerank fails"),
    pytest.param({"rerank": lambda ordered: [Hit(HIDDEN, Score(1.0))]}, id="hidden item"),
    pytest.param({"rerank": lambda ordered: [Hit(STRANGER, Score(1.0))]}, id="record of its own"),
    pytest.param({"rerank": lambda ordered: [ordered[0], ordered[0]]}, id="item twice"),
    pytest.param({"rerank": lambda ordered: [Hit(ordered[0].item, Score(0.5, ("科幻", "感人")))]}, id="made-up evidence"),
    pytest.param({"rerank": lambda ordered: ordered[::-1]}, id="equal scores in another order"),
    pytest.param({"rerank": lambda ordered: [replace_score(hit, n / 9) for n, hit in enumerate(ordered)]}, id="rising scores"),
    pytest.param({"rerank": lambda ordered: [replace_score(ordered[0], math.inf)]}, id="infinite score"),
])
def test_a_strategy_that_breaks_the_rules_is_an_error_and_no_list(how, caplog):
    with pytest.raises(EngineUnavailable):
        ask(Scripted(**how), "m1")
    assert "Recommendation engine failed for domain movie" in caplog.text


@pytest.mark.parametrize("rerank, message", [
    (lambda ordered: [ordered[0], ordered[0]], "an item twice, or one that was not a candidate"),
    (lambda ordered: [Hit(HIDDEN, Score(1.0))], "an item twice, or one that was not a candidate"),
    (lambda ordered: [Hit(ordered[0].item, Score(0.5, ("感人",)))], "changed the evidence"),
])
def test_reranking_is_checked_before_the_adapter_sees_a_list(rerank, message):
    """The adapter would find a repetition itself, but not say where it comes from."""
    liked = (HIDDEN.item_key,)
    with pytest.raises(ValueError, match=message):
        PersonalizedEngine(Shelf(), strategy=Scripted(rerank=rerank))(
            filters=MOVIES, limit=10, excluded=[*liked], signals=Signals(liked))


def replace_score(hit, value):
    return Hit(hit.item, Score(value, hit.score.evidence))


def test_a_failing_strategy_does_not_fall_back_in_silence():
    """The error is an outage for the client. Nobody is told that a default list was made for them."""
    broken = SimpleNamespace(name="broken", versions={"broken": "1"}, plan=raised)
    with pytest.raises(EngineUnavailable):
        ask(broken, "m1")


# What is measured


def test_each_step_is_measured_on_its_own(lines):
    with telemetry.request("test"):
        ask(TakingTurns(), "m1")
    with telemetry.request("test"):
        ask(Labels(), "m1")
    turns, labels = lines()
    for line in (turns, labels):
        assert min(line[step] for step in ("catalog_ms", "profile_ms", "rank_ms")) >= 0
        assert line["catalog_ms"] + line["profile_ms"] + line["rank_ms"] <= line["engine_ms"] <= line["total_ms"]
    assert 0 < turns["rerank_ms"] <= turns["rank_ms"] and "rerank_ms" not in labels


def test_the_work_of_a_strategy_counts_where_it_happens(lines, monkeypatch):
    """With a clock that only moves when somebody works, so that the numbers are exact."""
    now = [0.0]
    monkeypatch.setattr(telemetry, "perf_counter", lambda: now[0])

    def work(seconds, result):
        now[0] += seconds
        return result

    def rerank(ordered):
        now[0] += 0.004  # Before the first item,
        for hit in ordered:
            now[0] += 0.001  # and for each that is asked for.
            yield hit
    strategy = Scripted(score=lambda item: work(0.01, Score(0.5)), rerank=rerank)
    plan = strategy.plan
    strategy.plan = lambda context: work(0.1, plan(context))
    with telemetry.request("test"):
        ask(strategy, "m1", limit=2)
    [line] = lines()
    # Five candidates are scored, and two of them are shown.
    assert (line["profile_ms"], line["rerank_ms"], line["rank_ms"]) == (100, 6, 56)
    assert line["engine_ms"] == line["total_ms"] == 156


def test_a_step_that_is_taken_twice_counts_twice(lines, monkeypatch):
    ticks = iter([0, 1, 3, 4, 9, 10])
    monkeypatch.setattr(telemetry, "perf_counter", lambda: next(ticks))
    with telemetry.request("test"):
        telemetry.note(domain="movie")
        for _ in range(2):
            with telemetry.timed("rank_ms"):
                pass
    assert lines()[0]["rank_ms"] == 7000


def test_the_versions_of_the_test_strategies_are_not_those_of_a_real_one():
    real = {version for build in STRATEGIES.values() for version in build().versions.values()}
    assert not real & {*Shortest().versions.values(), *TakingTurns().versions.values()}
    assert replace(Labels(), name="semantic") == STRATEGIES["semantic"]()
