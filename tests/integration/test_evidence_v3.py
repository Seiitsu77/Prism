"""recommendation-evidence-3 with the module that produces it, on invented films only.

The module is that of one commit, loaded on its own. The adapter is app/evidence_v3.py, which nothing uses. It has to say
only what the server can confirm at that moment, and nothing at all as soon as one thing does not fit.
"""
import ast
import json
import re
import sys
import threading
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import evidence_v3 as v3
from app.personalization.strategies import KNOWN_EVIDENCE
from tests.integration import pinned

SNAPSHOT, SPACE = "synthetic-pair-1", "example-bow-3d-1"
WORDS = {"adventure": ("冒险", "adventure"), "drama": ("剧情", "drama"), "comedy": ("喜剧", "comedy"), "rescue": ("救援", "rescue"),
         "orbit": ("轨道", "orbit"), "island": ("海岛", "an island"), "tense": ("紧张", "tense")}
ORBIT, ISLAND, BAKERY = "movie:synthetic:orbit", "movie:synthetic:island", "movie:synthetic:bakery"
TITLES = {ORBIT: ("远轨救援", "Rescue in Orbit"), ISLAND: ("潮岛救援", "Rescue on the Island"), BAKERY: ("面包店的下午", "Bakery Afternoon")}
FIELDS = ("genres", "creators", "studios", "family_id", "release_year", "minutes")
EVERYTHING = frozenset((field, use) for field in (*FIELDS, *v3._DIMENSION, "vectors") for use in ("ranking", "display"))


@pytest.fixture(scope="module")
def codex(tmp_path_factory):
    before = {name: module for name, module in sys.modules.items() if name.partition(".")[0] == "backend"}
    parts = pinned.load(tmp_path_factory.mktemp("codex"))
    assert {name: module for name, module in sys.modules.items() if name.partition(".")[0] == "backend"} == before
    assert parts["evidence_v3"].VERSION == v3.VERSION and (parts["structured"].NEAR_YEARS, parts["structured"].NEAR_MINUTES) == tuple(v3.NEAR.values())
    return SimpleNamespace(**parts)


