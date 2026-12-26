"""Which films can be shown in which language, and what they are called there. docs/agent/display-language.md

One set of rules for every list and for the search. They only choose among the names that were imported and checked:
the title in the catalogue, a translation or a guess never takes the place of a missing name.
"""
from __future__ import annotations

import re
import threading
import unicodedata
from collections.abc import Collection, Iterable
from typing import NamedTuple

from sqlalchemy import Engine, or_, select

from app.db.connection import available
from app.db.tables import localized_titles
from app.schemas import Locale

# Names all of the rules below together, and is recorded with every list. Whatever changes a title, or who has one,
# needs a new name. Only films have names so far, so lists of anime are the same in every language.
POLICY = "movie-title-1"

# Text that stands for "there is no name". Real films are called "Unknown", "Untitled" and "$", so those are not in here.
_PLACEHOLDER = re.compile(
    r"[\s\-–—−_.…·]*|片名待[补定]|(?:暂)?无(?:片名|译名)|未命名|title (?:unavailable|pending|missing|unknown)|no title"
    r"|n/?a|tb[ad]|to be (?:announced|determined)|null|none|undefined|q[1-9][0-9]{2,}", re.IGNORECASE)
# Chinese, Japanese and Korean writing. A name with any of it is not an English one, whatever field it is in.
_CJK = re.compile("[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\U00020000-\U0003ffff]")


class Name(NamedTuple):
    source: str
    zh: str | None
    en: str | None


def title_of(name: Name, locale: Locale) -> str | None:
    """In English only an English name. In Chinese the one used in mainland China, or else the English one."""
    zh, en = _real(name.zh), _real(name.en)
    if locale == "en":
        return en if en and not _CJK.search(en) else None
    return zh or en


def _real(name: str | None) -> str | None:
    return None if name is None or _PLACEHOLDER.fullmatch(name.strip()) else name


def folded(text: str) -> str:
    """What two spellings of a title have in common: neither case, accents, spaces nor punctuation count.

    A title without a single letter or digit, such as "$", keeps its signs.
    """
    plain = "".join(c for c in unicodedata.normalize("NFKD", text).casefold() if not unicodedata.combining(c))
    return "".join(filter(str.isalnum, plain)) or "".join(plain.split())


class Names:
    """All names at one revision."""

    def __init__(self, revision: int, rows: Iterable[tuple[str, Name]]) -> None:
        self.revision = revision
        self.by_key = dict(rows)
        self.sources = frozenset(name.source for name in self.by_key.values())
        self._titles: dict[tuple[str, frozenset[str]], dict[str, str]] = {}
        self._folded: dict[str, tuple[str, ...]] | None = None

    def titles(self, locale: Locale, sources: Collection[str]) -> dict[str, str]:
        """By item key, for every film that can be shown in this language and came from one of these sources."""
        wanted = (locale, frozenset(sources))
        if (known := self._titles.get(wanted)) is None:
            known = self._titles[wanted] = {
                key: title for key, name in self.by_key.items()
                if name.source in wanted[1] and (title := title_of(name, locale))}
        return known

    def folded(self) -> dict[str, tuple[str, ...]]:
        """By item key, the names in both languages as a search compares them."""
        if self._folded is None:
            self._folded = {key: tuple(folded(name) for name in (_real(both.zh), _real(both.en)) if name)
                            for key, both in self.by_key.items()}
        return self._folded


class NameBook:
    """Keeps the latest names in memory. A revision never changes, so they are never out of date.

    There is one exception: when the names of a source are removed, they are gone from earlier revisions, too. What
    is read of one of those afterwards lacks them, as it should.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._latest: Names | None = None
        self._loading = threading.Lock()

    def at(self, revision: int) -> Names:
        if (known := self._latest) and known.revision == revision:
            return known
        with self._loading:  # One request reads, and the others find it afterwards.
            if (known := self._latest) and known.revision == revision:
                return known
            names = Names(revision, self._read(revision))
            if known is None or known.revision < revision:
                self._latest = names
            return names

    def _read(self, revision: int) -> list[tuple[str, Name]]:
        title = localized_titles.c
        with available(), self._engine.begin() as db:
            rows = db.execute(select(title.item_key, title.source, title.title_zh_cn, title.title_en).where(
                title.from_revision <= revision, or_(title.to_revision.is_(None), title.to_revision > revision))).all()
        return [(row.item_key, Name(*row[1:])) for row in rows]
