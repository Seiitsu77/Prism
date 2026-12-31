# `b3a061a` 旧列表停用方案前端兼容性评审

参考来源：`git show b3a061a:docs/agent/past-lists-frontend.md`（**只读核对**，本轮不改 `contracts/`、不改 HTTP 协议；后端尚未实施，本文仅记录模拟响应兼容评估与前端防御修改）。

## 1. 四项语义变化的兼容性评审

| # | 语义变化（来自 `b3a061a`） | 前端当前风险与处理结论 | 兼容性 |
| --- | --- | --- | --- |
| 1 | **同 `snapshot_id`、`state_version` 不变，`items` 变为空列表** | 旧版 `applySessionState` 先覆盖 `sessionRef.current` 再比对 `snapshot_id`，导致快照变更判断永假；且 `items.length === 0` 时未清理 `observedItemsRef` / `displayEntries`。**已修复**：先保存旧快照，在 `snapshotChanged`、`sameSnapshotEmptied` 或显式撤权时中止在途请求、清空旧理由并按需关闭非搜索来源的旧详情；空状态补充中性「重新推荐 / Recommend again」按钮（动漫 HTTP 空无筛选保留 `anime-preparing`）。 | 兼容（需配合前端修复） |
| 2 | **幂等重放不再总是原响应**（`POST /api/v2/chat` 同键同载荷返回 `200`，不重复写入，但去掉停用作品并替换 `reply`） | 前端不按 `reply` 文案推断业务状态，重放 `200` 经 `applySessionState` 同步最新 `items: []` 与 `feedback`，不重复计入本地反馈；`409 IDEMPOTENCY_CONFLICT` 维持禁止自动重发。若后端改用 `409 STALE_STATE`，前端也可走既有刷新提示，但会丢失“首次请求已成功”的语义；建议优先采用 `200` 裁剪重放并补充英文 `reply`。 | 兼容（建议保留 200 并补英文提示） |
| 3 | **`active_events[].title` 变为空字符串 `""`**（保留收藏/喜欢/看过记录与 `event_id` 撤销） | 原代码两处缺陷：1）`DashboardView.tsx` 近期记录传入空串导致出现 `已收藏《》` / `Saved “”`；2）`LibraryDrawer.tsx` 回退为 `作品详情暂未同步` 且优先读取内存 `observedItemsMap` 中的旧片名/片长。**已修复**：`ev.title === ''` 时将 `item_key` 记入撤权集合并仅定向清理该条目；空片名改用中性文案 `作品暂时不能展示` / `Title temporarily unavailable` 与 `已收藏一部作品` / `Saved a title`，绝不输出空书名号/空引号，计数与 `event_id` 撤销保留。 | 兼容（需配合前端修复） |
| 4 | **`POST /api/v2/feedback` 扩大返回 `404 ITEM_UNAVAILABLE`** | 原 `DashboardView.describeError` 将 404 显示为「当前列表已失效，请重新同步」并提供「刷新当前列表」；刷新读取到空列表后，配合第 1、3 项修复即可即时清除停用作品。不自动重试、不借用其他快照，正常 `422 INVALID_REQUEST` 与撤销不受影响。 | 兼容 |

## 2. 旧片名如何从四处撤下

| 位置 | 撤下机制 | 误删保护 |
| --- | --- | --- |
| **内存缓存**（`observedItemsRef` / `observedItemsMap`、`displayEntries`、`explanationData`） | `applySessionState` 收到 `ev.title === ''` 或同快照由非空变空时，定向剔除对应 `item_key`；从 `movieLookupKeySignature` 排除撤权键，并在 `lookupPresentations.then(...)` 返回时二次过滤，防止迟到查询复活旧片名；同时中止在途理由/看点请求并递增 `explanationSeqRef`。 | 仅标记明确撤权或同快照被清空的键；**来自其他健康快照且 `title` 非空的历史收藏绝不清理**；正常空搜索不触发撤权逻辑；后端重新放行并返回非空片名/条目时自动移出撤权集合。 |
| **片库抽屉**（`LibraryDrawer`） | `libraryEntries` 对撤权键强制置 `item: undefined`、`title: ''`；收藏/喜欢/活动列表不再展示旧片名、旧片长（如 `103 min`）与旧「查看详情」按钮，保留中性占位与可用「撤销」按钮。 | 正常历史收藏继续显示标题、片长与详情入口。 |
| **详情抽屉**（`ItemDetailDrawer`） | 当打开的详情项被明确撤权，或非搜索来源的详情所属快照已变更/清空时，立即清空理由并关闭抽屉。 | **仅从全片库搜索打开的正常详情不会被快照变更或空列表误关**（除非该作品键本身收到明确撤权）。 |
| **聊天消息**（`AssistantPanel`） | 本轮不篡改已发送的历史纯文本聊天记录（且 `b3a061a` 也注明“旧消息可以不处理”）；重放请求返回的新 `reply` 会直接替换渲染，点击历史纯文本 `《片名》` 仍仅走全片库候选搜索，不会打开本地过期缓存详情。 | 避免前端擅自解析或改写自然语言原文。 |

## 3. 限制与未联调说明

- 本评审与 [phase6aCacheRegression.test.tsx](../../frontend/src/test/phase6aCacheRegression.test.tsx) **仅基于前端模拟 HTTP 响应验证兼容性**。
- **后端 `b3a061a` 停用语义尚未实施**，本文不宣称已完成真实后端联调。
- 如产品后续需要区分「筛选无结果」与「来源已停用」，建议在契约层另行评审可选字段（例如列表清空原因枚举），前端不猜测错误文案或 `reply` 正文。
