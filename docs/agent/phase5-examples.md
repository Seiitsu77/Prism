# 合成响应示例（给前端）

[`phase5-examples.json`](phase5-examples.json) 是 21 组可以直接复制的请求与响应。它们来自一次真实的 HTTP 运行：默认 `rules` 模式，临时 PostgreSQL，虚构的片库，没有模型。测试 `tests/integration/postgres/test_pg_examples.py` 会重放一遍并逐字比较，所以文件与服务不会不一致。

有意改变后重新生成（需要 `PRISM_TEST_DATABASE_URL`）：

```
PRISM_WRITE_EXAMPLES=1 python -m pytest tests/integration/postgres/test_pg_examples.py
```

文件里的 `s1`、`q1`、`e1` 是测试用的固定编号，真实服务给的是随机值，请不要解析。`reply` 是给人看的文字，会随版本改动，请不要按它判断状态。

## 按什么判断

| 情形 | 看哪里 |
|---|---|
| 列表是否改变 | `state_version` 和 `snapshot_id`。提问、找片名、听不懂的话都不会改变它们 |
| 要不要打开搜索 | 有 `catalog_search` 就用其中的 `query` 和 `domain` 发起搜索。没有这个字段就不用 |
| 这次能不能撤销 | 有 `event_id` 就可以 |
| 这次是怎样回答的 | `chat?include=agent` 才有 `agent`。`scope` 里 `catalogue` 表示依据片库，`needs_live_check` 表示要联网才能确认，`unknown` 表示片库里没有 |
| 空列表 | 200，`items` 为空，`reply` 说明原因：频道没有作品、都看过了，或条件过严。条件过严时只列出试过有结果的放宽办法 |
| 片库读不出来 | 503 `SERVICE_UNAVAILABLE`，原来的列表和条件都还在。不要显示成空列表 |
| 旧列表的解释 | 409 `STALE_STATE`，刷新后再问 |

解释里的 `reasons` 是排序依据。`comparison` 和 `prose.viewing` 没有参与排序，界面上请与 `prose.ranking` 分开。

## 与前端现有类型的差别

对照的是 `origin/feature/frontend` 的 `d922fd1`，只读了代码，没有改动也没有运行。

| 前端 `types/contract.ts` | 服务现在的字段 | 说明 |
|---|---|---|
| 搜索请求 `filters: {genres[], year, max_minutes, max_episodes}` | `refine: {theme, year, max_length}` | 一次一个类型。长度按频道理解：电影是分钟，动漫是集。发送 `filters` 会得到 422。前端目前只在 mock 模式发送它 |
| 搜索响应 `facets: {genres, years}` | `facets: {themes, years, total}` | 带 `refine` 才有，可以是空对象 |
| `total_count` | `facets.total` | 筛选后的总数，不只这一页 |
| 没有 | 对话响应的 `catalog_search: {query, domain}` | 可选 |
| 没有 | 对话响应的 `agent`，解释的 `comparison` 和 `prose` | 可选，带 `include` 才有 |

建议以服务的字段为准，在前端的 HTTP 客户端里转换。若更希望改服务的字段，请在契约评审时提出。
