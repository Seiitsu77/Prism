"""From a catalogue file to search results and back, with the commands an operator would use.

The export goes to a stand-in for the encoder that sees nothing but the exported file. All data is invented.
"""
import hashlib
import json

import pytest

from app import synthetic
from app.catalog.semantic import Approximate
from app.catalog.texts import SCHEMA_VERSION
from app.db.__main__ import main
from app.db.embeddings import EmbeddingSpace

SPACE = EmbeddingSpace("synthetic", "1", 32)
FIELDS = ("title", "themes", "genres", "tags")
MODEL = ("--model", "synthetic", "--model-version", "1", "--dimension", "32")
HIDDEN = "自编简介"  # In every description, and never cleared.


class Operator:
    def __init__(self, library, folder, capsys):
        self.library, self.folder, self.capsys, self.exports = library, folder, capsys, 0

    def run(self, *arguments, code=0):
        assert main([*map(str, arguments)]) == code
        return json.loads(self.capsys.readouterr().out)

    def load(self, records):
        path = self.folder / "catalog.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in records), "utf-8")
        return self.run("import", path, "--strict")

    def approve(self, *options, fields=FIELDS):
        return self.run("approve", *(options or ("--source", "synthetic")), "--basis", "invented",
                        *(("--semantic-fields", *fields) if fields else ()), "--allow-export")

    def export(self):
        self.exports += 1
        path = self.folder / f"texts-{self.exports}.jsonl"
        return self.run("export-texts", path), path

    def encode(self, path):
        synthetic.main([str(self.folder), "--texts", str(path), "--dimension", "32"])
        return self.folder / "embeddings.jsonl"

    def embed(self, path, code=0):
        report = self.run("import-embeddings", self.encode(path), *MODEL, code=code)
        return report["inserted"], report["updated"], report["unchanged"], report["rejected"]

    def freshness(self):
        return {row["domain"]: {name: row[name] for name in ("approved", "current", "stale", "missing", "revoked")
                                if row[name]} for row in self.run("embeddings")}

    def search(self, labels, domain="movie", limit=100, exact=True, **filters):
        query = synthetic.Vectors(SPACE).of(labels, "query")
        found = self.library.retrieval().search(SPACE, query, {"domain": domain, **filters}, limit=limit,
                                                approximate=None if exact else Approximate(few=0))
        assert found.exact is exact
        return [match.item.item_key for match in found.items]


