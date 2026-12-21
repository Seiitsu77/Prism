# 契约扩展提案：反馈状态同步

状态：**仅提案，未实现**。提出方 feature/agent-backend，2026-12-21。需契约负责人与前端确认后，才会修改 `contracts/`。

## 要解决的问题

现有响应只有 `filters` 和 `items`，前端拿不到反馈状态，因此：

1. 刷新页面后，收藏和喜欢的高亮、可撤销的操作记录全部丢失。
2. 在对话里说“第一部收藏一下”，响应只有 `event_id`，前端不知道是哪部作品、什么动作，卡片不会高亮。
3. 在对话里说“撤销”，响应同样只有 `event_id`。前端无法得知撤销了哪一条，原作品仍然高亮，还会给这条撤销记录配上“撤销”按钮，点击必然失败。

## 提案

四个接口都接受可选查询参数 `include=feedback`。带上它时，成功响应多一个 `feedback` 对象。不带时，响应与现在完全相同。

```
GET  /api/v2/session?include=feedback
POST /api/v2/chat?include=feedback
```

```json
{
  "state_version": 4,
  "snapshot_id": "s4",
  "filters": { "domain": "movie", "themes": ["心理博弈"], "max_minutes": 120 },
  "items": [
    { "item_key": "movie:demo:1", "title": "倒数第七步", "score": 0.9, "evidence": ["心理博弈"], "minutes": 100 }
  ],
  "feedback": {
    "saved_item_keys": ["movie:demo:1"],
    "liked_item_keys": [],
    "active_events": [
      { "event_id": "e1", "action": "save", "item_key": "movie:demo:1", "title": "倒数第七步", "state_version": 3 },
      { "event_id": "e2", "action": "watched", "item_key": "movie:demo:2", "title": "弈局尽头", "state_version": 4 }
    ]
  }
}
```

| 字段 | 类型 | 含义 |
|---|---|---|
| `saved_item_keys` | 字符串列表 | 当前处于收藏状态的作品，去重，含所有频道 |
| `liked_item_keys` | 字符串列表 | 当前处于喜欢状态的作品，去重，含所有频道 |
| `active_events` | 对象列表 | 仍然有效的反馈，从旧到新。最后一条就是对话里说“撤销”会取消的那条 |
| `active_events[].action` | `watched` `save` `like` `skip` | 不会出现 `undo` |
| `active_events[].title` | 字符串 | 反馈时的标题。看过的作品会离开 `items`，没有它就无法显示操作记录 |
| `active_events[].state_version` | 整数 | 该反馈写入后的版本 |

## 规则

- `feedback` 是完整状态，不是增量。前端整体替换本地记录，不做合并。
- 它与同一响应的 `state_version` 一致，沿用“忽略较旧响应”的规则。
- 没有反馈时三个列表都为空，字段不省略。
- 已撤销的反馈和撤销操作本身都不列出。若响应的 `event_id` 不在 `active_events` 中，说明它是一次撤销，不应显示撤销按钮。
- 同一作品可能被收藏两次，产生两条事件。全部撤销后才会从 `saved_item_keys` 移除。
- 重复请求返回首次处理时的 `feedback`，与现有幂等规则一致。
- 只包含当前会话的数据。错误响应不含 `feedback`。

## 兼容性

| 组合 | 结果 |
|---|---|
| 旧前端 + 新后端 | 不带参数，响应不变，`contracts/flow.json` 仍逐字一致 |
| 新前端 + 旧后端 | 参数被忽略，响应没有 `feedback`，前端退回本地记录 |
| 新前端 + 新后端 | 使用服务端状态 |

第二行已验证：当前后端收到 `?include=feedback` 时正常返回，响应不变。

## 考虑过的其他方案

- **默认返回新字段**：前端更省事，但会让双方逐字比对 `flow.json` 的测试失败，等于改动现有契约。
- **单独的 `GET /feedback`**：每次写入后要多请求一次，两个响应的版本还可能不一致。
- **只返回收藏和喜欢的键**：能恢复高亮，但撤销入口和操作记录仍然丢失。

## 实现影响

- **后端**：事件记录增加标题和版本，响应按参数附加 `feedback`。不影响引擎接口。
- **前端**：用 `feedback` 替换本地推导的收藏、喜欢和操作记录。
- **ML**：无。

## 验收条件

1. 不带参数时，`flow.json` 六步响应逐字一致。
2. 对话收藏后，`saved_item_keys` 立即包含该作品；刷新后仍然包含。
3. 对话撤销后，目标事件从 `active_events` 消失，对应高亮取消。
4. 切换频道后，另一频道的收藏仍在列表中。
5. 重复请求返回相同的 `feedback`；其他会话看不到这些数据。
6. “怎么撤销？”这类消息前后，`feedback` 完全相同。

## 需要确认

1. 是否接受 `include=feedback` 这种按需返回的方式。
2. 长会话的 `active_events` 是否需要上限。建议先不设，多实例部署前再定。
3. 是否同时统一撤销目标无效时的错误。后端现在返回 422 `INVALID_REQUEST`，前端按 404 `EVENT_NOT_FOUND` 处理，双方不一致。建议采用前端的写法，因为专用错误码更明确，确认后由后端修改。

不在本提案内：历史对话气泡的恢复。它涉及保存对话原文，需要先定隐私和保留期限。
