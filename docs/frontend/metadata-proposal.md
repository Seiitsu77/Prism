# 契约扩展提案：作品展示元数据（Metadata Proposal）

状态：**提案中（仅前端文档，未修改 `contracts/` 或后端代码）**

## 背景
当前 Prism v2 契约的推荐项（`items[]`）仅提供：

```json
{
  "item_key": "movie:demo:1",
  "title": "倒数第七步",
  "score": 0.9,
  "evidence": ["心理博弈"],
  "minutes": 100
}
```

在 Phase 2.1 中，前端已完成媒体卡片、详情抽屉（`ItemDetailDrawer`）与个人片库抽屉（`LibraryDrawer`）的展示框架，并遵循「**不发明后端字段、不展示虚假信息**」原则：
- 在真实 HTTP 模式下，若后端未返回扩展元数据，前端仅渲染实际字段（标题、集数/片长、推荐依据、收藏/喜欢态）并展示本地缺省海报占位与不可用提示。
- 仅在 `mock` 演示模式下挂载独立的合成展示模型（`frontend/src/presentation/mediaMetadata.ts`）。

## 建议的可选扩展字段（向后兼容）

建议后续在 `items[]` 中按需附加（或通过可选查询参数如 `?include=metadata` 或详情端点 `GET /api/v2/items/{item_key}` 返回）：

| 字段 | 类型 | 适用频道 | 说明 |
| --- | --- | --- | --- |
| `localized_title` | `string \| null` | 全部 | 本地化展示标题；缺失时回退服务端 `item.title` |
| `original_title` | `string \| null` | 全部 | 原文标题（如英文/日文标题），用于多语言作品辨识 |
| `release_year` | `number \| null` | 全部 | 发行/上映年份（整数） |
| `release_label` | `string \| null` | 全部 | 可选发行时间标签（如 `2024 年秋季`） |
| `runtime_minutes` | `number \| null` | 电影 | 电影片长兜底字段（优先使用服务端 `item.minutes`） |
| `description` | `string \| null` | 全部 | 经审核的作品简介（纯文本，不含 HTML） |
| `genres` | `string[]` | 全部（电影重点强调） | 作品类型列表（如 `["悬疑", "惊悚"]`） |
| `themes` | `string[]` | 全部（动漫重点强调） | 主题标签列表（如 `["心理博弈"]`） |
| `series_info` | `string \| null` | 动漫（未来含剧集） | 连载/形态说明（如 `原创季番 · 已完结`） |
| `poster_url` | `string \| null` | 全部 | 经授权且同源/可信 `https://` 托管的海报 URL；缺失或加载失败时前端自动回退本地占位图 |
| `poster_alt` | `string \| null` | 全部 | 海报无障碍替代文本 |
| `metadata_source` | `string \| null` | 全部 | 元数据来源名称（如经批准的片库适配器名），用于诚实署名 |
| `metadata_attribution` | `string \| null` | 全部 | 可选来源署名说明文本（纯文本） |

### 决策动作（可选后续评估）
Phase 2.3D 中的「就看这个」（Choose this）当前为**纯本地内存原型**，不依赖任何新接口。若后续需跨刷新/跨设备记录用户最终决定，建议独立评审新动作或只读列表接口，**切勿将其混入 `like` 或 `watched` 反馈事件**。

### 个人片库（Library）增强建议
当前 `GET /api/v2/session?include=feedback` 返回 `saved_item_keys`、`liked_item_keys` 与 `active_events`（含 `title`）。若后续允许用户**跨会话刷新后直接查看片库完整卡片或点击进入详情**，建议评估：

1. 在 `GET /api/v2/library`（或 `feedback` 扩展）中返回收藏/喜欢作品的只读摘要列表（`item_key`、`domain`、`title`、`poster_url?`、`episodes?`/`minutes?`、`release_year?`）。
2. 当某作品历史反馈的 `active_events` 被保留且含 `title` 时，前端已可直接展示标题；若仅存在 `item_key`，前端目前仅显示中性占位「作品详情暂未同步」。

### 安全与版权约束
- `poster_url` 须仅指向经批准/授权的资产来源，禁止后端或前端抓取未经授权的第三方海报。
- 推荐排序分数 `score` 仅用于服务端内部排序，前端不会将其渲染为用户评分或匹配百分比。
- `description` 须以纯文本返回并由前端按文本节点渲染，防止 XSS。

## 兼容策略
- 所有新增字段均为**可选字段**；缺失时前端已有完善的加载态与缺省回退。
- 不改变既有 `contracts/flow.json` 六步基准测试响应。
