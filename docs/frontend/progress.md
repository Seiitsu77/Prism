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

## 6. Phase 2.1.1 修复：跨频道片库反馈快照关联（HTTP 422 回归修复）
- **根因**：此前从个人片库打开另一频道的已收藏作品详情并点击「喜欢 / 看过 / 跳过」时，前端误传了当前频道的 `session.snapshot_id` 与 `session.filters`，导致后端正确拒绝（422 `作品不在指定快照中`），且推荐解释误用了当前频道筛选条件。
- **修复内容**：
  - 在 `frontend/src/types/presentation.ts` 新增 `ObservedItemEntry`（`{ item, snapshotId, filters }`），并在 `LibraryEntryView` 中携带 `snapshotId`。
  - 在 `frontend/src/App.tsx` 将纯内存缓存升级为 `observedItemsMap`，记录每部作品**来源快照 `snapshotId` 与来源 `filters`**（零 `localStorage`）。
  - 提交反馈时严格通过 `resolveSnapshotForItem(item_key)` 解析包含该作品的有效来源快照，并始终携带最新已接受的 `state_version`；绝不回退至不包含该作品的当前频道快照。
  - `ItemDetailDrawer` 通过 `resolveFiltersForItem(item)` 渲染来源频道筛选对应的 `"Why Prism recommended this"` 说明。
  - 若来源快照缺失或后端返回 `404 SNAPSHOT_NOT_FOUND`（快照过期），调用 `invalidateSnapshot(expiredSnapshotId)` 将受影响作品的 `snapshotId` 置为 `null`（不污染当前 `session.items`、`savedKeys`、`likedKeys` 或 `activeEvents`），在详情抽屉优雅禁用四个快照依赖按钮并显示提示，同时**保留基于事件的「撤销」按钮**。
  - 未弱化后端校验，未改动共享契约。
- **新增回归测试**：`frontend/src/test/crossDomainLibrary.test.tsx`（5 项，模拟 `app/session.py` 严格快照校验）：
  - 动漫收藏 → 切到电影 → 喜欢动漫（验证来源动漫快照、最新 `state_version` 与动漫筛选解释）
  - 电影收藏 → 切到动漫 → 喜欢电影（验证来源电影快照、最新 `state_version` 与电影筛选解释）
  - 跨频道「看过」与「跳过」动作（验证来源快照与当前频道列表完好）
  - 刷新后元数据不全的片库条目（不臆造详情、不误用当前快照、保留事件撤销）
  - 快照过期 `404 SNAPSHOT_NOT_FOUND` 处理（禁用新反馈按钮、不污染状态、保留事件撤销）
- **验证结果**：
  - `npm --prefix frontend test`：**6 passed / 39 passed**
  - `npm --prefix frontend run build`：`tsc -b && vite build` 通过（`dist/assets/index-C-BVhOy6.css` 40.09 kB、`dist/assets/index-TE3wHN3R.js` 311.80 kB）
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`

## 7. Phase 2.2 完成：Recommendation Lab（离线实验可视化面板）
- **基线同步**：启动前已 fast-forward 至 `origin/main`（`2665b20`）。
- **特性开关与隔离**：默认关闭，通过 `VITE_ENABLE_RECOMMENDATION_LAB=true` 开启；使用 `React.lazy` 按需分包加载。进入 Lab 时保持 `Prism 助手`、会话状态与频道导航不中断（使用 `hidden` 保留挂载，确保唯一可见 `<main>` 语义）。
- **报告导入与严格校验**：
  - `frontend/src/lab/reportSchema.ts`：支持 `schema_version: "1.0"`、`data_mode`（`synthetic` / `development` / `full`）、`evaluation_mode`（`full_catalog` / `sampled_negatives`）及 6 种内置模型（未知模型 ID 优雅回退配色）。拒绝非法 JSON、不支持版本、越界指标、倒置置信区间、倒置 P50/P95 延迟与重复 `(model, feedback_budget)` 行。
  - `frontend/src/components/lab/ReportImporter.tsx`：拖放 + 键盘可达文件选择器（兼容 `file.text()` 与 `FileReader` 回退），纯浏览器本地解析不上传外部服务；导入异协议报告时明确拦截混排比较。
- **五大可视化视图（Recharts）与科学诚信保障**：
  - 合成演示报告固定展示：**`"Illustrative synthetic data — not measured recommendation performance."`**。
  - 区分 `development` 与 `full`，区分 `full_catalog` 与 `sampled_negatives`。
  - **A. 实验概览**：不跨模型求和 `n_users`；
  - **B. 冷启动性能曲线**：`connectNulls={false}` 留空不插值、可切换 5 项 Y 轴指标、模型显隐开关、可选 `NDCG@10` 95% 置信区间误差棒；
  - **C. 模型对比**：选定反馈预算下的分组柱状图（已补齐顶部图例与深色主题友好悬停高亮）；
  - **D. 质量 vs 延迟**：P95 延迟（越低越好）vs NDCG@10（越高越好）散点图；
  - **E. 详细结果表与 CSV 导出**：`aria-sort` 排序、`null` 显示为 `—` 且导出为空字符串、防护公式注入。
- **新增文件**：
  - `frontend/src/lab/reportSchema.ts`
  - `frontend/src/lab/csvExport.ts`
  - `frontend/src/lab/syntheticFixture.ts`
  - `frontend/src/components/lab/ReportImporter.tsx`
  - `frontend/src/components/lab/ResultsTable.tsx`
  - `frontend/src/components/lab/RecommendationLab.tsx`
  - `frontend/src/styles/lab.css`
  - `frontend/src/test/recommendationLab.test.tsx`
  - `docs/frontend/recommendation-lab.md`
- **测试、双配置构建与浏览器验证**：
  - `npm --prefix frontend test`：**7 passed / 48 passed**（保留全部 Phase 1/2.1 测试 + 新增 9 项 Lab 测试）。
  - 双配置构建（默认关闭 & `VITE_ENABLE_RECOMMENDATION_LAB=true`）：均通过。
  - 浏览器 QA（`1440×900` 与 `390×844`）：验证导入器空态、合成横幅、200 独立用户数、折线图/柱状图/散点图/表格联动（关闭 `ALS`、`Recall@10` 切换、预算 `10`）、0 控制台错误、390px 零页面级横向溢出；修复了柱状图亮色悬停遮罩、补齐顶部图例并用 `hidden` 消除隐藏 `<main>` 地标。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **已知限制**：真实 `MovieLens 32M` 与其他数据集实验报告待 ML 侧生成 `benchmark_report.json` 后导入验证；当前内置演示数据仅为 UI 合成样例。

## 8. Phase 2.2 补充改进：可选样本口径与配对 ΔNDCG vs ALS 字段
- **可选字段支持（向后兼容 `schema_version: "1.0"`）**：`n_labeled`、`without_labels`、`ndcg_delta_vs_als`、`delta_ci_low`、`delta_ci_high`（缺省均归一化为 `null`，不破坏旧报告导入）。
- **校验增强**（`frontend/src/lab/reportSchema.ts`）：
  - `n_labeled` / `without_labels` 须为非负整数或 `null`，且各自 `<= n_users`、`n_labeled + without_labels <= n_users`。
  - `ndcg_delta_vs_als` / `delta_ci_low` / `delta_ci_high` 须为 `[-1, 1]` 内有限数值或 `null`（完整支持负值），且 `delta_ci_low <= delta_ci_high`。
- **界面展示增强**：
  - 实验概览与结果表区分展示 `n_users`、`n_labeled`、`without_labels`（仅当报告提供时出现，不跨模型求和）。
  - 新增 `ΔNDCG@10 vs ALS` 配对差值散点误差棒图（含 `y=0` 参考线与 95% CI 区间）及结果表带符号差值列 `[delta_ci_low, delta_ci_high]`，区间跨 0 时不宣称显著差异。
- **CSV 导出修复**（`frontend/src/lab/csvExport.ts`）：仅对字符串单元格启用电子表格公式注入转义，避免将负数指标 `-0.042` 误加前导单引号；导出新增 5 个可选列，`null` 保持为空字符串。
- **验证结果**：
  - `npm --prefix frontend test`：**7 passed / 50 passed**（含旧版报告向后兼容、负差值与跨 0 CI、边界校验及 CSV 负值导出回归）。
  - 双配置构建（默认关闭 & `VITE_ENABLE_RECOMMENDATION_LAB=true`）：均通过。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。

## 9. Phase 2.3A 完成：Recommendation Lab 2.0
- **基线同步**：启动前已 fast-forward 至 `origin/main`（`e0bc20f`）。
- **新增模型支持与可选契约字段**（保持 `schema_version: "1.0"` 向后兼容，零外部依赖）：
  - 新增模型标签与稳定配色：`als_tuned`（`ALS (Tuned)`）、`recvae`（`RecVAE`）、`semantic_embedding`（`Semantic Embedding`），并保留全部既有模型与未知模型 ID 回退。
  - 新增可选报告级字段：`protocol_id`、`evaluation_split`、`reference_model`。
  - 新增可选行级字段：`model_family`（`collaborative | content | popularity | hybrid`）、`uses_population_interactions`（布尔）、`training_seconds`、`model_size_mb`、`peak_memory_mb`、`ndcg_delta_vs_reference`、`delta_vs_reference_ci_low`、`delta_vs_reference_ci_high`。
  - **严格语义隔离**：绝不将既有 `ndcg_delta_vs_als` / `delta_ci_*` 解释为对 `als_tuned` 的对比；两套差值列与参考模型卡片完全分开展示。
- **新增可视化与科学诚信保护**：
  - **验证集/测试集显式标识**：当 `evaluation_split === "validation"` 时固定显示 `"Validation split — not final test results."` 横幅，与 `test` 及 `synthetic` 显著区分；`canCompareProtocols` 同步拦截不同 `evaluation_mode`、`evaluation_split` 或 `protocol_id` 的混排比较。
  - **模型家族与群体交互筛选**：支持按 `model_family`（Collaborative / Content / Popularity / Hybrid / 未标注）与 `uses_population_interactions` 分组筛选，联动全部图表与结果表。
  - **资源效率对比（`ResourceEfficiencyCard.tsx`）**：支持切换训练耗时（s）、模型体积（MB）、峰值内存（MB）；`buildResourceSummary` 按模型去重，**绝不跨反馈预算累加 `training_seconds`**。
  - **参考模型对比（`ReferenceComparisonCard.tsx`）**：展示 `reference_model`、比值 `model NDCG@10 / reference NDCG@10`（仅在同一报告、同一预算、人群一致且参考分 `> 0` 时计算）及配对 `ΔNDCG vs {reference_model}` 95% 区间；缺失参考模型或参考分为 0 时诚实显示 `—` 与原因，不宣称统计等效或显著性。
  - **Performance vs Quality**：散点图 tooltip 补齐 `feedback_budget`、模型名、NDCG@10、P95、P50 与用户数。
  - **CSV 导出**（`csvExport.ts`）：同步输出全部新增可选字段（布尔与负数保持原值，`null` 输出为空字符串）。
- **新增/更新文件**：
  - `frontend/src/lab/reportSchema.ts`
  - `frontend/src/lab/csvExport.ts`
  - `frontend/src/lab/syntheticFixture.ts`
  - `frontend/src/components/lab/ResourceEfficiencyCard.tsx`
  - `frontend/src/components/lab/ReferenceComparisonCard.tsx`
  - `frontend/src/components/lab/ResultsTable.tsx`
  - `frontend/src/components/lab/RecommendationLab.tsx`
  - `frontend/src/test/recommendationLab.test.tsx`
  - `frontend/src/test/recommendationLab2.test.tsx`
  - `docs/frontend/progress.md`
  - `docs/frontend/recommendation-lab.md`
- **测试、构建与范围验证**：
  - `npm --prefix frontend test`：**8 passed / 57 passed**（覆盖旧版兼容、新可选字段与非法值校验、负置信区间、资源不跨预算累加、缺失/零分参考模型与人群不一致保护、模型家族与群体交互筛选、验证集横幅与 `delta_vs_als` 不混淆等）。
  - **默认构建（Lab 关闭）**：`tsc -b && vite build` 通过（主包 `314.74 kB` / `94.47 kB` gzip，按需 `RecommendationLab` 分包 `564.21 kB` / `158.91 kB` gzip）。
  - **开启构建（`VITE_ENABLE_RECOMMENDATION_LAB=true`）**：`tsc -b && vite build` 通过。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **剩余限制**：真实 `als_tuned`、`recvae`、`semantic_embedding` 基准数据待 ML 侧导出真实报告后导入验证；当前内置演示数据仅为确定性合成样例（`data_mode: "synthetic"`, `evaluation_split: "validation"`）。

## 10. Phase 2.3B 完成：Recommendation Lab 3.0（召回与排序诊断）
- **基线同步**：启动前已 fast-forward 至 `origin/main`（`96a5d8b`）。
- **契约兼容性扩展（保持 `schema_version: "1.0"`）**：
  - 支持 `protocol_id: "phase_2_3b_v1"`、`evaluation_split: "validation"`、`reference_model: "als_tuned"`。
  - 新增 9 个可选可空比率字段（`null` 或 `[0, 1]` 内有限数值，缺省归一化为 `null`）：
    - `recall_at_50`、`recall_at_100`、`recall_at_200`
    - `hit_rate_at_50`、`hit_rate_at_100`、`hit_rate_at_200`
    - `oracle_ndcg_at_10_from_50`、`oracle_ndcg_at_10_from_100`、`oracle_ndcg_at_10_from_200`
  - 完全向后兼容旧版报告；未知模型 ID 严格依据 `model_family` 与 `uses_population_interactions` 分类，不从模型名称猜测。
- **新增诊断面板与科学保护**：
  - **Retrieval Diagnostics（`RetrievalDiagnosticsCard.tsx`）**：展示 `Recall@10/50/100/200` 与 `HitRate@10/50/100/200`，支持指标切换、反馈预算联动与候选池截断筛选（`all | 10 | 50 | 100 | 200`），附无障碍数值表及 **Candidate Recall@K（相对留出真实标签）与 ANN 索引召回率（相对精确向量搜索）** 的显式口径区分说明。
  - **Ranking Diagnostics（`RankingDiagnosticsCard.tsx`）**：分组柱状图对比实际 `NDCG@10` 与 `Oracle NDCG@10`（候选池 `50 / 100 / 200`），仅在参考模型存在、有值且评估人群一致时绘制参考线；支持切换差距计算池计算 `Oracle − Actual`，并持续提示 `Oracle NDCG@10` 为假设性重排上限（绝不视为已达成性能，也不断言单一算法能消除差距）。
  - **模型能力徽章与筛选（`ResultsTable.tsx` & `RecommendationLab.tsx`）**：展示并筛选 `Collaborative filtering`、`Content-based`、`Popularity`、`Hybrid`、`Uses population interactions`、`No population interactions`、`Unknown`。
  - **协议保护强化**：`canCompareProtocols` 新增拦截 `data_mode` 不一致（`synthetic` / `development` / `full`）。
  - **CSV 导出（`csvExport.ts`）**：同步导出 9 个新可选字段，`null` 保持为空字符串，绝不转 `0`。
  - **确定性合成样例（`syntheticFixture.ts`）**：升级至 `run_id: "synthetic-ui-demo-v3"`（`protocol_id: "phase_2_3b_v1"`, `data_mode: "synthetic"`, `evaluation_split: "validation"`），仅用于 UI 开发演示。
- **可视化 QA 与修复**：
  - 浏览器实测发现并修复 **`.prism-body[hidden]` 被 `display: grid` 覆盖导致 Lab 视图下半屏漏出发现空间** 的布局缺陷（`layout.css` 增加 `.prism-body[hidden] { display: none; }`，`App.tsx` Lab `<main>` 增加 `minHeight: 0; zIndex: 1`）。
  - 修复 Recharts 图例默认按字母序排列（`k10, k100, k200, k50` 与 `oracle100, oracle200, oracle50`）问题，设置 `itemSorter={null}` 并为 `Bar` 增加 `${poolSelection}-${cutoff}` key，确保顺序严格为 `10 / 50 / 100 / 200` 与 `Actual / Pool 50 / Pool 100 / Pool 200`。
  - 优化移动端图表图例换行间距（移除固定 `height` 改为 `paddingBottom`）与底部 X 轴旋转标签留白（`bottom: 52/56`）。
- **新增/更新文件**：
  - `frontend/src/lab/reportSchema.ts`
  - `frontend/src/lab/csvExport.ts`
  - `frontend/src/lab/syntheticFixture.ts`
  - `frontend/src/components/lab/RetrievalDiagnosticsCard.tsx`（新增）
  - `frontend/src/components/lab/RankingDiagnosticsCard.tsx`（新增）
  - `frontend/src/components/lab/ResultsTable.tsx`
  - `frontend/src/components/lab/RecommendationLab.tsx`
  - `frontend/src/styles/lab.css`
  - `frontend/src/styles/layout.css`
  - `frontend/src/App.tsx`
  - `frontend/src/test/recommendationLab.test.tsx`
  - `frontend/src/test/recommendationLab2.test.tsx`
  - `frontend/src/test/recommendationLab3.test.tsx`（新增）
  - `docs/frontend/recommendation-lab.md`
  - `docs/frontend/progress.md`
- **测试、构建与范围验证**：
  - `npm --prefix frontend test`：**9 passed / 67 passed**（`3.96s`；含 `recommendationLab3.test.tsx` 7 项测试及全部既有回归）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）。
  - **默认构建（Lab 关闭）**：`tsc -b && vite build` 通过（`index-DkSQJIZf.js` `314.77 kB` / `94.48 kB` gzip，`index-B41YX6Cb.css` `47.23 kB` / `9.36 kB` gzip，按需 `RecommendationLab-BiAGu008.js` `579.59 kB` / `162.06 kB` gzip）。
  - **开启构建（`VITE_ENABLE_RECOMMENDATION_LAB=true`）**：`tsc -b && vite build` 通过（`index-Z7720CDz.js` `314.77 kB` / `94.48 kB` gzip，`RecommendationLab-CvfLdvo3.js` `579.59 kB` / `162.06 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
  - **浏览器实测（`1440×900` & `390×844`）**：零控制台错误、零页面级横向溢出、Lab 全屏无背景漏出、图例严格按 `10/50/100/200` 与 `Actual/Pool 50/Pool 100/Pool 200` 排列、移动端图例换行与 X 轴标签零遮挡零裁切。
- **剩余限制与集成请求**：
  - 当前内置演示数据为合成样例，真实 `phase_2_3b_v1` 实验结论待 ML 侧导出真实 `benchmark_report.json`（含 `recall_at_50/100/200`、`hit_rate_at_50/100/200`、`oracle_ndcg_at_10_from_50/100/200`）后导入验证。
  - 若 ML 侧未来新增 ANN 索引召回率字段，建议与 `recall_at_*` 严格分离命名（例如 `ann_recall_at_*`），避免语义混用。

### Phase 2.3B 评审修复：诊断卡片评估人群一致性保护
- 在 [reportSchema.ts](../../frontend/src/lab/reportSchema.ts) 抽离共享函数 `checkPopulationMatch` 与 `partitionRowsByPopulation`，与 `ReferenceComparisonCard` 共用同一套 `n_users` / `n_labeled` 兼容判定规则（并保留 `null` 与非 `null` `n_labeled` 混用的向后兼容性）。
- 更新 `RetrievalDiagnosticsCard` 与 `RankingDiagnosticsCard`：检测到任意 `n_users` 或 `n_labeled` 不一致（无论是否声明或缺失 `reference_model`）时，展示显式 `role="alert"` 警告横幅，并按人群拆分为独立图表与独立表格以供单独查看，禁止跨人群直接横向对比；`RankingDiagnosticsCard` 仅在与参考模型人群一致的分组上绘制参考线。
- 新增 3 项回归测试（`bge_max` `40` vs `32` `n_users` 不一致、`n_users=32` 下 `n_labeled` `32` vs `28` 不一致、缺失参考模型与兼容/旧版混合 `null` 报告），`npm test` 通过 **9 passed / 70 passed**，typecheck 与双配置构建通过，`Scope OK: feature/frontend`。

