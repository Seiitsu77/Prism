# Frontend 进展报告 · Phase 2.1（feature/frontend）

- **Branch**：`feature/frontend`（启动前已 fast-forward 至 `origin/main` `7d3029e`）
- **Assigned Scope**：`frontend/`, `docs/frontend/`（已通过 `python scripts/check_scope.py` 验证）
- **Dev Port**：`5173`（同源 `/api/v2` 代理）
- **Storage Policy**：未使用 `localStorage` 存储敏感信息（仅 `mock` 模式使用 `sessionStorage` 持久化合成演示会话；`http` 模式零 Web Storage）

## 1. Phase 2.1 UI 与 UX 升级
1. **克制的编辑级媒体卡片（`RecommendationCard.tsx`）**：
   - 移除此前卡片上的 `score`、`频道内评分`、`匹配度光谱` 进度条与百分比展示，避免将排序分数误导为用户评分或匹配百分比。
   - 新增可点击（并支持键盘焦点）的海报与标题区域，点击后打开作品详情抽屉。
   - **差异化双频道强调**：
     - **动漫（`anime`）**：纵幅画廊网格，强调**集数**、**主题**与**连载/系列信息**（`series_info`）。
     - **电影（`movie`）**：宽银幕横幅卡片，强调**片长**、**类型**与**上映年份**（`release_year`）。
   - 仅显示实际存在的数据字段；缺失海报时回退至本地优雅几何占位图（`poster-placeholder`）；支持长多语言标题截断/换行（`-webkit-line-clamp`、`overflow-wrap: anywhere`）。
   - 右上角清晰展示「已收藏」「已喜欢」状态角标。
2. **可无障碍访问的作品详情抽屉（`ItemDetailDrawer.tsx`）**：
   - 展示更大尺寸概念海报/占位图、标题、原文标题、发行时间、集数/片长、系列信息、类型与主题、作品简介（含未来异步加载态骨架屏与缺省提示）。
   - 独立区块 **`Why Prism recommended this`**：严格基于 `item.evidence`、作品集数/片长与当前 `filters` 模板生成可追溯理由，不编造 AI 解释。
   - 完整无障碍支持：`role="dialog"`、`aria-modal="true"`、`aria-labelledby`、初始焦点落至关闭按钮、`Tab`/`Shift+Tab` 焦点陷阱、`Escape` 关闭，以及**关闭后焦点恢复**（即使抽屉内触发收藏导致原卡片重新渲染也能按 `item_key` 恢复至触发按钮）。
3. **轻量个人片库抽屉（`LibraryDrawer.tsx`）**：
   - 顶栏新增「片库」入口与跨频道收藏/喜欢计数角标。
   - 内置「已收藏」「已喜欢」双标签页，直接由服务端权威 `feedback`（`saved_item_keys`、`liked_item_keys`、`active_events`）驱动，完全保留 `?include=feedback` 集成。
   - 支持同作品多次收藏事件跟踪：仅当存在对应活跃 `save`/`like` 事件时提供「撤销」按钮，绝不为 `undo` 生成撤销按钮；若某条目缺少标题与详情，仅显示中性「作品详情暂未同步」，绝不臆造标题、评分或海报。
4. **可扩展领域注册表与独立展示模型**：
   - 新增 `domainRegistry.ts`（`anime`/`movie` 配置化，预留 `FutureDomain: 'tv' | 'game'` 扩展位，本阶段不实现新频道功能）。
   - 新增 `types/presentation.ts` 与 `presentation/mediaMetadata.ts`：合成元数据**仅在 `mock` 模式下挂载**，`http` 模式默认 `null`，确保真实接口下绝不展示虚构元数据。
5. **全流程移动端与桌面端响应式精修**：
   - 修复 `390×844` 下打开移动端 Prism 助手抽屉时浮动按钮遮挡输入栏以及抽屉宽度/层级（stacking context）问题：打开抽屉时隐藏 FAB、提升 `.prism-body.has-mobile-drawer` 层级并在 `≤600px` 下全宽贴边 `0..390`。

## 2. 新增 / 更新组件与文件
- **新增**：
  - `frontend/src/types/presentation.ts`
  - `frontend/src/presentation/domainRegistry.ts`
  - `frontend/src/presentation/mediaMetadata.ts`
  - `frontend/src/hooks/useDialogA11y.ts`
  - `frontend/src/components/ItemDetailDrawer.tsx`
  - `frontend/src/components/LibraryDrawer.tsx`
  - `frontend/src/styles/phase2.css`
  - `frontend/src/test/phase2.test.tsx`
  - `docs/frontend/metadata-proposal.md`
- **更新**：
  - `frontend/src/App.tsx`
  - `frontend/src/main.tsx`
  - `frontend/src/components/HeaderBar.tsx`
  - `frontend/src/components/DashboardView.tsx`
  - `frontend/src/components/RecommendationCard.tsx`
  - `frontend/src/components/ItemArtwork.tsx`
  - `frontend/src/styles/layout.css`
  - `docs/frontend/progress.md`

## 3. 测试与构建结果
- **Vitest**（`npm --prefix frontend test`）：**5 passed / 34 passed**（保留全部 26 项 Phase 1 测试 + 新增 8 项 Phase 2.1 测试，覆盖无评分/百分比展示、详情抽屉无障碍与焦点恢复、缺省元数据/海报占位、元数据加载骨架屏、片库权威状态与不臆造标题、grounded 推荐解释模板、24 条大列表渲染、零 `localStorage` 写入）。
- **TypeScript & Vite 构建**（`npm --prefix frontend run build`）：通过（`dist/assets/index-nndvNDwy.css` 39.99 kB、`dist/assets/index-DuNaJQac.js` 310.43 kB）。
- **Scope 检查**（`python scripts/check_scope.py`）：`Scope OK: feature/frontend`。

> **区分说明**：上述浏览器视觉验收与 `mock` 模式测试基于内置合成数据；HTTP 模式回归通过 Vitest `fetch` 模拟覆盖，尚未在本轮连接运行中的 FastAPI 真实进程做手工点击联调。

## 4. 浏览器可视化与五视口响应式验收结果
在 `http://127.0.0.1:5173/` 实测（0 控制台错误、0 失败请求）：
- **`1920×1080`**：`scrollWidth === innerWidth`（无横向溢出），四按钮同行对齐，顶栏无重叠。
- **`1440×900`**：完成动漫卡片（无百分比/评分）→ `ItemDetailDrawer`（`540px`，收藏同步 + `Escape` 关闭）→ `LibraryDrawer`（`440px`，展示「纸上迷宫」与撤销）→ 电影宽银幕卡片全流程验收。
- **`1366×768`**：无溢出、无遮挡，筛选项与助手边栏正常。
- **`1024×768`**：无溢出，电影卡片自适应堆叠，助手边栏（`343px`）与四按钮同行对齐正常。
- **`390×844`**：复测修复后的移动端 Prism 助手抽屉（`0..390` 全宽、打开时隐藏浮动 FAB、底部输入与发送按钮零遮挡/零裁剪）；详情与片库抽屉全宽正常。

## 5. 剩余 API 依赖（见 `docs/frontend/metadata-proposal.md`）
- 可选扩展字段：`original_title`、`release_year`、`release_label`、`description`、`genres`、`themes`、`series_info`、`poster_url`、`poster_alt`。
- 跨会话完整片库视图：若希望刷新后直接展示已收藏/喜欢作品的完整详情与海报，建议提供 `GET /api/v2/library` 或在 `feedback` 中补充只读摘要。
- 历史对话气泡持久化仍待隐私与保留策略确定后评估。
