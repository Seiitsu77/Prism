"""Comparing names as people write them. No storage and no packages, so every part of the application can use it."""
from __future__ import annotations

import unicodedata


def folded(text: str) -> str:
    """What two spellings of a title have in common: neither case, accents, spaces nor punctuation count.

    A title without a single letter or digit, such as "$", keeps its signs.
    """
    plain = "".join(c for c in unicodedata.normalize("NFKD", text).casefold() if not unicodedata.combining(c))
    return "".join(filter(str.isalnum, plain)) or "".join(plain.split())
