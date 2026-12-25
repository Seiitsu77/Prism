"""Read-only Phase 4 coverage for the pinned local display bundle. No record output."""

import argparse
import hashlib
import json
import unicodedata
from collections import Counter

from . import bilingual_titles as bt
from . import wikidata as wd
from .title_pilot.audit import TITLES_SHA

TITLES = bt.RAW / "phase26b" / "titles-v1.json"
PLACEHOLDERS = {"暂无片名", "暂无译名", "暂无英文片名", "片名暂缺", "暂无中文片名",
                "title unavailable", "no title available", "n/a", "—", "-"}


def _usable(value):
    if value is not None and not isinstance(value, str):
        raise ValueError("invalid title field")
    text = bt.clean(value)
    return text if text and text.casefold() not in PLACEHOLDERS else None


def summarize(bundle, keys):
    if (not isinstance(bundle, dict) or set(bundle) != {"schema_version", "source", "snapshot", "items"}
            or type(bundle["schema_version"]) is not int or bundle["schema_version"] != 1
            or bundle["source"] != "wikidata" or bundle["snapshot"] != bt.SNAPSHOT
            or not isinstance(bundle["items"], list)):
        raise ValueError("unexpected display bundle")
    seen = set()
    counts = Counter(both=0, cn_only=0, en_only=0, missing=0, en_han=0, en_han_without_cn=0)
    for row in bundle["items"]:
        if not isinstance(row, dict) or set(row) != {"item_key", "title_zh_cn", "title_en"}:
            raise ValueError("unexpected title record")
        key = row["item_key"]
        if not isinstance(key, str) or key not in keys or key in seen:
            raise ValueError("unexpected or duplicate title key")
        seen.add(key)
        cn, en = _usable(row["title_zh_cn"]), _usable(row["title_en"])
        if cn:
            counts["both" if en else "cn_only"] += 1
        else:
            counts["en_only" if en else "missing"] += 1
        # A Han character flags a review, not a determination of the title's language.
        if en and any(unicodedata.name(ch, "").startswith(("CJK UNIFIED IDEOGRAPH",
                                                          "CJK COMPATIBILITY IDEOGRAPH")) for ch in en):
            counts["en_han"] += 1
            counts["en_han_without_cn"] += int(not cn)
    if seen != keys:
        raise ValueError("incomplete title key set")
    english = counts["both"] + counts["en_only"]
    fallback = len(keys) - counts["missing"]
    return dict(counts, total=len(keys), en_limit=english, cn_fallback_limit=fallback,
                missing_en=len(keys) - english, en_without_flag=english - counts["en_han"],
                cn_fallback_without_flag=fallback - counts["en_han_without_cn"])


def audit():
    keys = bt.catalog_keys()  # Verify v4 digest, revision, unique keys and size first.
    raw = TITLES.read_bytes()
    if hashlib.sha256(raw).hexdigest() != TITLES_SHA:
        raise ValueError("unexpected display bundle checksum")
    return summarize(json.loads(raw, object_pairs_hook=wd.distinct_keys), keys)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-local", required=True, action="store_true",
                        help="run only with current permission for this local aggregate audit")
    parser.parse_args()
    try:
        print(json.dumps(audit(), sort_keys=True))
    except (OSError, ValueError, RecursionError):
        parser.error("unable to verify pinned catalog and display bundle")