class Server:
    """What the server would hold: films, approved labels, likes and one current list. And the module, asked for that state."""

    def __init__(self, codex, *, share=0.5, filters=None, diversify=False, liked=(ORBIT,)):
        self.codex, self.share, self.diversify = codex, share, diversify
        media, provenance = codex.media.Media, codex.media.Provenance(SNAPSHOT)
        self.films = {
            ORBIT: media(item_key=ORBIT, title="A", provenance=provenance, genres=("adventure",), release_year=2019, minutes=121, description="rescue in orbit"),
            ISLAND: media(item_key=ISLAND, title="B", provenance=provenance, genres=("adventure",), release_year=2021, minutes=98, description="rescue on island"),
            BAKERY: media(item_key=BAKERY, title="C", provenance=provenance, genres=("comedy",), release_year=1995, minutes=88, description="flour and jokes"),
        }
        mark = codex.evidence_v3.Annotation
        self.marks = [mark(key, SNAPSHOT, dimension, self.films[key].description.split()[place], "extracted", f"description.word-{place}", "fixture-parser-1")
                      for key in (ORBIT, ISLAND) for dimension, place in (("theme", 0), ("setting", 2))]
        self.vectors = codex.semantic_v3.ExactVectors(SNAPSHOT, SPACE, "semantic", {ORBIT: (1, 1, 0), ISLAND: (1, 0, 1)}) if share else None
        self.likes, self.shown = frozenset(liked), {*self.films}
        self.cleared = {key: EVERYTHING for key in self.films}
        self.filters = {"domain": "movie", "themes": [], "max_minutes": 100} if filters is None else filters
        self.current, self.produced, self.lang = True, None, 0
        slate = self.slate()
        self.list = SimpleNamespace(order=tuple(row["item_key"] for row in slate.rows), strategy=slate.strategy, space=slate.space)

    def slate(self, likes=None):
        chosen = self.likes if likes is None else likes
        return self.codex.semantic_v3.experiment(catalog=[*self.films.values()], snapshot=SNAPSHOT, liked=[self.films[key] for key in sorted(chosen)], filters=self.filters,
                                                 excluded=[], channel=self.vectors, share=self.share, diversify=self.diversify)

    def rows(self, now=None):
        """By the rules of docs/ml/evidence_v3.md in that commit."""
        likes = self.likes if now is None else now.likes
        return self.codex.evidence_v3.project(self.slate(likes), snapshot=SNAPSHOT, allowed_keys=frozenset(self.shown), active_likes=likes, annotations=self.marks)

    def film(self, key):
        media = self.films[key]
        marks = {m.dimension: v3.Mark(**vars(m)) for m in self.marks if m.item_key == key}
        return v3.Film(TITLES[key][self.lang], {**{field: getattr(media, field) for field in FIELDS}, "labels": media.genres + media.themes + media.tags}, marks, self.cleared[key])

    def read(self):
        if not self.current:
            return None
        return v3.Now("s1", SNAPSHOT, self.list.strategy, self.list.space, self.list.order, tuple(self.filters["themes"]), self.filters.get("max_minutes"), (), self.likes,
                      {key: self.film(key) for key in sorted(self.shown)})

    def replay(self, now):
        return v3.Replay(now.likes, self.rows(now))

    def explain(self, key=ISLAND, lang="zh", rows=None, **options):
        """With `rows`, it gets these, as if they had been made for the state of now."""
        self.lang = int(lang == "en")
        adapter = v3.Adapter(self.read, rows if callable(rows) else self.replay if rows is None else lambda now: v3.Replay(now.likes, rows), WORDS, **options)
        try:
            return adapter.explain(key, lang)
        finally:
            adapter.close()

    def refused(self, *args, **options):
        with pytest.raises(v3.Withheld) as refused:
            self.explain(*args, **options)
        return refused.value.reason


@pytest.fixture
def server(codex):
    return Server(codex)


def texts(statements):
    return [statement.text for statement in statements]


def at(row, path):
    for step in path.split("."):
        row = row[int(step)] if isinstance(row, list) else row[step]
    return row


# --- The pair: one kind of film, two settings ------------------------------------------------------------------------

def test_the_pair_in_both_languages(server):
    told = server.explain()
    assert (told.list_id, told.item_key) == ("s1", ISLAND)
    assert texts(told.ranking) == [
        "它和你喜欢过的《远轨救援》同属冒险类。", "它和《远轨救援》年代接近，分别是 2021 年和 2019 年。",
        "按内容特征计算，它和你喜欢过的《远轨救援》接近，这也参与了排序。这只是计算结果，不说明剧情相同。"]
    assert texts(told.conditions) == ["片长 98 分钟，在 100 分钟的上限内。"]
    assert texts(told.content) == ["设定不同：《潮岛救援》标为“海岛”，《远轨救援》标为“轨道”（依据简介）。", "《潮岛救援》和《远轨救援》的主题都标为“救援”（依据简介）。"]
    told = server.explain(lang="en")
    assert texts(told.ranking)[0] == "Like “Rescue in Orbit”, which you liked, it is adventure."
    assert texts(told.content)[0] == "The setting differs: “an island” in “Rescue on the Island”, “orbit” in “Rescue in Orbit” (from the synopses)."
    assert not re.search("[\u3400-\u9fff]", " ".join(texts((*told.ranking, *told.conditions, *told.content))))


def test_every_sentence_can_be_checked_against_the_row(server):
    """By the places that it names, and without the code that wrote it."""
    [row], told = [row for row in server.rows() if row["item_key"] == ISLAND], server.explain()
    names = {code: zh for code, (zh, _) in WORDS.items()}
    for statement in (*told.ranking, *told.conditions, *told.content):
        assert statement.cites
        found = [at(row, path) for path in statement.cites]
        known = json.dumps(found) + "".join(names[code] for code in WORDS if f'"{code}"' in json.dumps(found)) + "".join(TITLES[key][0] for key in TITLES if key in json.dumps(found))
        for number in re.findall(r"\d+", statement.text):
            assert re.search(rf"\b{number}\b", json.dumps(found)), statement
        for quoted in re.findall("“([^”]+)”", statement.text):
            assert quoted in known, statement
        for title in re.findall("《([^》]+)》", statement.text):
            assert title in known, statement


