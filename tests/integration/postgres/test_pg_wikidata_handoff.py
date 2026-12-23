"""The two files documented for Wikidata, from import to a recommendation. Both works in them are invented."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.catalog.approval import approve
from app.catalog.importer import import_records
from app.catalog.permissions import NotPermitted
from app.catalog.presentations import import_presentations

DOCUMENT = (Path(__file__).parents[3] / "docs/agent/wikidata-adapter-handoff.md").read_text("utf-8")
_, WORK, SHOWN = re.findall(r"^```json\n(.*?)^```", DOCUMENT, re.MULTILINE | re.DOTALL)
WORK, SHOWN = (json.dumps(json.loads(example), ensure_ascii=False).encode() for example in (WORK, SHOWN))
KEY = json.loads(WORK)["item_key"]


def test_the_documented_files_get_a_work_recommended_by_its_genre(shop, browser, helpers):
    # The presentation has to come second.
    early = import_presentations(shop.engine, [SHOWN], strict=True)
    assert (early.written, [r.reason for r in early.rejected]) == (False, ["not_imported"])

    assert import_records(shop.engine, [WORK], strict=True).written
    assert import_presentations(shop.engine, [SHOWN], strict=True).inserted == 1
    retrieved = datetime(2027, 1, 15, 3, tzinfo=timezone.utc)
    assert shop.sql("SELECT source, external_id, url, license, retrieved_at FROM media_sources") == [
        ("wikidata", "Q900001", "https://www.wikidata.org/wiki/Q900001", "CC0-1.0", retrieved)]
    assert shop.sql("SELECT original_title, original_language, release_year, retrieved_at FROM media_presentations") == [
        ("The Lighthouse Clock", "en", 2019, retrieved)]

    assert approve(shop.engine, items=[KEY], basis="invented for this test").refused == ()
    found = browser(shop.boot()).chat("想看悬疑电影，两小时以内")
    assert (found.status_code, helpers.keys(found)) == (200, [KEY])


def test_nothing_from_wikidata_gets_in_without_a_recorded_permission(shop):
    shop.sql("DELETE FROM source_permissions WHERE source = 'wikidata'", purge=True)
    for run, line in ((import_records, WORK), (import_presentations, SHOWN)):
        with pytest.raises(NotPermitted, match="wikidata has no permission for 'store'"):
            run(shop.engine, [line])
    assert shop.sql("SELECT (SELECT count(*) FROM media_items), (SELECT count(*) FROM media_presentations)") == [(0, 0)]
