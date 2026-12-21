# Frontend 进展报告 · Phase 1（feature/frontend）

## 概览
- **分支**：`feature/frontend`
- **变更范围**：仅限 `frontend/` 与 `docs/frontend/`（未修改 `backend/`、`ml/`、`contracts/` 或根文件）
- **开发端口**：`5173`（`frontend/vite.config.ts` 中 `strictPort: true`，已预留同源 `/api/v2` 代理）
- **运行模式**：默认 `mock`（浏览器内置模拟，基准严格来自 `contracts/flow.json`，未连接真实后端或外部模型，未接入语音）

## 已完成功能
1. **棱镜光影折射视觉系统**（`frontend/src/styles/`）
   - 基于深色光学玻璃画布、细微光谱边框、环境光斑折射与自适应微交互动效（支持 `prefers-reduced-motion`）。
   - **动漫频道（Anime）**：青蓝 × 虹紫 × 玫粉折射光谱，纵幅画廊网格卡片，仅展示**集数上限**筛选。
   - **电影频道（Movie）**：琥珀金 × 香槟 × 靛蓝折射光谱，宽银幕横幅片单卡片，仅展示**片长上限**筛选（不出现集数筛选）。
   - 为 `contracts/flow.json` 中三部合成作品绘制纯本地 SVG 棱镜主题视觉图（`纸上迷宫`、`倒数第七步`、`弈局尽头`），零外链依赖。
2. **单一 API 客户端与契约模拟服务**
   - `frontend/src/types/contract.ts`：严格对齐 `contracts/README.md` 与 `contracts/flow.json`，未自造服务端字段。
   - `frontend/src/api/client.ts`：所有请求统一收口于 `PrismApiClient`（支持 `mock` / `http` 切换），自动丢弃/标记比当前 `state_version` 更旧的响应。
   - `frontend/src/mocks/mockServer.ts`：
     - 完整重放 `contracts/flow.json` 六步交互（`q1` → `q2` → `q3` → `session` → `e2 undo` → `q4`）。
     - 严格执行幂等检查（先查重放再查版本；同键同载荷返回原响应，同键异载荷返回 `409 IDEMPOTENCY_CONFLICT`）。
     - 跨频道同 ID 隔离：`movie:demo:2` 标记已看后，`anime:demo:2` 仍正常可见。
     - 不可变快照一基序号解析（“第二个看过了”按 `snapshot_id` 中下标 1 解析）。
     - 前端不执行本地自然语言解析；未命中脚本语料的输入返回澄清提示且不增加 `state_version`。
     - 通过 `sessionStorage` 模拟服务端会话持久化，刷新浏览器后自动 `GET /session` 恢复状态。
3. **常驻 AI 助手面板与状态覆盖**
   - `AssistantPanel` 在 `AppShell` 中常驻挂载（桌面端可折叠，移动端响应式抽屉），切换频道不丢失对话历史。
   - 切换频道独立保存并恢复滚动位置（`scrollPositionsRef`）。
   - 手动切换频道与调整筛选项仅调用 `POST /recommend`，不触发 `/chat`。
   - 覆盖加载态（棱镜骨架屏）、空结果态（引导放宽集数/片长/主题条件）、`409 STALE_STATE` 冲突提示与会话刷新、`503 SERVICE_UNAVAILABLE` 错误与原请求幂等重试、`404` 快照失效、`422` 参数校验与撤销提示 toast。
   - 顶栏「模拟场景」控制台支持单次异常注入（加载延迟、空结果、409、503、404）、**重发上次反馈（幂等验证）**、刷新会话与重置 `v0`。

## 验证命令与结果
```powershell
npm --prefix frontend install
npm --prefix frontend test
npm --prefix frontend run build
python scripts/check_scope.py
```
- `vitest run`：3 个测试文件 / 15 项测试全部通过（覆盖 `flow.json` 逐字回放、跨频道同 ID 隔离、重复 `event_id` 幂等、冲突 `409`、缺失快照 `404`、参数越界 `422`、`503` 重试恢复、旧版本响应忽略、滚动位置保持、刷新恢复会话）。
- `tsc -b && vite build`：类型检查与生产构建通过（产物 `dist/index.html`、CSS `~31 kB`、JS `~292 kB`）。
- 浏览器视觉 QA（`http://127.0.0.1:5173/`，1440×900）：完成初始空态 → `q1` → `q2` → `q3` → 撤销 `e1` 流程检查，0 控制台错误、0 失败请求；并根据检查结果修正了动漫竖卡四按钮单行布局、系统撤销消息对比度与 toast 居中定位。
- 范围检查：`python scripts/check_scope.py`（提交前复核通过）。

> **说明**：以上均为前端内置模拟（`mock`）验证，尚未与真实 `/api/v2` FastAPI 后端或真实推荐引擎联调。

## 浏览器演示步骤
1. 启动服务：`npm --prefix frontend run dev`，访问 `http://localhost:5173/`。
2. 观察初始态：动漫青蓝 × 虹紫主题、`v0`、`null` 快照、集数上限筛选。
3. 点击右侧助手快捷指令 `01 想看心理博弈类动漫，最多12集` → 出现《纸上迷宫》（`v1`、`s1`）。
4. 点击 `02 换成电影，两小时以内` → 主题切换为琥珀 × 靛蓝宽银幕卡片，集数筛选消失并显示片长筛选，助手保留上文（`v2`、`s2`）。
5. 点击 `03 第二个看过了` → 《弈局尽头》移除，仅保留《倒数第七步》（`v3`、`s3`、`e1`）。
6. 刷新页面 → 自动调用 `GET /session` 恢复到 `v3` 状态。
7. 点击撤销按钮（助手消息内或 toast）→ 恢复《弈局尽头》（`v4`、`s4`、`e2`）。
8. 手动点击顶栏「动漫」标签 → 仅调用 `POST /recommend`（`q4`），《纸上迷宫》依然可见（`v5`、`s5`）。
9. 打开顶栏「模拟场景」：可单次注入 `409` / `503` / `空结果` / `加载延迟`，或点击「重发上次反馈（幂等验证）」确认不会误删下一张卡片。

## 依赖清单
- 运行依赖：`react`、`react-dom`、`lucide-react`
- 开发依赖：`vite`、`typescript`、`@vitejs/plugin-react`、`vitest`、`@testing-library/react`、`@testing-library/user-event`、`@testing-library/jest-dom`、`jsdom`

## 待确认契约请求与已知限制
- **当前无阻塞性契约变更请求**：四个 v2 接口可完整支撑首轮双频道界面。
- **后续联调建议（供 Phase 2 评估）**：
  1. `GET /session` 若未来希望刷新页面后同时恢复**对话气泡历史**与**可撤销事件列表**，建议在独立字段（如 `events` / `messages`）中返回；当前前端仅在模拟模式下从本地状态展示对话轨迹，未发明服务端字段。
  2. 真实联调时需在 `frontend/.env.local` 设置 `VITE_PRISM_API_MODE=http` 并由后端在同源 `/api/v2` 提供服务。
  3. 当前合成作品仅使用 `contracts/flow.json` 中的 3 部作品，待接入真实领域引擎后再评估分页与海量列表虚拟滚动。