def test_what_ranked_and_what_is_only_set_side_by_side_do_not_mix(server):
    told, [row] = server.explain(), [row for row in server.rows() if row["item_key"] == ISLAND]
    assert all(path.startswith(("ranking.", "selection.")) for s in told.ranking for path in s.cites)
    assert all(at(row, path.rsplit(".", 1)[0] if path.endswith(("candidate", "reference")) else path)["use"] == "display_only" for s in told.content for path in s.cites)
    assert not any(word in text for text in texts(told.ranking) for word in ("救援”", "海岛", "轨道"))
    # The labels change nothing about the order, and without them only the comparison goes.
    server.marks = []
    without = server.explain()
    assert without.ranking == told.ranking and without.conditions == told.conditions and without.content == ()


def test_neither_taste_nor_numbers_nor_keys(server):
    for lang in ("zh", "en"):
        told = server.explain(lang=lang)
        said = " ".join(texts((*told.ranking, *told.conditions, *told.content)))
        assert not re.search(r"偏爱|偏好|口味|概率|%|0\.\d|prefer|taste|probab|synthetic|description|word-|fixture|example-bow", said), said


def test_only_an_uncertain_label_is_left_out(codex, server):
    first = server.marks[0]
    server.marks[0] = replace(first, origin="inferred")  # The theme of the liked one.
    assert [text for text in texts(server.explain().content) if "主题" in text] == [] and len(server.explain().content) == 1


def test_only_the_structured_part(codex):
    server = Server(codex, share=0)
    told = server.explain()
    assert not any("计算" in text for text in texts(told.ranking)) and len(told.ranking) == 2 and len(told.content) == 2


def test_only_the_similarity_part(codex):
    server = Server(codex, share=1)
    told = server.explain()
    assert len(told.ranking) == 1 and "计算结果" in told.ranking[0].text and len(told.content) == 2


def test_without_likes_no_taste_is_claimed(codex):
    server = Server(codex, share=0, liked=())
    told = server.explain()
    assert texts(told.ranking) == ["还没有可以参考的喜欢，所以先照顾不同的类型和年代。", "它属于冒险类。", "它是 2020 年代的。"] and told.content == ()
    # Likes that have nothing to do with it are not the same as having none.
    server = Server(codex, share=0, liked=(BAKERY,), filters={"domain": "movie", "themes": ["adventure"]})
    told = server.explain()
    assert told.ranking == told.content == () and texts(told.conditions) == ["它符合你要的冒险。"]  # Only a little closer in year.


def test_making_room_is_said_as_what_it_is(codex):
    server = Server(codex, share=0, diversify=True, filters={"domain": "movie", "themes": []})
    said = {key: texts(server.explain(key).ranking) for key in server.list.order}
    rows = {row["item_key"]: row["selection"]["mmr_penalty"] for row in server.rows()}
    assert all(any("重复的部分" in text for text in said[key]) == (rows[key] > 0) for key in said)


# --- Nothing is said that does not hold any more ---------------------------------------------------------------------

def test_an_undone_like(server):
    old = server.rows()
    server.likes = frozenset()
    assert server.refused(rows=old) == "likes"  # Reasons from before, for a list from before.
    # Made for the likes of now, it does not know that one any more. In the service an undo also ends the list.
    told = server.explain()
    assert texts(told.ranking)[0].startswith("还没有可以参考的喜欢") and "远轨救援" not in " ".join(texts((*told.ranking, *told.conditions, *told.content)))
    server.current = False
    assert server.refused() == "gone"


