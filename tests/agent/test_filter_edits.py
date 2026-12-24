"""Explicit local filter changes. No model, network, or persistent feedback."""
import pytest

from app.agent.filter_edits import canonical_edit
from app.agent.hybrid import HybridIntentParser
from app.agent.intents import IntentContext, SearchIntent
from app.agent.rules import RuleIntentParser
from app.schemas import make_filters

MOVIE = IntentContext(make_filters("movie", ["喜剧"], 105), ("山间信号",), ("动作", "历史"))
ANIME = IntentContext(make_filters("anime", ["校园"], 13))


class NoCalls:
    def propose(self, *args):
        raise AssertionError("No model needed for this edit")


@pytest.mark.parametrize("parser", [RuleIntentParser(), HybridIntentParser(NoCalls())])
@pytest.mark.parametrize("ctx,text,change", [
    (MOVIE, "片长上限改为七十分钟，其余设置不变", {"max_minutes": 70}),
    (MOVIE, "Cap the runtime at 87 minutes", {"max_minutes": 87}),
    (ANIME, "总集数上限设为20集", {"max_episodes": 20}),
    (ANIME, "Set the episode limit to 10 episodes.", {"max_episodes": 10}),
    (MOVIE, "105分钟的限制取消", {"drop_limit": "max_minutes"}),
    (ANIME, "Drop my episode cap", {"drop_limit": "max_episodes"}),
    (MOVIE, "取消对历史片的排除", {"avoid": ("动作",)}),
    (MOVIE, "Stop excluding action movies.", {"avoid": ("历史",)}),
])
def test_single_change(parser, ctx, text, change):
    assert parser.parse(text, ctx) == SearchIntent(**change)


@pytest.mark.parametrize("text", [
    "请问片长上限改成65分钟合适吗？", "别把上限设为65分钟", "他说上限改为80分钟",
    "最多九十分钟，收藏第二部", "《取消对动作片的排除》", "换成恐怖片，不再排除动作片",
    "片长至少95分钟", "片长上限设为1.5小时", "最多60到100分钟", "片长上限设为0分钟",
    "上限改为12集", "集数上限改为30分钟", "只要2018年以后，上限改为95分钟",
    "取消对犯罪片的排除", "移除99分钟的限制", "Stop excluding mystery movies",
    "If I say drop the runtime limit, what happens?", "template: cap the runtime at 85 minutes",
])
def test_no_partial_rewrite(text):
    assert canonical_edit(text, MOVIE) == text
