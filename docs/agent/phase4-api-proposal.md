# Phase 4 接口提案：展示语言、片名搜索、搜索喜欢、推荐解释

更新于 2026-12-25，分支 `feature/agent-backend`，需要数据库迁移 `0008`。**后端已实现，等待契约评审。** `contracts/` 没有改动，没有合并和部署。评审通过前，前端不要依赖这些字段。

所有新字段都是可选的。旧前端不发送它们时，请求和响应与以前逐字相同，`contracts/flow.json` 仍然通过。

| 方法与路径 | 变化 |
|---|---|
| `POST /api/v2/recommend`、`POST /api/v2/chat` | 请求可带 `locale`，响应可带 `display` |
| `GET /api/v2/session`、`POST /api/v2/feedback` | 响应可带 `display` |
| `POST /api/v2/search` | 新增 |
| `POST /api/v2/feedback` | 新增一种请求：来自搜索的喜欢 |
| `POST /api/v2/explanations` | 新增 |

## 展示语言

`locale` 是 `"zh-CN"` 或 `"en"`，其他值返回 422。规则见 [display-language.md](display-language.md)。

```
POST /api/v2/recommend
{"request_id": "r2", "state_version": 1, "filters": {"domain": "movie", "themes": []}, "limit": 10, "locale": "en"}

200
{"state_version": 2, "snapshot_id": "s…", "filters": …, "items": […], "display": {"locale": "en", "policy": "movie-title-1"}}
```

- **响应里有 `display` 才表示已生效。** 没有它，就是后端不支持（例如使用自带目录），前端**不能**自己删掉或重排列表里的作品。
- **会话会记住语言。** 之后的请求可以省略 `locale`，对话、按键、撤销和重排都沿用。没有指定过语言的会话与以前完全一样。
- **切换语言**：用当前的筛选条件再请求一次 `/recommend`，带上新的 `locale`。这会产生新的快照和版本，反馈、筛选和排除项都保留。
- **旧页面的写入会冲突**：切换前的 `state_version` 返回 409 `STALE_STATE`，与现有规则相同。
- **升级前的会话**没有 `display`，仍显示原来的片名。前端看到缺少 `display`，就按上一条的方法明确刷新一次。旧快照不重写。
- 只是反问的回答不产生新列表，所以也不切换语言。

## 片名搜索

```
POST /api/v2/search
{"query": "回声", "domain": "movie", "locale": "zh-CN", "limit": 10, "cursor": null}

200
{"search_id": "q…", "expires_in": 900,
 "items": [{"item_key": "movie:wikidata:Q900001", "title": "回声", "release_year": 1987, "minutes": 90}],
 "next_cursor": null}
```

| 字段 | 规则 |
|---|---|
| `query` | 去掉首尾空白后 1 至 100 个字符 |
| `limit` | 1 至 20 |
| `cursor` | 上一页的 `next_cursor`，只能用于相同的 `query`、`domain` 和 `locale`，否则 422 |
| `items` | 电影带 `minutes`，动漫带 `episodes`，未知时为 `null` |
| `search_id`、`expires_in` | 喜欢其中一部时的凭据和有效秒数。没有结果时都是 `null` |

- **搜得到的就是能推荐的**：已审核、来源有许可、在这种语言里有可展示的片名。与列表用同一套规则，每次请求重新核对。
- **中英文名都能匹配**，显示的是所选语言的片名。忽略大小写、重音、全角半角、空格和标点。
- **排序**：全名相同、开头相同、包含，依次在前。同一级按作品键排，每次顺序一样。同名电影靠年份区分。
- **不改变会话**：快照、筛选、`state_version` 和偏好都不变，也不影响助手刚提出的建议。没有会话时，有结果才建立一个，因为凭据要属于某个会话。
- **搜索结果的顺序不是推荐列表的序号。** 对话里的“第二部”始终指推荐列表。
- 每页各有一个 `search_id`，只对这一页的作品有效。
- 日志只有频道、语言、条数和耗时。搜索词不保存。

## 来自搜索的喜欢

```
POST /api/v2/feedback
{"event_id": "e7", "state_version": 2, "action": "like", "item_key": "movie:wikidata:Q900001", "search_id": "q…"}
```

响应与其他反馈相同。撤销时引用响应里的 `event_id`。

- `search_id` 代替 `snapshot_id`，两个都带返回 422。只允许 `like`，其他动作仍然要求 `snapshot_id`。
- 保留当前筛选、语言和条数，重新生成推荐。会话还没有列表时，建立该作品所在频道的列表。

按这个顺序核对，前一项不过就不看后一项：

| 核对 | 不通过时 |
|---|---|
| 相同的 `event_id` 是否处理过 | 内容相同返回原响应，不重复计数。内容不同返回 409 `IDEMPOTENCY_CONFLICT` |
| `state_version` 是当前版本 | 409 `STALE_STATE` |
| 搜索属于本会话，且没有过期 | 404 `SEARCH_NOT_FOUND`（新错误码） |
| 作品在那一页结果里 | 422 `INVALID_REQUEST` |
| 作品仍然上架、有许可、有可展示的片名 | 404 `ITEM_UNAVAILABLE`（新错误码） |