@pytest.fixture
def operator(library, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PRISM_DATABASE_URL", library.shop.url.render_as_string(hide_password=False))
    return Operator(library, tmp_path, capsys)


def test_the_whole_way(operator):
    works = {r["item_key"]: r for r in map(json.loads, synthetic.records(60))}
    movies, anime = ({k for k in works if k.startswith(d)} for d in ("movie", "anime"))
    assert operator.load(works.values())["inserted"] == 60
    assert operator.approve()["added"] == 60

    # The file holds the cleared text of every work, and its hash can be checked without this code.
    report, path = operator.export()
    lines = {line["item_key"]: line for line in map(json.loads, path.read_text("utf-8").splitlines())}
    assert (report["exported"], report["skipped"], lines.keys()) == (60, {}, works.keys())
    for key, line in lines.items():
        assert hashlib.sha256(line["semantic_text"].encode("utf-8")).hexdigest() == line["content_hash"]
        assert line["semantic_text"].startswith(f"title: {works[key]['title']}\nthemes: ")
        assert (line["schema_version"], line["approved_fields"]) == (SCHEMA_VERSION, sorted(FIELDS))
    assert HIDDEN not in path.read_text("utf-8")

    # Repeating any step changes nothing.
    assert operator.embed(path) == (60, 0, 0, {})
    again, copy = operator.export()
    assert copy.read_bytes() == path.read_bytes() and again == report
    assert operator.embed(copy) == (0, 0, 60, {})
    assert operator.approve()["unchanged"] == operator.load(works.values())["unchanged"] == 60
    assert operator.freshness() == {"anime": {"approved": 30, "current": 30}, "movie": {"approved": 30, "current": 30}}

    # Exactly the domain that was asked for, and the closest first.
    target = works["movie:synthetic:0"]
    labels = [*target["themes"], *target["genres"], *target["tags"]]
    first = operator.search(labels)
    assert set(first) == movies and first[0] == target["item_key"]
    assert set(operator.search(labels, "anime")) == anime
    rare = operator.search(labels, themes=[target["tags"][-1]])
    assert rare and all(target["tags"][-1] in {*works[k]["themes"], *works[k]["genres"], *works[k]["tags"]} for k in rare)
    operator.run("index-embeddings", *MODEL)
    assert operator.search(labels, limit=10, exact=False) == first[:10]
    assert set(operator.search(labels, "anime", limit=10, exact=False)) <= anime

    def findable(domain="movie"):
        """Both ways of searching have to agree on it. The index is asked for exactly as many as there are."""
        exact = operator.search(labels, domain)
        assert set(operator.search(labels, domain, limit=len(exact), exact=False)) == set(exact)
        return set(exact)

    # A new text takes effect with its approval, and the old vector is not used for it.
    renamed, narrowed, withdrawn = "movie:synthetic:2", "movie:synthetic:4", "movie:synthetic:6"
    works[renamed]["title"] = "改过的标题"
    works["movie:synthetic:8"]["minutes"] = 61  # Not part of the text.
    assert operator.load(works.values())["updated"] == 2 and findable() == movies
    assert operator.approve()["updated"] == 2 and findable() == movies - {renamed}
    # Neither is it after the reviewer cleared fewer fields, or withdrew the item.
    assert operator.approve("--item", narrowed, fields=("title", "genres"))["updated"] == 1
    operator.run("withdraw", "--item", withdrawn, "--basis", "licence ended")
    assert findable() == movies - {renamed, narrowed, withdrawn} and findable("anime") == anime
    assert operator.freshness()["movie"] == {"approved": 29, "current": 27, "stale": 2, "revoked": 1}

    # The vectors from before are refused, and only what changed has to be computed again.
    assert operator.embed(path, code=1) == (0, 0, 57, {"other_text": 2, "not_approved": 1})
    report, newer = operator.export()
    assert report["exported"] == 59
    changed = {line["item_key"] for line in map(json.loads, newer.read_text("utf-8").splitlines())
               if line["content_hash"] != lines[line["item_key"]]["content_hash"]}
    assert changed == {renamed, narrowed}
    assert operator.embed(newer) == (0, 2, 57, {})
    assert findable() == movies - {withdrawn}
    assert operator.freshness()["movie"] == {"approved": 29, "current": 29, "revoked": 1}

    # The end of a licence for the whole source.
    operator.run("withdraw", "--source", "synthetic", "--basis", "licence ended")
    assert operator.search(labels) == operator.search(labels, "anime") == []
    assert operator.freshness() == {"anime": {"revoked": 30}, "movie": {"revoked": 30}}
    assert operator.embed(newer, code=1) == (0, 0, 0, {"not_approved": 59})
    assert operator.run("export-texts", operator.folder / "none.jsonl", code=1)["written"] is False


def test_the_example_in_the_handoff_document_has_the_same_hash(operator):
    """docs/ml/embedding_handoff.md says what the recommendation module computes for this demo item."""
    operator.run("import", "app/infra/demo-catalog.jsonl", "--strict")
    operator.approve(fields=("title", "themes"))
    lines = map(json.loads, operator.export()[1].read_text("utf-8").splitlines())
    line = next(line for line in lines if line["item_key"] == "movie:synthetic:101")
    assert (line["snapshot"], line["semantic_text"]) == ("demo-1", "title: 雾港第九夜\nthemes: 悬疑")
    assert line["content_hash"] == "fbdb9d80a2f4d985822c41dc44353d448ef3239813c025dcf9bd695f6a48c5f6"


def test_a_new_model_version_never_mixes_with_the_old_one(operator, library):
    works = list(map(json.loads, synthetic.records(20)))
    operator.load(works)
    operator.approve()
    _, path = operator.export()
    operator.embed(path)
    newer = EmbeddingSpace("synthetic", "2", 32)
    query = synthetic.Vectors(newer).of(["标签000"], "query")
    with pytest.raises(ValueError, match="unknown embedding space"):
        library.retrieval().search(newer, query, {"domain": "movie"}, limit=5)
    # The first few vectors of the new version. The others are missing, and the old ones do not stand in for them.
    synthetic.main([str(operator.folder), "--texts", str(path), "--dimension", "32", "--model-version", "2"])
    file = operator.folder / "embeddings.jsonl"
    file.write_text("\n".join(file.read_text("utf-8").splitlines()[-3:]), "utf-8")
    options = ("--model", "synthetic", "--model-version", "2", "--dimension", "32")
    assert operator.run("import-embeddings", file, *MODEL, code=1)["rejected"] == {"other_space": 3}
    assert operator.run("import-embeddings", file, *options)["inserted"] == 3
    assert len(library.retrieval().search(newer, query, {"domain": "movie"}, limit=50).items) == 3
    assert {(r["space"]["version"], r["domain"]): (r["current"], r["missing"]) for r in operator.run("embeddings")} == {
        ("1", "anime"): (10, 0), ("1", "movie"): (10, 0), ("2", "anime"): (0, 10), ("2", "movie"): (3, 7)}


def test_recommendations_are_the_same_with_and_without_all_this(operator, library, browser):
    works = list(map(json.loads, synthetic.records(40)))
    library.shop.publish(*works)

    def lists():
        api = browser(library.shop.boot(storage="memory"))
        found = [api.recommend({"domain": d, "themes": []}, limit=20).json()["items"] for d in ("movie", "anime")]
        assert all(len(items) == 20 for items in found)
        return found

    before = lists()
    operator.approve()
    operator.embed(operator.export()[1])
    operator.run("index-embeddings", *MODEL)
    assert lists() == before