def test_a_like_that_is_undone_while_the_reasons_are_made(server):
    def slow(now):
        replay = server.replay(now)
        server.likes = frozenset()
        return replay
    assert server.refused(rows=slow) == "changed"


def test_an_undone_like_that_is_no_reference(codex):
    """It had a part in the scores all the same, and the row alone does not show it."""
    server = Server(codex, liked=(ORBIT, BAKERY))
    before = server.replay(server.read())
    [row] = before.rows
    assert BAKERY not in json.dumps(row)
    server.likes = frozenset({ORBIT})
    assert server.rows()[0]["ranking"]["relevance"] != row["ranking"]["relevance"]
    assert server.refused(rows=lambda now: before) == "likes"


@pytest.mark.parametrize("key", [ORBIT, ISLAND])
def test_a_withdrawn_film(server, key):
    old = server.rows()
    server.shown.discard(key)
    assert server.refused(rows=old) == "permission"
    assert server.refused() == "unavailable"  # The module refuses as well.


def test_a_film_that_is_withdrawn_while_the_reasons_are_made(server):
    def slow(now):
        replay = server.replay(now)
        server.shown.discard(ORBIT)
        return replay
    assert server.refused(rows=slow) == "changed"


@pytest.mark.parametrize(("field", "gone"), [("genres", "同属"), ("release_year", "年代"), ("setting", "设定"), ("theme", "主题"), ("minutes", "片长")])
@pytest.mark.parametrize("key", [ORBIT, ISLAND])
def test_a_field_that_must_not_be_shown(server, field, gone, key):
    """Only that sentence goes, because the ranking is still what it was. Of a limit only the length of this film is said."""
    everything = server.explain()
    server.cleared[key] = EVERYTHING - {(field, "display")}
    told = server.explain()
    said, before = (texts((*one.ranking, *one.conditions, *one.content)) for one in (told, everything))
    if (field, key) == ("minutes", ORBIT):
        assert said == before
    else:
        assert said == [text for text in before if gone not in text] and len(said) == len(before) - 1


@pytest.mark.parametrize("field", ["genres", "release_year", "minutes", "vectors"])
def test_a_field_that_must_not_rank_any_more(server, field):
    server.cleared[ORBIT] = EVERYTHING - {(field, "ranking")}
    assert server.refused() == "permission"


def test_a_list_that_is_not_current(server):
    server.current = False
    assert server.refused() == "gone"
    server.current = True
    assert server.refused("movie:synthetic:elsewhere") == "list" and server.refused(ORBIT) == "list"


def test_another_version(server):
    [row] = server.rows()[:1]
    for change in ({"version": "recommendation-evidence-4"}, {"version": "structured-evidence-2"}, {"new_field": 1}):
        assert server.refused(rows=[{**row, **change}]) == "form"
    assert server.refused(rows=[{k: v for k, v in row.items() if k != "comparisons"}]) == "form"
    server.list.strategy = "structured-movie-3+semantic"
    assert server.refused() == "list"
    server.list.strategy, server.list.space = "structured-movie-2+semantic", "example-bow-3d-2"
    assert server.refused() == "list"


def test_labels_of_another_snapshot_or_method(codex, server):
    old = server.rows()
    server.marks[3] = replace(server.marks[3], method_version="fixture-parser-2")  # The same value, found in another way.
    assert server.refused(rows=old) == "facts"
    server.marks[3] = replace(server.marks[3], snapshot="synthetic-pair-2")
    assert server.refused() == "unavailable"  # The module does not mix them either.


def changed(row, path, value):
    copy = json.loads(json.dumps(row))
    *steps, last = path.split(".")
    target = at(copy, ".".join(steps)) if steps else copy
    target[int(last) if isinstance(target, list) else last] = value
    return copy