## 11. Phase 2.3C 完成：面向用户的个性化发现体验与首次引导
- **基线同步**：启动前已 fast-forward 至 `origin/main`（`12acdc3`）。
- **核心交付**：
  1. **首次使用引导（`OnboardingFlow.tsx`）**：
     - 非阻塞式内联双步引导（`STEP 1/2` 选择动漫/电影；`STEP 2/2` 通过真实 `POST /api/v2/recommend` 获取首批推荐并可选标记「喜欢」），支持不选直接继续、随时跳过并仅在 `localStorage` 保存无敏感信息的 `prism.onboarding.completed.v1 = 'true'` 标记；已有会话状态（`state_version > 0` 或存在作品/收藏/喜欢/事件）绝不被重复拦截。
     - **严格顺序反馈队列**：引导页快速点击多个「喜欢」时通过 Promise 链顺序发送 `POST /api/v2/feedback`，每次使用最新权威 `state_version` 与有效 `snapshot_id`，无批量接口假设、无并发竞态。
     - 完整处理空结果、加载骨架屏与接口失败重试。
  2. **个性化发现看板与解释（`DashboardView.tsx`, `RecommendationCard.tsx`, `mediaMetadata.ts`）**：
     - 新增诚实的可观测状态条（`personalization-note`，如 `已记录 1 项明确喜欢` / `已按当前筛选条件展示`），不展示排名分或虚构匹配百分比。
     - 卡片新增平滑 `is-saved` / `is-liked` 状态过渡（遵守 `prefers-reduced-motion: reduce`）。
     - 空结果恢复增加跨频道切换快捷操作（`去看看电影` / `去看看动漫`）。
     - `buildGroundedExplanations` 新增基于元数据与 `evidence`/筛选主题重叠的**类型匹配**说明，保持严格有据可依，绝不编造历史喜欢引用、语义相似度或协同过滤话术。
  3. **片库与偏好管理（`LibraryDrawer.tsx`）**：
     - 升级为 3 标签单行视图：`已收藏` / `已喜欢` / `近期偏好`。
     - 清晰区分 `喜欢`、`收藏`、`已看`、`跳过` 徽章并明示「收藏不会自动视为喜欢」「不推断未经确认的偏好画像」。
     - 支持跨频道筛选（`全部频道` / `动漫` / `电影`）与分组展示，仅对 `active_events` 提供撤销操作；HTTP 模式下绝不伪造偏好或标题。
  4. **常驻 AI 助手体验（`AssistantPanel.tsx`）**：
     - 切换频道时保持挂载与历史上下文，新增按频道动态切换的起步建议（`试试这样问`）与追问建议（`继续追问`）。
     - 优化移动端输入提示（`enterKeyHint="send"`）与副标题诚实说明（`跨频道推荐对话 · 仅基于当前会话`，不声称已连接真实 Gemini 模型，不暴露密钥，预留语音输入至后续阶段）。
- **可视化 QA 与修复（`1440×900` / `768×1024` / `390×844`）**：
  - 修复 `.library-tabs` 在 3 标签下换行问题（改为 `repeat(3, minmax(0, 1fr))` 单行布局并调整 `.library-note` 间距）。
  - 修复桌面到平板（`1440px → 768px`）缩放时 `.prism-assistant-rail` 过渡期间短暂重叠 `<main>` 的缺陷（在 `max-width: 860px` 未打开态增加 `visibility: hidden`）。
  - 全部 3 档视口均通过零页面级横向溢出与零控制台错误检查。
- **新增/更新文件**：
  - `frontend/src/components/OnboardingFlow.tsx`（新增）
  - `frontend/src/styles/phase23c.css`（新增）
  - `frontend/src/main.tsx`
  - `frontend/src/App.tsx`
  - `frontend/src/components/DashboardView.tsx`
  - `frontend/src/components/RecommendationCard.tsx`
  - `frontend/src/components/LibraryDrawer.tsx`
  - `frontend/src/components/AssistantPanel.tsx`
  - `frontend/src/presentation/mediaMetadata.ts`
  - `frontend/src/styles/phase2.css`
  - `frontend/src/styles/layout.css`
  - `frontend/src/test/phase23c.test.tsx`（新增）
  - `docs/frontend/progress.md`
- **测试、构建与范围验证**：
  - `npm --prefix frontend test`：**10 passed / 78 passed**（`4.21s`；含 `phase23c.test.tsx` 8 项回归测试及全部既有测试）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）。
  - **默认构建（Lab 关闭）**：`tsc -b && vite build` 通过（`index-DEHk5_xe.js` `332.58 kB` / `98.97 kB` gzip，`index-Oz45x0nq.css` `56.67 kB` / `10.69 kB` gzip，`RecommendationLab-CN9RLPmy.js` `583.48 kB` / `163.08 kB` gzip）。
  - **开启构建（`VITE_ENABLE_RECOMMENDATION_LAB=true`）**：`tsc -b && vite build` 通过（`index-Dr_w3Sl0.js` `332.58 kB` / `98.97 kB` gzip，`RecommendationLab-CRan02tu.js` `583.48 kB` / `163.08 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **剩余限制与 API 集成需求**：
  - 若未来需要跨设备/跨刷新持久化引导完成状态或全量用户偏好画像，需后端新增对应会话/用户偏好接口（当前仅使用现有 `POST /api/v2/chat`、`POST /api/v2/recommend`、`POST /api/v2/feedback`、`GET /api/v2/session` 与无敏感信息的本地 `prism.onboarding.completed.v1` 标记）。
  - 当前 HTTP 模式在服务端未返回 `description` / `genres` / `themes` / 海报时仍优雅回退占位；完整媒体元数据依赖后续契约扩展（见 `docs/frontend/metadata-proposal.md`）。
  - 语音输入按规划预留至后续阶段。

### Phase 2.3C 集成评审修复：引导计数口径与反馈重试/冲突恢复
- **Issue 1（引导已喜欢计数失真）**：将 `OnboardingFlow.tsx` 的 `likedCount` 改为直接读取服务端权威 `likedKeys.length`，不再依赖当前可见 `items` 列表过滤；在后端开启个性化并立即移除已喜欢作品（包括删空列表）及撤销喜欢时，计数、提示文案与「完成并进入发现空间」按钮始终准确。
- **Issue 2（引导页错误处理与重试失配 / 双横幅冲突）**：
  - 抽离并复用集中式 `describeError(error, errorSource)` 与 `errorSource`（`session | recommend | feedback | chat`）；引导 Step 2 激活时抑制外层 `DashboardView` 重复错误横幅，仅保留单个 `onboarding-error` 横幅。
  - `handleOnboardingLikeItem` 复用集中式 `executeFeedback(..., { manageLoading: false })`；HTTP `503` 点击「重试原请求」时重发**原始 `/feedback` 载荷与原 `event_id`**（不再误调 `/recommend`）；HTTP `409 STALE_STATE` 仅提供「刷新当前列表」（`GET /api/v2/session?include=feedback`），绝不自动重放过期变更。
  - `applySessionState` 与 `invalidateSnapshot` 同步维护 `sessionRef` 与 `observedItemsRef`；队列中前序请求失败时按 epoch 立即中止后续排队请求并释放所有按钮 `disabled` 状态。
- **回归测试**（`frontend/src/test/phase23c.test.tsx` 新增 3 项，共 11 项）：覆盖个性化移除已喜欢作品（含最后一项清空列表及撤销后回落）、`/feedback` `503` 原 `event_id` 重试 + 队列中止解锁 + 单横幅、`/feedback` `409 STALE_STATE` 刷新会话而不重放 `/recommend`。
- **验证**：`npm test` **10 passed / 81 passed**；`typecheck` 与双配置生产构建通过；`python scripts/check_scope.py` 返回 `Scope OK: feature/frontend`。
- **限制**：本次修复未改动后端或共享契约，前端回归测试使用隔离 `fetch` 桩模拟真实个性化排除与 `409`/`503` 响应；真实 300-item FastAPI + PostgreSQL 端到端联调待集成侧复测确认。

## 12. Phase 2.3D 完成：消费者产品就绪评估与电影发现体验
- **基线同步**：启动前已 fast-forward 至 `origin/main`（`b2331ea`）。
- **核心交付**：
  1. **可复用电影元数据展示层**（`types/presentation.ts`, `presentation/mediaMetadata.ts`, `ItemArtwork.tsx`, `MetadataAttribution.tsx`）：
     - 扩展 `MediaPresentationMetadata` 支持 `localized_title`、`runtime_minutes`、`poster_url`、`poster_alt`、`metadata_source`、`metadata_attribution`。
     - 新增 `sanitizePosterUrl`（仅允许 `https://` 与同源相对路径 `/...`，拦截 `javascript:` / `http://` / `//...`），`ItemArtwork` 支持懒加载真实海报并在加载失败时自动回退本地棱镜占位图（`useId()` 消除多卡片渐变 ID 冲突）。
     - 新增 `MetadataAttribution` 署名组件，仅在显式提供来源时展示（mock 模式下明确标示「合成演示数据」，HTTP 无适配器模式下绝不伪造元数据或署名，绝不直连 TMDB 或引入 API 密钥）。
  2. **决策导向「就看这个」本地原型**（`ChooseThisDialog.tsx`, `phase23d.css`, `RecommendationCard.tsx`, `ItemDetailDrawer.tsx`, `DashboardView.tsx`, `App.tsx`）：
     - 在推荐卡片与详情抽屉中提供与「喜欢/收藏/看过/跳过」视觉和语义完全独立的 **`就看这个`** 动作按钮。
     - 确认弹窗复用 `useDialogA11y`（焦点锁定、`Escape` 关闭、焦点回归），显式声明仅保存在当前页面内存（不写 `localStorage`、不发后端事件、不采集统计）。
     - 确认后在看板展示柔和的 `chosen-banner`（「本次已选定：《…》」），支持随时更换或取消。
  3. **产品就绪文档**（`docs/frontend/product-readiness.md`, `docs/frontend/metadata-proposal.md`）：
     - 汇总首访体验审计结论、真实电影目录接入准备度、本地决策原型边界及 Phase 2.4 剩余依赖。
  4. **新增回归测试**（`frontend/src/test/phase23d.test.tsx`，4 项）：
     - 安全海报 URL 校验与 `onError` 占位回退、双标题/片长回退逻辑、HTTP 默认无伪造元数据与显式适配器热插拔、`就看这个` 无障碍弹窗与零网络写入/零持久化。
     - 同时将 `phase23c.test.tsx` 中 `503` 快速连击队列测试的 `20ms` 定时器改为确定性 Promise 门控，消除高负载并行测试下的竞态抖动。
- **测试、构建与范围验证**：
  - `npm --prefix frontend test`：**11 passed / 85 passed**（`3.78s`）。
  - `npm --prefix frontend run typecheck`：通过。
  - **默认构建（Lab 关闭）**：通过（`index-DzSAUTuZ.js` `342.84 kB` / `101.58 kB` gzip，`index-5seiOFsm.css` `61.88 kB` / `11.44 kB` gzip，`RecommendationLab-a5sDiu20.js` `583.16 kB` / `163.05 kB` gzip）。
  - **开启构建（`VITE_ENABLE_RECOMMENDATION_LAB=true`）**：通过（`index-h6zOQeXw.js` `342.84 kB` / `101.58 kB` gzip，`RecommendationLab-Dvb-oIPU.js` `583.16 kB` / `163.05 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **Phase 2.4 剩余前端依赖**：
  - 经批准的后端电影元数据只读字段/端点（详见 `docs/frontend/metadata-proposal.md`）。
  - 可选跨刷新个人片库摘要端点（`GET /api/v2/library`）。
  - 如需跨设备持久化「就看这个」决定或引导完成状态，建议评估独立于 `like` / `watched` 的契约字段。
  - 语音输入按规划预留。

## 13. Phase 2.4B 完成：电影发现体验与无海报电影卡片设计
- **基线同步**：启动前已 fast-forward 至 `origin/main`（`2e51352`）。
- **核心交付**：
  1. **集中式 18 词中文类型/主题词表与多选筛选**（`constants/catalog.ts`, `components/FilterBar.tsx`, `styles/phase24b.css`）：
     - 将词表完整扩展为 `docs/agent/wikidata-adapter-handoff.md` 规定的全部 18 个中文词：`心理博弈、悬疑、推理、科幻、奇幻、冒险、热血、治愈、恋爱、喜剧、日常、校园、运动、音乐、历史、战争、犯罪、恐怖`。
     - 集中管理 `MOVIE_PROMINENT_THEMES` / `ANIME_PROMINENT_THEMES` 与 `getProminentThemes` / `getSecondaryThemes`，便于 Codex 交付最终映射后单点更新。
     - 电影频道突出显示 13 个电影相关选项，其余 5 项支持 `更多` / `收起` 折叠展开（已选中的次要词始终保持可见）。
     - 支持多选（`aria-pressed` 清晰选中态）、`清空筛选`、无障碍键盘导航与显式 OR 语义说明（`匹配任意已选主题即可`）；跨频道切换至动漫时继续移除电影专有 `max_minutes` 上限并保留共享主题。
  2. **高质感无海报电影卡片（Editorial Cinema Plates）**（`presentation/genrePalette.ts`, `components/ItemArtwork.tsx`, `RecommendationCard.tsx`, `ItemDetailDrawer.tsx`, `ChooseThisDialog.tsx`, `OnboardingFlow.tsx`）：
     - 新增纯函数 `resolveGenrePalette`，严格依据服务端实际返回的 `genres` / `evidence`（无标签时回退电影/动漫中性光栅配色）生成确定性电影色板与几何折射纹样（`prism | orbits | grid | aperture | horizon | diagonal`）。
     - 无海报电影卡片呈现衬线首字/英文缩写字标（Monogram，`aria-hidden="true"` 避免重复标题语义冲突）、可选超大年份水印（仅在 `release_year` 存在时渲染）、可选类型眉标与片长，呈现刻意设计的影展/胶片质感，而非简陋的「暂无海报」占位框。
     - 严格兼容 `data-testid="poster-placeholder"` 并附加 `data-variant="editorial-movie"` 与 `data-palette="..."`。
     - 详情抽屉、推荐卡片与「就看这个」确认弹窗全面兼容无海报电影与超长多语言标题（`overflow-wrap: anywhere`）。
  3. **数据诚信**：
     - 绝不伪造海报、评分、上映年份、类型、简介、推荐解释或匹配百分比。
     - 合成元数据仅限显式 mock 模式；HTTP 模式仅渲染服务端实际可用字段。
     - 完整保留 `Like / Save / Watched / Skip / Undo / Choose This` 全部交互。
- **测试、构建与范围验证**：
  - `npm --prefix frontend test`：**12 passed / 89 passed**（`3.87s`；含 `phase24b.test.tsx` 4 项新测试覆盖 18 词集中词表、确定性色板、多选/OR 提示/清空/跨域剥离 `max_minutes`、空结果、HTTP 无元数据无海报卡片与年份水印边界、超长多语言标题与无障碍键盘关闭）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）。
  - `npm --prefix frontend run build`：通过（`index-CT4YIK_5.js` `355.03 kB` / `104.68 kB` gzip，`index-VSA7mM72.css` `64.46 kB` / `11.91 kB` gzip，`RecommendationLab-C7D5NrEV.js` `583.16 kB` / `163.05 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **剩余依赖**：
  - 真实 Wikidata 电影目录导入与最终规范化类型词表映射（待 Codex 完成 `WikidataMovieAdapter` 后单点更新 `frontend/src/constants/catalog.ts`）。
  - 后端展示资料只读接口（`original_title`、`release_year` 等）评审上线后，可通过既有 `MetadataProvider` 适配器无缝接入。
  - 若未来需展示经授权海报 URL，后端返回安全 `https://` 或同源相对路径即可由 `ItemArtwork` 直接渲染并在失败时自动回退至电影排版视觉卡。

## 14. Phase 2.4D 完成：真实电影看板就绪（5,000 部电影接入前准备）
- **开发分支**：`feature/frontend`（基线 `b91cd8e`，与 `origin/main` 最新 `2e51352` 保持一致）。
- **核心改动**：
  1. **电影 13 个目标类型优先筛选（`constants/catalog.ts`, `presentation/genrePalette.ts`）**：
     - 新增 `MOVIE_TARGET_GENRES`（按顺序优先展示）：`剧情、喜剧、纪录、恐怖、动作、冒险、奇幻、犯罪、恋爱、科幻、历史、战争、惊悚`。
     - 保留 `AVAILABLE_THEMES` / `ANIME_PROMINENT_THEMES` 原有 Anime 筛选词表不变（不混入 `纪录`/`动作`/`剧情`/`惊悚`）。
     - 为新增 4 类电影类型（`剧情`、`纪录`、`动作`、`惊悚`）补齐确定性影院色板与几何纹样。
     - 其余词（如 `心理博弈`、`悬疑`、`推理` 等）在电影频道下收进 `更多`，一旦选中仍保持可见；所有词表集中维护，待正式审核后可单点调整。
  2. **真实数据缺失与多语言标题健壮性（`components/ItemArtwork.tsx`）**：
     - 新增 `buildEditorialMonogram`：支持中文、英文、带重音拉丁语系（如 `Été 85`）、日文（`東京物語`）、西里尔文（`Сталкер`）及前导引号/标点剥离，按 Unicode 码点安全提取字标。
     - 在无中文片名、无海报、无评分、无简介、无片长时均优雅展示；绝不渲染虚构评分、内部推荐 `score`、百分比、虚构简介或虚构理由。
  3. **清晰的反馈影响说明（`App.tsx`）**：
     - 更新 `Like` / `Watched` / `Skip` / `Save` 的 Toast 反馈文案：
       - `like`：若作品已从当前列表移除，提示 `已喜欢，已从当前推荐中移出`；否则提示 `已喜欢，已加入明确偏好`。
       - `watched`：`已标记看过，后续将不再重复推荐`。
       - `skip`：`已跳过，暂不出现在当前列表`。
       - `save`：`已收藏，已加入待看片库`。
  4. **新增回归测试（`frontend/src/test/phase24d.test.tsx`，3 项）**：
     - 覆盖 13 个目标电影类型顺序与 Anime 词表隔离、4 种新类型色板。
     - 覆盖多语言与缺失元数据卡片（无中文名/无海报/无评分/无简介/无片长/带前导引号）。
     - 覆盖 `Like`、`Watched`、`Skip`、`Why this`（诚实回退）、多轮对话与 `503` 重试、空结果、切换领域及反馈影响提示。
     - 同步更新 `phase24b.test.tsx` 中因电影目标词表升级而调整的断言。
- **契约差异与未支持项声明（重要）**：
  - 当前 `contracts/README.md` v2 `POST /api/v2/feedback` 仅定义 `action: watched | save | like | skip | undo`，**不包含 `dislike` 或持久 `exclude` 动作**。
  - 按规范未擅自修改共享契约或后端代码，也未伪造前端假的 `dislike`/`exclude` 后端请求；如后端评审确认新增相应 `action`，前端可通过既有集中式 `executeFeedback` 管道低成本接入。
- **验证结果**：
  - `npm --prefix frontend test`：**13 passed / 92 passed**（`7.82s`）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）。
  - `npm --prefix frontend run build`：通过（`index-CFsVRyEi.js` `356.10 kB` / `105.08 kB` gzip，`index-VSA7mM72.css` `64.46 kB` / `11.91 kB` gzip，`RecommendationLab-BEd5zE6o.js` `583.16 kB` / `163.05 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **限制**：
  - 未直接读取 Wikidata 原始数据，未自行实现推荐算法，未依赖尚未上线的 API 字段。
  - 真实 5,000 部电影导入后端后的端到端联调待集成侧完成导入并启动服务后验证。

### Phase 2.4D 收尾：跨领域筛选条件兼容性修复
- **问题定位**：`App.tsx:handleDomainSwitch` 原本保留全部 `themes`，会导致电影独有类型（`动作`、`纪录`、`惊悚`、`剧情`）带入动漫频道，或动漫独有主题（`校园`、`治愈`、`心理博弈` 等）带入电影频道，产生隐藏或跨领域无效筛选；且 `catalog.ts` 的 `getSecondaryThemes('movie')` 仍混入了动漫词表。
- **最小修复**：
  - [catalog.ts](../../frontend/src/constants/catalog.ts)：新增 `getSupportedThemes(domain)` 与 `filterThemesForDomain(targetDomain, themes)`；`getSecondaryThemes('movie')` 仅基于电影目标 13 词计算。
  - [App.tsx](../../frontend/src/App.tsx)：手动切换频道时仅保留目标频道支持的共享主题，清除不支持主题及领域专有限制（`max_minutes` / `max_episodes`），当存在被清除项时通过 Toast 明确告知数量；完整保留助手会话、历史消息与反馈状态。
  - [FilterBar.tsx](../../frontend/src/components/FilterBar.tsx)：增加安全兜底，若服务端 `/chat` 或 `/session` 返回了当前领域标准词表之外的活动标签，仍将其渲染为可见可取消的选中芯片，杜绝不可取消的隐藏筛选。
- **回归测试**：在 `phase24d.test.tsx` 新增双向跨频道切换测试（`动作/纪录/惊悚/剧情`、`校园/治愈/心理博弈` 与共享 `科幻/奇幻/喜剧`，含助手历史与收藏/喜欢状态保持、片长/集数隔离），同步更新 `phase24b.test.tsx` 断言。
- **验证**：`npm test` **13 passed / 93 passed**；`typecheck`、`build`、`check_scope.py` 结果见提交记录。

## 15. Phase 2.5A 完成：Personalized Onboarding UX（电影偏好初始化）
- **基线同步**：已 fast-forward 至 `origin/main`（`9139ec5`）。
- **核心改动**：
  1. **电影偏好初始化三步引导（`OnboardingFlow.tsx`, `App.tsx`, `phase23c.css`）**：
     - 保留 Anime 原有 2 步引导与跨频道会话行为不变。
     - 电影频道新增 `STEP 2 / 3`（`data-step="genres"`）类型选择：复用集中式 13 个 `MOVIE_TARGET_GENRES`，支持多选、键盘操作、「不确定口味，直接看看」、「返回重选类型」与「跳过引导」。
     - **严格语义隔离**：选择类型仅用于调用 `POST /api/v2/recommend` 寻找候选电影，**绝不写入 `/api/v2/feedback` 长期喜欢记录**；只有用户明确点击「喜欢」才会提交反馈。
     - **完成初始化清理与并发保护**：点击「完成并进入发现空间」时等待任何在途 `Like` 完成，仅在无未处理反馈失败且使用过临时类型筛选时重新调用 `POST /api/v2/recommend`（`themes: []`）清除临时筛选；跳过引导时直接保存本地完成标记且不发多余请求。
  2. **反馈进度视觉表达（`OnboardingFlow.tsx`, `phase23c.css`）**：
     - 新增非强制 3 部目标进度条（`data-testid="onboarding-progress-state"`），清晰区分 `empty`（尚未选择）、`partial`（1–2 部）、`ready`（3 部及以上）与提交中（`onboarding-sync-note`）状态，鼓励而非强制挑选 3 部。
     - 绝不声称已训练模型或已了解用户，绝不展示虚构匹配百分比。
     - 无候选结果时提供「返回重选类型」与「不限类型重新找片」快捷恢复；错误与重试完整复用现有 `onboarding-error` 单横幅机制。
  3. **看板个性化清晰度（`DashboardView.tsx`, `LibraryDrawer.tsx`, `App.tsx`）**：
     - `personalization-note` 在存在已喜欢记录时变为可点击入口（`查看已喜欢`），点击直达 `LibraryDrawer` 的「已喜欢」标签页，便于随时查看与撤销。
- **测试、构建与范围验证**：
  - `npm --prefix frontend test`：**14 passed / 96 passed**（`8.07s`；新增 `phase25a.test.tsx` 3 项测试覆盖 13 类型选择零 feedback 写入、键盘选择、0→1→3 进度态、返回保留选择、完成清除临时筛选、在途 Like 禁用完成/跳过、空候选放宽类型恢复、跳过不发多余请求及 `personalization-note` 直达已喜欢标签；同步适配 `phase23c.test.tsx` 中电影引导多出类型步的交互）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）。
  - `npm --prefix frontend run build`：通过（`index-0s7mlThW.js` `362.83 kB` / `107.00 kB` gzip，`index-DPwemxyR.css` `66.11 kB` / `12.13 kB` gzip，`RecommendationLab-BWXvSBgT.js` `583.16 kB` / `163.05 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **限制**：
  - 引导完成状态继续仅在浏览器本地保存无敏感信息的 `prism.onboarding.completed.v1 = 'true'` 标记。
  - 未修改后端、推荐模块或共享契约，未引入 `dislike` / `exclude` API。

