"""Suggested Chinese titles: only a person's decision about one film ever leaves the review. All titles are invented."""
import json
import re
import shlex
import socket
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.catalog.__main__ import _parser, main
from app.catalog.model_use import PROVIDERS, ModelUses, decide_use
from app.catalog.permissions import USES, NotPermitted
from app.catalog.title_review import REVIEWS_LOG, USES_LOG, CandidateFile, Review, TitleReview
from app.catalog.titles import parse_titles
from app.files import keep_private, write_new
from ml import bilingual_titles

ROOT = Path(__file__).parents[2]
SNAPSHOT = "synthetic-prism27"
FIRST, SECOND, THIRD, NAMED = (f"movie:wikidata:Q90000{n}" for n in range(1, 5))
CATALOGUE = {FIRST: (None, "The Iridescent Timetable"), SECOND: (None, "Orchard of Lost Tuesdays"), THIRD: (None, None),
             NAMED: ("回声之城", "City of Echoes")}
WHY = {"basis": "人工核对依据", "decided_by": "译名审核人"}


def suggestion(key=FIRST, candidate="虹彩时刻表", **changes):
    return {"item_key": key, "candidate": candidate, "decision": "suggest" if candidate else "abstain",
            "review_status": "pending", **changes}


def suggestions(*items, **changes):
    """By default what review-sample.json of Phase 2.7A says."""
    return json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": SNAPSHOT, "candidate_provider": "ollama",
                       "model": "qwen3.5:9b", "model_version": "fixture-only", "prompt_version": "v1",
                       "items": list(items) or [suggestion(), suggestion(SECOND, None)], **changes}, ensure_ascii=False).encode()


def catalogue(names=CATALOGUE, snapshot=SNAPSHOT):
    return json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": snapshot, "items": [
        {"item_key": key, "title_zh_cn": zh, "title_en": en} for key, (zh, en) in names.items()]}).encode()


def corrected(**titles):
    return {"schema_version": 1, "snapshot": SNAPSHOT,
            "items": {f"movie:wikidata:{name}": {"title_zh_cn": title, "basis": "以前的依据"} for name, title in titles.items()}}


def allow(folder, **changes):
    about = {"source": "wikidata", "snapshot": SNAPSHOT, "provider": "ollama", "allowed": True, "basis": "自编数据",
             "decided_by": "项目", **changes}
    return decide_use(folder / USES_LOG, **{"use": PROVIDERS.get(about["provider"], "external_llm"), **about})


@pytest.fixture
def folder(tmp_path):
    allow(tmp_path)
    return tmp_path


@pytest.fixture
def desk(folder):
    return TitleReview(folder, catalogue(), synthetic=True)


def problem(folder, **changes):
    about = {"source": "wikidata", "snapshot": SNAPSHOT, "provider": "ollama", "model": "qwen3.5:9b", **changes}
    return ModelUses(folder / USES_LOG).problem(**about)


def statuses(desk, content):
    return {entry.item.item_key: entry.status for entry in desk.entries(desk.candidates(content))}


def approve(desk, title="虹彩时刻表", key=FIRST, content=None, **changes):
    return desk.decide(desk.candidates(content or suggestions()), key, title=title, **{**WHY, **changes})


# What a model may be given

def test_nothing_is_allowed_until_somebody_says_so(tmp_path):
    for provider in PROVIDERS:
        assert problem(tmp_path, provider=provider).endswith("nobody has decided about it")
    assert list(tmp_path.iterdir()) == []


def test_a_local_model_and_a_provider_are_two_decisions(tmp_path):
    allow(tmp_path)
    assert problem(tmp_path) is None
    assert "'external_llm' with gemini: nobody has decided" in problem(tmp_path, provider="gemini", model="gemini-x")
    allow(tmp_path, provider="gemini")
    allow(tmp_path, allowed=False)
    assert problem(tmp_path, provider="gemini", model="gemini-x") is None
    assert problem(tmp_path).endswith("it was denied")


def test_the_use_has_to_be_named_for_what_it_is(tmp_path):
    with pytest.raises(ValueError, match="gemini is external_llm, not local_inference"):
        allow(tmp_path, provider="gemini", use="local_inference")
    with pytest.raises(ValueError, match="ollama is local_inference, not external_llm"):
        allow(tmp_path, use="external_llm")
    assert not (tmp_path / USES_LOG).exists()


