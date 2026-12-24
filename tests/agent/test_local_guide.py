"""docs/agent/local-real-catalog.md must not drift away from the import plan, whose commands are carried out in tests."""
import json
import re
from pathlib import Path

from app import telemetry
from app.agent import local_model
from app.config import PERSONALIZATION, Settings

DOCS = Path(__file__).parents[2] / "docs/agent"


def commands(name):
    text = (DOCS / name).read_text("utf-8")
    return [block.strip() for block in re.findall(r"^```powershell\n(.*?)^```", text, re.MULTILINE | re.DOTALL)]


GUIDE, PLAN = commands("local-real-catalog.md"), commands("wikidata-import-plan.md")


def test_real_films_are_only_brought_in_as_the_plan_says():
    changes = [line for line in GUIDE if re.search(r"-m app\.db (allow|import|approve|import-presentations) ", line)]
    assert len(changes) == 4 and {*changes} <= {*PLAN}
    assert {line for line in GUIDE if "Sha = " in line} == {line for line in PLAN if "Sha = " in line} != set()
    assert "--use store display --basis" in changes[0] and not any("review" in line for line in GUIDE)


def test_every_block_is_one_command_and_every_setting_exists():
    assert all("\n" not in line for line in GUIDE)
    chosen = re.findall(r"PRISM_PERSONALIZATION = '(\w+)'", "\n".join(GUIDE))
    assert chosen and {*chosen} <= {*PERSONALIZATION}


def test_the_guide_to_the_hybrid_parser_fits_the_code():
    text, blocks = (DOCS / "hybrid-intents.md").read_text("utf-8"), commands("hybrid-intents.md")
    assert all("\n" not in block for block in blocks)
    [warm] = [block for block in blocks if "/api/generate" in block]
    assert f"http://{local_model.HOST}:{local_model.PORT}/api/generate" in warm
    body = json.loads(re.search(r"-Body '(.+)'$", warm)[1])
    assert body == {"model": local_model.MODEL, "keep_alive": local_model._KEEP, "options": {"num_ctx": local_model._CONTEXT}}
    assert not any(re.search("ollama (run|pull)", block) for block in blocks)
    assert Settings.from_env({"PRISM_INTENT_MODE": re.search(r"PRISM_INTENT_MODE = '(\w+)'", text)[1]}).intent_mode == "hybrid"
    line = json.loads(re.search(r"```json\n(.+)\n```", text)[1])
    assert {*line["totals"]} == {*telemetry._routes._counts}