## 16. Phase 2.5B 完成：Product Experience and Agent UI
- **基线同步**：已 fast-forward 至 `origin/main`（`28e05a8`）。
- **核心改动**：
  1. **修复引导跳过与返回时的临时类型筛选残留（`App.tsx`, `DashboardView.tsx`）**：
     - 定位并修复两个真实问题：
       - `handleOnboardingSkip` 原先未清除已在服务端生效的电影临时筛选（`themes`），用户在选择电影类型并点击「找候选电影」后再点「跳过引导」，临时筛选会被错误带入 Dashboard。
       - 用户拉取带临时筛选的候选电影后若点击「重选类型 → 重选频道」，`DashboardView.tsx` 原先只在 `session.items.length === 0 && !hasFilters` 时渲染第 1 步 `OnboardingFlow`，导致页面直接掉回带临时筛选的 Dashboard 且引导状态未结束。
     - 修复方案：新增 `hasServerSeedFilterRef`，将完成与跳过统一收敛到 `finishOnboarding(reason)`；仅在确实向服务端应用过电影临时筛选、无未处理反馈失败且当前仍处于电影带筛选态时，基于最新 `state_version` 重新发起 `POST /api/v2/recommend`（`themes: []`），完整保留已提交的 `Like` 反馈；未应用服务端临时筛选（如仅在 UI 勾选或「不确定口味」模式）时绝不发送多余请求；`handleOnboardingBackToDomain` 保留 `hasServerSeedFilterRef`，保证「返回 → 跳过」同样清理干净。
     - `DashboardView.tsx` 在 `onboardingStep === 'domain' && (session.items.length > 0 || hasFilters)` 时也保持展示 `OnboardingFlow`，确保返回第 1 步流程连续完整。
  2. **优化常驻 Agent 界面（`AssistantPanel.tsx`, `phase25b.css`）**：
     - 上下文标签栏新增严格来源于 `session.items.length` 的 `当前推荐 N 部` / `当前无结果` 提示（`data-testid="assistant-result-count"`）。
     - 助手消息携带 `snapshot_id` 时展示轻量的 `已同步列表` 关联提示（`data-testid="assistant-sync-cue"`），保持回复简洁且不伪造模型运行状态或 Gemini 声明。
     - 扩充电影/动漫快捷偏好表达芯片并增加 `role="group"` 无障碍语义；移动端抽屉聚焦状态下支持 `Escape` 关闭（桌面端不误折叠）；移动端优化芯片最小点击高度并遵循 `prefers-reduced-motion`。
  3. **准备未来语音交互组件骨架（`VoiceInputControl.tsx`, `phase25b.css`）**：
     - 实现完整 5 态受控组件：`idle` / `listening` / `processing` / `speaking` / `error`，具备完整的无障碍标签、`aria-live` 与错误 `role="alert"` 提示、取消与重试回调。
     - **严格默认隐藏**：`enabled` 默认为 `false`（直接返回 `null`），在 `App.tsx` 中保持未启用状态，确保正式用户绝不会看到尚未接入真实语音服务的虚假可用麦克风入口。
- **变更文件**：
  - `frontend/src/App.tsx`
  - `frontend/src/components/DashboardView.tsx`
  - `frontend/src/components/AssistantPanel.tsx`
  - `frontend/src/components/VoiceInputControl.tsx`（新增）
  - `frontend/src/styles/phase25b.css`（新增）
  - `frontend/src/main.tsx`
  - `frontend/src/test/phase25b.test.tsx`（新增）
  - `docs/frontend/progress.md`
- **测试、构建与范围验证**：
  - `npm --prefix frontend test`：**15 passed / 102 passed**（`5.62s`；新增 `phase25b.test.tsx` 6 项测试，覆盖：带临时电影筛选与已提交 Like 跳过引导、返回第 1 步后跳过引导、UI 勾选未拉取及「不确定口味」跳过零多余请求、`AssistantPanel` 结果与同步提示/快捷芯片/移动端 `Escape`/无 Gemini 与无默认语音控件、`VoiceInputControl` 默认隐藏及全部 5 态 mock 交互、真实 HTTP 模式空白首页/无海报长英文片名/Like 移除/切频道/刷新恢复/撤销恢复）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）。
  - `npm --prefix frontend run build`：通过（`index-BTO7-mfN.js` `368.07 kB` / `108.43 kB` gzip，`index-CgqG_QRa.css` `68.00 kB` / `12.39 kB` gzip，`RecommendationLab-Cq0C78O9.js` `582.80 kB` / `162.97 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **限制**：
  - 语音交互目前仅完成前端组件骨架与 mock 验证，未接入真实语音识别/合成服务，正式页面默认隐藏。
  - 未修改后端、推荐模块或共享契约，未合并或部署。
  - 真实后端联调下端到端流转与多端视觉核验待后续联调环境启动后补充。

## 17. Phase 2.6B 完成：全球化 i18n、双语电影名称接口与 2:3 海报卡片
- **基线同步**：已 fast-forward 至 `origin/main`（`555efb8`），参考只读交接包 `Prism-26B/START.md`、`gemini_titles.ts`、`sample.json`。
- **核心改动**：
  1. **全局 i18n 国际化机制（`i18n/messages.ts`, `i18n/I18nContext.tsx`, `HeaderBar.tsx`）**：
     - 仅开放简体中文（中国大陆）`zh-CN` 与 `en` 两种语言；首次按浏览器语言自动选择（`/^zh(?:-|$)/i` → `zh-CN`，否则 `en`）。
     - 顶部提供一键切换按钮（`data-testid="locale-toggle-btn"`），主动选择持久化至 `localStorage`（`prism.locale.v1`），同步更新 `document.documentElement.lang` 与页面标题。
     - 完整覆盖引导页、导航、筛选、卡片、详情、反馈、收藏/片库、空状态、错误、就看这个确认弹窗与助手界面框架；Developer Lab 按约定暂缓。
     - **严守状态隔离**：切换语言**不触发** `/recommend`、`/chat`、`/feedback` 或 `/presentations/lookup`，保留滚动位置、输入框草稿、喜欢/收藏记录、筛选条件与历史对话原文。
     - 筛选标签仅翻译展示文字，发往后端的类型/主题键保持原中文值；英文界面诚实标注对话解析当前仅支持中文输入，不翻译用户输入与历史回复原文。
  2. **双语电影名称与独立只读批量查询（`presentation/bilingualTitles.ts`, `api/presentations.ts`, `App.tsx`）**：
     - 按 `gemini_titles.ts` 约定实现 `selectLocale`、`displayTitle`、`displaySecondaryTitle` 与 `batches`（过滤 `movie:wikidata:Q...`、按首次出现去重、每批最多 50 个）。
     - `lookupPresentations` 对接同源 `POST /api/v2/presentations/lookup`：首页不阻塞先渲染现有结果，按 `item_key` 就地补全双语片名，严禁前端重排或把旧 `title` 写回本地化字段。
     - 明确区分三类结果：已确认双缺失（`title_zh_cn: null, title_en: null` → `片名待补` / `Title unavailable`）、响应省略/键不匹配（回退旧 `item.title`）与请求失败（`displayLookupFailed: true`，仅显示被动说明 `role="note"`，不覆盖既有有效缓存、不阻断页面）。
     - 使用 `AbortController` + 递增序号防止旧慢响应覆盖新列表；独立合成样例（`sample.json` 同构）仅限 `mock` 模式使用。
  3. **2:3 电影海报卡片与无海报排版优化（`phase26b.css`, `ItemArtwork.tsx`, `RecommendationCard.tsx`, `ItemDetailDrawer.tsx`）**：
     - 电影列表升级为响应式 `2:3` 海报网格（桌面多列自适应，手机双列），详情抽屉电影海报槽同步采用 `2:3` 比例。
     - 支持安全 `poster_url` 渲染并在加载失败（`onError`）时自动降级为排版占位板，绝不留破图；无海报时保留克制的单色编辑型版式（首字标识、类型提示与仅在真实存在时显示的年份/片长，不重复堆叠片名）。
     - **视觉降噪**：减弱环境光球与折射光束透明度，去掉卡片顶部彩色条、多层阴影与高亮渐变按钮，统一为更清爽的单层 `1px` 细边框与哑光质感。
- **桌面与手机端双语演示步骤**：
  1. 桌面端（≥1280px）打开首页，点击「电影」频道查看 `2:3` 海报网格；点击顶部语言切换按钮可在 `zh-CN` ↔ `en` 间就地切换，核对片名、筛选标签（如 `犯罪` ↔ `Crime`）、卡片操作与助手界面框架同步更新且无额外网络请求。
  2. 在片库、详情抽屉及「就看这个」弹窗中核对双语主/副标题与 `2:3` 海报槽；输入对话草稿后再切换语言，确认草稿与历史对话原文保持不变。
  3. 刷新页面确认语言选择已被记住；在手机宽度（如 `390×844`）下核对电影双列 `2:3` 卡片、顶部语言切换按钮与助手抽屉无裁切或横向溢出。
- **验证结果**：
  - `npm --prefix frontend test`：**16 passed / 107 passed**（新增 `phase26b.test.tsx` 5 项测试，全面覆盖 `test_titles.mjs` 断言、批量查询与失败隔离、零请求原地切语言、草稿与原文保留、英文筛选发送原中文键、语言持久化、慢响应防覆盖、`2:3` 海报图与破图降级）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）。
  - `npm --prefix frontend run build`：通过（`index-CdM3osh0.js` `393.86 kB` / `116.82 kB` gzip，`index-YyVEwPr5.css` `71.92 kB` / `13.05 kB` gzip，`RecommendationLab-DYDiKx3m.js` `582.80 kB` / `162.97 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **未验证项与待集成边界**：
  - `POST /api/v2/presentations/lookup` 尚待后端 `feature/agent-backend` 与公共契约联调接通；当前通过隔离 mock 与 HTTP mock 测试验证。
  - 真实 5,000 部电影双语数据覆盖与浏览器人工视觉核验待集成环境启动后补测。
  - Developer Lab（`RecommendationLab`）按 `START.md` 约定暂缓国际化。
  - 未修改 `app/`、`backend/`、`ml/`、`contracts/` 或根配置文件，未接入任何第三方图片服务，未合并或部署。

### Phase 2.6B 联调修正：动态双语 Toast、撤下缓存清理与遗漏 i18n 审计
- **补丁应用**：已按 `Prism-26B-review/README.md` 校验并应用 `frontend.patch`（`git apply --check` / `git apply` 通过；**未触碰** `contract.patch`，也未提交任何补丁或压缩包）。
- **核心修复**：
  1. **撤下展示资料后清理旧缓存（`App.tsx`）**：最新一次 `lookupPresentations` 返回后直接以 `setDisplayEntries(result.entries)` 替换旧展示缓存（空键集合时同步清空）；后端成功响应中省略的键不再沿用旧译名，失败批次仍回退旧卡片片名，已明确返回 `null/null` 的记录仍显示本地化占位；无额外后台轮询。
  2. **动态双语反馈通知（`App.tsx`, `messages.ts`）**：`toast.text` 升级为结构化 `NoticeText`，显示时按当前 `locale` 和 `displayEntries[item_key]` 实时计算文案与双语片名，在提示消失前切换语言可即时更新，历史聊天保留原文。
  3. **同类国际化遗漏排查与补齐（`App.tsx`, `messages.ts`, `DashboardView.tsx`, `OnboardingFlow.tsx`, `ItemArtwork.tsx`）**：
     - 将「就看这个」确认、频道切换、引导清除临时筛选、旧响应忽略（`staleChat` / `staleRecommend`）、冲突/过期系统消息、开发模拟工具提示与未知错误兜底文案全部纳入 `NoticeText` / `MESSAGES` 字典。
     - 补齐 `DashboardView` 加载骨架 `aria-label`、`OnboardingFlow` 偏好步骤 `aria-label` 及 `ItemArtwork` 合成概念海报 `aria-label` 的多语言支持。
     - 已确认 `VoiceInputControl.tsx` 当前默认隐藏（`enabled={false}`），待后续接入真实语音服务时一并国际化；Developer Lab 维持按约定暂缓。
- **验证结果**：
  - `git diff --check`：通过
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**16 passed / 108 passed**（`28.18s`，含新增回归用例 `drops omitted localized data after a fresh lookup and renders feedback in the current locale`）
  - `npm --prefix frontend run build`：通过（`index-C5nhGwNw.js` `395.61 kB` / `116.87 kB` gzip，`index-YyVEwPr5.css` `71.92 kB` / `13.05 kB` gzip，`RecommendationLab-DGC8gLHR.js` `582.80 kB` / `162.97 kB` gzip）
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`
- **待联调说明**：若管理端刚撤下某部电影展示资料，浏览器需在下一次查询或页面刷新后同步；无新增契约变更或后台轮询。

## 18. Phase 2.7A 完成：Typographic Poster Card 系统与克制编辑式视觉语言
- **基线核对与同步**：已确认 `b61763c` 已合入 `origin/main`（PR #26，`5c9a279`），并将 `feature/frontend` cleanly fast-forward 至 `5c9a279`。
- **核心改动**：
  1. **确定性 Typographic Poster 生成系统（`presentation/typographicPoster.ts`, `components/TypographicPoster.tsx`）**：
     - 使用本地 SVG + CSS（零外部图片源、零字体依赖、零 API 变更）实现 **4 套差异显著的 2:3 编辑式海报版面**：
       - `orbital`：瑞士几何轨道与细十字参考线，居中无衬线单字标识。
       - `cutblock`：包豪斯 / Criterion 风格斜切哑光色块，左下锚定粗体首字。
       - `bookplate`：Letterboxd / A24 风格留白档案书封，双层极细线框与居中衬线首字。
       - `stripe`：唱片/经典电影海报竖向色带节奏，右侧错位排布。
     - **严格确定性**：构图变体、几何偏移、翻转方向与无元数据回退色板**完全基于稳定 `item_key`（FNV-1a 32-bit 哈希）**派生，刷新、切语言（`zh-CN` ↔ `en`）或调整排名均不会跳变。
     - **诚实数据边界**：采用克制的胶片印刷哑光色系（赭石、石油蓝、酒红、赤陶、苔藓绿、石墨灰、档案纸等），仅在真实存在类型/依据、年份或片长时展示对应标签与年代（`decadeLabel`）；绝不虚构导演、评分、年份、奖项或分数，也不暴露原始 `item_key`。
     - **双缺失片名与破图兜底**：双语片名均确认缺失（`null/null`）时，海报内不生成“片”或“TU”等误导性首字，改为抽象极简横线徽记并提示本地化占位；真实图片与坏图降级（`onError`）继续由 `ItemArtwork` 完整承接，卡片下方 `<h3>` 独占完整可读片名，杜绝机械重复。
  2. **跨组件统一接入与克制视觉降噪（`ItemArtwork.tsx`, `RecommendationCard.tsx`, `ItemDetailDrawer.tsx`, `ChooseThisDialog.tsx`, `OnboardingFlow.tsx`, `styles/phase27a.css`, `main.tsx`）**：
     - 电影列表卡片、单片详情抽屉、「就看这个」确认弹窗及引导页均统一传入 `itemKey` 与 `isMissingTitle`，确保同一影片在不同视图下保持一致的排版海报。
     - 进一步收敛环境光球、移除折射光束与冗余玻璃拟态（`backdrop-filter`），统一扁平深色底面与单层 `1px` 细边框，参考 Apple TV、Letterboxd 与 Spotify 的内容优先层级。
     - 完整保留 `b61763c` 的语言切换、实时双语 Toast、撤下资料清缓存与全部推荐/反馈/跨频道助手交互；Developer Lab 保持不动。
- **本机预览步骤**：
  1. 启动 `npm --prefix frontend run dev`，访问 `http://127.0.0.1:5173/`。
  2. 切换至「电影」频道，在桌面宽度 `1440×900` 下核对 4 套 2:3 排版海报（`orbital` / `cutblock` / `bookplate` / `stripe`）、色板克制感及详情抽屉一致构图。
  3. 切换 `zh-CN` ↔ `en` 并对比卡片构图与偏移不跳变，在 `390×844` 下检查双列 2:3 网格无横向溢出、长标题与操作按钮无冲突。
- **测试、构建与范围验证**：
  - `git diff --check`：通过
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**17 passed / 111 passed**（`19.10s`；新增 `phase27a.test.tsx` 3 项测试，覆盖 12 张合成卡片：超长英文、超长中文、双语、仅英文、仅大陆、双缺失、多类型、无元数据、合成海报图与破图降级、4 套布局确定性稳定性与详情抽屉一致性；同步更新 `phase24b.test.tsx` 与 `phase24d.test.tsx` 的新 class/palette 选择器并完整保留原有行为断言）。
  - `npm --prefix frontend run build`：通过（`index-C1KIOV53.js` `398.37 kB` / `118.49 kB` gzip，`index-DKl9wSHN.css` `75.63 kB` / `13.66 kB` gzip，`RecommendationLab-wXdNQ_5R.js` `582.80 kB` / `162.97 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **限制与待办**：
  - 本轮未连接外部图片生成 API 或第三方图源；真实 5,000 部电影实机截图人工复核待联调环境确认。
  - 未修改后端、推荐模块或共享契约，未合并或部署。

## 19. Phase 3A 完成：助手等待反馈、条件变化确认与澄清状态保护
- **基线核对与同步**：已确认 `0f76a57` 已合入 `origin/main`（PR #29，`44752c5`），工作区干净并 fast-forward 至 `44752c5`。
- **核心改动（小范围增量改进）**：
  1. **保持当前列表可见 + 分级延迟进度提示（`App.tsx`, `AssistantPanel.tsx`, `phase3a.css`, `messages.ts`）**：
     - 拆分 `chatPending` 与 `loading`，提交对话期间**不再将推荐列表替换为骨架屏**；通过 `chatInFlightRef` 同步防抖防止快速重复点击，同时通过 `DashboardView.actionsBusy` 避免并发误操作。
     - `< 500ms` 不显示进度提示（避免快响应闪烁）；`≥ 500ms` 在助手区域显示简短提示（`正在整理条件…` / `Updating filters…`）；`≥ 4000ms` 切换为 `还在处理中，请稍候…` / `Still working on it…`，具备 `role="status"` 与 `aria-live="polite"`，绝不声称正在调用特定模型。
     - 失败时立即清除等待态；仅在可重试的瞬时错误（`503` / `NETWORK_ERROR`）且草稿框为空时回填原消息文本并保留内联「重试」（复用原 `request_id`），`409 STALE_STATE` / `IDEMPOTENCY_CONFLICT` 不回填草稿也不自动重放；后续对话成功后清除旧错误气泡上的过期 `retryRequest`。
     - 滚动仅作用于助手消息区，遵循 `prefers-reduced-motion`（`auto` vs `smooth`）。
  2. **服务端确认条件变化高亮与澄清无变化保护（`App.tsx`, `AssistantPanel.tsx`, `types/contract.ts`）**：
     - `ChatTranscriptEntry` 新增纯 UI 字段 `listChanged?: boolean`（不修改服务端契约）。
     - 仅在 `!result.staleIgnored` 后比对服务端返回的 `prevFilters` vs `nextFilters`、`items.length` 与 `snapshot_id`；短暂（`2.2s`）强调实际变化的条件芯片（频道、结果数、集数/分钟上限、新增 `#主题`），跨频道自动移除旧单位。
     - 澄清/无变化回复（无 `event_id`、无筛选/快照变化）保持原列表与条件不变，不显示高亮、不标 `已同步列表`、不弹成功 Toast。
     - 覆盖 `zh-CN` 与 `en` 界面文案，绝不翻译服务端 `reply` 原文，也不根据用户原文猜测条件或虚构排除项/个性化原因。
