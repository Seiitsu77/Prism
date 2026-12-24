"""The offline evaluator, with cases that were made up for these tests."""
import json

import pytest

from tests.agent import evaluate_intents
from tests.agent.fake_ollama import FakeOllama, proposal

ANIME = {"filters": {"domain": "anime", "themes": ["科幻"], "max_episodes": 12}, "titles": ["纸上迷宫", "风的刻度"], "avoided": []}
MOVIE = {"filters": {"domain": "movie", "themes": []}, "titles": [], "avoided": ["恐怖"]}
CASES = [
    {"id": "b", "message": "换成电影，两小时以内", "context": ANIME, "expected": {"kind": "undo"}, "note": "x"},
    {"id": "a", "message": "第二部看过了", "context": ANIME},
    {"id": "你好", "message": "撤销", "context": MOVIE},
    {"id": "d", "message": "来点烧脑的", "context": MOVIE},
    {"id": "e", "message": "“收藏第二部”", "context": ANIME},
    {"id": "f", "message": "《纸上迷宫》看过了", "context": ANIME},
]


@pytest.fixture
def run(tmp_path, capsys):
    def go(cases, *options):
        source, out = tmp_path / "cases.jsonl", tmp_path / "predictions.jsonl"
        lines = [case if isinstance(case, str) else json.dumps(case, ensure_ascii=False) for case in cases]
        source.write_text("\n".join(lines) + "\n", "utf-8")
        evaluate_intents.main(["--cases", str(source), "--out", str(out), *options])
        return [json.loads(line) for line in out.read_text("utf-8").splitlines()], json.loads(capsys.readouterr().out)
    go.out = tmp_path / "predictions.jsonl"
    return go


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.close()


def test_the_rules(run):
    lines, summary = run(CASES)
    assert [line["id"] for line in lines] == ["b", "a", "你好", "d", "e", "f"]
    assert [line["intent"] for line in lines[:3]] == [
        {"kind": "search", "domain": "movie", "max_minutes": 120}, {"kind": "feedback", "action": "watched", "ordinal": 2}, {"kind": "undo"}]
    assert lines[5]["intent"] == {"kind": "feedback", "action": "watched", "title": "纸上迷宫"}
    assert all(set(line) == {"id", "intent", "route", "elapsed_ms"} and line["route"] == "rules" for line in lines)
    assert (summary["mode"], summary["cases"], summary["errors"], summary["unanswered"]) == ("rules", 6, 0, 0)
    assert summary["all"]["p50_ms"] <= summary["all"]["max_ms"]


def test_the_whole_context_counts(run):
    """A title without 《》 is only known from the list, and a genre can only be allowed again if it was ruled out."""
    lines, _ = run([{"id": "a", "message": "纸上迷宫看过了", "context": ANIME}, {"id": "b", "message": "可以看恐怖片了", "context": MOVIE},
                    {"id": "c", "message": "再来点悬疑", "context": {**MOVIE, "titles": None, "avoided": None}}])
    assert lines[0]["intent"] == {"kind": "feedback", "action": "watched", "title": "纸上迷宫"}
    assert lines[1]["intent"] == {"kind": "search", "avoid": []}
    assert lines[2]["intent"]["kind"] == "search"


def test_hybrid(run, ollama):
    ollama.loaded = None
    ollama.says(proposal([("心理博弈", "烧脑")]))
    lines, summary = run(CASES, "--mode", "hybrid", "--port", str(ollama.port))
    assert [(line["route"], line["intent"]["kind"]) for line in lines] == [
        ("rules", "search"), ("rules", "feedback"), ("rules", "undo"), ("model", "search"), ("guard", "clarify"), ("rules", "feedback")]
    assert lines[3]["intent"] == {"kind": "search", "themes": ["心理博弈"]}
    assert ollama.questions == [{"message": "来点烧脑的"}]
    assert "expected" not in json.dumps(ollama.asked) and "纸上迷宫" not in json.dumps(ollama.asked, ensure_ascii=False)
    assert summary["routes"]["model/accepted"] == 1 and summary["with_model"]["max_ms"] > 0


def test_hybrid_without_the_model(run):
    lines, summary = run(CASES, "--mode", "hybrid", "--without-model")
    assert (lines[3]["route"], lines[3]["reason"], lines[3]["intent"]["kind"]) == ("fallback", "off", "clarify")
    assert (summary["mode"], summary["unanswered"]) == ("hybrid-without-model", 1)


def test_there_are_no_predictions_in_place_of_a_missing_model(run, ollama):
    ollama.replies["/api/tags"] = {"models": []}
    with pytest.raises(SystemExit, match="^The local model cannot be used: missing. Nothing was written.$"):
        run(CASES, "--mode", "hybrid", "--port", str(ollama.port))
    assert not run.out.exists()


@pytest.mark.parametrize("case", [
    {"message": "换成电影"}, {"message": "换成电影", "context": None}, {"message": "换成电影", "context": {}}, {"context": ANIME}, {"message": "", "context": ANIME},
    {"message": 5, "context": ANIME}, {"message": "长" * 1001, "context": ANIME}, {"message": "机密", "context": {"filters": {"domain": "game"}}},
    {"message": "机密", "context": {"filters": {"domain": "anime", "themes": [], "max_minutes": 9}}}, {"message": "机密", "context": {**ANIME, "titles": "机密"}},
])
def test_a_case_that_cannot_be_read_keeps_its_place(run, case):
    lines, summary = run([CASES[0], {"id": "bad"} | case, CASES[1]])
    assert lines[1] == {"id": "bad", "error": "ValidationError"}
    assert [line["id"] for line in lines] == ["b", "bad", "a"] and summary["errors"] == 1


def test_a_parser_that_fails(run, monkeypatch):
    def broken(self, message, context):
        raise RuntimeError(message)
    monkeypatch.setattr(evaluate_intents.RuleIntentParser, "parse", broken)
    lines, summary = run(CASES[:2])
    assert lines == [{"id": "b", "error": "RuntimeError"}, {"id": "a", "error": "RuntimeError"}]
    assert "all" not in summary


@pytest.mark.parametrize(("line", "problem"), [
    ("{", "Line 2 is not JSON."), ("[]", "Line 2 has no id."), ('{"message": "x"}', "Line 2 has no id."), ('{"id": ""}', "Line 2 has no id."), ('{"id": "b"}', "Line 2 repeats an id.")])
def test_a_file_that_cannot_be_matched(run, line, problem):
    with pytest.raises(SystemExit, match=f"^{problem}$"):
        run([CASES[0], line])
    assert not run.out.exists()


def test_empty_lines_and_a_byte_order_mark(run):
    lines, _ = run(["\ufeff" + json.dumps(CASES[0]), "", json.dumps(CASES[1])])
    assert [line["id"] for line in lines] == ["b", "a"]


@pytest.mark.parametrize("options", [["--without-model"], ["--mode", "model"], ["--mode", "hybrid", "--timeout", "0"], ["--mode", "hybrid", "--timeout", "61"]])
def test_options_that_make_no_sense(run, options):
    with pytest.raises(SystemExit):
        run(CASES, *options)


def test_the_cases_are_not_overwritten(tmp_path):
    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps(CASES[0]), "utf-8")
    with pytest.raises(SystemExit):
        evaluate_intents.main(["--cases", str(cases), "--out", str(cases)])
    assert json.loads(cases.read_text("utf-8")) == CASES[0]
