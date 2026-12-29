"""docs/agent/phase5-examples.json: requests and what the server really answers, for whoever builds a page on it.

It is written by this test, from an invented catalogue and with names in place of random ones. After a wanted change:
PRISM_WRITE_EXAMPLES=1 python -m pytest tests/integration/postgres/test_pg_examples.py
"""
import json
import os
from pathlib import Path

import pytest

from app.catalog.serving import PostgresCatalog
from app.errors import StorageUnavailable
from tests.integration.evidence import stand_in
from tests.integration.postgres.replay import application, stock

EXAMPLES = Path(__file__).parents[3] / "docs/agent/phase5-examples.json"
MOVIES = {"domain": "movie", "themes": []}


class Recorder:
    """A browser that writes down what it sends and gets."""

    def __init__(self, http):
        self.http, self.state, self.examples, self.sent = http, {"state_version": 0, "snapshot_id": None}, [], 0

    def send(self, about, path, body, changes=True):
        response = self.http.post(f"/api/v2/{path}", json=body)
        self.examples.append({"about": about, "request": {"method": "POST", "path": f"/api/v2/{path}", "body": body},
                              "response": {"status": response.status_code, "body": response.json()}})
        if changes and response.status_code == 200:
            self.state = response.json()
        return response.json()

    def said(self, message):
        self.sent += 1
        return {"request_id": f"chat-{self.sent}", "state_version": self.state["state_version"], "domain": self.state.get("filters", MOVIES)["domain"],
                "message": message, "snapshot_id": self.state["snapshot_id"], "locale": "zh-CN"}

    def chat(self, about, message, path="chat"):
        return self.send(about, path, self.said(message))

    def explain(self, about, path="explanations"):
        body = {"snapshot_id": self.state["snapshot_id"], "item_key": self.state["items"][0]["item_key"]}
        return self.send(about, path, body, changes=False)


def conversation(http, outage):
    page = Recorder(http)
    page.chat("推荐：一句具体的建议，依据是命中的条件和时长", "推荐科幻或犯罪电影")
    page.chat("只换频道，主题保留", "换成动漫频道")
    page.chat("换回来", "换成电影频道")
    page.chat("事实问题，片库里没有。除了 reply，响应与上一次相同。include=agent 才有 agent", "复仇者联盟的最新电影是哪个", "chat?include=agent")
    page.chat("事实问题，片库里有。同样说明只代表片库", "星门守卫的最新电影是哪个", "chat?include=agent")
    page.chat("找片名：catalog_search 里是可以直接交给搜索的片名和频道。列表不变", "帮我找找回声湾的电影")
    page.chat("接着问：“它”是刚谈到的那一部，不在列表里也可以", "它多长")
    search = {"query": "回声", "domain": "movie", "locale": "zh-CN", "limit": 10}
    page.send("搜索：带 refine（可以为空对象）才有 facets", "search", search | {"refine": {}}, changes=False)
    page.send("搜索：再按类型筛选。facets 的 themes 和 years 仍是全部匹配的，total 是筛选后的", "search", search | {"refine": {"theme": "科幻", "max_length": 120}}, changes=False)
    page.chat("筛选过严：逐条试过，只说试出来的", "推荐60分钟以内的科幻电影")
    page.chat("放宽片长", "不限片长")
    feedback = page.send("喜欢第一部。记录在前，新列表在后", "feedback", {
        "event_id": "like-1", "state_version": page.state["state_version"], "action": "like", "item_key": page.state["items"][0]["item_key"],
        "snapshot_id": page.state["snapshot_id"]})
    page.explain("为什么推荐：comparison 只作对照，没有参与排序。prose.ranking 与 prose.viewing 要分开展示", "explanations?include=comparison&include=prose")
    page.send("撤销这次喜欢", "feedback", {"event_id": "undo-1", "state_version": page.state["state_version"], "action": "undo", "target_event_id": feedback["event_id"]})
    page.explain("撤销以后再问：不再提那部喜欢过的", "explanations?include=comparison&include=prose")
    page.send("旧列表的解释：409，刷新后再问", "explanations", {"snapshot_id": feedback["snapshot_id"], "item_key": feedback["items"][0]["item_key"]}, changes=False)
    last = page.said("第一部看过了")
    page.send("对话里的反馈：带 event_id，可以用它撤销", "chat", last)
    page.send("同一个请求重发：完全相同的响应，不会再记一次", "chat", last)
    page.chat("默认模式听得懂英文提问", "how long is the first one?")
    page.chat("默认模式听不懂英文指令，会如实说明，什么都不改", "sci-fi films under 120 minutes")
    outage()
    page.chat("片库读不出来：503，列表和条件都没有改动。不要当成空列表", "换成动漫频道")
    return page.examples


def test_the_examples_are_what_the_server_answers(shop, monkeypatch):
    from fastapi.testclient import TestClient
    stand_in(monkeypatch)

    def outage():
        def fail(*_, **__):
            raise StorageUnavailable()
        monkeypatch.setattr(PostgresCatalog, "candidates", fail)
    now = conversation(TestClient(application(stock(shop))), outage)
    text = json.dumps({"note": "由 tests/integration/postgres/test_pg_examples.py 生成，请勿手工修改。片库是虚构的，编号是测试用的固定值。", "examples": now},
                      ensure_ascii=False, indent=1) + "\n"
    if os.environ.get("PRISM_WRITE_EXAMPLES"):
        EXAMPLES.write_text(text, encoding="utf-8", newline="\n")
        pytest.skip("written")
    assert json.loads(EXAMPLES.read_text(encoding="utf-8"))["examples"] == now
