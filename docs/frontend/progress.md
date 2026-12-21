# Frontend 进展报告 · Phase 1.2（feature/frontend）

- **Branch**：`feature/frontend`
- **Assigned Scope**：`frontend/`, `docs/frontend/`（已通过 `python scripts/check_scope.py` 验证）
- **Dev Port**：`5173`（`frontend/vite.config.ts` 中 `strictPort: true`，已配置同源 `/api/v2` 开发代理）
- **Current Mode**：默认 `mock`；通过 `VITE_PRISM_API_MODE=http` 切换同源 `/api/v2` HTTP 联调

## 1. Phase 1.2 完成内容（Server-Authoritative Feedback State）
1. **四个接口统一请求 `?include=feedback`**：`frontend/src/api/client.ts` 默认在 `GET /session`、`POST /chat`、`POST /recommend`、`POST /feedback` 上统一附加 `?include=feedback` 查询参数（支持通过 `includeFeedback: false` 选项关闭以兼容旧测试/后端）。
2. **以服务端 `feedback` 为权威状态**：新增 `ActiveFeedbackEvent` 与 `ServerFeedbackState` 类型（`frontend/src/types/contract.ts`）。只要非过期响应包含 `feedback`，`App.tsx` 直接以 `saved_item_keys`、`liked_item_keys` 和 `active_events` 整表替换本地展示状态，不做合并或臆测。
3. **页面刷新恢复收藏/喜欢/撤销态**：启动与刷新调用 `GET /session?include=feedback` 后，立即恢复卡片「已收藏 / 已喜欢」标识、顶部摘要计数与「近期操作记录」中的可撤销入口。
4. **对话反馈同步（不推断助手回复文本）**：`POST /chat?include=feedback` 返回 `feedback` 后直接同步卡片状态，不解析也不推断 `reply` 文本语义。
5. **仅 `active_events` 可生成撤销按钮**：在服务端权威模式下，操作记录、助手消息气泡与浮动 toast 的「撤销」按钮均严格受 `activeEventIds`（即 `feedback.active_events`）控制。
6. **绝不为 `undo` 操作生成撤销按钮**：权威模式下过滤掉非 `save | like | watched | skip` 动作，且助手消息新增 UI 内部标记 `wasUndoable`，确保 `undo` 返回的 `event_id` 既不生成撤销按钮也不误显示「已撤销」。
7. **优雅处理 `404 EVENT_NOT_FOUND`**：撤销失败返回 `EVENT_NOT_FOUND` 时立即从本地活跃列表移除该失效事件与撤销按钮，展示「该操作已撤销或已失效」横幅与「刷新当前列表」入口，不重试冲突请求。
8. **保留过期响应保护**：当响应 `staleIgnored === true`（`state_version` 小于当前已接受版本）时，整条响应连同其旧 `feedback` 一并忽略，不覆盖当前状态。
9. **向后兼容缺省 `feedback`**：若后端响应未携带 `feedback` 字段，应用不崩溃并平滑回退到本地直接反馈记录。
10. **更新模拟服务与测试**：`mockServer.ts` 在传入 `includeFeedback: true` 时按实际事件状态与作品标题构造 `feedback`（未传入时保持 `contracts/flow.json` 基准结构）；未修改后端、ML 或共享契约，也未重新设计 UI。

## 2. Files changed（本轮变更文件）
- `frontend/src/types/contract.ts`
- `frontend/src/api/client.ts`
- `frontend/src/mocks/mockServer.ts`
- `frontend/src/App.tsx`
- `frontend/src/components/DashboardView.tsx`
- `frontend/src/components/AssistantPanel.tsx`
- `frontend/src/test/client.test.ts`
- `frontend/src/test/mockServer.test.ts`
- `frontend/src/test/httpIntegration.test.tsx`
- `docs/frontend/progress.md`

## 3. Test results（测试与验证结果）
- **`npm --prefix frontend test`**（Vitest）：**4 passed / 26 passed**
  - `src/test/mockServer.test.ts`（9 tests）：含 `includeFeedback: true` 返回权威 `saved_item_keys`/`liked_item_keys`/`active_events`、排除 `undo` 事件及缺省兼容
  - `src/test/client.test.ts`（3 tests）：含四个端点统一附加 `?include=feedback` 校验与旧版本响应忽略
  - `src/test/httpIntegration.test.tsx`（9 tests）：含刷新恢复收藏/喜欢/撤销态、无回复文本推断的对话反馈同步、`undo` 事件不生成撤销按钮、`404 EVENT_NOT_FOUND` 优雅移除撤销按钮、过期响应不覆盖新 `feedback`、缺省 `feedback` 向后兼容、UUID 唯一性与 `IDEMPOTENCY_CONFLICT` 阻止重放
  - `src/test/App.test.tsx`（5 tests）：全流程跨频道回归通过
- **`npm --prefix frontend run build`**：`tsc -b && vite build` 通过（`dist/index.html` 1.24 kB、`dist/assets/index-B8BYKUGT.css` 31.16 kB、`dist/assets/index-COg6UWHx.js` 293.09 kB）。
- **`python scripts/check_scope.py`**：`Scope OK: feature/frontend`。

## 4. Known issues & Next steps
- **历史对话持久化**：若后续需要刷新页面后恢复历史聊天气泡，可在 Phase 2 评估新增 `GET /session/messages` 或可选只读 `messages` 字段。
- **下一步**：与支持 `?include=feedback` 的真实后端完成 HTTP 端到端联调验收，并补充 Playwright E2E 覆盖。
