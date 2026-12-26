"""Lists that are the same for everybody are computed once. Nobody may ever notice, except by the time it takes."""
import random
import threading
import time

import pytest

from app import telemetry
from app.catalog.serving import Candidates
from app.engine.adapter import EngineAdapter, ServingIdentity
from app.errors import EngineUnavailable
from app.personalization.engine import PersonalizedEngine, SharedLists
from app.personalization.strategies import STRATEGIES, Plan
from app.schemas import parse_filters
from app.session import Signals
from backend.domains.media import Media, Provenance
from backend.domains.ranking import Score
from tests.agent.test_strategies import Scripted, lines  # noqa: F401

GENRES = ["科幻", "悬疑", "喜剧", "爱情"]


def film(number, rng):
    return Media(item_key=f"movie:synthetic:{number}", title=f"片{number}", provenance=Provenance("s"),
                 genres=tuple(rng.sample(GENRES, rng.randint(0, 3))), minutes=rng.choice([None, 80, 100, 130]),
                 release_year=rng.choice([None, 1985, 1999, 2010]), family_id=rng.choice([None, None, "a", "b"]))


class Shelf:
    def __init__(self, films):
        self.films = films

    def candidates(self, domain, *, themes, maximum, excluded=(), named=(), **_):
        return Candidates(1, [m for m in self.films if m.item_key not in excluded
                              and (not themes or {*themes} & {*m.genres})
                              and (maximum is None or m.minutes and m.minutes <= maximum)],
                          [m for m in self.films if m.item_key in named])


def adapter(shelf, strategy):
    return EngineAdapter(PersonalizedEngine(shelf, strategy=strategy), ServingIdentity("domains", "prior-1"),
                         personal=True, over_catalog=True)


def ask(engine, liked=(), hidden=(), limit=5, **filters):
    return engine.recommend(parse_filters({"domain": "movie", "themes": [], **filters}), limit,
                            [*liked, *hidden], Signals(tuple(liked)))


@pytest.mark.parametrize("name", ["structured", "structured_mmr", "labels_cold_start"])
def test_nothing_is_different_from_computing_it_again(name, caplog):
    """While records are corrected, withdrawn and added, and people like, skip and filter."""
    caplog.set_level("INFO", "prism.metrics")
    rng = random.Random(name)
    shelf = Shelf([film(n, rng) for n in range(40)])
    lasting = adapter(shelf, STRATEGIES[name]())
    for turn in range(400):
        if rng.random() < 0.1:
            shelf.films = list(shelf.films)
            place = rng.randrange(len(shelf.films))
            number = shelf.films[place].item_key.split(":")[-1]
            shelf.films[place:place + 1] = rng.choice([[], [film(100 + turn, rng)], [film(number, rng)]])
        keys = [media.item_key for media in shelf.films]
        question = {"liked": rng.sample(keys, 2) if rng.random() < 0.2 else [],
                    "hidden": rng.sample(keys, rng.choice([0, 0, 0, 3])), "limit": rng.choice([5, 5, 10]),
                    "themes": rng.choice([[], [], ["科幻"], ["喜剧", "爱情"]])}
        if rng.random() < 0.3:
            question["max_minutes"] = rng.choice([90, 120])
        rng.shuffle(shelf.films)
        with telemetry.request("test"):
            found = ask(lasting, **question)
        assert found == ask(adapter(shelf, STRATEGIES[name]()), **question)
    assert 50 < caplog.text.count('"reused": true') < 350


def test_only_what_is_the_same_for_everybody_is_used_again(lines):  # noqa: F811
    rng = random.Random(1)
    engine = adapter(Shelf([film(n, rng) for n in range(20)]), STRATEGIES["structured"]())

    def reused(**question):
        with telemetry.request("test"):
            ask(engine, **question)
        [line] = lines()
        return line.get("reused")

    assert [reused(), reused(), reused()] == [False, True, True]
    for other in ({"limit": 6}, {"themes": ["科幻"]}, {"max_minutes": 100}, {"hidden": ["movie:synthetic:3"]}):
        assert [reused(**other), reused(**other), reused()] == [False, True, True]
    assert [reused(liked=["movie:synthetic:4"]) for _ in range(2)] == [None, None]  # A list of somebody's own.


def test_what_somebody_does_with_a_list_changes_no_other():
    shared, films = SharedLists(), [film(1, random.Random(1))]
    for _ in range(3):
        _, items = shared.get(films, {}, 5, [], lambda: ("cold_start", [{"title": "一"}]))
        assert items == [{"title": "一"}]
        items[0]["title"] = "二"
        items.clear()


def test_records_that_are_gone_are_never_taken_for_new_ones():
    """New ones can get their place in memory. So as long as a list is kept, its records are as well."""
    shared, rng = SharedLists(most=3), random.Random(1)
    for turn in range(300):
        films = [film(turn, rng)]
        assert shared.get(films, {}, 5, [], lambda: ("cold_start", [{"turn": turn}]))[1] == [{"turn": turn}]
        assert len(shared._kept) <= 3


def test_the_latest_ones_are_kept():
    shared, films, computed = SharedLists(most=2), [film(1, random.Random(1))], []
    for limit in (1, 2, 1, 3, 1, 2):
        shared.get(films, {}, limit, [], lambda: (computed.append(limit), ("cold_start", []))[1])
    assert computed == [1, 2, 3, 2]


def test_a_failure_is_not_kept_and_stops_nobody_else():
    broken = [True]

    def score(item):
        if broken[0]:
            raise RuntimeError("broken")
        return Score(0.5)

    strategy = Scripted()
    strategy.plan = lambda context: Plan(score, lambda shown: "scripted", for_everybody=True)
    engine = adapter(Shelf([film(n, random.Random(n)) for n in range(3)]), strategy)
    for _ in range(2):
        with pytest.raises(EngineUnavailable):
            ask(engine)
    broken[0] = False
    assert len(ask(engine).items) == 3


def test_one_list_at_a_time_is_put_in_order(lines):  # noqa: F811
    busy, most = [0], [0]

    def score(item):
        busy[0] += 1
        most[0] = max(most[0], busy[0])
        time.sleep(0.002)
        busy[0] -= 1
        return Score(0.5)

    engine = adapter(Shelf([film(n, random.Random(n)) for n in range(5)]), Scripted(score=score))

    def visit():
        with telemetry.request("test"):
            assert len(ask(engine).items) == 5

    threads = [threading.Thread(target=visit) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == [1]
    waited = sorted(line["turn_ms"] for line in lines())
    assert len(waited) == 6 and waited[-1] > waited[0] and waited[-1] > 10


def test_nothing_to_choose_from_is_an_answer_as_well():
    engine = adapter(Shelf([]), STRATEGIES["structured"]())
    assert ask(engine).items == ask(engine).items == ()
