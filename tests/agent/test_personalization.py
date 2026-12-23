"""What counts as taste and what it does to a score. No database: every work here is invented."""
import itertools
import json
import random
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import synthetic, telemetry
from app.catalog.serving import Candidates
from app.config import Settings
from app.engine.adapter import EngineAdapter, Ranking
from app.main import create_app
from app.personalization.engine import PersonalizedEngine
from app.personalization.profile import SHARED, VERSION, Interest, TasteProfile
from app.personalization.scoring import NOTHING, TasteScore, Weights
from app.schemas import parse_filters
from app.session import Exclusions, FeedbackEvent, ServingIdentity, Signals
from backend.domains.media import Media, Provenance
from backend.domains.ranking import TagSimilarity, features, rank

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def media(name, **details):
    """`m1` is a movie and `a1` an anime."""
    domain = {"m": "movie", "a": "anime"}[name[0]]
    return Media(item_key=f"{domain}:synthetic:{name}", title=name, provenance=Provenance("fixture-1"), **details)


def events(*said):
    return [FeedbackEvent(f"e{n}", action, START + timedelta(minutes=n), f"movie:synthetic:{name}", name, state_version=n)
            for n, (action, name) in enumerate(said, start=1)]


def profile(*liked):
    return TasteProfile.build(Signals(tuple(m.item_key for m in liked)), liked)


# From feedback to signals


def test_only_likes_are_likes():
    signals = Signals.of(events(("watched", "m1"), ("save", "m2"), ("skip", "m3"), ("like", "m4")))
    assert signals.liked == ("movie:synthetic:m4",)
    assert signals.counts == {"like": 1, "save": 1, "skip": 1, "watched": 1}


def test_an_item_counts_once_however_often_it_was_liked():
    twice = Signals.of(events(("like", "m1"), ("like", "m2"), ("like", "m1")))
    assert twice.liked == ("movie:synthetic:m1", "movie:synthetic:m2") and twice.counts == {"like": 2}


def test_the_most_recent_like_comes_first():
    assert [key[-2:] for key in Signals.of(events(("like", "m1"), ("like", "m2"), ("like", "m3"))).liked] == [
        "m3", "m2", "m1"]
    assert Signals.of([]) == Signals()


# From signals to a profile


def test_a_profile_knows_what_the_liked_items_are_about():
    taste = profile(media("m1", themes=("时间旅行",), genres=("科幻",), tags=("太空站",)),
                    media("m2", themes=("时间旅行",), genres=("爱情",))).within("movie")
    assert taste.themes == {"时间旅行": 0.75}
    assert taste.genres == {"爱情": 0.5, "科幻": 0.5}
    assert taste.tags == {"太空站": 0.5}
    assert taste.support == 2 and taste.confidence == pytest.approx(2 / 3)


def test_a_new_interest_never_weakens_an_earlier_one():
    works = [media(f"m{n}", genres=(genre,)) for n, genre in enumerate(("科幻", "喜剧", "恐怖", "音乐"))]
    for count in range(1, 5):
        assert set(profile(*works[:count]).within("movie").genres.values()) == {0.5}


def test_only_themes_are_shared_between_domains():
    liked = profile(media("m1", themes=("时间旅行",), genres=("科幻",), tags=("太空站",)))
    movies, anime = liked.within("movie"), liked.within("anime")
    assert (anime.genres, anime.tags, anime.own) == ({}, {}, ())
    assert 0 < anime.themes["时间旅行"] < movies.themes["时间旅行"]
    assert anime.support == SHARED * movies.support and anime.confidence < movies.confidence


def test_a_like_without_themes_says_nothing_about_another_domain():
    anime = profile(media("m1", genres=("科幻",))).within("anime")
    assert (anime.support, anime.confidence) == (0, 0)


def test_confidence_grows_with_every_like_but_is_never_complete():
    works = [media(f"m{n}", genres=("科幻",)) for n in range(200)]
    values = [profile(*works[:n]).within("movie").confidence for n in range(200)]
    assert values[0] == 0 and values == sorted(set(values)) and values[-1] < 1


