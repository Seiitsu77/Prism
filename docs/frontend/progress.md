# Frontend 进展报告 · Phase 1（feature/frontend）

- **Branch**：`feature/frontend`
- **Assigned Scope**：`frontend/`, `docs/frontend/`（已通过 `git diff --name-only origin/main...HEAD` 与 `python scripts/check_scope.py` 验证）
- **Dev Port**：`5173`（`frontend/vite.config.ts` 中 `strictPort: true`，已配置同源 `/api/v2` 开发代理）
- **Current Mode**：默认 `mock`（浏览器内置契约模拟，基准严格来自 `contracts/flow.json`；未连接真实后端、外部模型或语音服务）

## 1. Completed features（已完成功能）
- **棱镜光影折射视觉系统**：基于深色光学玻璃画布、细微光谱边框与环境光斑折射动效，完整支持 `prefers-reduced-motion` 与响应式布局。
- **双频道差异化仪表盘**：
  - **动漫频道（`anime`）**：青蓝 × 虹紫 × 玫粉光谱主题，纵幅画廊网格卡片，仅展示**集数上限**筛选。
  - **电影频道（`movie`）**：琥珀金 × 香槟 × 靛蓝光谱主题，宽银幕横幅片单卡片，仅展示**片长上限**筛选（不出现集数筛选）。
  - 为 `contracts/flow.json` 中三部合成作品（`纸上迷宫`、`倒数第七步`、`弈局尽头`）提供纯本地 SVG 棱镜海报，零外链依赖。
- **动态切换与滚动保持**：切换频道独立保存并恢复各自滚动位置（`scrollPositionsRef`）；手动切换频道和筛选仅调用 `POST /recommend`，不触发 `/chat`。
- **常驻 AI 助手面板**：`AssistantPanel` 在 `AppShell` 中常驻挂载（桌面端可折叠，移动端为响应式抽屉），保留跨频道对话历史，提供 `q1 → q3` 快捷指令、行内 `撤销` 与失败 `重试`。
- **契约级模拟服务端**：完整重放 `contracts/flow.json` 六步流程（`q1` → `q2` → `q3` → `session` → `e2 undo` → `q4`），支持幂等键校验、不可变快照一基序号解析、跨频道同 ID 隔离、`sessionStorage` 刷新恢复。
- **完整状态覆盖与模拟控制台**：包含棱镜骨架屏加载态、空结果放宽限制引导、`409 STALE_STATE` 刷新会话、`503 SERVICE_UNAVAILABLE` 原请求幂等重试、`404` 快照失效、`422` 参数校验、撤销 toast；顶栏「模拟场景」支持单次异常注入、**重发上次反馈（幂等验证）**、刷新会话与重置 `v0`。

## 2. Architecture decisions（架构决策）
- **单一 API 客户端收口**：所有 `/api/v2` 调用仅通过 `frontend/src/api/client.ts`（`PrismApiClient`）发起，通过 `VITE_PRISM_API_MODE=http|mock` 无缝切换模拟与真实联调，组件层不直接调用 `fetch`。
- **严格遵循契约**：`frontend/src/types/contract.ts` 与 `contracts/README.md`、`contracts/flow.json` 一一对应，不发明服务端字段；响应中 `state_version` 小于客户端已接受版本时标记 `staleIgnored` 并忽略。
- **不在前端解析自然语言**：`mockServer.ts` 仅匹配 `contracts/flow.json` 脚本语料；其他自由文本统一返回澄清提示且不增加 `state_version`。
- **无外部运行依赖与零凭据**：使用原生 CSS 自定义属性 + SVG 图标/海报（仅引入 `lucide-react`），无外部 CDN 字体/图片、无模型凭据、无直接 Gemini API 调用。
- **独立副本避免越界耦合**：`frontend/src/mocks/flowData.ts` 保持 `contracts/flow.json` 的精确合成副本，未修改共享 `contracts/` 文件，也避免 Vite 构建读取 `frontend/` 目录外的路径。