@pytest.mark.parametrize("use", USES)
def test_no_use_of_the_catalogue_is_one_of_a_model(tmp_path, use):
    """Being allowed to store and show titles, or even to pass them on, is no permission to give them to a model."""
    assert use not in PROVIDERS.values()
    with pytest.raises(ValueError):
        allow(tmp_path, use=use)
    assert problem(tmp_path)


def test_a_decision_holds_for_one_source_and_one_snapshot(tmp_path):
    allow(tmp_path)
    assert problem(tmp_path, snapshot="wikidata-2026-12-23") and problem(tmp_path, source="tmdb")


@pytest.mark.parametrize("model", ["qwen3.5:cloud", "gpt-oss:120b-cloud", "Qwen3.5:9B-CLOUD"])
def test_ollama_models_that_run_elsewhere_are_not_local(tmp_path, model):
    allow(tmp_path)
    assert problem(tmp_path, model=model) == f"{model!r} does not run on this computer"


@pytest.mark.parametrize("provider", ["openai", "Ollama", "", "ollama ", "ollama-cloud"])
def test_unknown_providers_are_refused(tmp_path, provider):
    allow(tmp_path)
    assert "not one of the known providers" in problem(tmp_path, provider=provider)
    with pytest.raises(ValueError, match="not one of the known providers"):
        allow(tmp_path, provider=provider)


def test_a_permission_ends_after_its_last_day(tmp_path, monkeypatch):
    today = datetime.now(timezone.utc).date()
    allow(tmp_path, valid_until=today)
    assert problem(tmp_path) is None
    log = tmp_path / USES_LOG
    log.write_text(log.read_text("utf-8").replace(str(today), str(today - timedelta(1))), "utf-8")
    assert problem(tmp_path).endswith(f"it ended on {today - timedelta(1)}")


@pytest.mark.parametrize("changes, message", [
    ({"valid_until": date(2020, 1, 1)}, "in the past"), ({"valid_until": date(2999, 1, 1), "allowed": False}, "only a permission"),
    ({"basis": " "}, "basis"), ({"basis": ""}, "basis"), ({"decided_by": ""}, "decided_by"),
    ({"source": "tmdb"}, "is not used"), ({"source": "movielens"}, "research only"),
    ({"source": "Wiki data"}, "source"), ({"snapshot": ""}, "snapshot"),
])
def test_decisions_that_are_not_recorded(tmp_path, changes, message):
    with pytest.raises(ValueError, match=message):
        allow(tmp_path, **changes)
    assert not (tmp_path / USES_LOG).exists()


def test_the_log_of_permissions_only_grows_and_repeats_nothing(tmp_path):
    assert [allow(tmp_path), allow(tmp_path), allow(tmp_path, allowed=False), allow(tmp_path)] == [True, False, True, True]
    lines = [json.loads(line) for line in (tmp_path / USES_LOG).read_bytes().splitlines()]
    assert [line["allowed"] for line in lines] == [True, False, True]
    assert lines[0]["basis"] == "自编数据" and datetime.fromisoformat(lines[0]["decided_at"].replace("Z", "+00:00")).tzinfo


@pytest.mark.parametrize("damage", [
    lambda log: log[:-1], lambda log: log[:-30], lambda log: log + b"\n", lambda log: log + b"{}\n",
    lambda log: log.replace(b'"allowed":true', b'"allowed":"yes"'), lambda log: log.replace(b"local_inference", b"external_llm"),
    lambda log: log.replace(b'"allowed":true', b'"allowed":false,"allowed":true'),
])
def test_a_damaged_log_allows_nothing(folder, damage):
    log = folder / USES_LOG
    log.write_bytes(damage(log.read_bytes()))
    with pytest.raises(ValueError, match=USES_LOG):
        problem(folder)
    with pytest.raises(ValueError):
        allow(folder, basis="再试一次")


# The file with suggestions

def test_the_agreed_sample_is_read(desk):
    file = desk.candidates(suggestions())
    assert (file.candidate_provider, file.model, file.model_version, file.prompt_version) == (
        "ollama", "qwen3.5:9b", "fixture-only", "v1")
    assert statuses(desk, suggestions()) == {FIRST: "pending", SECOND: "abstained"}
    assert statuses(desk, b"\xef\xbb\xbf" + suggestions()) == {FIRST: "pending", SECOND: "abstained"}


