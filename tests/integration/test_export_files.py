"""What an export does to the files around it: it adds one complete file, or nothing, and never touches another.

No database is needed, so this also runs where there is none. `source` names the made-up catalogue.
"""
import errno
import hashlib
import json
import os
import pathlib
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from app.catalog import texts
from app.catalog.media import content_hash
from app.catalog.texts import ApprovedText, export_texts
from backend.domains.media import Media, Provenance

LINES = 5


def items(source, exportable=True):
    for number in range(LINES):
        media = Media(item_key=f"movie:{source}:{number}", title=f"片{number} {source}",
                      provenance=Provenance("s", ("title",)))
        yield ApprovedText(media.item_key, 1, "usable", exportable, media, content_hash(media))


@pytest.fixture(autouse=True)
def catalogue(monkeypatch):
    monkeypatch.setattr(texts, "reading", lambda engine: nullcontext(SimpleNamespace(scalar=lambda query: 1)))
    monkeypatch.setattr(texts, "Permissions", lambda db, hold: SimpleNamespace(problem=lambda source, *uses: None))
    monkeypatch.setattr(texts, "approved_texts", lambda db, *, domain, source: items(source or "a", source != "none"))


@pytest.fixture(autouse=True)
def rename_as_on_linux(monkeypatch):
    """There it replaces what exists, which a test on Windows would not notice."""
    monkeypatch.setattr(os, "rename", os.replace)
    monkeypatch.setattr(pathlib.Path, "rename", lambda self, target: os.replace(self, target))


@pytest.fixture
def path(tmp_path):
    return tmp_path / "texts.jsonl"


def files(path):
    return {found.name: found.read_bytes() for found in path.parent.iterdir()}


def interrupt(monkeypatch, action, line=3):
    """Does something while an export is writing its lines."""
    write, written = texts._line, []

    def run(found):
        written.append(found)
        if len(written) == line:
            action()
        return write(found)

    monkeypatch.setattr(texts, "_line", run)


def fail(*args, **options):
    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


def link_to_nothing(path):
    target = path.with_name("nothing")
    if os.name == "nt":  # A junction, because symbolic links take a privilege there.
        import _winapi
        target.mkdir()
        _winapi.CreateJunction(str(target), str(path))
        target.rmdir()
    else:
        path.symlink_to(target)
    assert os.path.lexists(path) and not path.exists()


def test_a_finished_export_is_one_ordinary_file(path):
    report = export_texts(None, path)
    assert report.written and files(path) == {path.name: path.read_bytes()}
    assert report.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert len(path.read_text("utf-8").splitlines()) == report.exported == LINES
    plain = path.with_name("plain")
    plain.touch()
    # Whoever may read other new files can read this one, and it has no second name.
    assert (path.stat().st_mode, path.stat().st_nlink) == (plain.stat().st_mode, 1)


# The name that exports used for their unfinished file, and others that someone may have there.
OTHERS = ("texts.jsonl.partial", ".partial", "texts.jsonl.tmp", "texts.partial")


@pytest.mark.parametrize("ending", ["success", "failure", "nothing to export", "existing output", "no hard links"])
def test_unfinished_files_of_others_stay_as_they_are(path, monkeypatch, ending):
    before = {name: f"precious {name}".encode() for name in OTHERS}
    for name, content in before.items():
        path.with_name(name).write_bytes(content)
    if ending == "success":
        export_texts(None, path)
        assert files(path) == {**before, path.name: path.read_bytes()}
        return
    if ending == "nothing to export":
        assert not export_texts(None, path, source="none").written
    else:
        if ending == "failure":
            interrupt(monkeypatch, fail)
        elif ending == "no hard links":
            monkeypatch.setattr(os, "link", fail)
        else:
            before[path.name] = b"precious"
            path.write_bytes(b"precious")
        with pytest.raises(OSError):
            export_texts(None, path)
    assert files(path) == before


def test_even_the_name_of_our_own_file_may_be_taken(path, monkeypatch):
    """Then the export stops: it neither writes to that file nor deletes it."""
    monkeypatch.setattr(texts.secrets, "token_hex", lambda size: "0" * 2 * size)
    seen = []
    interrupt(monkeypatch, lambda: seen.extend(files(path)))
    export_texts(None, path)
    path.unlink()
    [name] = seen
    path.with_name(name).write_bytes(b"precious")
    with pytest.raises(FileExistsError):
        export_texts(None, path)
    assert files(path) == {name: b"precious"}
    # Nor does it follow a link that was put there.
    path.with_name(name).unlink()
    link_to_nothing(path.with_name(name))
    with pytest.raises(OSError):
        export_texts(None, path)
    assert os.listdir(path.parent) == [name]


