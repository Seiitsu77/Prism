# Frontend 进展报告 · Phase 1.1（feature/frontend）

- **Branch**：`feature/frontend`
- **Assigned Scope**：`frontend/`, `docs/frontend/`（已通过 `python scripts/check_scope.py` 验证）
- **Dev Port**：`5173`（`frontend/vite.config.ts` 中 `strictPort: true`，已配置同源 `/api/v2` 开发代理）
- **Current Mode**：默认 `mock`；通过 `VITE_PRISM_API_MODE=http` 切换同源 `/api/v2` HTTP 联调

## 1. Phase 1.1 修复内容（集成回归修复）
1. **UUID 请求与事件标识**：新增 `frontend/src/utils/id.ts`（`crypto.randomUUID()`），全面替代顺序计数器 `reqCounterRef` / `evtCounterRef`；仅在可重试的瞬时错误（`503` / `NETWORK_ERROR`）下保留原请求载荷与原 UUID 进行重试。
2. **移除 `App.tsx` 中的夹具特判逻辑**：删除 `isCanonicalQ4`、硬编码 `max_episodes = 12`、`presetRequestId`、`completedFlowIds` 以及 `q1`/`q2`/`q3`/`q4`/`e1`/`e2` 特殊分支；手动切换频道统一保留 `themes` 并移除另一频道的集数/片长限制。
3. **统一生产与模拟环境的反馈状态机（修复 HTTP 模式）**：
   - 在 `App.tsx` 中统一根据服务端/模拟端返回的成功响应更新 `feedbackHistory`、`savedKeys`、`likedKeys` 与 `undoneEventIds`，修复此前 HTTP 模式下收藏/喜欢/撤销状态不更新的问题。
   - 对 `event_id` 去重，确保幂等重放不会重复记录或产生副作用。
   - `chat` 返回 `event_id` 时记为 `chat_event`，不臆测具体 `item_key` 或动作类型，不发明后端字段。
4. **撤销成功后移除/禁用撤销按钮**：操作记录列表、助手消息气泡及浮动 toast 在目标事件已撤销后均立即移除「撤销」按钮并显示「已撤销」状态；请求进行中禁用按钮防止连点；若服务端返回 `404 EVENT_NOT_FOUND` 则同步标记该事件不可撤销。
5. **明确区分 `IDEMPOTENCY_CONFLICT` 与 `STALE_STATE`**：
   - `IDEMPOTENCY_CONFLICT`（`409`）：显示「请求标识冲突，已阻止自动重试」，清空 `pendingRetry` 且不在错误横幅或助手消息中显示重试按钮，绝不自动重放冲突写入。
   - `STALE_STATE`（`409`）：显示「列表已过期，请刷新当前内容」，清空 `pendingRetry` 并引导调用 `GET /session`。
   - `SERVICE_UNAVAILABLE`（`503`）/ `NETWORK_ERROR`：保留原载荷与原 UUID 供用户点击重试。
6. **正常产品 UI 移除开发夹具与原始技术标识**：
   - 在普通产品界面（无论 mock 还是 http）中隐藏 `state_version`、`snapshot_id`、`item_key`、`event_id`、`SessionState` JSON 预览、`flow.json` 路径条及接口路径文案。
   - 卡片摘要改为面向用户的「动漫精选 / 电影精选」与集数/片长；顶部摘要改为「当前推荐 / 已收藏 / 已喜欢」；近期操作改为自然语言记录。
   - 开发用快捷指令、单次异常注入（含 `IDEMPOTENCY_CONFLICT 409`）、幂等重发验证、刷新/重置与状态 JSON 预览全部收敛至仅在 `mock` 模式下可见的「模拟工具」弹窗中；`http` 模式下完全不渲染该入口。
7. **主题常量解耦**：将 `AVAILABLE_THEMES` 移至 `frontend/src/constants/catalog.ts`，避免生产组件依赖 `src/mocks/`。
8. **隔离环境夹具整理**：`mockServer.ts` 仅在匹配 `/^e(\d+)$/` 时推进 `event_seq`，避免 UUID 尾号影响序列；新增 `idempotency_conflict_409` 单次故障注入用于回归测试。

## 2. 完整刷新恢复所需的 API 扩展说明（不自造字段）
当前契约 `GET /api/v2/session` 仅返回 `state_version`、`snapshot_id`、`filters`、`items`。因此**页面刷新后**：
- 可完整恢复当前频道、筛选项与推荐列表；
- **尚无法从后端恢复**先前已标记的「收藏（`saved`）」「喜欢（`liked`）」状态、近期操作历史、各事件可撤销状态以及历史对话气泡。