def test_liked_items_that_are_gone_are_counted_but_say_nothing():
    signals = Signals(("movie:synthetic:m1", "movie:synthetic:m2"), {"like": 2})
    found = TasteProfile.build(signals, [media("m2", genres=("喜剧",))])
    assert [i.item_key for i in found.interests] == ["movie:synthetic:m2"]
    assert (found.unavailable, found.counts, found.version) == (1, {"like": 2}, VERSION)
    assert found.within("movie") == profile(media("m2", genres=("喜剧",))).within("movie")


def test_a_profile_does_not_depend_on_the_order_in_which_records_are_read():
    works = [media(f"m{n}", themes=(f"主题{n % 3}",), genres=(f"类型{n % 2}",)) for n in range(6)]
    signals = Signals(tuple(m.item_key for m in works))
    first = TasteProfile.build(signals, works)
    for order in itertools.islice(itertools.permutations(works), 50):
        again = TasteProfile.build(signals, order)
        assert again == first and list(again.within("movie").themes) == list(first.within("movie").themes)


def test_an_interest_needs_no_item():
    """So that later ones can come from a conversation."""
    taste = TasteProfile((Interest("movie", themes=("时间旅行",)),)).within("movie")
    assert TasteScore(taste)(media("m1", themes=("时间旅行",))).evidence == ("时间旅行",)


# What feedback hides


@pytest.mark.parametrize("action, off, on", [
    ("watched", True, True), ("like", False, True), ("save", False, False), ("skip", True, True)])
def test_only_personalisation_hides_what_somebody_likes(action, off, on):
    said = events((action, "m1"))
    for liked, hidden in ((False, off), (True, on)):
        rule = Exclusions(liked=liked)
        assert rule.keys("movie", said, START + timedelta(hours=1)) == ["movie:synthetic:m1"] * hidden
        assert rule.keys("anime", said, START + timedelta(hours=1)) == []


def test_every_reason_to_hide_an_item_counts_on_its_own():
    like, again, skip, seen = said = events(("like", "m1"), ("like", "m1"), ("skip", "m1"), ("watched", "m1"))
    rule, soon, later = Exclusions(liked=True), START + timedelta(hours=1), START + timedelta(hours=25)
    for active, now, hidden in (
            (said, later, True), ([like, again, skip], later, True), ([again], later, True), ([seen], later, True),
            ([skip], soon, True), ([skip], later, False), ([], soon, False)):
        assert rule.keys("movie", active, now) == ["movie:synthetic:m1"] * hidden


def test_the_rules_are_recorded():
    assert Exclusions().revision == "skip_ttl_seconds=86400"
    assert Exclusions(liked=True).revision == "skip_ttl_seconds=86400;liked=hidden"


# From a profile to a score


@pytest.fixture(scope="module")
def works():
    return [Media(item_key=r["item_key"], title=r["title"], provenance=Provenance("fixture-1"),
                  quality_prior=r["quality_prior"], **{kind: tuple(r[kind]) for kind in ("themes", "genres", "tags")})
            for r in map(json.loads, synthetic.demonstration())]


def test_similarity_is_that_of_the_shared_module_to_the_closest_liked_item(works):
    movies = [m for m in works if m.domain == "movie"]
    rng = random.Random(1)
    only_similarity = Weights(similarity=1, themes=0, genres=0)
    for _ in range(20):
        liked = rng.sample(movies, 4)
        score = TasteScore(profile(*liked).within("movie"), weights=only_similarity)
        expected = [TagSimilarity(features(m)) for m in liked]
        for item in movies:
            assert score.match(item).value == max(one(item).value for one in expected)


def test_works_of_another_domain_are_compared_by_their_themes(works):
    movies, anime = ([m for m in works if m.domain == domain] for domain in ("movie", "anime"))
    rng = random.Random(3)
    only_similarity = Weights(similarity=1, themes=0, genres=0)

    def themes(item):
        return frozenset(item.themes)
    for _ in range(20):
        near, far = rng.sample(movies, 2), rng.sample(anime, 3)
        score = TasteScore(profile(*near, *far).within("movie"), weights=only_similarity)
        expected = [(1, TagSimilarity(features(m))) for m in near] + [(SHARED, TagSimilarity(themes(m), themes)) for m in far]
        for item in movies:
            assert score.match(item).value == max(share * one(item).value for share, one in expected)