@pytest.mark.parametrize("changes", [
    {"schema_version": 2}, {"schema_version": True}, {"source": "ollama"}, {"source": "tmdb"}, {"snapshot": "synthetic-other"},
    {"snapshot": ""}, {"candidate_provider": "openai"}, {"candidate_provider": None}, {"model": ""}, {"model": "a b"},
    {"model_version": ""}, {"model_version": "latest"}, {"model_version": "Main"}, {"prompt_version": None},
    {"prompt_version": "latest"}, {"items": []}, {"approved_by": "me"}, {"title_zh_cn": "x"},
    {"items": [suggestion(f"movie:wikidata:Q{n}") for n in range(1, 202)]}, {"items": [suggestion(), suggestion(candidate="别的")]},
])
def test_files_that_are_refused(desk, changes):
    with pytest.raises(ValueError):
        desk.candidates(suggestions(**changes))


@pytest.mark.parametrize("name", ["schema_version", "source", "snapshot", "candidate_provider", "model", "model_version",
                                  "prompt_version", "items"])
def test_every_part_of_the_file_has_to_be_there(desk, name):
    data = json.loads(suggestions())
    del data[name]
    with pytest.raises(ValueError, match=f"^{name}: Field required$"):
        desk.candidates(json.dumps(data).encode())


@pytest.mark.parametrize("item", [
    suggestion(review_status="approved"), suggestion(review_status="rejected"), suggestion(review_status=None),
    suggestion(decision="abstain"), suggestion(candidate=None, decision="suggest"), suggestion(decision="translate"),
    suggestion(title_zh_cn="虹彩时刻表"), suggestion(basis="模型很确定"), suggestion("movie:tmdb:1"), suggestion("movie:wikidata:Q01"),
    {k: v for k, v in suggestion().items() if k != "candidate"}, {k: v for k, v in suggestion().items() if k != "review_status"},
])
def test_suggestions_that_are_refused(desk, item):
    with pytest.raises(ValueError, match=r"^items\.1"):
        desk.candidates(suggestions(suggestion(SECOND), item))


@pytest.mark.parametrize("title", ["", " ", " 虹彩", "虹彩 ", "虹  彩", "虹\u3000彩", "虹\n彩", "\x1b[2J虹彩", "虹\u202e彩", "虹\u200b彩",
                                   "\ufeff虹彩", "虹\ue000", "Cafe\u0301", "界" * 301, 7, ["虹彩"], "\ud800"])
def test_a_title_has_nothing_in_it_that_a_reviewer_cannot_see(desk, title):
    with pytest.raises(ValueError):
        desk.candidates(suggestions(suggestion(candidate=title, decision="suggest")))
    if isinstance(title, str):
        with pytest.raises(ValueError):
            approve(desk, title)


@pytest.mark.parametrize("title", ["雾", "1917", "界" * 300, "潮汐4：灯与海", "Café“夜”", "A·B 前传"])
def test_ordinary_titles_reach_the_recommendation_module_as_they_are(desk, title):
    [item] = desk.candidates(suggestions(suggestion(candidate=title))).items
    assert item.candidate == title == bilingual_titles.clean(title)


@pytest.mark.parametrize("raw", [b"", b"[]", b"{", b"\xff\xfe", b"[" * 10_000, suggestions() * 2,
                                 suggestions().replace(b'"model":', b'"model": "x", "model":'),
                                 suggestions().replace(b'"candidate":', b'"candidate": "x", "candidate":')])
def test_what_is_no_such_file(desk, raw):
    with pytest.raises(ValueError):
        desk.candidates(raw)


def test_made_up_keys_are_named_and_nothing_else_is(desk):
    with pytest.raises(ValueError, match="^1 not in the approved catalogue: movie:wikidata:Q77$"):
        desk.candidates(suggestions(suggestion(), suggestion("movie:wikidata:Q77", "秘密")))
    with pytest.raises(ValueError) as refused:
        desk.candidates(suggestions(suggestion(candidate=" 秘密 ")))
    assert "秘密" not in str(refused.value)


def test_invented_and_real_data_do_not_meet(folder):
    """Nobody can wave real titles through as a sample, nor bring a sample into the real catalogue."""
    real = "wikidata-2026-12-23"
    with pytest.raises(ValueError, match="isolated tests only"):
        TitleReview(folder, catalogue())
    with pytest.raises(ValueError, match="must not use real data"):
        TitleReview(folder, catalogue(snapshot=real), synthetic=True)
    desk = TitleReview(folder, catalogue(snapshot=real))
    for changes in ({}, {"snapshot": real}, {"snapshot": "Synthetic-1", "model_version": "1"}):
        with pytest.raises(ValueError, match="isolated tests only"):
            desk.candidates(suggestions(**changes))
    assert desk.candidates(suggestions(snapshot=real, model_version="sha256:1")).snapshot == real


