"""Explicit cross-worktree compatibility test. Entirely fictional data."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ml.title_pilot import cases, local, pipeline
from tests.ml.test_title_local import BAD_TEXT, OK_TEXT, isolated_batch


def main():
    # Use the same backend code as check-model. Never modify a real permission log.
    sys.path.insert(0, str(local.CLAUDE))
    from app.catalog.model_use import Plain, decide_use
    from app.catalog.title_review import TitleReview, USES_LOG
    from pydantic import TypeAdapter, ValidationError

    validator = TypeAdapter(Plain)
    for name in OK_TEXT:
        assert validator.validate_python(name) == name
    for name in BAD_TEXT:
        try:
            validator.validate_python(name)
        except ValidationError:
            continue
        raise AssertionError("Plain rules changed")
    frozen, first, final = isolated_batch()
    titles = dict(schema_version=1, snapshot=cases.SYNTHETIC, source="wikidata", items=[
        dict(item_key=row["case_id"], title_en=row["input"]["title_en"],
             title_zh_cn=row["accepted"][0] if row["accepted"] else None)
        for row in frozen["cases"]])
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        decide_use(folder / USES_LOG, source="wikidata", snapshot=cases.SYNTHETIC, provider="ollama",
                   use="local_inference", allowed=True, basis="Synthetic test", decided_by="Test fixture")
        review = TitleReview(folder, json.dumps(titles).encode(), synthetic=True)
        for result, count in ((first, 19), (final, 199)):
            file = review.candidates(cases.compact(pipeline.review(result)).encode())
            entries = list(review.entries(file))
            assert len(entries) == count
            assert all(entry.status in {"pending", "abstained"} for entry in entries)
        assert sum(e.status == "abstained" for e in entries) == 1
    print("Claude Plain and TitleReview OK: 19/20 and 199/200 reviewable, 1 hidden character isolated.")


if __name__ == "__main__":
    main()