@pytest.mark.parametrize("kind", ["file", "empty file", "directory", "link to nothing"])
@pytest.mark.parametrize("when", ["before", "while writing", "at the last moment"])
def test_an_existing_output_is_never_replaced(path, monkeypatch, kind, when):
    def create():
        if kind == "directory":
            path.mkdir()
        elif kind == "link to nothing":
            link_to_nothing(path)
        else:
            path.write_bytes(b"precious" if kind == "file" else b"")

    link, read = os.link, []
    monkeypatch.setattr(texts, "reading", lambda engine, known=texts.reading: read.append(engine) or known(engine))
    if when == "before":
        create()
    elif when == "while writing":
        interrupt(monkeypatch, create)
    else:
        monkeypatch.setattr(os, "link", lambda *args, **options: (create(), link(*args, **options)))
    with pytest.raises(FileExistsError) as refused:
        export_texts(None, path)
    assert refused.value.filename == str(path) and refused.value.strerror == os.strerror(errno.EEXIST)
    assert os.listdir(path.parent) == [path.name]
    assert len(read) == (0 if when == "before" else 1)  # No work for nothing.
    if kind == "directory":
        assert path.is_dir()
    elif kind == "link to nothing":
        assert not path.exists()
    else:
        assert path.read_bytes() == (b"precious" if kind == "file" else b"")


def test_one_of_many_concurrent_exports_wins(path, monkeypatch):
    """All of them have finished writing before the first one publishes."""
    writers, link = 8, os.link
    together = threading.Barrier(writers)

    def linking(*args, **options):
        together.wait(30)
        return link(*args, **options)

    monkeypatch.setattr(os, "link", linking)

    def run(number):
        try:
            return export_texts(None, path, source=f"s{number}")
        except FileExistsError as exc:
            return exc

    with ThreadPoolExecutor(writers) as pool:
        for _ in range(10):
            results = list(pool.map(run, range(writers)))
            [winner] = [n for n, result in enumerate(results) if not isinstance(result, FileExistsError)]
            content = path.read_bytes()
            assert files(path) == {path.name: content}
            assert results[winner].sha256 == hashlib.sha256(content).hexdigest()
            assert {json.loads(line)["source"] for line in content.splitlines()} == {f"s{winner}"}
            path.unlink()


def test_a_failing_export_leaves_a_running_one_alone(path, monkeypatch):
    """The second one starts and fails while the first one is writing the same file."""
    def second():
        with monkeypatch.context() as patch:
            patch.setattr(texts, "_line", fail)
            with pytest.raises(OSError):
                export_texts(None, path, source="b")

    interrupt(monkeypatch, second)
    report = export_texts(None, path)
    assert report.exported == LINES and report.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert os.listdir(path.parent) == [path.name]


@pytest.mark.parametrize("step", ["reading", "a line", "saving", "publishing"])
def test_a_failed_export_leaves_nothing(path, monkeypatch, step):
    target = {"reading": (texts, "approved_texts"), "a line": (texts, "_line"), "saving": (os, "fsync"),
              "publishing": (os, "link")}[step]
    monkeypatch.setattr(*target, fail)
    with pytest.raises(OSError) as failed:
        export_texts(None, path)
    assert failed.value.errno == errno.ENOSPC and os.listdir(path.parent) == []


@pytest.mark.parametrize("code", [errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS, errno.EINVAL])
def test_a_file_system_without_hard_links_is_refused(path, monkeypatch, code):
    """What Linux and Windows report for FAT, for example. Nothing less safe is tried instead."""
    def unsupported(*args, **options):
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(os, "link", unsupported)
    with pytest.raises(OSError, match="hard link") as refused:
        export_texts(None, path)
    assert (refused.value.errno, refused.value.filename) == (code, str(path))
    assert os.strerror(code) in refused.value.strerror and os.listdir(path.parent) == []


def test_a_file_that_cannot_be_deleted_is_reported(path, monkeypatch, caplog):
    """Another program may have it open, on Windows. The export is what it is, and nobody has to search for the rest."""
    monkeypatch.setattr(pathlib.Path, "unlink", fail)
    assert export_texts(None, path).written
    [left] = [name for name in os.listdir(path.parent) if name != path.name]
    assert left in caplog.text and path.name in os.listdir(path.parent)
    # And it does not hide why an export failed.
    interrupt(monkeypatch, lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        export_texts(None, path.with_name("second.jsonl"))
    assert len(caplog.records) == 2 and not path.with_name("second.jsonl").exists()