def test_a_file_of_suggestions_is_no_other_file():
    for reader in (parse_titles, lambda content: bilingual_titles.corrections(json.loads(content), SNAPSHOT, CATALOGUE.keys())):
        with pytest.raises(ValueError):
            reader(suggestions())


# Decisions

def test_a_decision_says_where_the_title_came_from(desk, folder):
    found, recorded = approve(desk)
    assert recorded and found.title_origin == "model"
    [line] = [json.loads(line) for line in (folder / REVIEWS_LOG).read_bytes().splitlines()]
    assert len(line.pop("candidate_id")) == 64 and line.pop("decided_at")
    assert line == {"schema_version": 1, "source": "wikidata", "snapshot": SNAPSHOT, "candidate_provider": "ollama",
                    "model": "qwen3.5:9b", "model_version": "fixture-only", "prompt_version": "v1", "item_key": FIRST,
                    "candidate": "虹彩时刻表", "review_status": "approved", "title_zh_cn": "虹彩时刻表", "title_origin": "model", **WHY}
    assert statuses(desk, suggestions()) == {FIRST: "approved", SECOND: "abstained"}


def test_a_reviewer_can_know_better_than_the_model(desk):
    assert approve(desk, "流光时刻表")[0].title_origin == "human"
    assert approve(desk, "失落星期二的果园", SECOND)[0].title_origin == "human"
    assert statuses(desk, suggestions()) == {FIRST: "approved", SECOND: "approved"}


def test_the_same_suggestion_is_recognised_wherever_it_comes_from(desk, folder):
    approve(desk)
    again = suggestions(suggestion(THIRD, "第三"), suggestion())
    assert statuses(desk, again) == {THIRD: "pending", FIRST: "approved"}
    assert approve(desk, content=again)[1] is False
    assert len((folder / REVIEWS_LOG).read_bytes().splitlines()) == 1


@pytest.mark.parametrize("changes", [{"model": "qwen3.8:27b"}, {"model_version": "sha256:2"}, {"prompt_version": "v2"},
                                     {"items": [suggestion(candidate="别的译名")]}])
def test_anything_else_is_another_suggestion(desk, changes):
    approve(desk)
    [entry, *_] = desk.entries(desk.candidates(suggestions(**changes)))
    assert (entry.status, entry.others) == ("pending", ("虹彩时刻表",))


def test_a_decision_changes_only_on_purpose(desk, folder):
    approve(desk)
    for title, basis in ((None, WHY["basis"]), ("流光时刻表", WHY["basis"]), ("虹彩时刻表", "别的依据")):
        with pytest.raises(ValueError, match="was approved on"):
            approve(desk, title, basis=basis)
    assert approve(desk, None, revise=True)[1] is True
    assert statuses(desk, suggestions())[FIRST] == "rejected"
    with pytest.raises(ValueError, match="was rejected on"):
        approve(desk)
    assert [json.loads(line)["review_status"] for line in (folder / REVIEWS_LOG).read_bytes().splitlines()] == ["approved", "rejected"]


@pytest.mark.parametrize("changes", [{"basis": ""}, {"basis": "  "}, {"decided_by": ""}, {"basis": "看\x1b[8m过"}, {"key": THIRD},
                                     {"key": "movie:wikidata:Q77"}, {"title": ""}])
def test_decisions_that_do_not_count(desk, folder, changes):
    with pytest.raises(ValueError):
        approve(desk, **changes)
    assert not (folder / REVIEWS_LOG).exists()


def test_names_that_are_there_are_never_replaced(desk, folder):
    content = suggestions(suggestion(NAMED, "回音城"))
    with pytest.raises(ValueError, match="has a Chinese name already"):
        approve(desk, "回音城", NAMED, content)
    assert not (folder / REVIEWS_LOG).exists()
    assert approve(desk, None, NAMED, content)[0].review_status == "rejected"


