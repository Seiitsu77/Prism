import math

import pytest

from app.engine import EngineAdapter, load_engine
from app.engine.fake import FakeEngine
from app.errors import EngineUnavailable
from app.schemas import make_filters


def movie(number, score=0.5, minutes=100, **extra):
    return {"item_key": f"movie:demo:{number}", "title": f"片{number}", "score": score,
            "evidence": [], "minutes": minutes, **extra}


def recommend(raw, *, cap=120, limit=10, excluded=()):
    return EngineAdapter(lambda **_: raw).recommend(make_filters("movie", length_limit=cap), limit, excluded).items


def test_valid_result_drops_unknown_fields():
    [item] = recommend([movie(1, debug_vector=[1, 2])])
    assert "debug_vector" not in item.model_dump()


@pytest.mark.parametrize("raw, options", [
    (None, {}),
    ([{"item_key": "movie:demo:1"}], {}),
    ([movie(1, score=math.nan)], {}),
    ([movie(1, title=" ")], {}),
    ([movie(1) | {"item_key": "anime:demo:1"}], {}),
    ([movie(1), movie(1)], {}),
    ([movie(2), movie(1)], {}),
    ([movie(1, 0.1), movie(2, 0.9)], {}),
    ([movie(1), movie(2)], {"limit": 1}),
    ([movie(1)], {"excluded": ["movie:demo:1"]}),
    ([movie(1, minutes=121)], {}),
    ([movie(1, minutes=None)], {}),
])
def test_result_breaking_the_contract_is_rejected(raw, options):
    with pytest.raises(EngineUnavailable):
        recommend(raw, **options)


def test_unknown_length_is_fine_without_a_cap():
    assert len(recommend([movie(1, minutes=None)], cap=None)) == 1


def test_engine_receives_only_plain_contract_data():
    seen = {}
    EngineAdapter(lambda **kwargs: seen.update(kwargs) or []).recommend(
        make_filters("anime", ["心理博弈"], 12), 5, ("anime:demo:2",))
    assert seen == {"filters": {"domain": "anime", "themes": ["心理博弈"], "max_episodes": 12},
                    "limit": 5, "excluded": ["anime:demo:2"]}


def test_fake_engine_filters_dedupes_and_orders():
    def work(number, score, minutes, themes=("悬疑",)):
        return {"item_key": f"movie:t:{number}", "title": "片", "score": score, "themes": list(themes),
                "minutes": minutes}

    engine = FakeEngine([work(3, 0.5, 90), work(1, 0.5, 90), work(1, 0.5, 90), work(2, 0.9, None),
                         work(4, 0.9, 130), work(5, 0.9, 90, ["科幻"]), work(6, 0.7, 120)])
    filters = {"domain": "movie", "themes": ["悬疑"], "max_minutes": 120}
    result = engine(filters=filters, limit=10, excluded=[])
    assert [i["item_key"][-1] for i in result] == ["6", "1", "3"]
    assert [i["item_key"][-1] for i in engine(filters=filters, limit=1, excluded=["movie:t:6"])] == ["1"]
    assert engine(filters={"domain": "anime", "themes": []}, limit=10, excluded=[]) == []


def test_unknown_engine_stops_startup():
    with pytest.raises(RuntimeError):
        load_engine("typo")
