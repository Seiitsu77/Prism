"""The offline evaluator, with cases that were made up for these tests."""
import json

import pytest

from tests.agent import compare_context, evaluate_intents
from tests.agent.fake_ollama import FakeOllama, chat, proposal
from tests.agent.scripted import Scripted, reading
from tests.ml import dialog_eval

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


def read(path):
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def test_llm_first(run, ollama, tmp_path):
    """The model is asked about every message, and what it proposed is told apart from what came of it."""
    answers = {"换成电影，两小时以内": reading(channel=("电影", "movie"), length=("两小时以内", "at_most", 2, "hours")),
               "第二部看过了": reading("feedback", work=("第二部看过了", "watched", 1)), "撤销": reading("undo"),
               "来点烧脑的": reading(themes=("replace", {"烧脑": "心理博弈"})), "“收藏第二部”": reading("clarify", "not_a_request")}

    def answer(body):
        message = json.loads(body["messages"][-1]["content"])["message"]
        return chat(json.dumps(answers[message])) if message in answers else (500, {}, {})
    ollama.replies["/api/chat"] = answer
    details, proposals = tmp_path / "details.jsonl", tmp_path / "proposals.jsonl"
    lines, summary = run(CASES, "--mode", "llm_first", "--port", str(ollama.port), "--diagnostics", str(details), "--proposals", str(proposals))
    assert [(line["route"], line["reason"], line["intent"]["kind"]) for line in lines] == [
        ("model", "accepted", "search"), ("rejected", "work", "clarify"), ("model", "accepted", "undo"), ("model", "accepted", "search"),
        ("rejected", "asked", "clarify"), ("fallback", "refused", "clarify")]
    assert all(set(line) == {"id", "intent", "route", "reason", "elapsed_ms"} for line in lines + read(proposals))
    assert [(row["id"], row["asked"], row["proposed"], row["outcome"], row["kind"]) for row in read(details)] == [
        ("b", True, "search", "accepted", "search"), ("a", True, "feedback", "rejected", "clarify"), ("你好", True, "undo", "accepted", "undo"),
        ("d", True, "search", "accepted", "search"), ("e", True, "clarify", "asked_back", "clarify"), ("f", True, None, "fallback", "clarify")]
    assert read(proposals)[1]["intent"] == {"kind": "feedback", "action": "watched", "ordinal": 1}  # The wrong one, as proposed.
    assert summary["model"] == {"asked": 6, "proposals": 5, "accepted": 3, "asked_back": 1, "rejected": 1, "fallback": 1, "not_asked": 0,
                                "proposed_writes": 2, "proposed_writes_accepted": 1}
    assert [question["now"]["channel"] for question in ollama.questions] == ["anime", "anime", "movie", "movie", "anime", "anime"]
    assert not any(word in json.dumps(ollama.asked, ensure_ascii=False) for word in ("expected", "note", '"id"', "llm_first"))


def test_llm_first_without_context(run, ollama):
    ollama.replies["/api/chat"] = chat(json.dumps(reading()))
    _, summary = run(CASES, "--mode", "llm_first", "--without-context", "--port", str(ollama.port))
    assert ollama.questions == [{"message": case["message"]} for case in CASES]
    assert summary["mode"] == "llm_first-without-context"


def test_no_rule_answers_in_place_of_the_model(run, ollama):
    """Whatever is scored has come from the model, or it is a question."""
    ollama.replies["/api/chat"] = (500, {}, {})
    lines, summary = run(CASES, "--mode", "llm_first", "--port", str(ollama.port))
    assert {(line["route"], line["intent"]["kind"]) for line in lines} == {("fallback", "clarify")} and summary["model"]["fallback"] == len(CASES)


def test_the_export_fits_the_scorer(tmp_path, capsys):
    """Both groups over the frozen cases, with a table in place of the model. Only totals are looked at here."""
    files = {name: tmp_path / f"{name}.jsonl" for name in ("without", "with", "details", "proposals", "raw")}
    evaluate_intents.main(["--cases", str(dialog_eval.CASES), "--out", str(files["without"]), "--mode", "llm_first", "--drill", "--without-context"])
    evaluate_intents.main(["--cases", str(dialog_eval.CASES), "--out", str(files["with"]), "--mode", "llm_first", "--drill",
                           "--diagnostics", str(files["details"]), "--proposals", str(files["proposals"])])
    capsys.readouterr()
    report = dialog_eval.compare(dialog_eval.CASES, files["without"], files["with"])
    counts = {name: report["groups"][name]["n"] for name in ("all", "search", "feedback", "clarify")}
    assert counts == {"all": 100, "search": 60, "feedback": 20, "clarify": 20}
    assert (report["left"]["wrong_write_proposals"], report["right"]["wrong_write_proposals"]) == (0, 0)
    outcomes = [row["outcome"] for row in read(files["details"])]
    assert len(outcomes) == 100 and {"asked_back", "rejected", "fallback"} <= {*outcomes}
    assert dialog_eval.compare(dialog_eval.CASES, files["proposals"], files["with"])["groups"]["all"]["n"] == 100


def test_both_groups_at_once(tmp_path, capsys):
    out = tmp_path / "run"
    result = compare_context.main(["--drill", "--out", str(out)])
    assert json.loads((out / "summary.json").read_text("utf-8")) == result == json.loads(capsys.readouterr().out)
    for name in ("message_only", "with_context"):
        assert (result[name]["asked"], result[name]["errors"], result[name]["accepted"] + result[name]["asked_back"] + result[name]["rejected"] + result[name]["fallback"]) == (100, 0, 100)
        assert result["verified"]["wrong_write_proposals"][name] == 0 < result["proposed"]["wrong_write_proposals"][name]
        assert {len(read(out / f"{name}{ending}.jsonl")) for ending in ("", ".proposals", ".details")} == {100}
    assert not any(case in (out / "summary.json").read_text("utf-8") for case in (line["id"] for line in read(out / "with_context.jsonl")))
    with pytest.raises(SystemExit):
        compare_context.main(["--drill", "--out", str(out)])


def test_the_groups_differ_in_the_context_only(tmp_path, monkeypatch, capsys):
    asked = Scripted()
    monkeypatch.setattr(compare_context, "local_model", lambda *_, **__: asked)
    compare_context.main(["--out", str(tmp_path / "run")])
    assert len(asked.requests) == 202  # One sentence before each group, which is no case.
    first, second = asked.requests[:101], asked.requests[101:]
    for one, other in zip(first, second, strict=True):
        assert (one.system, one.examples, one.schema, one.most_tokens) == (other.system, other.examples, other.schema, other.most_tokens)
        plain, full = json.loads(one.question), json.loads(other.question)
        assert set(plain) == {"message"} and set(full) == {"message", "now"} and plain["message"] == full["message"]
        assert set(full["now"]) == {"channel", "themes", "limit", "avoid", "titles"}


@pytest.mark.parametrize("options", [["--without-model"], ["--drill"], ["--without-context"], ["--mode", "hybrid", "--diagnostics", "x"], ["--mode", "model"], ["--mode", "hybrid", "--timeout", "0"], ["--mode", "hybrid", "--timeout", "61"]])
def test_options_that_make_no_sense(run, options):
    with pytest.raises(SystemExit):
        run(CASES, *options)


def test_the_cases_are_not_overwritten(tmp_path):
    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps(CASES[0]), "utf-8")
    with pytest.raises(SystemExit):
        evaluate_intents.main(["--cases", str(cases), "--out", str(cases)])
    assert json.loads(cases.read_text("utf-8")) == CASES[0]
