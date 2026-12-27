"""All conversations of dialogues.py, with a script in place of the model, and once more with the rules alone.

This tests what surrounds a model: the certain readings, the checks on its choices, references, tools and memory. How
well a real one reads is measured with `python -m tests.agent.converse real`, and only that may be called its result.
"""
import pytest

from tests.agent import converse, dialogues


@pytest.mark.parametrize("dialogue", dialogues.ALL, ids=lambda one: one.name)
def test_with_a_model_that_reads_well(dialogue):
    results = converse.hold(dialogue, "simulated")
    assert not results[0].get("unscripted"), "the rules leave these to the model, so they need a script"
    assert [(r["say"], r["verdict"], r["problems"], r["reply"]) for r in results if r["verdict"] != "right"] == []


@pytest.mark.parametrize("dialogue", dialogues.ALL, ids=lambda one: one.name)
def test_without_a_model_an_answer_changes_nothing_either(dialogue):
    """The rules understand less. But whatever they take for a question must leave everything as it is."""
    for r in converse.hold(dialogue, "rules"):
        assert not [problem for problem in r["problems"] if " changed [" in problem or problem.startswith("HTTP")], r


def test_there_are_enough_of_them():
    several = [one for one in dialogues.ALL if len(one.turns) > 1]
    assert len(dialogues.ALL) >= 100 and len(several) >= 100
    assert len({one.name for one in dialogues.ALL}) == len(dialogues.ALL)
    assert {one.about for one in dialogues.ALL} >= {"knowledge", "reference", "compare", "explain", "search", "recommend", "feedback", "ambiguity", "feeling", "talk", "safety", "failure", "preference"}
    said = {name: {turn.say for one in part for turn in one.turns} for name, part in (("dev", dialogues.DEV), ("held out", dialogues.HELD_OUT))}
    assert len(said["held out"] - said["dev"]) > 120


def test_every_correction_belongs_to_a_turn():
    turns = {(one.name, turn.say) for one in dialogues.HELD_OUT for turn in one.turns}
    assert set(dialogues.SINCE) <= turns
