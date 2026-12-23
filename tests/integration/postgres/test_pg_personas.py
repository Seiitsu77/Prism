"""Whether the application itself follows somebody's likes, and only theirs. See app/persona_evaluation.py."""
import pytest

ROUNDS = 2


@pytest.fixture(scope="module")
def evaluated(server):
    from app.db import make_engine
    from app.db.testing import temporary_database
    from app.persona_evaluation import evaluate, prepare, report
    with temporary_database(server) as url:
        engine = make_engine(url)
        works = prepare(engine)
        engine.dispose()
        found = evaluate(url.render_as_string(hide_password=False), works, likes_each=3, rounds=ROUNDS)
    return found, report(found, works), works


@pytest.mark.parametrize("mode", ["labels", "semantic", "semantic without vectors"])
def test_a_list_fits_its_own_likes_and_not_those_of_somebody_else(evaluated, mode):
    people = evaluated[1][mode]["people"]
    for name in ("science fiction", "romance", "mystery", "mixed"):
        person = people[name]
        assert person["own"] >= 0.8 > 0.3 > person["off"] and person["reassigned"] <= person["off"], name
        assert person["rounds_in_which_own_fits_best"] == ROUNDS
    # Neither of two interests is pushed out by the other one.
    assert all(share >= 0.2 for share in people["mixed"]["each_interest"].values())


def test_somebody_without_likes_sees_what_everybody_sees_without_personalisation(evaluated):
    found, summary, _ = evaluated
    for mode in ("labels", "semantic", "semantic without vectors"):
        assert summary[mode]["people"]["no history"] == {"same_as_off": True}
        # Although others with likes of their own came before them, to the same server.
        assert found[mode].own["no history", 1] == found["off"].own["no history", 0]


def test_different_people_see_different_lists(evaluated):
    for mode in ("labels", "semantic"):
        common = evaluated[1][mode]["in_common_between_two_people"]
        assert common["off"] > 8 and common["own"] < 2


def test_a_reassigned_list_is_exactly_what_the_other_person_would_see(evaluated):
    """Nothing about a person but their likes decides, so whose they are makes no difference."""
    found, _, _ = evaluated
    for mode in ("labels", "semantic"):
        lists = found[mode]
        assert lists.reassigned["science fiction", 0] == lists.own["romance", 0]
        assert lists.reassigned["mystery", 1] == lists.own["mixed", 1]


def test_without_vectors_the_labels_decide_everything(evaluated):
    found, summary, _ = evaluated
    assert summary["semantic without vectors"]["same_as_labels"] is True
    assert found["semantic"].own != found["labels"].own  # So the vectors do make a difference.


def test_what_somebody_already_likes_is_no_success(evaluated):
    """Without personalisation liked works stay in the list. Counting them would flatter it."""
    found = evaluated[0]
    usual = set(found["off"].own["no history", 0])
    assert any(usual & set(known) for known in found["off"].likes.values())  # Or this would prove nothing.
    for lists in found.values():
        for person, known in lists.likes.items():
            for shown in (lists.off, lists.own, lists.reassigned):
                assert set(known).isdisjoint(shown.get(person, ()))


def test_the_measure_itself_can_fail(evaluated):
    """A report about people who all got the usual list must not look like a success."""
    from app.persona_evaluation import Found, report
    found, _, works = evaluated
    off = found["off"].own
    usual = Found(off=off, own=off | {("no history", 0): off["mystery", 0][::-1]}, reassigned=off)
    people = report(dict.fromkeys(("labels", "semantic", "semantic without vectors"), usual), works)["labels"]["people"]
    assert people["no history"] == {"same_as_off": False}
    person = people["mystery"]
    assert person["own"] == person["off"] == person["reassigned"] < 0.3
    assert person["rounds_in_which_own_fits_best"] == 0