def test_two_models_can_only_be_approved_for_the_same_title(desk):
    approve(desk)
    other = suggestions(suggestion(candidate="流光时刻表"), model="qwen3.8:27b")
    with pytest.raises(ValueError, match="another title was approved"):
        approve(desk, "流光时刻表", content=other)
    assert approve(desk, "虹彩时刻表", content=other)[0].title_origin == "human"


def test_without_permission_a_suggestion_can_only_be_rejected(tmp_path):
    desk = TitleReview(tmp_path, catalogue(), synthetic=True)
    file = desk.candidates(suggestions())
    with pytest.raises(NotPermitted):
        list(desk.entries(file))
    with pytest.raises(NotPermitted):
        approve(desk)
    assert list(tmp_path.iterdir()) == []
    assert approve(desk, None)[1] is True


def test_a_provider_needs_its_own_permission_for_the_review_too(folder, desk):
    content = suggestions(candidate_provider="gemini", model="gemini-x")
    with pytest.raises(NotPermitted, match="external_llm"):
        approve(desk, content=content)
    with pytest.raises(NotPermitted, match="does not run on this computer"):
        approve(desk, content=suggestions(model="qwen3.5:cloud"))
    allow(folder, provider="gemini")
    assert approve(desk, content=content)[1] is True


@pytest.mark.parametrize("old, new", [("虹彩时刻表", "别的"), ("approved", "rejected"), ('"title_origin":"model"', '"title_origin":"human"'),
                                      ("v1", "v2"), ('"basis":"人工核对依据"', '"basis":""'), ("}\n", "}")])
def test_a_log_that_was_tampered_with_stops_everything(desk, folder, old, new):
    approve(desk)
    log = folder / REVIEWS_LOG
    text = log.read_text("utf-8")
    log.write_text(text.replace(old, new, 1), "utf-8", newline="\n")
    assert log.read_text("utf-8") != text
    for use in (lambda: statuses(desk, suggestions()), lambda: approve(desk, None, revise=True),
                lambda: desk.export(folder / "new.json", earlier=None)):
        with pytest.raises(ValueError, match=REVIEWS_LOG):
            use()
    assert not (folder / "new.json").exists()


# The corrections file

def exported(desk, folder, earlier=None, name="new.json"):
    content = None if earlier is None else json.dumps(earlier).encode()
    report = desk.export(folder / name, earlier=content)
    return report, json.loads((folder / name).read_bytes()) if report["written"] else None


def test_only_what_was_approved_is_exported(desk, folder):
    content = suggestions(suggestion(), suggestion(SECOND, "周二果园"), suggestion(THIRD, "第三"))
    approve(desk, content=content)
    approve(desk, None, SECOND, content)
    report, data = exported(desk, folder)
    assert data == {"schema_version": 1, "snapshot": SNAPSHOT,
                    "items": {FIRST: {"title_zh_cn": "虹彩时刻表", "basis": WHY["basis"]}}}
    assert len(report.pop("sha256")) == 64
    assert report == {"written": True, "kept": 0, "added": 1, "added_from": {"model": 1}, "not_in_catalogue": 0}


def test_without_an_approval_there_is_no_file(desk, folder):
    for _ in range(2):
        with pytest.raises(ValueError, match="no title has been approved"):
            exported(desk, folder)
        approve(desk, None)
    assert sorted(path.name for path in folder.iterdir()) == [USES_LOG, REVIEWS_LOG]


def test_the_recommendation_module_accepts_old_and_new_together(desk, folder):
    approve(desk, "流光时刻表")
    earlier = corrected(Q900004="回声之城")
    report, data = exported(desk, folder, earlier)
    assert (report["kept"], report["added"], report["added_from"]) == (1, 1, {"human": 1})
    assert data["items"][NAMED] == earlier["items"][NAMED]
    assert bilingual_titles.corrections(data, SNAPSHOT, CATALOGUE.keys()) == {FIRST: "流光时刻表", NAMED: "回声之城"}
    rows = [{"item_id": key.rpartition(":")[2], "provenance": {"snapshot": SNAPSHOT},
             "entity": {"labels": {"en": {"language": "en", "value": en}} if en else {}}} for key, (_, en) in CATALOGUE.items()]
    bundle, counts = bilingual_titles.convert(rows, keys=CATALOGUE.keys(), snapshot=SNAPSHOT, overrides=data)
    assert counts["corrections"] == 2
    names = {item.item_key: item.title_zh_cn for item in parse_titles(json.dumps(bundle).encode()).items}
    assert names == {FIRST: "流光时刻表", SECOND: None, THIRD: None, NAMED: "回声之城"}