## 3. Files changed（变更文件清单）
全部 29 个文件均位于 `frontend/` 与 `docs/frontend/`：
- **配置与入口**：`frontend/index.html`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/tsconfig.json`, `frontend/tsconfig.app.json`, `frontend/tsconfig.node.json`, `frontend/vite.config.ts`, `frontend/src/main.tsx`, `frontend/src/vite-env.d.ts`, `frontend/src/App.tsx`
- **契约类型、客户端与模拟服务**：`frontend/src/types/contract.ts`, `frontend/src/api/client.ts`, `frontend/src/mocks/flowData.ts`, `frontend/src/mocks/mockServer.ts`
- **UI 组件**：`frontend/src/components/HeaderBar.tsx`, `frontend/src/components/DashboardView.tsx`, `frontend/src/components/FilterBar.tsx`, `frontend/src/components/RecommendationCard.tsx`, `frontend/src/components/AssistantPanel.tsx`, `frontend/src/components/ItemArtwork.tsx`, `frontend/src/components/PrismLogo.tsx`
- **样式系统**：`frontend/src/styles/tokens.css`, `frontend/src/styles/layout.css`, `frontend/src/styles/components.css`
- **测试**：`frontend/src/test/setup.ts`, `frontend/src/test/mockServer.test.ts`, `frontend/src/test/client.test.ts`, `frontend/src/test/App.test.tsx`
- **文档**：`docs/frontend/progress.md`

已审计确认：**无凭据/密钥、无私有数据、无模型权重、无 `node_modules/` 或 `dist/` 构建产物被提交**。

## 4. Test results（测试与验证结果）
- `npm --prefix frontend test`（Vitest）：**3 passed / 15 passed**
  - `src/test/mockServer.test.ts`（8 tests）：`flow.json` 逐字回放、跨频道同 ID 隔离、重复 `event_id` 幂等、冲突 `409`、缺失快照 `404`、参数越界 `422`、澄清不升版本、`503` 重试恢复、时长/集数严格过滤
  - `src/test/client.test.ts`（2 tests）：旧版本响应忽略（`staleIgnored`）、`http` 模式调用 `/api/v2` 与错误体解析
  - `src/test/App.test.tsx`（5 tests）：完整跨频道交互流与常驻助手、手动切频道仅调用 `/recommend`、双频道独立滚动位置保持、空结果放宽限制、`409` 刷新与 `503` 重试恢复、`sessionStorage` 刷新恢复
- `npm --prefix frontend run build`（`tsc -b && vite build`）：**通过**（产物：`dist/index.html` 1.24 kB，`dist/assets/index-B8BYKUGT.css` 31.16 kB，`dist/assets/index-D2nd1Rbu.js` 292.43 kB）
- `python scripts/check_scope.py`：**`Scope OK: feature/frontend`**
- 浏览器可视化验收（`http://127.0.0.1:5173/`，1440×900）：完成空态 → `q1` → `q2` → `q3` → 撤销 `e1`，0 控制台错误、0 失败请求；并修正了动漫卡片四按钮单行布局、系统撤销消息对比度与 toast 居中定位。

> **区分说明**：以上测试与演示均为前端 `mock` 模式验证，尚未与真实后端 FastAPI 服务联调。

## 5. Known issues（已知限制与待优化项）
1. **刷新后对话历史不持久化**：当前 `GET /session` 契约仅返回 `state_version`、`snapshot_id`、`filters`、`items`，不包含对话消息列表与事件历史，因此刷新页面会正确恢复服务端会话状态与卡片，但不会恢复先前聊天气泡（不自造服务端字段）。
2. **仅使用 3 部合成作品**：严格遵守 `contracts/flow.json` 首轮基线，未虚构额外条目，真实大量列表的分页、虚拟滚动和长标题截断效果需联调后再压测。
3. **自由文本模拟提示**：在 `mock` 模式下输入非 `flow.json` 预设文本只会返回澄清提示，不会进行意图切换。
4. **开发依赖告警**：`npm install` 报告 `esbuild` 安装脚本提示与间接开发依赖 audit 建议，未在运行时暴露，后续升级 Vitest/Vite 大版本时统一处理。
5. **移动端与窄屏深测**：桌面 1440×900 已完成浏览器实测，移动端抽屉与触摸滚动建议在真机/联调阶段补充回归。

## 6. Integration requirements（联调需求）
- **环境配置**：联调时在 `frontend/.env.local` 设置 `VITE_PRISM_API_MODE=http`，后端提供同源 `/api/v2`（或通过 Vite dev proxy `http://127.0.0.1:8000`）。
- **必需端点与行为**：
  - `GET /api/v2/session`
  - `POST /api/v2/chat`（支持 `request_id` 幂等、澄清不升版本、写入附 `event_id`）
  - `POST /api/v2/recommend`（`limit` 1–50、严格按频道过滤与排除、返回 `snapshot_id`）
  - `POST /api/v2/feedback`（支持 `watched`/`save`/`like`/`skip`/`undo`，先查幂等重放再查 `state_version`）
  - 统一错误格式：`{"error":{"code":"...","message":"..."}}`，HTTP 状态码 `404` / `409` / `422` / `503`。
- **CORS / 会话 Cookie**：若生产环境与开发代理一致保持同源 `/api/v2` 则无需额外跨域配置；需确保服务端正确维护会话标识以支持刷新恢复。
- **可选非阻塞契约建议（Phase 2 评估）**：如需刷新页面后同时展示历史对话与可撤销事件列表，建议评估为 `GET /session` 增加可选的只读字段（如 `events` 或 `messages`）。当前首轮无阻塞性契约变更请求。

## 7. Suggested next steps（建议下一步）
1. **去掉默认 mock 联调验收**：待 `feature/recommendation` 与 `feature/agent-backend` 合入 `main` 并完成真实引擎对接后，在 `VITE_PRISM_API_MODE=http` 模式下回归完整跨频道流程（含并发操作、`409` 刷新、`503` 超时回退与幂等重复提交）。
2. **补充 E2E 自动化测试**：引入 Playwright 在真实浏览器中验证桌面端与移动端抽屉交互、滚动位置保持、多标签页 `409 STALE_STATE` 冲突处理与刷新恢复。
3. **扩展领域与反馈体验**：待 Phase 2 明确契约后支持真实片单分页、更多证据维度展示、已看/收藏/喜欢历史视图，以及后续的按键说话（语音）与游戏/剧集频道。