def test_a_score_is_what_the_documentation_says():
    taste = profile(media("m1", themes=("时间旅行",), genres=("科幻",), tags=("太空站", "机器人"))).within("movie")
    item = media("m2", themes=("时间旅行",), genres=("科幻",), tags=("海边",), quality_prior=0.8)
    result = TasteScore(taste)(item)
    # Two of five labels in common, one like, so half of the influence.
    assert result.value == pytest.approx(0.65 * 0.8 + 0.35 * (0.4 * 2 / 5 + 0.3 * 0.5 + 0.3 * 0.5))
    assert result.evidence == ("时间旅行", "科幻")
    # From the other domain only the theme: half a like, so a third of the influence, and half the similarity.
    taste = profile(media("a1", themes=("时间旅行",), genres=("科幻",), tags=("海边",))).within("movie")
    result, influence = TasteScore(taste)(item), 0.7 / 3
    assert result.value == pytest.approx((1 - influence) * 0.8 + influence * (0.4 * 0.5 * 1 + 0.3 * (1 - 0.5 ** 0.5)))
    assert result.evidence == ("时间旅行",)


def test_reasons_are_labels_that_both_really_have(works):
    rng = random.Random(2)
    for _ in range(20):
        liked = rng.sample(works, 3)
        for domain in ("movie", "anime"):
            score = TasteScore(profile(*liked).within(domain))
            told = {label for m in liked for label in (features(m) if m.domain == domain else m.themes)}
            for item in works:
                if item.domain == domain:
                    match = score.match(item)
                    assert set(match.labels) <= told & features(item)
                    assert bool(match.labels) == (match.value > 0)


def test_unrelated_items_keep_their_order(works):
    movies = [m for m in works if m.domain == "movie"]
    taste = profile(movies[0]).within("movie")
    options = {"domain": "movie", "themes": set(), "maximum": None, "excluded": set(), "limit": len(movies)}
    score = TasteScore(taste)
    unrelated = {m.item_key for m in movies if not score.match(m).value}
    before, after = ([i["item_key"] for i in rank(movies, **options, **extra) if i["item_key"] in unrelated]
                     for extra in ({}, {"score": score}))
    assert before == after and len(before) > 100


def test_vectors_can_only_add_similarity():
    taste = profile(media("m1", genres=("科幻",), tags=("机器人",))).within("movie")
    item, stranger = media("m2", genres=("科幻",)), media("m3")
    plain = TasteScore(taste).match(item)
    for near, by_meaning in ((-0.5, False), (0.0, False), (0.3, False), (0.5, False), (0.9, True)):
        match = TasteScore(taste, {item.item_key: near}).match(item)
        assert match.by_meaning == by_meaning
        assert match.value > plain.value if by_meaning else match == plain
    assert TasteScore(taste, {stranger.item_key: -0.4}).match(stranger) == NOTHING
    # Similar in meaning, with no label in common. There is no label to name as the reason.
    assert TasteScore(taste, {stranger.item_key: 0.9}).match(stranger) == (pytest.approx(0.36), (), True)


@pytest.mark.parametrize("weights", [
    {"influence": 1.1}, {"influence": -0.1}, {"similarity": 0.5}, {"similarity": 1.3, "themes": -0.6}])
def test_weights_have_to_make_sense(weights):
    with pytest.raises(ValueError, match="weights"):
        Weights(**weights)


def test_the_shared_module_still_checks_every_condition():
    """Even if the catalogue offered more than it should."""
    works = [media("m1", genres=("科幻",), minutes=90), media("m2", genres=("科幻",), minutes=90),
             media("m3", genres=("科幻",), minutes=200), media("m4", genres=("科幻",)), media("m5", minutes=90),
             media("a1", genres=("科幻",)), media("m6", genres=("科幻",), minutes=90)]

    class Careless:
        def candidates(self, *_, named, **__):
            return Candidates(1, works, [m for m in works if m.item_key in named])
    ranking = PersonalizedEngine(Careless())(
        filters={"domain": "movie", "themes": ["科幻"], "max_minutes": 120}, limit=10,
        excluded=["movie:synthetic:m1", "movie:synthetic:m2"], signals=Signals(("movie:synthetic:m1",)))
    assert [item["title"] for item in ranking.items] == ["m6"] and ranking.variant == "+taste-2"


# Settings and wiring