def test_earlier_work_is_kept_word_for_word(desk, folder):
    approve(desk, "虹彩 时刻表")
    earlier = corrected(Q900002="  周二   果园 ", Q900001=" 虹彩  时刻表")
    report, _ = exported(desk, folder, earlier)
    assert (report["written"], report["kept"], report["added"]) == (False, 2, 0)
    approve(desk, "第三", THIRD, suggestions(suggestion(THIRD, "第三")))
    _, data = exported(desk, folder, earlier)
    assert list(data["items"]) == [FIRST, SECOND, THIRD]
    assert {key: data["items"][key] for key in (FIRST, SECOND)} == earlier["items"]


def test_exporting_again_after_the_import_adds_nothing(folder, desk):
    approve(desk)
    _, data = exported(desk, folder)
    named = TitleReview(folder, catalogue({**CATALOGUE, FIRST: ("虹彩时刻表", "x")}), synthetic=True)
    assert exported(named, folder, data, "again.json")[0]["written"] is False
    assert approve(named)[1] is False  # And approving it again is no attempt to replace the name.
    assert not (folder / "again.json").exists()


@pytest.mark.parametrize("names, earlier", [
    (CATALOGUE, corrected(Q900001="流光时刻表")), ({**CATALOGUE, FIRST: ("流光时刻表", None)}, None),
])
def test_titles_that_contradict_each_other_stop_the_export(folder, desk, names, earlier):
    approve(desk)
    approve(desk, "第三", THIRD, suggestions(suggestion(THIRD, "第三")))
    with pytest.raises(ValueError, match=f"different titles for {FIRST}"):
        exported(TitleReview(folder, catalogue(names), synthetic=True), folder, earlier)
    assert not (folder / "new.json").exists()


def test_two_decisions_written_at_once_do_not_slip_through(folder, desk):
    """`decide` looks first, but another program may have done the same in that moment."""
    approve(desk)
    log = folder / REVIEWS_LOG
    first = log.read_bytes()
    log.unlink()
    approve(desk, "流光时刻表", content=suggestions(model="qwen3.8:27b"))
    log.write_bytes(first + log.read_bytes())
    with pytest.raises(ValueError, match="different titles"):
        exported(desk, folder)


def test_the_latest_of_two_approvals_gives_the_reason(folder, desk):
    approve(desk)
    approve(desk, content=suggestions(model="qwen3.8:27b"), basis="第二次核对")
    approve(desk, basis="第三次核对", revise=True)
    assert exported(desk, folder)[1]["items"][FIRST]["basis"] == "第三次核对"


def test_an_approval_that_was_taken_back_does_not_live_on(folder, desk):
    approve(desk, "流光时刻表")
    approve(desk, "第三", THIRD, suggestions(suggestion(THIRD, "第三")))
    _, data = exported(desk, folder)
    approve(desk, None, revise=True)
    with pytest.raises(ValueError, match=f"taken back for {FIRST};"):
        exported(desk, folder, data, "again.json")
    del data["items"][FIRST]
    assert exported(desk, folder, data, "again.json")[0] == {
        "written": False, "kept": 1, "added": 0, "added_from": {}, "not_in_catalogue": 0}


def test_a_permission_that_was_taken_back_stops_new_titles_only(folder, desk):
    approve(desk)
    _, data = exported(desk, folder)
    allow(folder, allowed=False)
    with pytest.raises(NotPermitted, match="it was denied"):
        exported(desk, folder, name="again.json")
    with pytest.raises(NotPermitted):
        approve(desk, "第三", THIRD, suggestions(suggestion(THIRD, "第三")))
    assert exported(desk, folder, data, "again.json")[0]["written"] is False
    assert not (folder / "again.json").exists()


def test_films_that_left_the_catalogue_are_left_out(folder, desk):
    approve(desk)
    approve(desk, "第三", THIRD, suggestions(suggestion(THIRD, "第三")))
    smaller = TitleReview(folder, catalogue({k: v for k, v in CATALOGUE.items() if k != FIRST}), synthetic=True)
    report, data = exported(smaller, folder)
    assert list(data["items"]) == [THIRD] and report["not_in_catalogue"] == 1


def test_decisions_about_another_snapshot_do_not_count(folder, desk):
    approve(desk)
    other = TitleReview(folder, catalogue(snapshot="synthetic-later"), synthetic=True)
    with pytest.raises(ValueError, match="no title has been approved"):
        exported(other, folder)