- **验证命令与结果**：
  - `git diff --check`：通过
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：
    - 首次运行发现 2 处真实 UX 问题：1）`409` 不可重试错误也回填草稿导致 `App.test.tsx` 后续输入拼接；2）`503` 重试成功后旧错误气泡残留 `重试` 按钮。均已修复。
    - 复跑结果：**18 passed / 115 passed**（`31.42s`；新增 `phase3a.test.tsx` 4 项测试覆盖快速/慢响应/长等待、防重复点击、无模型名声明、服务端确认条件高亮与跨频道去旧单位、澄清无 Toast/无同步标、503 重试与 409 刷新无重放、旧响应晚到忽略）。
  - `npm --prefix frontend run build`：通过（`index-DG8TuKj0.js` `401.26 kB` / `119.49 kB` gzip，`index-DzTMlbC-.css` `76.40 kB` / `13.78 kB` gzip，`RecommendationLab-CRSf26me.js` `582.80 kB` / `162.97 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **浏览器核验**：
  - 通过本地 `http://127.0.0.1:5173/`（mock 模式）执行“想看心理博弈类动漫，最多12集 → 换成电影，两小时以内 → 如果收藏第二部会怎样？”，确认桌面（`1280×800` 布局框）与手机（`390×844`）均无横向滚动或裁切；切换电影后旧 `≤ 12 集` 移除并更新为 `≤ 120 分钟`；询问收藏问题后未标 `已同步列表`、列表保持两部电影不变。
  - 截图仅保存在浏览器证据目录（未入库）：`browser_evidence/0dd24c22-1dd6-4532-8a61-f2c4bfa2eff8/final_step_20.png`。
- **未测项与限制**：
  - 本轮未连接真实后端语义解析服务（mock 模式不执行本地自然语言解析，澄清回复按约定展示演示说明）；真实后端“2020 年以后”等限制说明与跨轮澄清联调待集成环境验证。
  - 未修改 `app/`、`backend/`、`ml/`、`contracts/` 或根配置文件，未新增依赖，未合并或部署。

## 20. Phase 3B 完成：首次访问电影优先引导、诚实标签语义与模拟 AI 设置预览
- **基线同步**：已确认 `e1199b3` 已合入 `origin/main`（PR #32，`738da65`），工作区干净并 fast-forward 至 `738da65`。
- **核心改动**：
  1. **HTTP 模式首访电影优先引导（`App.tsx`, `DashboardView.tsx`, `OnboardingFlow.tsx`, `phase3b.css`）**：
     - 仅在 `client.mode === 'http'` 时，向全新空会话的引导第 1 步优先展示「电影 · Movie」入口及说明（不修改服务端初始空会话字段，不声称动漫未上线），同时保留清晰的「动漫 · Anime」和「跳过引导」。
     - 首访用户若直接从第 1 步点击「跳过引导」，通过现有 `POST /api/v2/recommend`（`domain: 'movie', themes: []`，无 `/chat`）直接加载电影列表；手动选择动漫、已有快照、老会话或刷新后的非空动漫会话均保持原状不被拉回电影；`mock` 模式保持原有双频道顺序不变。
     - 若从类型选择步（`genres`）或偏好步跳过，延续 Phase 2.5A/2.5B 的零多余请求与临时筛选清理逻辑。
  2. **诚实标签语义与清晰反馈区分（`messages.ts`, `mediaMetadata.ts`）**：
     - 将卡片和详情页的 `推荐依据` / `Evidence` 文案调整为更诚实的 **`相关标签` / `Related tags`**，并在说明中明确提示标签可能仅来自当前筛选条件，不单独代表个性化因果；绝不展示虚构匹配百分比、画像、在线状态或评分。
     - 保持「喜欢」「收藏」「已看」「跳过」「撤销」各自独立，复用服务端权威反馈与片库已喜欢撤销入口。
  3. **开发/mock 工具内 AI 设置预览弹窗（`AiSettingsPreviewModal.tsx`, `HeaderBar.tsx`, `App.tsx`, `useDialogA11y.ts`）**：
     - 仅在 `devToolsEnabled`（开发/mock 模式）下挂载，从顶部模拟工具弹窗进入；**正式 HTTP 页面不展示该菜单、任何密钥输入框、TV/Game 或语音按钮**。
     - 完整覆盖基础模式（无需 Key）、可选模型入口（假提供方 + 只读占位符 `demo-key-placeholder-••••`）、连接中、连接失败、回到基础模式 5 个状态；明确标注模拟，零可编辑密码/密钥框、零存储写入、零日志、零网络请求。
     - 修复 `useDialogA11y.ts` 焦点恢复缺陷：当弹窗从已卸载 popover 内部打开导致 `document.activeElement` 退回 `document.body` 时，正确回退至 `fallbackFocusSelector`（`[data-testid="dev-tools-toggle"]`）。
- **未来最小后端契约提案（待评审，暂未接入）**：
  - 若未来正式支持 Web BYOK / 多提供方模型配置，建议先在公共契约评审最小只读能力声明与连接状态字段：
    - `GET /api/v2/assistant/capabilities` → `{ mode: "basic" | "configured", supported_providers: Array<{ id: string, label: string, requires_key: boolean, host_accessible: boolean }> }`（注：服务端无法直接访问访客本机 Ollama）。
    - 可选会话级连接测试结果（绝不回传、落库或记录明文密钥）。
- **60 秒人工演示步骤**：
  1. **已真实接入**：在 HTTP 空会话（已清除本地 `prism.onboarding.completed.v1`）打开首页 → 确认优先显示「电影 · Movie」与「动漫 / 跳过」→ 点「跳过引导」直入电影推荐 → 点「喜欢」确认计数独立于「收藏」→ 打开「片库 / 已喜欢」撤销 → 切换 `English` / `简体中文` 确认「相关标签 / Related tags」与助手会话保持不变。
  2. **仅供开发预览**：在 mock 模式打开顶部「模拟工具 → AI 设置预览（模拟）」→ 依次点击「预览可选模型入口 → 模拟连接测试 → 回到基础模式」→ 按 `Escape` 确认关闭且焦点回到「模拟工具」按钮。
- **验证命令与结果**：
  - `git diff --check`：通过
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**19 passed / 118 passed**（`19.77s`；新增 `phase3b.test.tsx` 3 项测试覆盖 HTTP 新会话优先电影/跳过直入电影无 `/chat`/手选动漫保留、非空动漫刷新不被拉回/诚实相关标签/503 失败不假成功/点赞收藏独立与撤销/中英切换、mock AI 预览无密钥输入/零存储与零请求/`Escape` 焦点恢复）。
  - `npm --prefix frontend run build`：通过（`index-DqmduNbi.js` `411.01 kB` / `122.31 kB` gzip，`index-BPyiq7OT.css` `78.37 kB` / `14.07 kB` gzip，`RecommendationLab-CSINNIJJ.js` `582.36 kB` / `162.83 kB` gzip）。
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`。
- **未验证事项与限制**：
  - 本轮使用隔离 HTTP mock 客户端验证，未连接真实 FastAPI + PostgreSQL 服务与真实模型；真实两端不同喜欢历史对照排序及“取消时长，其他照旧”联调待集成验收执行。
  - 未修改 `app/`、`backend/`、`ml/`、`contracts/` 或根配置文件，未合并或部署。

## 21. Phase 4 第一轮完成：双主题深色界面、全片库搜索、同名区分、推荐解释与诚实边界
- **基线核对**：分支 `feature/frontend`（HEAD `81f2cf5`），共同基线 `origin/main` `738da65`，验收标签 `phase-3b-acceptance`；保留未跟踪 `docs/frontend/HANDOFF.md` 未删除。严格仅改动 `frontend/` 与 `docs/frontend/`。
- **来源合规声明**：Phase 4 **未接入 TMDB**（`frontend/src` 内零 `themoviedb` / `tmdb.org` / `api.tmdb` / `image.tmdb` 引用，无免费 Key 配置，无虚构剧情简介、评分或仿制图片）。
- **核心改动**：
  1. **深色双主题与紧凑头部（`styles/phase4.css`, `main.tsx`）**：
     - 电影主色 `#0088af`、高亮 `#6dfaff`；动漫主色 `#31e5ff`、高亮 `#ffc2ee`；高亮统一用于 `:focus-visible`、选中态、爱心与助手入口，浅色按钮统一使用深色文字（`--accent-btn-ink` / `--accent-highlight-contrast`）。
     - 头部高度收敛至 `56px`（移动端自适应换行承载搜索栏），桌面保留右侧常驻助手，移动端保留浮动入口。
  2. **顶部常驻全片库中英文搜索（`components/CatalogSearchBar.tsx`, `components/HeaderBar.tsx`, `api/client.ts`, `mocks/mockServer.ts`）**：
     - 明确标注 **`全片库` / `Full catalog`**；支持 `/` 聚焦（输入框/弹窗内自动忽略）、`Esc` 清空并退出、`250ms` 防抖、`AbortController` 取消与递增序号丢弃过期响应。
     - 结果同时展示 `year`（无年份显示 `年份未知` / `Year unknown`，绝不虚构）与 `item_key` 以区分同名电影；搜索、查看详情、关闭弹窗均不改动 `state_version`、`snapshot_id`、`filters` 或喜欢记录；`409 STALE_STATE` 仅提示刷新不自动重放。
     - **诚实能力门控**：`client.canLikeFromSearch` 在 `http` 模式下严格为 `false`（**不开放**搜索喜欢按钮，绝不借用推荐 `snapshot_id`），遇到后端 `404`/`405`/`501` 诚实提示「全片库搜索接口待后端上线」；仅 `mock` 模式内置合成同名样例（`潮汐轨道` 2016 vs 2023，零 TMDB）演示 `search_id` 喜欢（禁止同时携带 `snapshot_id`）与撤销。
  3. **卡片精简、详情分离与「为什么推荐」（`components/RecommendationCard.tsx`, `components/ItemDetailDrawer.tsx`, `presentation/mediaMetadata.ts`）**：
     - **片长/集数只出现一次**：移除卡片角标与海报底部的重复时长/集数渲染，统一仅在 `rec-meta-line` 展示一次。
     - 保留长标题完整换行可读（解除 `-webkit-line-clamp` 截断）；卡片与详情保留 `item_key` 以区分同名作品；新增 **`为什么推荐` / `Why this`** 入口，自动定位解释区块并在 `mock` / 可用后端调用 `POST /api/v2/explanations`（`404`/`405`/`501` 时静默回退至有据可依的本地标签/筛选说明，不推断个人偏好）。
     - 详情抽屉明确拆分「剧情简介」（暂无获准简介时诚实提示）与「为什么推荐」；清理 3 处残留旧措辞（`mediaMetadata.ts` 两处「推荐依据」及 `ChooseThisDialog` 的「依据：/ Evidence:」）。
  4. **双语规则与空动漫状态（`presentation/bilingualTitles.ts`, `i18n/messages.ts`, `components/DashboardView.tsx`, `App.tsx`）**：
     - `displaySecondaryTitle` 在 `en` 模式下固定返回 `null`（**英文卡片不额外显示中文副标题**）。
     - 新增 `containsCjk` 与 `isPendingLocalizedTitle`，在 `en` 模式下当 Wikidata 电影标题查询仍在途中时避免闪现中文旧 `title`。
     - 英文助手的中文输入支持提示收敛至**仅提示一次**（顶部 `assistant-en-caveat`），移除占位符、欢迎语与快捷标签上的重复说明；欢迎语改为自然简短表达（不假装有观影经历或跨会话记忆）。
     - HTTP 模式下真实动漫列表为空且无筛选时，保留 `data-testid="empty-state"` 并附加 `data-state="anime-preparing"`，展示 **`动漫片库还在准备中`** 与 **`返回电影频道`** 按钮。
     - 顺带修复此前核对发现的 `App.tsx:refreshSession` 依赖遗漏（补齐 `t.errors.failedGeneric`）及 `LibraryDrawer.onOpenDetail` 统一走 `openItemDetail(item)` 重置搜索预览/解释状态。
- **因 Phase 4 产品政策变更而替换的旧测试断言（逐条记录）**：
  1. `frontend/src/test/phase26b.test.tsx`：`displaySecondaryTitle(..., 'en', ...)` 由 `'回声之城'` 改为 `null` —— 原因：Phase 4 要求「英文卡片不额外显示中文副标题」。
  2. `frontend/src/test/phase27a.test.tsx`、`frontend/src/test/App.test.tsx`、`frontend/src/test/httpIntegration.test.tsx`：原 `not.toHaveTextContent(item_key)` 改为校验 `card-item-key` 展示 `item_key` —— 原因：Phase 4 要求「片单与搜索保留作品键和年份区分同名」（`snap-server-42`、`/api/v2`、`/recommend`、`SessionState` 等其余技术标识仍保持隐藏）。
  3. `frontend/src/test/phase2.test.tsx`、`frontend/src/test/phase24d.test.tsx`：原 `'Why Prism recommended this'` 改为 `'为什么推荐'`，原 `'当前响应未包含额外的推荐依据字段'` 改为 `'当前响应未包含额外的证据字段'` —— 原因：Phase 4 要求切换语言覆盖全部界面且无证据时不暗示个人偏好/因果归因。
- **待后端评审的新契约提案（前端仅做只读门控/mock 演示，未擅自改 `contracts/` 或 `app/`）**：
  1. `POST /api/v2/search`：`{ query, domain, locale, limit?, cursor? }` → `{ search_id, items: SearchResultItem[], next_cursor? }`（不改变 `state_version` / `snapshot_id` / `filters`）。
  2. `POST /api/v2/feedback` 搜索来源变体：`{ event_id, state_version, action: 'like', item_key, search_id }`（禁止同时携带 `snapshot_id`；后端上线前 HTTP 模式不开放搜索喜欢按钮）。
  3. `POST /api/v2/explanations`：`{ snapshot_id, item_key, locale? }` → `{ snapshot_id, item_key, reasons, personalized }`。
  4. 显式展示语言过滤策略：API 未协商前，前端不会私自删行或重排服务端返回列表。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**20 个测试文件 / 123 项测试全部通过**（`33.15s`，含新增 `phase4.test.tsx` 5 项测试；首次运行发现上述 3 处旧断言冲突，按 Phase 4 政策更新并复跑全绿）
  - `npm --prefix frontend run build`：通过（`index-DpeO-jYa.js` `431.73 kB` / `128.01 kB` gzip，`index-DDjdfFO7.css` `85.88 kB` / `15.38 kB` gzip，`RecommendationLab-zE20zJSH.js` `582.36 kB` / `162.83 kB` gzip）
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`
  - `git diff --check`：通过
- **未验证 / 待联调事项**：
  - 真实 FastAPI + PostgreSQL 端到端联调待后端交付 `POST /api/v2/search`、`search_id` 喜欢与 `POST /api/v2/explanations` 后验收。
  - 未在当前会话做桌面/移动端实机浏览器截图目检（样式已按深色高对比与响应式规则实现，建议联调时复核 `1440×900` 与 `390×844`）。
  - 未执行 `VITE_ENABLE_RECOMMENDATION_LAB=true` 单独构建。
  - 未合并、未推送、未部署、未修改后端或共享契约。

## 22. Phase 4 集成评审修复完成：对齐 `72299b4` 真实 HTTP 契约与图片白名单
- **基线核对**：分支 `feature/frontend`（HEAD `807565b`），对照 `72299b4:docs/agent/phase4-api-proposal.md` 与合成交互样例 `Prism-Phase4-HTTP.json`；保留未跟踪 `docs/frontend/HANDOFF.md` 未混入。严格仅改动 `frontend/` 与 `docs/frontend/`。
- **逐项修复内容**：
  1. **展示语言 `locale` 与 `display` 策略对齐（`types/contract.ts`, `App.tsx`, `DashboardView.tsx`, `mocks/mockServer.ts`）**：
     - `POST /api/v2/recommend`（含首访引导、跳过直入电影、筛选、跨频道、切换语言）与 `POST /api/v2/chat` 统一携带 `locale`。
     - 切换语言时按当前 `filters`、当前会话条数（`lastRecommendLimitRef`）、最新 `state_version` 重新请求 `POST /recommend`，以 `localeSwitchSeqRef` 丢弃晚到的旧语言响应；电影 `session.display.policy === 'movie-title-1'` 时跳过对当前 `session.items` 的 `presentations/lookup`，避免旧查询覆盖服务端已本地化片名。
     - 升级前缺少 `display` 的非空电影会话在挂载后显式刷新**一次**（`legacyDisplayRefreshRef` 防无限循环）；仅当响应携带 `display` 时覆盖当前会话，避免误伤未支持 `display` 的旧服务端。
     - 收到不支持的 `display.policy` 时显示明确提示（`unsupported-display-policy-note`），禁止无限刷新，也不做客户端删卡或重排。
  2. **真实 HTTP 搜索与 `search_id` 喜欢（`api/client.ts`, `components/CatalogSearchBar.tsx`, `App.tsx`）**：
     - 移除 `PrismApiClient.canLikeFromSearch` 的 `mock`-only 限制；`search()` 默认 `limit` 控制在 `1–20`，`explanations()` 仅发送 `{ snapshot_id, item_key }`。
     - 按服务端字段 **`release_year`** 展示同名电影年份（修复 Chromium 出现 `Year unknown` 的缺陷）；支持空结果 `search_id: null, expires_in: null`（无喜欢按钮）、有效期检查与 `next_cursor` 分页（**每页保留独立 `search_id` 与过期时间**）。
     - 仅明确点击「喜欢」写入 `{ event_id, state_version, action: 'like', item_key, search_id }`（省略 `snapshot_id`）；同步防抖与重试复用同一 `event_id`；`404 SEARCH_NOT_FOUND` 提示重搜、`404 ITEM_UNAVAILABLE` 提示作品不可用、`409 STALE_STATE` 刷新且不自动重放。
  3. **推荐解释契约与防过期守卫（`presentation/explanationFormatter.ts`, `components/ItemDetailDrawer.tsx`, `App.tsx`）**：
     - 严格只传 `{ snapshot_id, item_key }`（不传 `locale`，避免 `422 INVALID_REQUEST`）。
     - 新增 `formatExplanationResponse` 按 `category`（`preference | filters | exploration | none`）和 `reasons[].{ kind, reference, evidence }` 渲染；`creators` 严格写为「有共同的主创 / shares credited creators」（绝不推断「同一导演」）；`release_year`（差 ≤ 3 年）与 `minutes`（差 ≤ 10 分钟）仅在与实质依据并存时展示；无有效证据返回「依据不足，暂不提供个人化理由」。
     - 响应抵达时核对 `aborted`、`explanationSeqRef`、`detailItemRef.item_key`、`sessionRef.snapshot_id` 及响应自身的 `snapshot_id`/`item_key`；快照变更、撤销、切语言、关闭或切换作品立即清除并中止旧解释请求；`409` / `404` 分别展示过期/不可用提示。
  4. **未获批远端图片拦截（`presentation/mediaMetadata.ts`）**：
     - `sanitizePosterUrl` 新增空默认白名单 `APPROVED_POSTER_HOSTS`，**拒绝一切未获批远端图片 URL（包括任意 `https://`）**，同时拦截 `/\`、`//`、`http://`、`javascript:` 与 `data:`；仅放行安全同源相对路径 `/...`，其余保持确定性 `TypographicPoster`。
     - 完整保留深色电影 `#0088af` / `#6dfaff`、动漫 `#31e5ff` / `#ffc2ee` 及 HTTP 空动漫「动漫片库还在准备中 / 返回电影频道」。
- **因本次评审规则更新的测试断言（逐条记录）**：
  1. `frontend/src/test/phase23d.test.tsx`：`sanitizePosterUrl('https://cdn.example.com/posters/movie1.jpg')` 改为 `toBeNull()`（评审第 4 条：未获批远端图片一律不加载，不能只凭 HTTPS 放行）。
  2. `frontend/src/test/phase4.test.tsx`：原 HTTP `canLikeFromSearch === false` 改为 `true` 并验证真实 `release_year` 与省略 `snapshot_id` 写入；原 `explanations` 404 测试改为 200 `exploration` 校验（对齐 `72299b4`）。
  3. `frontend/src/test/phase26b.test.tsx`：切换语言改为校验重新请求 `POST /recommend`（带新 `locale` 且 `lookup` 零增加）；`drops omitted` 用例将 `withdrawn = true` 移入 `themes.includes('犯罪')` 分支避免被一次性升级刷新误触发。
  4. `crossDomainLibrary.test.tsx`、`httpIntegration.test.tsx`、`phase23c.test.tsx`、`phase23d.test.tsx`、`phase24b.test.tsx`、`phase24d.test.tsx`：在已有模拟 Phase 4 电影会话中补齐 `display: { locale: 'zh-CN', policy: 'movie-title-1' }`，避免触发旧会话升级刷新干扰既有用例请求计数。