@pytest.mark.parametrize("changes, message", [
    ({"personalization": "on"}, "^Unknown PRISM_PERSONALIZATION: 'on'. Use off or labels or labels_cold_start or semantic or structured or structured_mmr$"),
    ({"personalization": "labels", "catalog": "bundled"}, "^PRISM_PERSONALIZATION=labels requires PRISM_CATALOG=postgres"),
    ({"personalization": "semantic"}, "requires PRISM_EMBEDDING_MODEL, PRISM_EMBEDDING_VERSION and PRISM_EMBEDDING_DIM"),
    ({"personalization": "semantic", "embedding_model": "m", "embedding_version": "1"}, "requires PRISM_EMBEDDING_MODEL"),
])
def test_wrong_settings_are_named(changes, message):
    with pytest.raises(ValueError, match=message):
        create_app(Settings(**{"engine": "domains", "catalog": "postgres", "database_url": "postgresql://h/d", **changes}))


@pytest.mark.parametrize("value", ["", "0", "-1", "1.5", "１２", "16001", "99999999", "64 "])
def test_a_dimension_is_a_number_that_postgresql_can_store(value):
    with pytest.raises(ValueError, match="^PRISM_EMBEDDING_DIMENSION must be a whole number from 1 to 16000$"):
        Settings.from_env({"PRISM_EMBEDDING_DIMENSION": value})


def test_settings_come_from_the_environment():
    assert Settings.from_env({}).personalization == Settings().personalization == "off"
    found = Settings.from_env({"PRISM_PERSONALIZATION": "semantic", "PRISM_EMBEDDING_MODEL": "m",
                               "PRISM_EMBEDDING_VERSION": "1", "PRISM_EMBEDDING_DIMENSION": "64"})
    assert (found.personalization, found.embedding_model, found.embedding_version, found.embedding_dimension) == (
        "semantic", "m", "1", 64)


MOVIES = parse_filters({"domain": "movie", "themes": []})


def test_other_engines_never_learn_about_taste():
    def plain(*, filters, limit, excluded):
        return []
    assert EngineAdapter(plain).recommend(MOVIES, 1, [], Signals(("movie:synthetic:1",))).items == ()


def test_the_identity_names_what_really_ranked_the_list():
    def engine(*, filters, limit, excluded, signals):
        return Ranking([], 7, "+taste" if signals.liked else "")
    adapter = EngineAdapter(engine, ServingIdentity("domains", "prior-1", config_revision="c"), personal=True)
    assert adapter.recommend(MOVIES, 1, [], Signals(("k",))).identity == ServingIdentity("domains", "prior-1+taste", 7, "c")
    assert adapter.recommend(MOVIES, 1, []).identity == ServingIdentity("domains", "prior-1", 7, "c")


def test_without_the_setting_a_like_changes_nothing(caplog):
    """The bundled catalogue and the default settings, as before."""
    http = TestClient(create_app(Settings(engine="domains")))
    body = {"filters": {"domain": "movie", "themes": []}, "limit": 10}
    first = http.post("/api/v2/recommend", json={"request_id": "1", "state_version": 0, **body}).json()
    with caplog.at_level("INFO", "prism.metrics"):
        liked = http.post("/api/v2/feedback", json={
            "event_id": "e", "state_version": 1, "action": "like", "item_key": first["items"][-1]["item_key"],
            "snapshot_id": first["snapshot_id"]}).json()
    assert liked["items"] == first["items"]
    [line] = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
    assert not {"strategy", "fallback", "profile_ms", "semantic_ms"} & set(line)
    assert (line["model_version"], line["config_revision"]) == ("prism-prior-2.1.1", "skip_ttl_seconds=86400")


def test_fallbacks_are_counted_only_where_taste_could_matter(caplog):
    caplog.set_level("INFO", "prism.metrics")
    before = telemetry.totals()
    for fields in ({}, {"strategy": "labels", "fallback": None}, {"strategy": "prior", "fallback": "no_likes"},
                   {"strategy": "labels", "fallback": "no_vectors"}):
        with telemetry.request("/api/v2/recommend"):
            telemetry.note(domain="movie", returned=1, **fields)
    after = json.loads(caplog.records[-1].getMessage())["totals"]
    assert [after.get(k, 0) - before.get(k, 0) for k in ("recommendations", "as_configured", "fallbacks")] == [4, 1, 2]
    assert after["fallback_rate"] == round(after["fallbacks"] / (after["fallbacks"] + after["as_configured"]), 4)