@pytest.mark.parametrize("earlier", [
    {**corrected(), "snapshot": "synthetic-old"}, {**corrected(), "schema_version": True}, {**corrected(), "extra": 1},
    corrected(Q77="别的"), corrected(Q900002=""), corrected(Q900002=" "), corrected(Q900002="a\x00b"), corrected(Q900002="界" * 301),
    {**corrected(), "items": {SECOND: {"title_zh_cn": "x"}}}, {**corrected(), "items": {SECOND: {"title_zh_cn": "x", "basis": " "}}}, [], {},
])
def test_earlier_corrections_follow_the_rules_of_the_recommendation_module(folder, desk, earlier):
    approve(desk)
    with pytest.raises(ValueError):
        bilingual_titles.corrections(earlier, SNAPSHOT, CATALOGUE.keys())
    with pytest.raises(ValueError):
        exported(desk, folder, earlier)
    assert not (folder / "new.json").exists()


def test_no_file_is_ever_replaced(folder, desk):
    approve(desk)
    (folder / "new.json").write_text("人工成果", "utf-8")
    with pytest.raises(FileExistsError):
        exported(desk, folder)
    assert (folder / "new.json").read_text("utf-8") == "人工成果"
    assert sorted(path.name for path in folder.iterdir()) == [USES_LOG, "new.json", REVIEWS_LOG]


# Files that must stay on this computer

@pytest.fixture
def repository(tmp_path):
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("/data/\n")
    return tmp_path


def test_nothing_is_written_where_git_would_find_it(repository):
    keep_private(repository / "data" / "deep" / "x.json")
    for path in (repository / "x.json", repository / "docs" / "x.json"):
        with pytest.raises(ValueError, match="Git does not ignore"):
            keep_private(path)
    with pytest.raises(ValueError, match="Git does not ignore"):
        allow(repository / "review")
    assert not (repository / "review").exists()
    folder = repository / "data" / "review"
    allow(folder)
    desk = TitleReview(folder, catalogue(), synthetic=True)
    approve(desk)
    with pytest.raises(ValueError, match="Git does not ignore"):
        desk.export(repository / "new.json", earlier=None)
    assert not (repository / "new.json").exists() and desk.export(folder / "new.json", earlier=None)["written"]


def test_the_usual_folder_is_one_that_git_ignores(monkeypatch):
    monkeypatch.chdir(ROOT)
    keep_private(Path(_parser().parse_args(["check-model", "--source", "x", "--snapshot", "x", "--provider", "ollama",
                                            "--model", "x"]).folder / REVIEWS_LOG))
    with pytest.raises(ValueError):
        keep_private(Path("docs/agent/reviews.jsonl"))


def test_a_failed_write_leaves_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("app.files.os.link", lambda *_: (_ for _ in ()).throw(OSError(1, "no links")))
    with pytest.raises(OSError, match="hard links"):
        write_new(tmp_path / "x.json", b"x")
    assert list(tmp_path.iterdir()) == []


# The command line