最后两类情况在提交前**再核对一次**，并锁住相关记录：核对之后才发生的撤下，要等这次写入结束。会话存在内存里时没有这把锁，只在提交前一刻核对。

**没有沿用推荐快照的外键。** 事件表新增 `search_id`，用外键指向 `search_hits`。数据库保证每个事件只有一个来源，而且作品确实在那次搜索的结果里。

## 推荐解释

```
POST /api/v2/explanations
{"snapshot_id": "s…", "item_key": "movie:wikidata:Q900002"}

200
{"snapshot_id": "s…", "item_key": "movie:wikidata:Q900002", "category": "preference",
 "reasons": [
   {"kind": "preference", "reference": {"item_key": "movie:wikidata:Q900001", "title": "回声"},
    "evidence": [{"field": "genres", "values": ["科幻"]}, {"field": "creators", "values": []}]},
   {"kind": "filters", "reference": null, "evidence": [{"field": "max_minutes", "values": [120]}]}
 ]}
```

`category` 是最主要的一类：`preference`、`filters`、`exploration`，或 `none`（依据不足，请不要写个人化的理由）。`reasons` 里各类分开：

| `kind` | 什么时候有 | `evidence` |
|---|---|---|
| `preference` | 这部作品的分数来自用户喜欢的某一部 | 见下表。`reference` 是那一部，没有可展示的片名时为 `null` |
| `filters` | 用户设了条件 | `themes`、`max_minutes` 或 `max_episodes`、`avoided`（已排除的类型） |
| `exploration` | 还没有可参考的喜欢，列表对所有人一样 | `genres`、`decade` |
| `diversity` | 为了多样，它排在了更接近喜好的作品前面。只有 `structured_mmr` 会出现 | 空 |

| 偏好依据 | `values` | 建议文案 |
|---|---|---|
| `genres` | 共同的类型 | 都有科幻元素 |
| `creators` | 总是空 | 有共同的主创。**不要写“同一导演”**，数据里没有职务 |
| `studios`、`series` | 总是空 | 有共同的制作方，同属一个系列 |
| `release_year`、`minutes` | `[这一部, 参照的那一部]` | 年代接近、片长接近。只在相差 3 年、10 分钟以内，**并且还有其他依据时**才出现 |
| `labels` | 共同的标签 | 动漫，以及 `labels` 策略 |

- **理由是重新算出来的，没有模型参与。** 用这份快照记录的目录版本、筛选和当时的喜欢再算一次，分数对不上就不给个人化理由。策略版本与现在不同的旧列表也不给。
- **参照的是哪一部，由推荐模块说明**（`Explanation.reference_key`）。后端只核对它仍是有效的喜欢。只认逐一核对过的证据版本，目前是 `structured-evidence-1` 和 `structured-evidence-2`。版本为空、较旧或不认识时，不给个人化理由，启动时记一条警告，列表和排序不受影响。
- **只解释当前列表。** 更早的快照返回 409，提示刷新，所以撤销、换语言之后不会拿到上一页的理由。
- 参照的那部电影已撤下或没有许可时，整条偏好理由都不返回。
- 不写入任何内容，也不建立会话。

| 情况 | 响应 |
|---|---|
| 快照不存在，或属于别的会话 | 404 `SNAPSHOT_NOT_FOUND` |
| 快照不是当前的 | 409 `STALE_STATE` |
| 作品不在这份列表里 | 422 `INVALID_REQUEST` |
| 作品现在不能展示 | 404 `ITEM_UNAVAILABLE` |

## 先确认再应用

没有接口变化。用户说“今天有点累”，助手答“那今晚咱们看点轻松的吧。想看 90 分钟以内的喜剧吗？”，`state_version` 不变。**下一条消息**是“好”“可以”之类的单纯同意，才执行这次搜索。

- 任何其他写入都会使建议失效，包括点按钮。隔了一条别的消息再说“好”也不会执行。
- “如果我很累呢”“我朋友有点累”“我不累”不算。“今天有点累，想看喜剧”直接搜索。
- 三种解析模式的行为相同，都由固定规则判断，不问模型。

## 请评审的问题

1. **动漫不受展示语言影响。** 目前没有动漫的双语片名，英文界面会显示目录里的原标题。是否接受，还是英文界面先隐藏动漫频道？
2. `display` 是否写进契约的四个现有响应，`policy` 是否需要暴露给前端。
3. 两个新错误码 `SEARCH_NOT_FOUND`、`ITEM_UNAVAILABLE` 是否接受。
4. 凭据 15 分钟有效、每页最多 20 条是否合适。
5. 搜索可以匿名调用，**公开部署前需要限流**，额度由项目负责人决定。
6. 解释接口的文案由前端按 `field` 组织，后端不返回句子。是否同意。