**建议后端在 Phase 2 评估的可选只读扩展（非阻塞）**：
1. 在 `GET /session` 中增加可选只读字段 `saved_item_keys: string[]` 与 `liked_item_keys: string[]`（或统一的当前用户活跃状态摘要），以便刷新后准确高亮卡片收藏/喜欢态。
2. 如需刷新后保留撤销入口与操作记录，可在 `GET /session`（或独立端点 `GET /session/events`）返回当前会话活跃事件列表：`{ event_id, action, item_key?, target_event_id?, state_version, undone }[]`。
3. 如需刷新后保留对话气泡，可评估增加可选的 `messages` 只读字段或独立 `GET /session/messages` 端点。

在后端明确契约前，前端严格遵循现有 `contracts/README.md`，不发明或读取任何未约定字段。

## 3. Files changed（本轮变更文件）
- **新增**：
  - `frontend/src/utils/id.ts`
  - `frontend/src/constants/catalog.ts`
  - `frontend/src/test/httpIntegration.test.tsx`
- **更新**：
  - `frontend/src/App.tsx`
  - `frontend/src/types/contract.ts`
  - `frontend/src/mocks/flowData.ts`
  - `frontend/src/mocks/mockServer.ts`
  - `frontend/src/components/HeaderBar.tsx`
  - `frontend/src/components/FilterBar.tsx`
  - `frontend/src/components/RecommendationCard.tsx`
  - `frontend/src/components/DashboardView.tsx`
  - `frontend/src/components/AssistantPanel.tsx`
  - `frontend/src/test/App.test.tsx`
  - `docs/frontend/progress.md`

## 4. Test results（测试与验证结果）
- **生产代码夹具残留检查**：`git grep` 确认 `frontend/src/`（排除 `mocks/` 与 `test/`）中无 `isCanonicalQ4`、`max_episodes = 12`、`reqCounterRef`、`evtCounterRef`、`q1..q4`、`e1..e2`。
- **`npm --prefix frontend test`**（Vitest）：**4 passed / 20 passed**
  - `src/test/mockServer.test.ts`（8 tests）：`contracts/flow.json` 逐字回放、跨频道同 ID 隔离、重复 `event_id` 幂等、冲突 `409`、缺失快照 `404`、参数越界 `422`、澄清不升版本、`503` 重试恢复、时长/集数严格过滤
  - `src/test/client.test.ts`（2 tests）：旧版本响应忽略、`http` 模式错误解析
  - `src/test/App.test.tsx`（5 tests）：跨频道完整对话/撤销/手动切换（断言全部使用唯一 UUID 且无硬编码 `max_episodes=12`）、独立滚动保持、空结果放宽、`STALE_STATE` vs `IDEMPOTENCY_CONFLICT` vs `503` 原 UUID 重试、`sessionStorage` 刷新恢复
  - `src/test/httpIntegration.test.tsx`（5 tests）：HTTP 产品界面隐藏开发工具与技术 ID、`GET /api/v2/session` 页面刷新恢复、HTTP 模式收藏/喜欢/撤销状态同步与撤销按钮移除、UUID 唯一性与 `503` 同 ID 重试、`IDEMPOTENCY_CONFLICT` 阻止自动重放、电影→动漫手动切换不注入 `max_episodes=12`
- **`npm --prefix frontend run build`**：`tsc -b && vite build` 通过（`dist/index.html` 1.24 kB、`dist/assets/index-B8BYKUGT.css` 31.16 kB、`dist/assets/index-D4IqLLjR.js` 289.71 kB）。
- **`python scripts/check_scope.py`**：`Scope OK: feature/frontend`。

## 5. Known issues（已知限制）
1. HTTP 模式下页面刷新后，受限于当前 `GET /session` 契约范围，收藏/喜欢高亮与可撤销事件记录仅覆盖当前页面生命周期。
2. 模拟模式下仅内置 `contracts/flow.json` 对应的 3 部合成作品，真实数据量下的分页与虚拟列表待联调阶段评估。
3. 浏览器自动化端到端测试（Playwright）尚未接入，当前 HTTP 回归通过 Vitest + `fetch` mock 覆盖。

## 6. Suggested next steps（建议下一步）
1. 与后端在真实 `/api/v2` 服务上复跑 HTTP 模式下双频道切换、收藏/喜欢/撤销、`STALE_STATE` 与 `IDEMPOTENCY_CONFLICT` 联调。
2. 在 Phase 2 契约评审时确认是否扩展 `GET /session` 以支持刷新后恢复收藏/喜欢状态、活跃事件与历史消息。
3. 补充 Playwright E2E 回归（覆盖真实刷新、多标签页版本冲突与移动端抽屉）。