@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """With no network at all, and in an empty folder."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(socket, "socket", lambda *_, **__: pytest.fail("this must not use the network"))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: pytest.fail("this must not use the network"))
    monkeypatch.delenv("PRISM_DATABASE_URL", raising=False)
    Path("titles.json").write_bytes(catalogue())
    Path("candidates.json").write_bytes(suggestions(suggestion(), suggestion(SECOND, None), suggestion(THIRD, "第三")))

    def start(line):
        try:
            code = main(shlex.split(line), synthetic=True)
        except SystemExit as exc:
            code = exc.code
        return code, capsys.readouterr().out
    return start


MODEL = f"--source wikidata --snapshot {SNAPSHOT} --provider ollama"
BECAUSE = "--basis 人工核对 --decided-by 审核人"
FILES = "candidates.json --titles titles.json"


def test_a_whole_review_on_the_command_line(run):
    code, out = run(f"check-model {MODEL} --model qwen3.5:9b")
    assert code == 1 and json.loads(out)["reason"].endswith("nobody has decided about it")
    code, _ = run(f"list-titles {FILES}")
    assert "app.catalog allow-model" in code
    assert run(f"allow-model {MODEL} --use local_inference {BECAUSE}")[0] == 0
    code, out = run(f"check-model {MODEL} --model qwen3.5:9b")
    assert (code, json.loads(out)) == (0, {"allowed": True, "use": "local_inference"})

    code, out = run(f"list-titles {FILES}")
    assert code == 0 and out.endswith("3 films: 2 pending, 1 abstained, 0 approved, 0 rejected\n")
    assert re.search(f"^{FIRST}  pending\n  English: +The Iridescent Timetable\n  Suggested: +虹彩时刻表\n"
                     "  Look it up: +https://www.wikidata.org/wiki/Q900001$", out, re.M)
    code, out = run(f"approve-title {FILES} --item {FIRST} --title 流光时刻表 {BECAUSE}")
    assert code == 0 and (json.loads(out)["recorded"], json.loads(out)["title_origin"]) == (True, "human")
    assert run(f"reject-title {FILES} --item {THIRD} {BECAUSE}")[0] == 0
    assert "was rejected on" in run(f"approve-title {FILES} --item {THIRD} --title 第三 {BECAUSE}")[0]
    code, out = run(f"list-titles {FILES} --status approved")
    assert "流光时刻表" in out and THIRD not in out and "1 approved, 1 rejected" in out

    code, out = run("export-titles new.json --titles titles.json --no-corrections")
    assert code == 0 and json.loads(out)["added"] == 1
    assert list(json.loads(Path("new.json").read_bytes())["items"]) == [FIRST]
    assert run("export-titles new.json --titles titles.json --no-corrections")[0].startswith("Cannot read or write")
    code, out = run("export-titles again.json --titles titles.json --corrections new.json")
    assert code == 0 and json.loads(out)["written"] is False and not Path("again.json").exists()

    assert run(f"deny-model {MODEL} --use local_inference {BECAUSE}")[0] == 0
    assert "it was denied" in run(f"list-titles {FILES}")[0]


def test_nobody_can_forget_the_earlier_corrections(run):
    assert run("export-titles new.json --titles titles.json")[0] == 2


def test_leaving_films_out_is_not_a_clean_result(run):
    run(f"allow-model {MODEL} --use local_inference {BECAUSE}")
    run(f"approve-title {FILES} --item {FIRST} --title 虹彩时刻表 {BECAUSE}")
    Path("titles.json").write_bytes(catalogue({SECOND: (None, None)}))
    code, out = run("export-titles new.json --titles titles.json --no-corrections")
    assert (code, json.loads(out)["not_in_catalogue"], json.loads(out)["written"]) == (1, 1, False)


@pytest.mark.parametrize("line", ["export-titles new.txt --titles titles.json --no-corrections", "list-titles no.json --titles titles.json",
                                  "list-titles titles.json --titles titles.json"])
def test_mistakes_are_explained_without_a_traceback(run, line):
    assert re.match("Refused: |Cannot read", run(line)[0])


def test_the_real_command_takes_no_invented_data(tmp_path):
    (tmp_path / "titles.json").write_bytes(catalogue())
    (tmp_path / "candidates.json").write_bytes(suggestions())
    done = subprocess.run([sys.executable, "-m", "app.catalog", "list-titles", str(tmp_path / "candidates.json"), "--titles",
                           str(tmp_path / "titles.json"), "--folder", str(tmp_path)], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 1 and "accepted in isolated tests only" in done.stderr
    assert "synthetic" not in _parser().format_help()


def test_the_models_and_the_log_agree_on_what_identifies_a_suggestion(desk):
    found, _ = approve(desk)
    assert Review.model_validate_json(found.model_dump_json()) == found
    assert CandidateFile.model_validate_json(suggestions()).items[0].review_status == "pending"


def test_the_guide_shows_commands_and_a_file_that_work(desk):
    guide = (ROOT / "docs/agent/title-review.md").read_text("utf-8")
    commands = re.findall(r"^```powershell\n(.+?)\n```$", guide, re.M | re.S)
    used = set()
    for command in commands:
        program, module, name, *arguments = shlex.split(command.replace("\\", "/"))
        assert (program, module, name) == ("app/.venv/Scripts/python", "-m", "app.catalog")
        used.add(_parser().parse_args(arguments).command)
    assert used == {"allow-model", "deny-model", "check-model", "list-titles", "approve-title", "reject-title", "export-titles"}
    [example] = re.findall(r"^```json\n(.+?)\n```$", guide, re.M | re.S)
    assert json.loads(example) == json.loads(suggestions()) and desk.candidates(example.encode())