@pytest.mark.parametrize(("path", "value", "reason"), [
    ("snapshot", "synthetic-pair-2", "list"), ("source", "other", "list"), ("selection.rank", 2, "list"), ("filters.max_minutes", 90, "list"), ("filters.avoided", ["comedy"], "list"),
    ("filters.minutes", 97, "facts"), ("filters.matched", ["adventure"], "facts"), ("ranking.relevance", 0.9, "facts"), ("ranking.effective_share", 0.4, "facts"),
    ("ranking.factors.0.reference_key", BAKERY, "likes"), ("ranking.factors.0.shared.genres", ["adventure", "drama"], "facts"), ("ranking.factors.0.shared.genres", [], "facts"),
    ("ranking.factors.0.shared.release_year", [2021, 2020], "facts"), ("ranking.factors.0.shared.minutes", [98, 121], "facts"), ("ranking.factors.0.shared.creators", ["someone"], "facts"),
    ("ranking.factors.0.repetition_sources", {"adventure": [ORBIT, BAKERY]}, "likes"), ("ranking.factors.0.repetition_sources", {}, "facts"), ("ranking.factors.0.use", "display_only", "form"),
    ("ranking.factors.1.cosine", 0.9, "facts"), ("ranking.factors.1.cosine", float("nan"), "form"), ("ranking.factors.1.space", "another", "facts"), ("ranking.factors.1.origin", "fact", "form"),
    ("comparisons.0.use", "ranking", "form"), ("comparisons.0.relation", "shared", "facts"), ("comparisons.0.candidate.value", "orbit", "facts"), ("comparisons.0.candidate.value", "<b>island</b>", "form"),
    ("comparisons.0.candidate.origin", "fact", "facts"), ("comparisons.0.reference.locator", "description.word-9", "facts"), ("comparisons.0.reference.item_key", BAKERY, "likes"),
    ("comparisons.0.confidence", ["recorded", "recorded"], "facts"), ("selection.exploration", {"genres": ["adventure"], "decade": 2020}, "form"),
])
def test_one_thing_that_does_not_fit_withholds_all(server, path, value, reason):
    row = server.rows()[0]
    assert row["item_key"] == ISLAND
    assert server.refused(rows=[changed(row, path, value), *server.rows()[1:]]) == reason


def test_a_changed_record(server):
    old = server.rows()
    server.films[ORBIT] = replace(server.films[ORBIT], release_year=2018)
    assert server.refused(rows=old) == "facts"


def test_reasons_that_come_too_late(server):
    release = threading.Event()

    def hangs(now):
        release.wait(10)
        return server.replay(now)
    try:
        assert server.refused(rows=hangs, within=0.05) == "timeout"
    finally:
        release.set()
    times = iter([0.0, 0.0, 9.0])  # The clock at the start, before the wait and at the end.
    assert server.refused(clock=lambda: next(times)) == "timeout"


def test_a_module_that_fails(server):
    def fails(now):
        raise RuntimeError("片名")
    assert server.refused(rows=fails) == "unavailable"
    assert server.refused(rows=lambda now: None) == "form"


def test_a_word_without_a_name_is_not_mentioned(server, monkeypatch):
    monkeypatch.delitem(WORDS, "island")
    told = server.explain()
    assert len(told.content) == 1 and "island" not in " ".join(texts(told.content))


# --- Apart from the service --------------------------------------------------------------------------------------------

def test_nothing_in_the_service_uses_it():
    app = Path(v3.__file__).parent
    for file in app.rglob("*.py"):
        if ".venv" in file.parts or file.name == "evidence_v3.py":
            continue
        assert "evidence_v3" not in file.read_text(encoding="utf-8") and v3.VERSION not in file.read_text(encoding="utf-8"), file.name
    assert v3.VERSION not in KNOWN_EVIDENCE
    imported = {(node.module if isinstance(node, ast.ImportFrom) else node.names[0].name).partition(".")[0]
                for node in ast.walk(ast.parse(Path(v3.__file__).read_text(encoding="utf-8"))) if isinstance(node, (ast.Import, ast.ImportFrom))}
    assert imported == {"__future__", "json", "collections", "concurrent", "dataclasses", "math", "time", "typing", "pydantic"}  # No model, no database, no network.