- **新增测试**：[phase4HttpFixture.test.tsx](../../frontend/src/test/phase4HttpFixture.test.tsx)（4 项），完整回放 `Prism-Phase4-HTTP.json` 的 14 步链路（`en` 初始推荐、`exploration` 仅传两字段、同名 `Echo Bay` 2001/2002 区分、`search_id` 喜欢后首位变为 `Orbit 9`、引用 `Echo Bay` 的个性化解释、切中文重推荐并丢弃旧理由、恢复英文并撤销还原顺序、空搜索返回 `null` 凭据）、分页独立 `search_id` + `503` 原 `event_id` 重试 + `404 SEARCH_NOT_FOUND`、以及旧会话缺少 `display` 单次刷新 + 不支持 `policy` 不循环提示。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**21 个测试文件 / 127 项测试全部通过**（`28.36s`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-B1Onhu7U.js` `445.18 kB` / `131.99 kB` gzip，`index-DDjdfFO7.css` `85.88 kB` / `15.38 kB` gzip，`RecommendationLab-D5ErwTAS.js` `582.36 kB` / `162.83 kB` gzip）
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`
  - `git diff --check`：通过
- **待复验 / 限制**：
  - 本轮为前端分支独立验证（基于 `Prism-Phase4-HTTP.json` 合成 HTTP 桩）；真实 FastAPI + PostgreSQL 跨分支联合 Chromium 验收（含 `1440×900` / `390×844` / 键盘）与性能压测待集成负责人复跑。
  - `phase4.test.tsx` 运行中存在 1 条 React `act(...)` stderr 警告（来自搜索防抖异步更新，测试本身全绿，可在后续整理时收紧 `act`）。
  - 未提交、未推送、未合并、未部署。

## 23. Phase 5 完成：Premium Discovery Experience（视觉重塑、全页搜索、分层解释、AI 助手与多视口浏览器验收）

- **开发分支与基线**：`feature/frontend`（基线 `aef1672`；远端 `origin/main` 集成基线 `a4171cb`，`git merge-base HEAD origin/main` = `aef1672`，未合并/未拉取 `main`）。
- **设计方案与接口文档**：先产出 [phase5-design.md](./phase5-design.md)，明确视觉方向、页面结构、待后端扩展契约及独立可实施范围。
- **试用补丁核查**：`../Prism-4.1.1/frontend.patch` 在本机 `C:\Study\Toy project\Prism\` 下**不存在**（已如实记录于 `phase5-design.md`，未编造或臆测补丁内容）。
- **核心改动**：
  1. **整体视觉重塑与旧色清除**（`tokens.css`, `phase5.css`, `PrismLogo.tsx`, `genrePalette.ts`, `typographicPoster.ts`, `ItemArtwork.tsx`, `main.tsx`）：
     - 严格执行双频道配色：**Movies** 主色 `#0088af` / 高亮 `#6dfaff`；**Anime** 主色 `#31e5ff` / 高亮 `#ffc2ee`，深色黑曜石基底 `#06090e`，克制渐变与高对比深色按钮文字。
     - 彻底移除旧版电影金色、棕色、橙色、琥珀及不符主题的紫/蓝渐变（`#f59e0b`、`#fde68a`、`#d97706`、`#b45309`、`#d6a449`、`#c8a675`、`#b9935c`、`#8a3d30`、`#a29568`、`#1a1103`、`#818cf8`、`#a78bfa`、`#f472b6`、`#38bdf8`）。
     - 隐藏普通用户界面中的 Wikidata QID 与原始 `item_key`（仅保留 `data-item-key` DOM 属性供测试/状态关联）。
     - `DashboardView.tsx` 与 `SearchResultsView.tsx` 过滤掉确认无标题 / `Title unavailable` / `片名待补` 的卡片。
     - 未批准的远端海报 URL 继续拦截（`APPROVED_POSTER_HOSTS` 默认为空，严禁接入未授权 TMDB/外部图源）。
  2. **独立全页搜索体验**（`SearchResultsView.tsx`, `CatalogSearchBar.tsx`, `HeaderBar.tsx`, `App.tsx`, `client.ts`, `mockServer.ts`）：
     - 顶部搜索框保留 `/` 聚焦与 `Esc` 退出，驱动 `<main>` 内独立全页 `SearchResultsView`（关键词、结果计数、2:3 海报网格、同名年份+时长区分、查看详情、喜欢与基于服务端有效 `event_id` 的真实 `undo` 取消喜欢、返回推荐列表保留搜索前筛选与滚动位置、`AbortController` 与递增序号丢弃过期响应、分页各自绑定独立 `search_id`）。
     - **完整匹配集筛选**：`mock` 模式在分页前基于完整匹配集执行类型/年份/时长筛选并返回 `total_count`/`facets`；`http` 模式在后端扩展契约落地前诚实展示待扩展说明，**不对单页结果做误导性局部过滤**，且不向 HTTP 后端发送未约定字段。
     - 搜索本身不写入用户偏好或修改 `state_version` / `snapshot_id`。
  3. **分层推荐解释**（`WhyThisPanel.tsx`, `ItemDetailDrawer.tsx`）：
     - 按 6 层结构展示：一句话推荐亮点、为什么适合你、与喜欢作品的共同点（`creators` 严格写为“共同主创”，绝不推断导演）、值得注意的差异、风格/观影体验、可折叠 `<details>` 推荐依据。
     - 预留 `streamingText`、`isStreaming`、`onStopStream` 流式解释槽位；证据不足时自然简洁降级，不编造剧情、评分、百分比或模型能力。
  4. **智能顾问聊天体验**（`safeMarkdown.ts`, `SafeMessageContent.tsx`, `AssistantPanel.tsx`, `App.tsx`）：
     - 零依赖 XSS 安全 Markdown 解析（禁用 `dangerouslySetInnerHTML`，过滤 `<script>` 等标签）。
     - 支持 `《片名》` 可点击跳转详情或回退打开全页搜索；同步展示后端 `listChanged` 返回的推荐作品内联卡片；支持停止生成（`AbortController` + `assistant-stop-btn`）。
     - 不在前端解析自然语言，不伪造工具调用或 AI 思考过程。
- **因 Phase 5 策略调整的既有测试断言（逐条记录）**：
  1. `App.test.tsx`、`phase23c.test.tsx`、`recommendationLab.test.tsx`：原 `getByText('试试《纸上迷宫》。')` 因片名变为可点击 `<button>《纸上迷宫》</button>` 而拆分为段落文本 + 按钮，更新为核验段落 `textContent` 与可点击按钮。
  2. `App.test.tsx`、`httpIntegration.test.tsx`、`phase27a.test.tsx`、`phase4.test.tsx`：按 Phase 5 策略移除可见 `card-item-key`，保留 `data-item-key` 属性校验。
  3. `phase26b.test.tsx`：按 Phase 5 策略不渲染 `片名待补` / `Title unavailable` 卡片。
  4. `phase4.test.tsx`、`phase4HttpFixture.test.tsx`：迁移旧下拉搜索测试 ID 至独立全页 `SearchResultsView` ID（`search-results-view`、`search-view-unavailable`、`search-card-*`、`search-card-year`、`search-view-empty`、`search-view-load-more`、`search-view-like-*`）。
  - **新增测试**：`frontend/src/test/phase5.test.tsx`（5 项：零旧色调、安全 Markdown 防 XSS 与 `《片名》` 点击、全页搜索完整匹配集筛选 + 真实 `undo` + 返回保留筛选、`WhyThisPanel` 分层与流式停止、HTTP 诚实待扩展说明与停止生成）。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**22 个测试文件 / 132 项测试全部通过**（`26.60s`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-Bwzkq0on.css` `95.67 kB` / `17.03 kB` gzip，`index-Cgt7oIlo.js` `461.26 kB` / `136.33 kB` gzip，`RecommendationLab-C5MuuRnL.js` `582.36 kB` / `162.83 kB` gzip，`3.44s`）
  - `npm --prefix frontend run build`（默认模式）：通过（`index-Bwzkq0on.css` `95.67 kB` / `17.03 kB` gzip，`index-DATU5Khy.js` `461.26 kB` / `136.33 kB` gzip，`RecommendationLab-CeRedIu_.js` `582.36 kB` / `162.83 kB` gzip，`3.16s`）
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`
  - `git diff --check`：通过
- **真实浏览器多视口验收与截图（Chrome Headless CDP，mock 模式，零控制台错误/零页面异常/零横向溢出/零 QID 或 `item_key` 泄露）**：
  - 截图目录：`C:\Users\QingH\.gemini\antigravity\brain\404cd8ff-a465-478f-a9a0-0116aec929fe\phase5-screenshots\`（共 16 张）
  - **1920×1080**：`06-movies-1920x1080.png`、`07-anime-1920x1080.png`、`08-search-1920x1080.png`
  - **1440×900**：`01-movies-1440x900.png`、`02-anime-1440x900.png`、`03-search-1440x900.png`、`04-detail-why-1440x900.png`、`04b-why-expanded-1440x900.png`、`05-chat-1440x900.png`
  - **1280×720**：`09-movies-1280x720.png`、`10-search-1280x720.png`、`11-detail-1280x720.png`
  - **390×844**：`12-movies-390x844.png`、`13-anime-390x844.png`、`14-search-390x844.png`、`15-chat-drawer-390x844.png`
  - **目视发现并已修复的问题**：
    1. `ItemDetailDrawer` 中电影 2:3 海报继承了 `.detail-artwork-frame { max-height: 300px }` 导致裁剪，已在 `phase5.css` 设置 `max-height: none; flex-shrink: 0;` 并补充 `.drawer-scroll` 的 `scroll-padding-top`，复查 `04-detail-why-1440x900.png` 完整展示 2:3 比例海报。
    2. 移动端 `390×844` 下切换频道的 `prism-toast` 曾遮挡助手抽屉内的“继续追问”快捷项，已在 `phase5.css` 收紧为圆角矩形并在 `.prism-body.has-mobile-drawer` 激活时自动隐藏，复查 `15-chat-drawer-390x844.png` 无遮挡；同时将移动端搜索卡片操作栏改为单列堆叠。
  - **诚实说明**：以上视觉截图基于本地 mock 演示数据，并非真实 FastAPI + PostgreSQL 后端联调数据；`components/lab/*`（默认关闭的 Developer Lab）仍保留图表示例色板，`HeaderBar.tsx` 仅 mock 开发工具弹窗内含调试 JSON。
- **待后端/契约评审的接口请求**（详见 `docs/frontend/phase5-design.md`）：
  1. `POST /api/v2/search` 扩展完整匹配集筛选参数 `filters`、`total_count` 与 `facets`。
  2. 推荐解释流式接口（如 SSE / chunked）与结构化分层字段。
  3. 对话流式输出与后端真实工具调用返回卡片结构。
  4. 获授权海报图片域名白名单与可靠简介/评分元数据来源（严禁未经批准接入 TMDB）。
- **Git 状态**：仅计划在 `feature/frontend` 本地提交（不推送、不合并、不部署）；未提交预存未跟踪文件 `docs/frontend/HANDOFF.md`。

## 24. Phase 6 完成：等轴折叠玻璃 Logo、深浅双主题、悬浮液态玻璃与 FLIP 剧院转场

- **开发分支与基线**：`feature/frontend`（基线 `38a3430`）。
- **核心改动**：
  1. **等轴折叠玻璃 Prism Logo**（`frontend/src/components/PrismLogo.tsx`）：按用户选定的方案 A 替换旧版物理射线三角线框，使用 3 块渐变切面与镜面脊线；通过 `useTheme()` + `domain` **同时随频道（Movie / Anime）与主题（Dark / Light）动态变色**，并使用 `useId()` 隔离渐变 ID。
  2. **深色 + 浅色双主题系统**（`frontend/src/theme/ThemeContext.tsx`, `HeaderBar.tsx`, `main.tsx`, `phase6.css`）：默认深色并支持顶栏一键切换浅色/深色（`data-testid="theme-toggle-btn"`），持久化至 `prism.theme.v1` 并同步 `document.documentElement[data-theme]`。
     - **深色主题**：黑曜石暗底 + 呼吸焦散氛围光；Movies 保留 `#0088af`/`#6dfaff` 并注入青碧→薄荷浮光色散，Anime 保留 `#31e5ff`/`#ffc2ee` 并注入冰蓝→柔紫→樱粉光谱。
     - **浅色主题**：清透珠光冰蓝/淡樱粉画布 + 柔和漂移焦散池，保证正文、卡片、输入框、角标与按钮高对比度可读。
  3. **悬浮液态玻璃导航岛与动态浮光玻璃按钮**（`phase6.css`）：
     - 顶栏改为 `position: fixed` 悬浮圆角玻璃岛（`blur(22px) saturate(190%)` + 方向性 `1px` 镜面亮边 + 底部光谱脊线），主内容滚动时真实从顶栏后方穿过折射。
     - 主按钮、分段频道滑块与选中筛选胶囊采用双色高活力渐变 + `1px` 顶部内高光 + 浮起投影 + 悬停高光扫射 + `scale(0.96)` 按压弹性反馈。
     - 卡片悬停叠加零重渲染的鼠标跟随边缘镜面高光（`--mx`/`--my`）。
  4. **Agent 思考动态光效**（`AssistantPanel.tsx`, `phase6.css`）：请求等待期间展示旋转 `conic-gradient` 光谱玻璃边框与 5 根光学律动光柱（`data-testid="assistant-thinking-glow"`），遵守 `prefers-reduced-motion: reduce`。
  5. **海报点击 FLIP 共享元素剧院转场**（`ItemDetailDrawer.tsx`, `App.tsx`, `phase6.css`）：点击推荐/搜索/助手内联卡片时捕获海报 `getBoundingClientRect()`，桌面端以 GPU `transform` 将海报干净利落放大并飞至左侧剧院舞台（`theatre-poster-stage`），右侧同步展开液态玻璃详情卡片；移动端 `390×844` 自动切换为上方居中海报 + 底部玻璃抽屉升起；完整保留 `Escape` 关闭与焦点归还。
- **新增测试**：`frontend/src/test/phase6.test.tsx`（4 项：等轴 Logo 双频道双主题变色、深浅主题切换持久化与 Logo 联动、剧院详情展示与 `Escape` 关闭、5 根光学律动思考光柱）。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**23 个测试文件 / 136 项测试全部通过**（`30.51s`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-Bl2R9mk0.css` `115.32 kB` / `20.68 kB` gzip，`index-C6J8qiMK.js` `466.74 kB` / `138.04 kB` gzip，`2.67s`）
  - `npm --prefix frontend run build`（默认模式）：通过（`index-Bl2R9mk0.css` `115.32 kB` / `20.68 kB` gzip，`index-Sps3xhaw.js` `466.74 kB` / `138.03 kB` gzip，`2.61s`）
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`
  - `git diff --check`：通过
- **真实浏览器截图验收（Chrome Headless CDP，mock 模式，零控制台错误/零异常/零横向溢出）**：
  - 截图目录：`C:\Users\QingH\.gemini\antigravity\brain\404cd8ff-a465-478f-a9a0-0116aec929fe\phase6-screenshots\`（共 10 张，覆盖深/浅 × 电影/动漫 × 桌面 `1440×900` / 手机 `390×844` × 滚动穿透玻璃 × 剧院详情浮层）
  - 目视发现并已修复：1）浅色模式下 `.composer-input` 仍保留深色底；2）浅色模式下海报左上角 `#1/#2` 角标文字随主题变暗，已统一锁定深色磨砂底白字；3）移动端 `390×844` 三行悬浮顶栏轻压 Hero 顶部，已将移动端 `.prism-main` 上边距调至 `168px`；4）剧院卡片 `.drawer-header` 增加 `flex-shrink: 0`；5）优化浅色模式 `就看这个` 按钮对比度。
- **Git 状态**：仅在 `feature/frontend` 本地提交（不推送、不合并、不部署）；未提交预存未跟踪文件 `docs/frontend/HANDOFF.md`。

### Phase 6.1 视觉一致性升级：全画布统一渐变与通透玻璃层次
- 针对产品负责人反馈“浅色背景大部分仍是白色、颜色只体现在按钮上、整体缺乏一致性”，已升级 `frontend/src/styles/phase6.css`：
  - **浅色 · Movie**：全画布青碧→薄荷→天蓝渐变（`#9be7f2 → #a8f5e6 → #c7f0ff → #8ce2ec`），导航岛/Hero/筛选/卡片/助手栏降至通透磨砂玻璃（`rgba(255,255,255,0.28–0.58)` + `blur`），彻底消除大块纯白板面。
  - **浅色 · Anime**：全画布冰蓝→薰衣草紫→樱粉渐变（`#9ee4ff → #d4cbff → #ffbae8 → #b5e4ff`），文字锁定深海靛紫 `#061d27` 保证高对比度。
  - **深色 · Movie / Anime**：背景分别升级为深海青碧渐变与暮光青靛樱紫渐变，焦散光斑亮度提升至与浮光按钮一致的色域，并直接挂载于 `.prism-backdrop` 贯穿整屏与悬浮顶栏毛玻璃后方。
- 校验：`typecheck`、HTTP/默认双模式 `build`、`python scripts/check_scope.py` 与 `git diff --check` 全部通过；已重新采集并目视核对 [phase6-screenshots](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase6-screenshots/)（零报错、零溢出）。

### Phase 6.2 电影频道配色更新：酡颜色 `#ED9874` × 牙色 `#E9EEB9`（去蓝去绿）
- 按产品负责人确认（从上传色卡选定第 1 组），将 **Movies** 主题切换为 **酡颜色 `#ED9874` × 牙色 `#E9EEB9`**，与 **Anime** 的冰蓝 `#31e5ff` × 樱粉 `#ffc2ee` 形成鲜明冷暖区分：
  - 更新 `frontend/src/components/PrismLogo.tsx` 与 `frontend/src/styles/phase6.css`（全画布渐变、浮光玻璃按钮、Agent 思考流光环、深/浅双主题字色与玻璃边光）。
  - 一并修复目视检出的 3 处细节：覆盖 `.detail-drawer`/`.library-drawer`/`.choose-dialog` 内层 Movie 旧青色 token；优化浅色 Movie 左上角 `PRISM` 字标对比度；统一深/浅 Movie 禁用态发送按钮色温。
- 注：保留 `genrePalette.ts` / `typographicPoster.ts` 与 `phase5.test.tsx` 既有断言不变（卡片内未授权占位海报仍以冷深色调与暖桃牙色形成冷暖影院反差）。
- 校验：`typecheck`、Vitest **23 个测试文件 / 136 项通过**（`24.81s`，CSS 修复后二次执行 HTTP/默认双模式 `build`、`python scripts/check_scope.py`、`git diff --check` 全部通过）。
- 实机截图：[phase6-screenshots](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase6-screenshots/)（零报错、零溢出、零青色残留）。

## 25. Phase 5 真实后端契约对接（对齐 `d7d4eeb:docs/agent/phase5-agent.md`）

- **开发分支与基线**：`feature/frontend`（基线 `d922fd1`，远端 `origin/feature/frontend` 与本地一致，未修改共享 `contracts/`）。
- **核心改动**：
  1. **真实 HTTP 全匹配集搜索（`refine` / `facets`）**（`contract.ts`, `client.ts`, `mockServer.ts`, `SearchResultsView.tsx`, `App.tsx`）：
     - `client.search()` 在 `mock` 与 `http` 模式下使用同一套 `refine` 语义：首屏发送 `refine: {}` 读取 `facets: { themes, years, total }`；后续发送 `refine: { theme?, year?, max_length? }`（`theme` 单值，电影按分钟、动漫按集），切换条件清 `cursor`，翻页保留相同 `refine`，每张卡片绑定所在页 `search_id`。不再发送未约定的 `filters` 字段。
     - 修复竞态与旧后端降级：`searchRefineSupportedRef` 移出搜索 `useEffect` 依赖，避免无 `facets` 返回时误触发重发清空结果；旧后端 `422` 拒绝 `refine` 或筛选响应缺 `facets` 时，明确降级并展示 `search-refine-unsupported-note`，绝不悄悄忽略筛选或将第一页当全集。
  2. **聊天触发整页搜索（`catalog_search`）**（`contract.ts`, `App.tsx`）：
     - `executeChat` 增加 `chatSeqRef` 与 `state_version` 守卫，过期响应绝不劫持页面；非过期响应含 `catalog_search: { query, domain }` 时，在不改动原会话 `filters`、`snapshot_id`、`liked` 与 `state_version` 的前提下打开对应频道独立整页搜索，返回时恢复原频道、列表与滚动位置。
  3. **两段式推荐解释（`?include=comparison` / `?include=prose`）**（`contract.ts`, `client.ts`, `mockServer.ts`, `WhyThisPanel.tsx`, `ItemDetailDrawer.tsx`, `App.tsx`, `phase5.css`）：
     - 打开「为什么推荐」先请求 `POST /api/v2/explanations?include=comparison`，渲染标注「仅作对照 · 未参与排序」的 `comparison`。
     - 用户点击「展开看点」时按需请求 `?include=comparison&include=prose`（带 `9000ms` 超时）；区分模板生成的 `prose.ranking` 与 `prose.viewing`（标注来源与「未参与排序」）；`viewing === null` 时完全隐藏看点区块；失败/超时保留基础解释与对照。
     - `client.requestJson` 保留并重抛 `AbortError`，确保超时文案准确；换片、换语言、撤销、关闭与快照变更时中止并丢弃旧响应。
  4. **配色与移动端检查**（`docs/frontend/phase5-design.md`, `phase6.css`）：
     - 保留最新 Movies `#ED9874` / `#E9EEB9` 与 Anime `#31e5ff` / `#ffc2ee` 及深/浅双主题，同步更新 `phase5-design.md` 中旧蓝青配色记载。
     - 移动端 `390×844` 上移 `prism-toast`（`bottom: 84px`）并加大主区域底部留白（`104px`），在移动端助手抽屉及剧院详情浮层打开时自动隐藏提示条避免遮挡操作。
- **测试更新与新增**（`phase5.test.tsx`, `phase4.test.tsx`, `phase4HttpFixture.test.tsx`）：
  - 移除把「等待后端支持」当作成功的旧断言，新增完整 HTTP 请求体与渲染测试：33 条同名前缀 → 13 条科幻（单值 `theme`）→ 叠加 100 分钟后 2 条、翻页保留 `refine` 与第二页 `search_id` 喜欢/撤销、聊天 `catalog_search` 打开跨频道搜索且过期响应不劫持、`?include=comparison` 与 `?include=prose` 两段式（含 `viewing === null` 与超时保留基础解释）、旧后端 `422` 拒绝 `refine` 诚实降级。
  - 更新 `phase4.test.tsx` 与 `phase4HttpFixture.test.tsx` 中 `/api/v2/explanations` URL 前缀匹配以兼容 `?include=comparison`。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**23 个测试文件 / 139 项测试全部通过**（`55.79s`，零未捕获错误）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`，`index-CGVUGyrY.js` `475.95 kB`，`5.85s`）
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`，`index-BkFrEyjl.js` `475.95 kB`，`4.75s`）
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`
  - `git diff --check`：通过
- **未验证项**：
  - 本轮全部使用合成数据与 Vitest HTTP 桩验证，**未访问真实 FastAPI/PostgreSQL、Ollama 或 Gemini 服务**。
  - 真实联调下的 `agent` 模型措辞（`source: "model"`）延迟、中文/英文双语 `viewing` 引用原文与移动端真机软键盘交互待集成负责人复测。
  - 本轮仅本地提交至 `feature/frontend`（**不推送、不合并、不部署**）。


## 26. Phase 5 第二轮联调修复：同名片名直达候选搜索、移动端抽屉遮挡与搜索喜欢提示

- **开发分支与基线**：`feature/frontend`（基线 `3659e5d`，与 `origin/feature/frontend` 同步；未修改共享 `contracts/`、`backend/`、`ml/` 或根配置文件；未触碰未跟踪的 `docs/frontend/HANDOFF.md`）。
- **核心修复**：
  1. **聊天纯文本同名片名点击（`App.tsx`, `AssistantPanel.tsx`, `contract.ts`）**：
     - 取消 `handleAssistantTitleClick` 对推荐列表与历史观察列表的 `.find(...)` 盲匹配逻辑；无唯一 `item_key` 的纯文本 `《片名》` 链接统一进入对应频道（`msg.catalog_search?.domain ?? msg.domain ?? searchDomainOverride ?? activeDomain`）的全页候选搜索 `SearchResultsView`，完整展示年份与时长/集数供用户自行点选准确作品（避免 `Echo Bay` 2001/103 min 覆盖 2002/104 min 或同年同名作品）。
     - 保留携带结构化 `item.item_key` 的推荐卡片（`msg.items`）直接打开对应详情抽屉；重复点击同一候选查询时不重复发请求；不写入偏好反馈、不改变 `snapshot_id` / `state_version`。
     - `ChatTranscriptEntry` 补充可选纯前端记录字段 `catalog_search?: CatalogLookup | null`，保证点击跨频道消息内纯文本片名时维持触发频道。
  2. **移动端 `390×844` 助手抽屉遮挡搜索结果（`App.tsx`, `SearchResultsView.tsx`）**：
     - `SearchResultsView` 主标题 `<h1>` 增加 `tabIndex={-1}` 与 `data-testid="search-results-heading"`。
     - 有效且非过期的 `catalog_search` 或聊天 `《片名》` 点击在窄屏（`matchMedia('(max-width: 860px)')`）下自动收起 `.prism-assistant-rail.is-mobile-open`，并通过 `mobileSearchFocusPendingRef` 将焦点移至可见搜索结果标题（兜底输入框）。
     - 普通问答、请求失败及过期聊天响应保持抽屉打开；桌面端助手面板保持常驻不关闭；返回搜索前恢复原频道、筛选、滚动位置、输入草稿与已喜欢记录。
  3. **搜索来源喜欢提示语（`i18n/messages.ts`, `App.tsx`）**：
     - 新增 `toasts.searchLike(title, removedFromRecommendations)` 中英双语模板，修复 `handleSearchLike` 对不在推荐列表中的作品（如 `Q900024`）误报「已从当前列表移出 / removed it from this list」的问题；仅当 `wasInRecommendations && !inNewItems` 时说明已从**推荐列表**移出。
- **TDD 先红后绿（`frontend/src/test/phase5Round2.test.tsx`）**：
  - 在未修改的 `3659e5d` 基线上首次运行 3 项新增回归用例，复现 **2 failed / 1 passed**（Bug #1 误开 `movie:wikidata:Q900023` 详情抽屉；Bug #2 移动端 `.prism-assistant-rail` 仍保留 `is-mobile-open`）。
  - 修复后 3/3 全部通过，覆盖：中/英同名 `Echo Bay`（`Q900023` 2001/103 min、`Q900024` 2002/104 min、`Q900025` 2002/118 min 跨页候选）、重复片名链接、第二页喜欢与撤销及英文 Toast 准确性；`390×844` 抽屉自动收起、焦点迁移、重开保留草稿与返回恢复；普通问答/失败/过期响应保留抽屉打开。
- **真实浏览器命中测试与截图（Chrome Headless CDP，mock 模式）**：
  - 视口 **`390×844`（移动端）**：点击助手消息中的纯文本片名后，`railHasMobileOpen: false`、`elementFromPoint` 命中返回按钮（`hitClosestBack: true`, `hitClosestAssistant: false`）、焦点位于 `search-results-heading`、`overflowX: false`。截图：[01-mobile-after-title-click-390x844.png](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase5-round2-screenshots/01-mobile-after-title-click-390x844.png)
  - 视口 **`1440×900`（桌面端）**：进入候选搜索页（`hasSearchView: true`）、未自动打开详情抽屉（`autoOpenedDetailDrawer: false`）、右侧助手保持打开（`hasAssistantPanel: true`）、`overflowX: false`。截图：[02-desktop-candidates-1440x900.png](file:///C:/Users/QingH/.gemini/antigravity/brain/404cd8ff-a465-478f-a9a0-0116aec929fe/phase5-round2-screenshots/02-desktop-candidates-1440x900.png)
  - 零控制台错误、零页面异常。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**24 个测试文件 / 142 项测试全部通过**（`48.24s`，零未捕获错误；其中 `phase5Round2.test.tsx` **3/3**、`phase26b.test.tsx` **6/6**、`1798ms`、`phase5.test.tsx` **8/8**、`phase3b.test.tsx` **3/3** 无 teardown 报错）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB` / `21.54 kB` gzip，`index-Dd54oFU9.js` `476.93 kB` / `141.20 kB` gzip，`5.63s`）
  - `python scripts/check_scope.py`：`Scope OK: feature/frontend`
  - `git diff --check`：通过
- **诚实说明与未验证项**：
  - 真实浏览器命中测试基于本地 **mock 模式**（验证《纸上迷宫》纯文本链接在 `390×844` 收起抽屉、`elementFromPoint` 命中与 `1440×900` 保持助手面板）；`Echo Bay`（`Q900023`/`Q900024`/`Q900025`）跨页候选、`catalog_search`、喜欢/撤销与英文 Toast 由 Vitest **HTTP fetch 桩**验证。
  - **未连接真实 FastAPI + PostgreSQL 后端或真实模型服务**。
  - 本轮仅本地提交至 `feature/frontend`（**不推送、不合并、不部署**）。


## 27. Phase 6A 完成：影评与个人偏好的独立合成交互预览（`prism-6a-synth-v1`）

- **开发分支与基线**：`feature/frontend`（基线 `525a58a`，远端 `origin/feature/frontend` 同步于 `525a58a`，协调基线 `origin/main` `a4171cb`；未修改 `app/`、`backend/`、`ml/`、`contracts/`、锁文件或预存未跟踪 `docs/frontend/HANDOFF.md`）。
- **交付内容**：
  - 新增仅本地开发与测试可用的独立预览入口 `http://127.0.0.1:5173/?preview=phase6a`（[main.tsx](../../frontend/src/main.tsx) 通过 `import.meta.env.DEV` 动态导入隔离，默认 `/` 首页与真实用户流程零改动）。
  - 新增模块：[fixtures.ts](../../frontend/src/dev/phase6a/fixtures.ts)、[Phase6aPreview.tsx](../../frontend/src/dev/phase6a/Phase6aPreview.tsx)、[phase6a.css](../../frontend/src/dev/phase6a/phase6a.css)、[phase6a.test.tsx](../../frontend/src/test/phase6a.test.tsx) 与说明文档 [phase6a-preview.md](./phase6a-preview.md)。
  - 复用 `PrismLogo`、`ItemArtwork`（确定性 `TypographicPoster`）与最新双频道配色（Movies `#ED9874` / `#E9EEB9`、Anime `#31e5ff` / `#ffc2ee`，深浅双主题与中英双语全部纯内存切换）。
- **逐项验收（全部基于合成样例 `prism-6a-synth-v1`，非真实数据/线上结论）**：
  - **隐私与无副作用**：页面醒目提示「演示数据，仅本次预览有效」；零真实文本录入框、零文件上传、零第三方授权、零 Agent、零 `/api/v2` 运行时请求、零 `localStorage`/`sessionStorage` 写入、零埋点。
  - **三类来源清晰分离**：「你刚刚说过」（R9）、「观众反馈」（R1/R2）、「剧情资料」（R10）。
  - **R1 / R2**：同源同键同版去重为 `1` 条有效样本（收到 `2`、忽略重复 `1`）；禁止渲染 R1 原文，不宣称口碑共识或推断本人偏好。
  - **R3 / R4**：支持片名歧义消歧弹窗（`R4` 以 `92 分钟` vs `109 分钟` 区分同年同名 `F3` / `F4`），支持选择、返回、取消、跳过、`Escape` 关闭与焦点回归触发按钮；选择候选仅确认身份，不自动喜欢或学习。
  - **R5 / R6 / R7 / R8**：冲突隔离（不改标 `F2`）、套装商品评价排除、未匹配不补造、无权第三方评论仅匹配 `F5` 且正文完全不入 DOM（非 CSS 隐藏）。
  - **R9**：确认前分别展示「你喜欢的细节」「今晚的要求」两个独立勾选项；合并顾问回复仅在两项同时勾选时展示；确认前零生效；确认后支持撤销、清除与重置；撤销/清除仅清除 R9 派生状态，完整保留已有 Like（`F1`/`F2`）与手动筛选（`≤ 110 分钟`）。
  - **R10**：合成署名「虚构资料馆 · 潮汐档案 · v1」；剧透默认折叠；展开可见「最后一卷录音来自未来的灯塔」与派生说明；点击「模拟撤权」后署名、剧透正文与派生说明全部从 DOM 卸载（非 CSS 隐藏）。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**25 个测试文件 / 149 项测试全部通过**（`63.30s`，含新增 `phase6a.test.tsx` 7/7、全页搜索与同名点击回归 `phase5.test.tsx` 8/8 & `phase5Round2.test.tsx` 3/3）
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`，`index-D4EESN-m.js` `476.94 kB`，`RecommendationLab-CXZrJaRX.js` `582.36 kB`；无 `Phase6aPreview` 分包）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`，`index-BZ4i2ysA.js` `476.94 kB`，`RecommendationLab-BA9eHrtU.js` `582.36 kB`；无 `Phase6aPreview` 分包）
  - **真实浏览器检查（Chrome Headless CDP，`1440×900` 与 `390×844`）**：零控制台错误、零页面异常、零横向溢出、`localStorage.length === 0`、`sessionStorage.length === 0`、`freeTextCount === 0`、`R4` 区分 `92 分钟` / `109 分钟`、`Escape` 焦点回归 `p6a-open-R4`、撤权后 DOM 零残留、撤销 R9 保留 `F1、F2` 与 `≤ 110 分钟`、移动端 `hitConfirmBtn: true`。截图见 [phase6a-preview.md](./phase6a-preview.md)。
  - **注**：在 `390×844` 初版截图中发现 `.p6a-brand-title` 末字「览」孤行换行，已补充 `flex: 1 1 220px` 与移动端 `font-size: 14px` 样式微调（未影响生产构建）。
- **仍需的后端契约与阻塞（待后续阶段评审）**：
  1. 评论/短评身份核验与消歧只读接口（返回冲突状态、套装标记与同年同片长候选列表，不得将无权正文传入前端）。
  2. 许可与撤权状态模型（`allow_display` / `allow_aggregate` / `allow_model` / `revoked_at`），撤权后前端缓存与派生说明同步失效契约。
  3. 个人短评两项拆分确认与独立撤销契约（持久化偏好 vs 会话级临时限制分别确认、分别/联合撤销，且不修改现有 Like 与手动筛选）。
  4. **Phase 5 Linux P95 ≤ 300 ms 验收仍待合格环境重测，本轮未标为通过**；本轮仅使用合成数据，未获真实影评数据来源许可（TMDB 与旧 MAL 数据维持禁用）。
- **Git 状态**：仅本地提交至 `feature/frontend`（**不推送、不新建分支、不合并、不部署**）。


## 28. Phase 6A 复验修复完成（双独立提交：`applySessionState`/停用缓存撤下 + 合成预览 C1–C5 与焦点循环）

- **开发分支与基线**：`feature/frontend`（起点 `0502c8b`，远端 `origin/feature/frontend` `0502c8b`，隔离复验基线 `main a4171cb` + 后端 `b3a061a` + 推荐 `929759f`；未修改 `contracts/`、后端、推荐、锁文件或预存未跟踪 `docs/frontend/HANDOFF.md`）。
- **提交 1（独立缓存与停用兼容性修复，SHA：`19d3f62`）**：
  - 改动：[App.tsx](../../frontend/src/App.tsx)、[LibraryDrawer.tsx](../../frontend/src/components/LibraryDrawer.tsx)、[DashboardView.tsx](../../frontend/src/components/DashboardView.tsx)、[messages.ts](../../frontend/src/i18n/messages.ts)、[phase6aCacheRegression.test.tsx](../../frontend/src/test/phase6aCacheRegression.test.tsx)。
  - 修复 `applySessionState` 先覆盖 `sessionRef.current` 再比对 `snapshot_id` 的既有缺陷；在 `snapshotChanged`、`sameSnapshotEmptied` 或显式撤权（`active_events[].title === ''`）时立即中止在途解释/看点请求、清空旧理由并按需关闭非搜索来源的旧详情（**不误关正常搜索详情**）。
  - 定向将明确撤权或同快照清空的键写入 `withdrawnKeysRef`，从 `observedItemsRef` / `observedItemsMap`、`displayEntries`、`movieLookupKeySignature` 及迟到的 `lookupPresentations.then(...)` 中剔除，彻底消除 `Echo Bay` / `103 min` 残留与复活；正常历史收藏完整保留；后端重新返回非空条目/片名时自动恢复。
  - 修复 `DashboardView.tsx` 近期记录空片名输出 `已收藏《》` / `Saved “”` 的缺陷（改用中性 `actionPhrasesNoTitle`）；空状态补充中性 `重新推荐 / Recommend again` 按钮；片库抽屉区分 `title === ''`（`作品暂时不能展示` / `Title temporarily unavailable`）与 `undefined`（`作品详情暂未同步`）。
  - TDD 先红后绿：在 `0502c8b` 上复现 `Echo Bay / 103 分钟` 残留；修复后 `phase6aCacheRegression.test.tsx` 与定向 7 个测试文件 **36/36 通过**。
- **提交 2（合成预览去重/隔离、焦点陷阱、兼容评审与文档）**：
  - 改动：[fixtures.ts](../../frontend/src/dev/phase6a/fixtures.ts)、[Phase6aPreview.tsx](../../frontend/src/dev/phase6a/Phase6aPreview.tsx)、[phase6a.test.tsx](../../frontend/src/test/phase6a.test.tsx)、[phase6a-preview.md](./phase6a-preview.md)、[past-lists-compat-review.md](./past-lists-compat-review.md)、`docs/frontend/progress.md`。
  - 修复 `aggregateAudienceSamples`：按 `(sourceId, upstreamRecordKey, upstreamVersion)` 分组（不再拼接 `dedupeFingerprint`）；组内出现不同指纹、作品键或年份时**整组隔离，有效样本为 0**（顺序无关、分批无关、重放无关）；有效样本为 `0` 时不展示任何依赖该组的结论；无作者核验依据时仅称「评论记录」而不推断观众人数（C5）。
  - 新增独立反例纯逻辑校验（不混入原 R1–R10 分母）：C1、C2（拒绝改写载荷/改标 `F5` / `2023` 继承旧授权）、C3（第二条短评默认无同意，单项确认不串味）、C4（作品/署名/剧透标记/哈希篡改逐项拦截）、C5（两独立记录不推断两位观众）。
  - 修复 `R3` / `R4` 弹窗焦点陷阱：打开期间背景 `.p6a-inner` 设置 `inert` 与 `aria-hidden="true"`，捕获 `Tab` / `Shift+Tab` 在弹窗首尾循环，`Escape` 关闭并恢复焦点至触发按钮。
  - 移除 `docs/frontend/phase6a-preview.md` 中所有个人电脑 `file:///` 链接，改为可复现步骤与生产构建 `?preview=phase6a` 检查说明。
  - 只读对照 `b3a061a:docs/agent/past-lists-frontend.md` 编写 [past-lists-compat-review.md](./past-lists-compat-review.md)，明确四项语义变化兼容结论与内存/片库/详情/聊天四处撤下机制（标注后端尚未实施）。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**26 个测试文件 / 153 项测试全部通过**（`41.55s`）
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-cpZXSdf9.js` `479.30 kB`、`RecommendationLab-CPXFHYmU.js` `582.36 kB`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-CiWKwHgs.js` `479.30 kB`、`RecommendationLab-DqySq85a.js` `582.36 kB`），`frontend/dist/` 关键词扫描 **`hitCount: 0`**
  - **真实 Chromium（dev `?preview=phase6a`，`1440×900` 与 `390×844`）**：`bgInert: true`、`overflowX: false`、`Tab`（7 次）与 `Shift+Tab`（6 次）全部留在弹窗内、`Escape` 关闭且焦点回归 `p6a-open-R4`、`apiRequests: []`、`localStorage.length === 0`、`sessionStorage.length === 0`、零控制台错误/页面异常。
  - **真实 Chromium（prod `vite preview --port 4173/?preview=phase6a`）**：`hasPhase6aPreview: false`、`hasNormalAppHeader: true`、`bodyHasFixture: false`、`pageErrors: []`。
- **未测与限制**：
  - `b3a061a` 旧列表停用语义在后端尚未实施，前端仅完成**模拟 HTTP 响应兼容性测试**，未宣称已联调。
  - Phase 5 Linux P95 ≤ 300 ms 验收与真实影评许可审批仍另行安排。
  - 本轮仅本地提交（**未推送、未新建分支、未合并、未部署**）。


## 29. Phase 6A · R2 单项修复：同一清空快照下保留有效独立收藏片名

- **开发分支与基线**：`feature/frontend`（基线 `dc4e5f1`，远端 `origin/feature/frontend` `dc4e5f1`；未修改后端、共享契约、默认主题、推荐逻辑或未跟踪的 `docs/frontend/HANDOFF.md`；保留 `19d3f62` 与 `dc4e5f1` 全部既有修复）。
- **根因**：`App.tsx` 的 `applySessionState` 在 `sameSnapshotEmptied` 分支中无差别把 `prev.items` 与同 `snapshot_id` 的 `observedItemsRef` 条目全部加入 `withdrawnKeysRef`，覆盖了前面从 `active_events` 识别出的非空有效片名（导致收藏页 A/B 都显示 `Title temporarily unavailable`，而活动页仍显示 `Orbit 8`）。
- **修复内容**（[App.tsx](../../frontend/src/App.tsx)）：
  - **拆分列表可见性与单作品展示权**：
    - 单遍扫描 `active_events` 汇总 `eventEmptyKeys`（`title === ''`）与 `eventNonEmptyKeys`（`title.trim() !== ''`）；**同一 `item_key` 同时出现空片名与非空片名时，空片名严格优先，不受数组顺序影响**。
    - `sameSnapshotEmptied` 时将 `emptiedSnapshotKeys`（`prev.items` 及同 `snapshot_id` 的观测记录）全部从 `observedItemsRef` / `observedItemsMap` 和 `displayEntries` 中清除，并递增 `lookupEpoch` 取消刷新前的迟到展示资料查询；**但不把已有明确非空片名且无空片名冲突的 B 加入 `withdrawnKeysRef`**。
    - 无明确非空事件的清空快照条目仍保持撤权（不因活动事件缺失推断旧资料可用）。
  - `displayedHistory` 对 `withdrawnKeySet` 键统一掩码 `item_title: ''`，保证收藏页、喜欢页与活动页始终一致。
  - 原列表保持为空（不局部恢复、不改编号、不自动重推）；A 仅中性占位且保留计数/撤销；B 仅展示当前响应片名（或刷新后的有效展示资料），不带旧快照片长/理由/详情；后续权威响应重新允许时自动恢复。
- **TDD 与验证结果**：
  - **先红后绿**（[phase6aCacheRegression.test.tsx](../../frontend/src/test/phase6aCacheRegression.test.tsx)）：在未修改的 `dc4e5f1` 上新增混合快照测试（A=`movie:synthetic:Q900023` `Echo Bay` `103 min`、B=`movie:wikidata:Q900018` `Orbit 8` `115 min` 同快照收藏 → C 返回 `404 ITEM_UNAVAILABLE` → 刷新清空），复现 `rowB` 显示 `作品暂时不能展示`；修复后 **3/3 通过**（覆盖中/英、两种冲突事件顺序、重复刷新、刷新前迟到 `lookup` 忽略、刷新后有效 B `lookup`、明确恢复 A、撤销 A 保留 B）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**26 个测试文件 / 154 项测试全部通过**（`58.86s`，未提高超时阈值；含 `phase6a.test.tsx` **9/9**、`phase6aCacheRegression.test.tsx` **3/3**、`phase5.test.tsx` **8/8**、`phase5Round2.test.tsx` **3/3**）
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-DtGxFlyB.js` `479.58 kB`、`RecommendationLab-CsWdXXb8.js` `582.36 kB`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-Cyc19RFj.js` `479.58 kB`、`RecommendationLab-Of2xEy39.js` `582.36 kB`）
  - **真实 Chromium 验证（HTTP 构建 `vite preview --port 4174` + CDP 拦截合成 `/api/v2/*`，`1440×900` 与 `390×844`）**：`candidateCount: "0"`，Saved 与 Activity 页完全一致（A：`Title temporarily unavailable`，B：`Orbit 8`，无 `103`/`115`/详情，Undo 可用），`overflowX: false`、零控制台错误、零页面异常。
- **未测项与边界**：
  - 后端拟议停用接口尚未实现，本轮全部使用合成响应验证，未连接真实数据库、外部模型或数据源。
  - 本轮仅本地提交至 `feature/frontend`（**未推送、未新开分支、未强推、未合并、未部署**）。


## 30. Phase 6A R3 完成：撤权/清空快照时清理助手卡片、无卡追问与旧回复

- **开发分支与基线**：`feature/frontend`（基线 `c4f8c9c`，远端 `origin/feature/frontend` `c4f8c9c`；复现环境上下文：`main a4171cb` + 后端 `0d95d14` + 推荐 `053d94e` + 前端 `c4f8c9c`；未修改后端、推荐、共享契约、配色布局或未跟踪的 `docs/frontend/HANDOFF.md`）。
- **核心修复**（[contract.ts](../../frontend/src/types/contract.ts)、[messages.ts](../../frontend/src/i18n/messages.ts)、[AssistantPanel.tsx](../../frontend/src/components/AssistantPanel.tsx)、[App.tsx](../../frontend/src/App.tsx)）：
  - **结构化归属（零自然语言解析、零片名字符串匹配）**：
    - `ChatTranscriptEntry` 新增纯 UI 字段 `referenced_item_keys?: string[]`（直接取自服务端 `data.items.map((it) => it.item_key)`，包括 `listChanged === false` 的同快照追问轮次）与 `redacted?: boolean`。
    - 新增 `emptiedSnapshotsRef` 记录同快照被服务器清空的 `snapshot_id`（仅在后续权威响应返回非空 `items` 时移出）。
  - **定向撤下受影响的助手回复与入口**（`applySessionState`）：
    - 仅在 `sameSnapshotEmptied` 或服务端显式返回 `active_events[].title === ''` 时触发；**普通换片、搜索空结果与切频道绝不触发**。
    - 匹配 `msg.snapshot_id === emptiedSnap`（同时覆盖带卡片的第 1 轮与**无卡片**的第 2 轮「第二部多长」）或 `msg.items` / `msg.referenced_item_keys` 命中撤权键的助手消息（包含更早快照中的同一作品）。
    - 被撤下消息从 React 状态中彻底清空 `text: ''`、`items: undefined`、`referenced_item_keys: undefined`、`catalog_search: null`、`listChanged: false`，置 `redacted: true`（非 CSS 隐藏）；`AssistantPanel` 改为渲染中性纯文本占位（无 `SafeMessageContent` 可点击片名、无内联卡片、无同步标记）；保留用户原话、独立无关聊天与有效 `event_id` 撤销按钮。
  - **防复活与旧回调拦截**：
    - `executeChat` 拒绝 `state_version <= sessionRef.current.state_version` 且命中 `emptiedSnapshotsRef`（带非空 `items`）或 `withdrawnKeysRef` 的迟到响应。
    - `openItemDetail` 对 `withdrawnKeysRef` 命中的旧回调直接拦截并提示 `t.toasts.itemUnavailable`，不打开旧详情。
    - 无任何反馈记录（`feedback: undefined`）时同样按 `sameSnapshotEmptied` 生效；不重放 `/chat` 探测权限，不新增接口。
- **TDD 与验证结果**：
  - **先红后绿**（[phase6aR3ChatRedaction.test.tsx](../../frontend/src/test/phase6aR3ChatRedaction.test.tsx)）：在 `c4f8c9c` 上复现 **2 failed**（主回复卡片 `Echo Bay 103 min` 与无卡追问 `《Echo Bay》片长 103 分钟。` 均残留在助手面板）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`：**27 个测试文件 / 156 项测试全部通过**（`36.04s`，零未捕获错误；含 `phase6aR3ChatRedaction.test.tsx` **2/2** 覆盖 EN 桌面+收藏 B、ZH 窄屏抽屉收起刷新后重开+收藏 B、EN 无反馈记录、更早快照撤权、无关聊天保留、普通换片与空搜索不误清、迟到聊天不复活；注：首轮跑全量时 `phase3b.test.tsx` 曾出现一次既有的卸载后 `window is not defined` 异步警告，复跑全绿）。
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-hytvqtNn.js` `481.12 kB`、`RecommendationLab-ByXX0e_I.js` `582.36 kB`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-yOJI-OwY.js` `481.12 kB`、`RecommendationLab-CFXIzJQX.js` `582.36 kB`）
- **保守处理边界与最小契约建议**：
  1. **早期快照中既无 `items` 也无 `referenced_item_keys` 的纯文本回复**：前端在无法取得结构化归属时不解析自然语言或匹配片名字符串，目前保守保持不盲删；同理，同快照清空时整条混合回复（如同时提及 Orbit 8 和 Echo Bay）会整体替换为中性占位。
  2. **最小契约建议（供后续评审）**：在 `POST /api/v2/chat` 响应中增加可选的 `mentioned_item_keys?: string[]`（由后端按本轮实际引用的作品键填充）以及可选的 `withdrawn_item_keys?: string[]`（在 `GET /api/v2/session` 返回当前被停用的键），这样即便跨多轮快照或无反馈记录，前端也能按精确键级撤下而无需整份清空。
- **剩余风险与未测项**：
  - 本轮仅使用合成数据与 Vitest HTTP 桩验证；**真实 HTTP 构建 + 临时 PostgreSQL 的完整联调由集成负责人复验**。
  - 本轮仅本地提交至 `feature/frontend`（**不推送、不合并、不部署、不建分支或 PR**）。


## 31. Phase 6A R4 完成：可选试验性 `POST /api/v2/chat/visibility` 跨列表回复核验

- **开发分支与基线**：`feature/frontend`（基线 `9e8c8f9`，远端 `origin/feature/frontend` `9e8c8f9`；集成上下文：`main a4171cb` + 后端 `ac762df` + 推荐 `053d94e` + 前端 `9e8c8f9`；未修改 `contracts/`、后端、推荐、共享脚本或预存未跟踪 `docs/frontend/HANDOFF.md`）。
- **启用方法（默认关闭，不依赖草案接口）**：
  - 环境变量：`VITE_ENABLE_CHAT_VISIBILITY_CHECK=true`（默认 `false`）
  - 或组件属性：`<App enableChatVisibilityCheck />`（供隔离测试与本地联调使用）
  - 关闭时对 `POST /api/v2/chat/visibility` 发起 **`0` 次请求**，完整保留 R3 既有防护。
- **核心改动**（[contract.ts](../../frontend/src/types/contract.ts)、[client.ts](../../frontend/src/api/client.ts)、[messages.ts](../../frontend/src/i18n/messages.ts)、[AssistantPanel.tsx](../../frontend/src/components/AssistantPanel.tsx)、[App.tsx](../../frontend/src/App.tsx)）：
  - `ChatTranscriptEntry` 保留原聊天请求 `request_id`（与 `event_id`、`snapshot_id`、UI 随机 `id` 严格区分；重试沿用同一 `request_id`），并新增纯内存临时状态 `visibilityHeld?: boolean`。
  - `PrismApiClient.checkChatVisibility` 严格按草案发起 `POST /api/v2/chat/visibility`（`{ request_ids }`，1–50 个唯一值，`cache: 'no-store'`；mock 模式直接返回全量输入）。
  - 每次 `applySessionState` 后（含同快照、同版本、无反馈场景）以非阻塞、无定时轮询的方式批量核验尚可见且未撤下的历史助手回复；超过 50 条按每批 ≤ 50 切分，仅对本批 ID 应用结果。
  - **并发与故障边界**：
    - 新一轮核验中止旧在途请求并递增 `visibilitySeqRef`（配合会话重置递增 `visibilityEpochRef`），丢弃乱序迟到响应。
    - 核验响应省略某 `request_id` → 永久清空 `text` / `items` / `referenced_item_keys` / `catalog_search` 并置 `redacted: true`（迟到响应绝不复活）。
    - 核验通过 → 仅清除该条的临时 `visibilityHeld`，**绝不恢复已撤下的旧卡或旧详情**。
    - 临时 `503` / 网络失败 → 仅把该批标记 `visibilityHeld: true` 在 UI 中渲染中性暂隐占位（不永久删除，后续刷新重试可恢复或确认撤下），不影响用户原话、无关对话与有效撤销。
    - 旧后端返回 `404`/`405`/`501` → 自动关闭本会话后续核验调用，不清空既有消息。
    - 聊天内容与核验状态绝不写入 `localStorage` / `sessionStorage`。
- **验证结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - 全量 Vitest（`task-1269`）：27/28 个测试文件 / **159/160 通过**（唯一失败为新增测试中 `'Reply #1'` 子串误匹配 `'Reply #10'`，修正为 `/Reply #1(?!\d)/` 后单独复跑通过）。
  - `npm --prefix frontend test -- src/test/phase6aR4ChatVisibility.test.tsx`（`task-1275`）：**4/4 通过**（`16.04s`，覆盖默认关闭 `0` 请求、R4 跨列表撤下 A 含点赞/无点赞 × EN/ZH × 桌面/窄屏、用户原话/B/撤销保留、`cache: 'no-store'`、零持久化、`503` 暂隐→重试恢复、`404` 旧服务降级、客户端乱序与 50 条上限、52 轮 `50 + 1` 分批核验）。
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-BcS8nDke.js` `483.55 kB`、`RecommendationLab-DMsbifZ-.js` `582.36 kB`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-CDvIesHh.js` `483.55 kB`、`RecommendationLab-qBPKx_7c.js` `582.36 kB`）
- **限制与说明**：
  - `POST /api/v2/chat/visibility` 仍为**本地技术草案**，尚未进入公共契约 `contracts/` 或默认生产服务；本轮全部基于合成数据与 Vitest HTTP 桩验证，未联网、未连真实数据库。
  - 若需端到端复验，待后端分支在本地启用对应试验端点后由集成负责人统一联调。
  - 本轮仅本地提交至 `feature/frontend`（**不建分支、不推送、不合并、不部署**）。


## 32. Phase 6A · R5 完成：分离清卡、暂隐核验与确认撤下（保留获准纯文字 t3 / t4）

- **开发分支与基线**：`feature/frontend`（基线 `46e857d`，远端 `origin/feature/frontend` `46e857d`；集成上下文：`main a4171cb` + 后端 `a13963b` + 推荐 `053d94e` + 前端 `46e857d`；未修改 `contracts/`、后端、推荐、共享脚本、默认配置或未跟踪的 `docs/frontend/HANDOFF.md`）。
- **根因**：`App.tsx` 的 `applySessionState` 在 `sameSnapshotEmptied` / `eventEmptyKeys` 分支中先将受影响的 `t1–t4` 全部写入 `redacted: true` 并清空 `text`，随后 `scheduleChatVisibilityCheck()` 返回 `visible_request_ids: ['t3', 't4']` 时跳过了已标记 `redacted` 的消息，导致页面出现四条隐藏提示。
- **修复内容**（[contract.ts](../../frontend/src/types/contract.ts)、[App.tsx](../../frontend/src/App.tsx)）：
  - **三段分离**：
    1. **立即清卡与旧入口**：`sameSnapshotEmptied` 或 `eventEmptyKeys` 触发时，立即清空 `items`、`referenced_item_keys`、`catalog_search`、`listChanged`，旧卡、旧详情与旧序号同步标记立即消失且不可恢复。
    2. **暂隐待核验 vs 永久撤下**：当启用 `VITE_ENABLE_CHAT_VISIBILITY_CHECK=true`（或 `<App enableChatVisibilityCheck />`）、服务支持且消息含真实 `request_id` 时，置 `visibilityHeld: true` + `riskHeld: true`（等待核验期间文字隐藏、不泄露风险内容，同时**同步更新 `messagesRef.current`**）；未启用、旧服务或无 `request_id` 时仍立即走 R3 永久撤下。
    3. **仅按最新有效批次 `request_id` 决议正文**：核验通过 → 清除 `visibilityHeld` / `riskHeld`，保留获准纯文字原文（**绝不恢复旧卡、旧详情或旧同步标**）；核验拒绝 → 永久清空 `text` 并置 `redacted: true`；临时 `503` → 保持暂隐，后续有效重试可恢复纯文字或确认撤下；旧服务 `404`/`405`/`501` → 立即把 `riskHeld` 消息降级为永久撤下（绝不默认放行风险文字）。
  - 零聊天重发、零片名解析、零持久化正文、零轮询、零新增接口。
- **TDD 与验证结果**：
  - **先红后绿**（[phase6aR5SelectiveHold.test.tsx](../../frontend/src/test/phase6aR5SelectiveHold.test.tsx)）：在未修改的 `46e857d` 上复现 `expected length 2 but got 4`（四条均被隐藏）。
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - **全量 Vitest**（`task-1308`）：28/29 个测试文件 / **161/162 通过**（含 `phase6aR4ChatVisibility.test.tsx` **4/4**、`phase6aR3ChatRedaction.test.tsx` **2/2**、`phase6aCacheRegression.test.tsx` **3/3**、`phase6aR5SelectiveHold.test.tsx` 用例 1 通过；用例 2 因测试中 `max_minutes: 120` 渲染放宽按钮而非 `re-recommend-btn`，仅调整测试输入后单独复跑）。
  - `npm --prefix frontend test -- src/test/phase6aR5SelectiveHold.test.tsx`（`task-1314`）：**2/2 通过**（`4.76s`，覆盖 EN 桌面 + ZH 窄屏抽屉收起/刷新/重开、核验在途时零风险泄露与零旧卡、返回 `['t3', 't4']` 后 2 条隐藏 + 2 条原文 + 4 条用户消息 + 零旧卡 + 零 `/chat` 重放、`503` 暂隐→重试恢复、`404` 旧服务降级永久撤下）。
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-25PWUy9P.js` `484.14 kB`、`RecommendationLab-DOQ_XDVT.js` `582.36 kB`）
  - `$env:VITE_PRISM_API_MODE='http'; $env:VITE_ENABLE_CHAT_VISIBILITY_CHECK='true'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-DbNM5Xz7.js` `484.14 kB`、`RecommendationLab-NTStI2yd.js` `582.36 kB`）
- **未验证项与限制**：
  - 本轮仅使用合成响应与 Vitest HTTP 桩验证；未连接真实数据库、外部模型或后端服务。
  - `POST /api/v2/chat/visibility` 仍为本地试验草案，未修改共享契约；真实联调待集成负责人统一复验。
  - 本轮仅本地提交至 `feature/frontend`（**不推送、不新建分支、不合并、不建 PR、不部署**）。


## 33. Phase 6B 完成：「今晚看哪部」独立合成试用预览（`/?preview=phase6b`）

- **开发分支与基线**：`feature/frontend`（基线 `47f92d3`，远端 `origin/feature/frontend` `47f92d3`，协调基线 `main a4171cb` + 后端 `a13963b` + 推荐 `053d94e`；未修改 `contracts/`、共享脚本、其他模块、默认排序、服务配置或未跟踪的 `docs/frontend/HANDOFF.md`）。
- **交付模块（保留原 6A 预览与 R5 保护）**：
  - [types.ts](../../frontend/src/dev/phase6b/types.ts)：与 Claude `render_trial(state, ranked, locale)` 同形的纯 JSON 类型（不引入 V3 内部 `rows`）。
  - [fixtures.ts](../../frontend/src/dev/phase6b/fixtures.ts)：固定 `synthetic-prism-6b-v1` 合成数据集与可替换场景夹具（`S0–S5` × `zh-CN` / `en`）。
  - [Phase6bDisplayView.tsx](../../frontend/src/dev/phase6b/Phase6bDisplayView.tsx)：**纯只读展示组件**，可直接接收 Claude `render_trial` 输出；默认折叠「依据」，展开后按筛选/排序/内容对照可读展示并隐藏 `refs`、完整 `item_key` 与数值；`evidenceActive === false` 时从 DOM 卸载全部剧情、标注与内容对照。
  - [Phase6bPreview.tsx](../../frontend/src/dev/phase6b/Phase6bPreview.tsx)：交互容器（支持 `resolveTrial` 替换夹具），包含 R9 双项独立确认/撤回/撤销/清除、独立 Like《潮汐档案》与手动 110 分钟、`S1 → S3` 首选切换解释、温柔推荐顾问侧栏/窄屏抽屉（含 3 个固定快捷追问与焦点陷阱/`Escape` 恢复）以及独立标识的预览模拟区（撤权、恢复、迟到响应丢弃、跨会话到期、重置）。
  - [phase6b.css](../../frontend/src/dev/phase6b/phase6b.css)：仅由 `Phase6bPreview.tsx` 动态导入，延续电影 `#ED9874` / `#E9EEB9` 与动漫 `#31e5ff` / `#ffc2ee` 双主题规范。
  - [main.tsx](../../frontend/src/main.tsx)：新增 `import.meta.env.DEV` 动态导入入口 `/?preview=phase6b`（未触碰 `App.tsx`）。
  - [phase6b.test.tsx](../../frontend/src/test/phase6b.test.tsx) 与说明文档 [phase6b-preview.md](./phase6b-preview.md)。
- **S0–S5 实际对齐结果**（中/英双语一致）：
  - `S0`：`b1, b2, b3, b5`（首选 `b1`《静水索引》）
  - `S1`：`b2, b3`（首选 `b2`《零点急件》）
  - `S2`：`b1, b3, b2, b5`（首选 `b1`《静水索引》）
  - `S3`：`b3, b2`（首选 `b3`《失拍一秒》）
  - `S4`：`[]`（`lead: null`，`alternative: null`，`basis: []`，空状态邀请用户显式放宽）
  - `S5`：`b1, b2, b3, b5`（首选 `b1`《静水索引》，仅结构排序，无剧情与节奏说明）
  - `b4`（124 分钟）与参考片 `f2`（118 分钟）均未进入候选；`b5` 未知节奏未当作快或慢；取消 `f2` 独立 Like 后 `S3 → S1` 且不声称仍喜欢。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`（`task-1351`）：**30 个测试文件 / 167 项测试全部通过**（`74.35s`，含新增 `phase6b.test.tsx` **5/5**、`phase6aR5SelectiveHold.test.tsx` **2/2**、`phase6aR4ChatVisibility.test.tsx` **4/4**、`phase6aR3ChatRedaction.test.tsx` **2/2**、`phase6aCacheRegression.test.tsx` **3/3**、`phase6a.test.tsx` **9/9**）
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-25PWUy9P.js` `484.14 kB`、`RecommendationLab-DOQ_XDVT.js` `582.36 kB`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-LVDggE1S.js` `484.14 kB`、`RecommendationLab-Bfu2OlV5.js` `582.36 kB`），`frontend/dist/` 6A/6B 关键词扫描 **`hitCount: 0`**
  - **真实 Chromium 验证（`http://127.0.0.1:5173/?preview=phase6b`，`1440×900` 与 `390×844`）**：桌面右侧顾问栏精确并列（`x=980, w=360`）、`overflowX: false`、`hasRefLeak: false`、`leakedPremise: false`、`drawerTrap: true`、`Escape` 焦点回归 `p6b-mobile-advisor-fab`、`localStorage.length === 0`、`sessionStorage.length === 0`、`apiRequests: []`、零控制台错误/页面异常；目视检出语言切换后旧 `simNotice` 未清除并已修复（同时补充顾问消息滚底）。
- **限制与说明**：
  - 本轮仅使用本地合成夹具验证前端展示与交互；**不代表真实推荐质量提升或 Linux 性能验收通过**。
  - 待集成负责人在临时副本中以 `<Phase6bDisplayView trial={claudeOutput} />` 或 `<Phase6bPreview resolveTrial={...} />` 换入 Claude 的 `render_trial` 输出复验。
  - 本轮仅本地提交至 `feature/frontend`（**不推送、不开新分支、不建 PR、不合并、不部署**）。


## 34. Phase 6B · R1 完成：分离独立 Like、短评偏好确认与排序实际使用

- **开发分支与基线**：`feature/frontend`（验收基线 `f3b9936`，远端 `origin/feature/frontend` 同步于 `f3b9936`；未修改 `contracts/`、`app/`、`backend/`、`ml/`、共享脚本、默认配置或预存未跟踪 `docs/frontend/HANDOFF.md`）。
- **根因（单个核心问题）**：
  - `f3b9936` 把「是否点过喜欢（`liked`）」「是否确认短评偏好（`taste`）」「本轮排序是否使用该偏好（`taste && hasLikeF2 && evidence`）」混在 `S0–S5` 场景编号中：
    1. `selectTrialFixture` 未覆盖 `liked: []` 组合，无 Like 且无今晚限制时错误返回 `['b1', 'b2', 'b3', 'b5']` 而非 `['b5', 'b2', 'b3', 'b1']`，且撤权或无 Like 文案错误声称「独立喜欢仍保留」及「你已亲自取消今晚的节奏限制」。
    2. `getTransitionReason` 与 `Phase6bPreview` 仅靠 `prevScenarioId -> nextScenarioId` 猜测用户动作，导致取消独立 Like（`S3 -> S1`）时误报「已撤回“喜欢伏笔回收” / Withdrew」，重开 Like（`S1 -> S3`）时误报「因为你确认了“喜欢伏笔回收”」（**自带与 `resolveTrial` 注入模式同时受影响**）。
- **修前失败（TDD Red，未修改 `f3b9936` 上运行 `src/test/phase6bR1.test.tsx`）**：
  - **9 failed / 9 total**（`1285ms`）：
    1. 32 组语义校验：`S5` 通用文案误写「你已亲自取消今晚的节奏限制。」。
    2. `[built-in · zh-CN]`、`[built-in · en]`、`[injected · zh-CN]`、`[injected · en]` 仅取消 `f2` Like 时，`aria-pressed` 仍为 `true`，过渡提示却误报「已撤回“喜欢伏笔回收”」/「Withdrew “Enjoys setups & payoffs”」。
    3. `[built-in · zh-CN]`、`[built-in · en]` 从 `S0` 直接取消 `f2` Like 后仍返回 `['b1', 'b2', 'b3', 'b5']`，未切至 `['b5', 'b2', 'b3', 'b1']`。
    4. `[injected · zh-CN]`、`[injected · en]` 从 `S0` 直接取消 `f2` Like 时缺少 `p6b-transition-reason` 说明。
- **修复内容**：
  - [types.ts](../../frontend/src/dev/phase6b/types.ts)：新增 `Phase6bUserAction` 与 `Phase6bTransitionRecord`（记录真实用户动作、`prevState`/`nextState`、`prevScenario`/`nextScenario` 与实际渲染前后 `prevLead`/`nextLead`）。
  - [fixtures.ts](../../frontend/src/dev/phase6b/fixtures.ts)：
    - `selectTrialFixture(state, locale)` 完整覆盖 **16 种状态 × 2 种语言 = 32 组**组合，严格对齐规则表（`!tonight && !hasLikeF2` → `['b5', 'b2', 'b3', 'b1']`，不猜测《雾站》剧情/节奏，明确「先后不代表高下」；无 Like 绝不写「独立喜欢仍保留」；通用 `S5` 绝不假定用户主动取消今晚限制；`evidence: false` 零剧情/节奏泄露）。
    - `getTransitionReason(transition, locale)` 严格根据实际用户操作与前后状态/首选差异生成中英双语提示（支持切换语言实时重译，**自带与 `resolveTrial` 注入模式行为完全一致**）。
  - [Phase6bDisplayView.tsx](../../frontend/src/dev/phase6b/Phase6bDisplayView.tsx)：在 `S4` 空状态同样渲染 `transitionReason`，确保直接撤销剧情许可等动作有准确过渡反馈；`evidenceActive === false` 仍从 DOM 彻底卸载全部 `content` 依据条目及剧情/节奏标注。
  - [Phase6bPreview.tsx](../../frontend/src/dev/phase6b/Phase6bPreview.tsx) 与 [phase6b.css](../../frontend/src/dev/phase6b/phase6b.css)：
    - 记录 `lastTransition` 替代 `prevScenarioId`；将撤权清理 `history` / `basisOpen` 移出 `setTrialState` updater；移除真实状态变化与 `simNotice` 的重复提示（`simNotice` 仅用于迟到旧响应模拟）。
    - 新增三态状态条（`p6b-state-like` / `p6b-state-taste` / `p6b-state-taste-used`）与根属性 `data-like-active` / `data-taste-confirmed` / `data-taste-used` / `data-tonight-active` / `data-evidence-active`，清晰区分「保留/已取消 Like」「已确认/未确认短评偏好」「已使用/未使用（原因）」。
  - 测试夹具与用例：[phase6bR1Cases.json](../../frontend/src/test/fixtures/phase6bR1Cases.json)（来自随附 `Prism-6B-R1-Cases.json`，仅限测试目录导入，业务代码不读取外部文件）、[phase6bR1.test.tsx](../../frontend/src/test/phase6bR1.test.tsx)（10 项测试，含 32 组对照、自带/注入 × 中/英全链路与反向操作、直接从 `S0` 取消 Like、语言切换零残留、以及 `S3` 直接撤权 / `S4 -> S5` 跳转不误报主动放宽）、[phase6b.test.tsx](../../frontend/src/test/phase6b.test.tsx)（更新 `unlike_f2` 文案断言区分过渡提示与通用无 Like 回复）。
- **验证命令与修后结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`；首轮捕获 `Phase6bPreview.tsx` 未使用导入 `resolveScenarioId`，移除后复跑 `typecheck=0`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`（`task-1449`）：**31 个测试文件 / 177 项测试全部通过**（`66.87s`，含 `phase6bR1.test.tsx` **10/10**、`phase6b.test.tsx` **5/5**、`phase6aR5SelectiveHold.test.tsx` **2/2**、`phase6aR4ChatVisibility.test.tsx` **4/4**、`phase6aR3ChatRedaction.test.tsx` **2/2**、`phase6aCacheRegression.test.tsx` **3/3**）
  - `npm --prefix frontend run build`（默认模式）：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-25PWUy9P.js` `484.14 kB`、`RecommendationLab-DOQ_XDVT.js` `582.36 kB`，`4.17s`）
  - `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：通过（`index-CbyaB_hQ.css` `121.34 kB`、`index-LVDggE1S.js` `484.14 kB`、`RecommendationLab-Bfu2OlV5.js` `582.36 kB`，`3.30s`），`frontend/dist/` 产物共 4 个文件，6A/6B 及 `phase6bR1Cases` / `雾站` 等关键词扫描 **`hitCount: 0`**
  - **真实 Chromium 验证（`http://127.0.0.1:5173/?preview=phase6b`，`1440×900` 与 `390×844` × `zh-CN` 深色 / `en` 浅色）**：四组矩阵全部通过（确认今晚→确认偏好→仅取消 Like→放宽今晚至《雾站》首位→撤权并展开依据→恢复并重开 Like→单独撤 `taste`→清除派生偏好→模拟到期→重置后直接从 `S0` 取消 Like）；`overflowX: false`、`localStorage.length === 0`、`sessionStorage.length === 0`、`apiRequests: []`、零控制台错误、零页面异常；目视核对 7 张截图（`phase6b-r1-screenshots/`），注：`390×844` 英文初屏未滚动时右下角固定 `Advisor` 浮钮轻压 `Independent Like` 行末括号，滚动后正常避让，无横向溢出。
- **未验证项与限制**：
  - 本轮仅验证本地合成数据、Vitest 用例与 `Prism-6B-R1-Cases.json` 对照（注入模式由本地测试加载该 JSON）；未连接真实推荐/后端/模型/数据库服务，不代表真实推荐效果或 Linux 性能达标。
  - `Phase6bDisplayView` 在 `evidenceActive === false` 时保守移除全部 `kind: 'content'` 条目（含 `Prism-6B-R1-Cases.json` 中的 `year`/`genres` 类 `content` 条目），防止误泄任何剧情/节奏正文；`filter` 与 `ranking` 依据仍正常展示。
  - 本轮仅在 `feature/frontend` **本地提交**（**不新建分支、不推送、不合并、不开 PR、不部署**）。


## 35. Phase 6C 完成：让用户看见一句偏好怎样改变推荐（`/?preview=phase6c`）

- **开发分支与基线**：`feature/frontend`（基线 `9de7192`，已推送至 `origin/feature/frontend`；协调基线 `main a4171cb` + 后端 `bdf435b` + 推荐 `01dca25`；未修改 `contracts/`、`app/`、`backend/`、`ml/`、共享脚本、正式首页、6A/6B 逻辑或预存未跟踪 `docs/frontend/HANDOFF.md`）。
- **交付模块（严格通过 `main.tsx` 的 `import.meta.env.DEV` 动态导入隔离）**：
  - [types.ts](../../frontend/src/dev/phase6c/types.ts)：镜像 `render_trial(state, ranked, locale, variant)` 的可 JSON 往返类型（含 `preference_mode: 'direct' | 'reference' | 'none'` 与显式用户动作类型）。
  - [fixtures.ts](../../frontend/src/dev/phase6c/fixtures.ts)：按完整输入键直接查表的 **64 组确定性合成样例**（16 状态 × 2 实验组 × 2 语言；零排序、零 V3 分数计算、零外链、零导入 `src/test/`）、虚构来源署名/修订/许可/修改说明、折叠剧透数据，以及基于真实动作与前后 `lead`/`preference_mode` 的双语过渡提示生成。
  - [Phase6cDisplayView.tsx](../../frontend/src/dev/phase6c/Phase6cDisplayView.tsx)：纯只读展示组件，按「基础片单 / 按今晚节奏筛选 / 按你的短评偏好 / 结合你的喜欢与偏好」清晰呈示，隐藏 `refs`、内部编号与数值；默认折叠依据、剧透与「资料署名与修订」；`evidenceActive === false` 时从 DOM 彻底卸载摘录、标签、剧透、署名与内容依据。
  - [Phase6cPreview.tsx](../../frontend/src/dev/phase6c/Phase6cPreview.tsx)：面向用户的成品预览（默认 `0001` + `direct`），提供「没有点赞也参考已确认偏好 / 沿用原排序」对比切换、「对照 6B」入口、四个顾问快捷操作（为什么 / 另一部呢 / 只撤回短评偏好 / 今晚可以慢一点）、同步 `resolveTrial(state, locale, variant)` 与异步可控延迟 `resolveTrialAsync`（严格序号守卫防旧结果复活）；仅内存状态，零自由文本、零网络请求、零存储写入。
  - [phase6c.css](../../frontend/src/dev/phase6c/phase6c.css)：延续电影 `#ED9874` / `#E9EEB9` 与动漫 `#31e5ff` / `#ffc2ee` 双主题，窄屏使用独立全宽底栏（预留底部空间，零遮挡）。
  - [main.tsx](../../frontend/src/main.tsx)：仅新增 DEV 动态导入 `/?preview=phase6c`。
  - [phase6c.test.tsx](../../frontend/src/test/phase6c.test.tsx) 与说明文档 [phase6c-preview.md](./phase6c-preview.md)。
- **两组差异验证**：
  - 全部 16 状态 × 2 组 × 2 语言 = **64 组**通过精确顺序、`preference_mode`、JSON 往返及零泄露校验；仅 `0111`（`b2, b3` vs `b3, b2`）与 `0101`（`b5, b2, b3, b1` vs `b3, b1, b5, b2`）改变顺序；`1111` 与 `1101` 两组均为 `reference`；`0110` 为空且 `preference_mode: 'none'`；`1111 ↔ 0111` 首位不变但理由与依据实时在参考片与短评偏好之间切换。
- **验证命令与结果**：
  - `npm --prefix frontend run typecheck`：通过（`tsc -b --pretty false`；二次微调后复跑亦通过）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`（`task-1525`）：**32 个测试文件 / 184 项测试全部通过**（`63.75s`，含 `phase6c.test.tsx` **7/7**：64 组表校验、自带/注入 × 中/英完整链路、切组/撤 `taste`/撤权 3 组可控延迟竞态防复活、`main.tsx` DEV 隔离与无外部导入）
  - `npm --prefix frontend run build`（默认模式）与 `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`（`task-1530`）：全部通过；`frontend/dist/` 产物共 4 个文件，6A/6B/6C 关键词扫描 **`hitCount: 0`**
  - **真实 Chromium CDP 验收**（`http://127.0.0.1:5173/?preview=phase6c`，`1440×900` 与 `390×844` × `zh-CN` 深色 / `en` 浅色）：
    - 桌面走通 `0001 → 0011 → 0111`（`失拍一秒` / `direct`）→ 切 `control`（`零点急件`）→ 切回 `direct` → `1111`（`reference`）→ `0111`（`direct`）→ 展开依据/署名/剧透 → 撤下剧情资料（`0110`，空状态、无署名/无剧透/无剧情泄露、保留用户原话）→ 恢复并切英文浅色。
    - 窄屏 `390×844` 独立底栏 `barHeight: 57px`，`.p6c-shell` `paddingBottom: 92px`，滚动至底部 `cardBottom: 751.8px <= barTop: 787px`、`btnBottom: 675.75px`、`elementFromPoint` 直接命中按钮（`hitInsideBar: false`、`hitInsideBtn: true`）；打开抽屉后 `bgInert: true`，`Tab`（7 次）与 `Shift+Tab`（6 次）**`tabEscapes: 0`**，`Escape` 关闭并归还焦点至 `p6c-mobile-advisor-btn`；`overflowX: false`、`localStorage`/`sessionStorage` 零写入、`apiRequests: []`、零控制台错误、零页面异常。
    - 目视检查 7 张截图后顺手完成两项细节打磨：为选中态策略卡片补充 `--p6c-lead-bg` 背景提升区分度；为固定快捷提问记录 `promptId` 使中英切换时用户快捷气泡同步更新语言。
- **未验证项与边界**：
  - 仅使用本地合成夹具验证前端交互、展示与并发竞态；**待集成负责人将 Codex `01dca25` / 6C 与 Claude `render_trial` 实际 JSON 注入 `resolveTrial` 联调复验**。
  - 本试验仅限固定候选集内的会话内重排演示，**不代表候选召回、真实冷启动质量提升、开放式语言理解、真实资料许可获批、Linux 性能达标或可上线状态**。
  - 本轮仅在 `feature/frontend` **本地提交**（**不推送、不开新分支、不建 PR、不合并、不部署**）。


## 36. Phase 6C · R1 修复：刷新失败绝不回显旧推荐 & 首位变化如实比较

- **开发分支与基线**：`feature/frontend`（复验基线 `035859c`，远端 `origin/feature/frontend` 同步于 `035859c`，协调基线 `main a4171cb`；未修改 `contracts/`、`app/`、`backend/`、`ml/`、正式入口、默认排序、测试超时配置或预存未跟踪 `docs/frontend/HANDOFF.md`）。
- **修前失败（TDD Red，未修改 `035859c` 上运行 `src/test/phase6cR1.test.tsx`）**：
  - **10 failed / 10 total**（`2293ms`）：
    1. `[async zh-CN/en]`：`0111 -> 0011`（撤回 `taste`）及 `1111 -> 0111`（取消 Like）在请求挂起或 reject 后，旧 `<article data-film-code="b3" data-preference-mode="direct">` / `reference` 卡片、依据和顾问回复仍可见。
    2. `[async zh-CN/en]`：初始 `resolveTrialAsync` 同步抛错直接导致组件崩溃。
    3. `[built-in/injected · zh-CN/en]`：`0101 → 1101` 首位实际从《失拍一秒》变为《静水索引》，过渡提示却误报「首位片名未变」/「The first pick stayed the same」（且含「参考片通道 / reference-film channel」技术词）。
- **修复内容**：
  - [Phase6cPreview.tsx](../../frontend/src/dev/phase6c/Phase6cPreview.tsx)：
    - 将异步结果收口为 `AsyncEnvelope`（`phase: 'idle' | 'loading' | 'ready' | 'error'` + 完整输入键 `outputKey` + `output`）；仅当 `phase === 'ready'` 且 `outputKey === currentKey` 时渲染结果，其余情况（等待、reject、同步抛错、撤权）一律立即撤下旧顺序、卡片、模式、依据、当前回复、剧透与署名，保持用户最新选择与筛选不回滚、不自动放宽。
    - 维持 `trialStateRef` / `variantRef` / `localeRef` 实时引用，保证 `handleRetry` 始终读取最新状态且绝不断言「首位仍是…」。
    - 统一路由初始加载（兼容 `<StrictMode>` 双挂载）、切组、切语言、重置、撤权、撤回及重试到 `runAsyncRequest`（`requestSeqRef` + `liveKey` 双重守卫，覆盖同步抛错、reject 与 `A → B → A` 乱序迟到成功/失败）。
    - 等待与失败期间禁用「为什么 / 另一部呢」并在 handler 内双守卫（避免过期文案进入历史）；允许随时点击「只撤回短评偏好 / 今晚可以慢一点」；顾问区显式标注「当前回复」与「历史记录」。
    - 同步 `resolveTrial` 也包入 `try/catch` 降级至错误重试视图。
  - [Phase6cDisplayView.tsx](../../frontend/src/dev/phase6c/Phase6cDisplayView.tsx) 与 [phase6c.css](../../frontend/src/dev/phase6c/phase6c.css)：新增 `viewStatus: 'ready' | 'loading' | 'error'` 与 `onRetry`；`loading` 与 `error` 绝不伪装成「无匹配影片」空状态；新增 `.p6c-error-card` 与 `.p6c-chat-section-label` 样式。
  - [fixtures.ts](../../frontend/src/dev/phase6c/fixtures.ts)：`getPhase6cTransitionReason` 严格按 `prevLead !== null && nextLead !== null` 比较真实前后首位（`0101 ↔ 1101` 如实写出首位改变，`0111 ↔ 1111` 才写首位仍是，任一为空或失败后重试绝不断言首位不变）；将「参考片通道 / reference-film channel」改为更自然的「你喜欢过的电影 / a film you liked」。
  - 测试与文档：[phase6cR1.test.tsx](../../frontend/src/test/phase6cR1.test.tsx)（11 项回归）、[phase6c.test.tsx](../../frontend/src/test/phase6c.test.tsx)（仅更新两处自然化文案断言）、[phase6c-preview.md](./phase6c-preview.md)。
- **修后验证结果**：
  - `npm --prefix frontend run typecheck`：**通过**（`tsc -b --pretty false`）
  - `npm --prefix frontend test -- --maxWorkers=2 --minWorkers=1`（`task-1606`）：**33 个测试文件 / 195 项测试全部通过**（`66.18s`，含 `phase6cR1.test.tsx` **11/11**、`phase6c.test.tsx` **7/7**、`phase6aR3ChatRedaction.test.tsx` **2/2** `4420ms`；未改超时配置）
  - `npm --prefix frontend run build`（默认）与 `$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build`：**全部通过**，`frontend/dist/` 产物 4 个文件，6A/6B/6C 关键词扫描 **`hitCount: 0`**
  - **真实 Chromium CDP 验收**（`http://127.0.0.1:5173/?preview=phase6c`，`1440×900` 与 `390×844` × `zh-CN` 深色 / `en` 浅色）：
    - `0101 → 1101`：`首位从《失拍一秒》变为《静水索引》`（无「参考片通道」）
    - `1101 → 0101`：`首位从《静水索引》变为《失拍一秒》`
    - `0111 → 1111`（EN 浅色）：`First pick stayed “A Beat Missing”.`（无 `channel`）
    - 窄屏 `390×844` 底栏 `barTop: 787`、`btnBottom: 676.08`、`hitInsideBtn: true`、`bgInert: true`、`Tab`（6 次）留存抽屉内、`Escape` 关闭归还焦点至 `p6c-mobile-advisor-btn`；`overflowX: false`、`localStorage`/`sessionStorage` 零写入、`apiRequests: []`、零控制台/页面错误。
- **未测项与边界**：
  - 仅使用本地合成预览与可控 Promise 验证；待负责人结合 Codex / Claude 实际输出离线复验（相对 `035859c` 的独立补丁已随完成报告导出）。
  - 本轮仅在 `feature/frontend` **本地提交**（**不推送、不新建分支、不建 PR、不合并、不部署**）。
