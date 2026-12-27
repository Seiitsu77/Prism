# Prism Phase 5 · Premium Discovery Experience 设计方向、页面结构与接口需求

- **分支 / 基线**：`feature/frontend`（HEAD `aef1672`），远端 `origin/main` 基线为 `a4171cb`（`aef1672` 为其直接祖先）。
- **试用补丁核查**：已检查 `../Prism-4.1.1/frontend.patch`，**当前工作区父目录下不存在该目录与补丁文件**（现有同级目录为 `Prism-26B` ~ `Prism-3B` 与 4 个 worktree）。本阶段仅基于现有代码与 `a4171cb` 只读契约差异实施，未臆造或引入缺失补丁内容。
- **范围约束**：严格仅修改 `frontend/` 与 `docs/frontend/`；**不推送、不合并、不部署、不接入 TMDB 或任何未获批外部图片/数据源**。

---

## 1. 设计方向（Prism 视觉语言）

参考 Apple TV 的留白与呼吸感、Netflix 的沉浸式暗黑片单层级、Letterboxd 的克制印刷质感，以及爱奇艺成熟的搜索与筛选动线，避免后台管理系统观感、廉价霓虹光污染、重玻璃拟态、嵌套边框与冗余按钮堆砌。

### 核心配色（严格执行，清除旧金色/棕色/橙色/紫红遗留）

| 角色 | Movies (`data-domain='movie'`) | Anime (`data-domain='anime'`) |
| --- | --- | --- |
| Primary | `#0088af` | `#31e5ff` |
| Highlight | `#6dfaff` | `#ffc2ee` |
| Deep Canvas | `#06090e` / `#0a0f16` | `#060a0f` / `#0a1018` |
| Surface / Elevated | `#0e151f` / `#131c28` | `#0d151f` / `#121c29` |
| Hairline | `rgba(109, 250, 255, 0.14)` / `rgba(255, 255, 255, 0.08)` | `rgba(49, 229, 255, 0.16)` / `rgba(255, 255, 255, 0.08)` |
| Light Button Ink | `#041419` | `#05131a` / `#1a0a16` |

- **清理项**：彻底替换 `tokens.css`、`PrismLogo.tsx`、`ItemArtwork.tsx`（含 mock SVG 插画）与 `genrePalette.ts` 中遗留的 `#f59e0b`、`#fde68a`、`#d97706`、`#b45309`、`#1a1103`、`#140e07`、`#1b1409`、`#818cf8`、`#a78bfa`、`#f472b6`、`#38bdf8`。
- **排版与密度**：
  - 减少卡片边框与徽章数量，海报占视觉主体；电影保持 2:3 海报比例，动漫保持清晰画廊比例。
  - 普通用户界面**严禁显示** Wikidata QID、原始 `item_key`、内部评分 `score`、百分比、调试参数或 `Title unavailable` / `片名待补` 占位卡片。
  - 同名电影通过**上映年份 + 片长**区分（不暴露 `item_key`）。
  - 浅色高亮按钮统一搭配深色文字（WCAG AA+ 对比度）。

---

## 2. 页面结构与交互流程

### A. 顶栏与双频道导航（`HeaderBar`）
- 精简高度（56px），左侧 Prism Logo + 频道分段切换（`电影` / `动漫`），中间常驻搜索框（`/` 聚焦、`Esc` 退出），右侧语言切换、片库入口、助手折叠开关。

### B. 独立搜索视图（`SearchResultsView`）
- 在搜索框输入关键词后，主区域平滑切换为**独立搜索结果页**（保留返回推荐列表入口，进入前记录筛选与滚动位置，退出后精确恢复）。
- 完整能力：
  - 显示关键词与已加载/匹配总数（标明全片库范围）。
  - 响应式海报网格（电影 2:3）。
  - 类型、年份、时长筛选栏：
    - **契约诚实原则**：当后端 `POST /api/v2/search` 尚未支持服务端全集筛选字段时，**在 HTTP 模式明确标注筛选接口待后端支持（避免误导性地只过滤已加载第一页）**；仅在 `mock` 模式（持有完整合成片库）或后端支持筛选参数时执行**针对完整匹配集**的筛选。
  - 支持分页加载更多（每页保存独立 `search_id` 与有效期）。
  - 同名电影通过 `release_year` + `minutes` 清晰区分。
  - 支持查看详情、明确喜欢与**取消喜欢（必须经服务端有效 `event_id` 调用 `undo`，绝不仅切换前端爱心颜色）**。
  - 搜索本身绝不写入用户偏好或改动推荐快照；完整处理竞态取消、过期凭据与网络失败。

### C. 发现空间与精致占位封面（`DashboardView` / `RecommendationCard` / `TypographicPoster`）
- 克制电影感 Hero 区，与主题色自然呼应，减少后台感统计卡片。
- 过滤确认无标题（`title_zh_cn === null && title_en === null` 或空白占位）的条目，确保**不出现 `Title unavailable` 卡片**。
- 无获准图片时使用精致双主题克制排版封面（4 套确定性构图，仅基于稳定 `item_key` 哈希），保留真实获准海报/简介插槽，严禁未经批准接入 TMDB 或外部图片源。
- 无可靠评分时不渲染评分或星级。

### D. 详情抽屉与分层「为什么推荐」（`ItemDetailDrawer` / `WhyThisPanel`）
- 上部预留授权海报/封面槽 + 标题 + 年份 + 片长/集数 + 独立「喜欢 / 收藏 / 已看 / 跳过 / 就看这个」操作栏。
- **剧情简介**（仅渲染获准元数据；缺失时简洁提示，不编造剧情）。
- **Why This 分层解释面板**（`WhyThisPanel`）：
  1. 一句话推荐亮点（严格基于真实返回证据组合，无证据时诚实降级）。
  2. 为什么适合你（仅在 `category === 'preference'` 且存在实质证据时展示）。
  3. 与喜欢作品的共同点（引用 `reference.title` 与 `genres`/`creators`/`studios`/`series`/`labels`；`creators` 不推断为「导演」）。
  4. 值得注意的差异（仅当真实字段如片长/年份差存在且有实质依据时展示，否则自然省略）。
  5. 风格与观影体验分析（仅渲染服务端明确提供的结构化字段/流式文本；缺失时不编造）。
  6. 可折叠「查看推荐依据」（`details/summary` 展开真实结构化证据标签与筛选条件）。
- 预留**流式解释**受控渲染态（`streamingText` / `isStreaming` / `onStop`），当前在 `mock` 模式可选以明确标注的合成 fixture 演示分层展示，HTTP 模式严格以 `POST /api/v2/explanations` 返回为准。

### E. 智能顾问聊天区域（`AssistantPanel`）
- 高质量对话阅读体验：自然行高、安全 Markdown 渲染器（自建零依赖白名单：段落、粗体、斜体、无序/有序列表、行内代码、`[片名]` 安全可点击引用；**严禁 `dangerouslySetInnerHTML`**，拦截 `javascript:` 等危险链接）。
- **片名可点击**：匹配当前会话/已见作品或后端推荐卡片中的片名，点击直接打开详情抽屉或进入搜索视图。
- **聊天内嵌推荐作品卡片**：当后端消息附带/关联本轮更新后的推荐结果时，在气泡内呈现紧凑可点击的推荐卡片（点击打开详情，与主列表同步）。
- 清晰的**状态机指示**：思考/查询/生成中/失败/重试，并提供**停止生成**按钮（真实中止 `AbortController` 请求或停止流式输出展示）。
- **诚实边界**：前端绝不自行解析自然语言、绝不伪造工具调用、绝不伪造模型思考过程或真实 AI 回复；移动端抽屉全屏舒适适配。

---

## 3. 待后端评审的新增 / 扩展接口需求

现有 `a4171cb` 后端接口（`/session`、`/chat`、`/recommend`、`/feedback`、`/search`、`/explanations`、`/presentations/lookup`）继续作为真实 HTTP 基准。以下为 Phase 5 完整体验所需的增量契约提案（**评审通过前前端仅预留类型与诚实降级，不在 HTTP 模式强行发送未支持字段**）：

1. **全匹配集搜索筛选（扩展 `POST /api/v2/search`）**
   - 请求可选增加：`filters?: { genres?: string[]; year_from?: number; year_to?: number; max_minutes?: number; max_episodes?: number }`
   - 响应可选增加：`total_count?: number`、`facets?: { genres: string[]; years: number[] }`
   - 语义：筛选必须作用于服务端**完整匹配集**（在分页 `cursor` 之前），而非仅过滤当前页。
2. **分层 / 流式推荐解释（扩展 `POST /api/v2/explanations` 或新增 SSE 端点）**
   - 可选流式事件：`summary`、`fit`、`commonalities`、`differences`、`experience`、`done`、`error`（`text/event-stream`），支持客户端 `AbortController` 断流停止。
   - 若服务端继续返回 JSON 结构化对象，新增可选字段（`highlights`、`experience_note`）前需先评审许可与来源。
3. **流式聊天与结构化工具结果卡片（扩展 `POST /api/v2/chat` 或 SSE）**
   - 可选流式阶段事件：`status`（`thinking | querying | generating`）、`delta`、`items`（本轮推荐作品卡片）、`done`、`cancelled`、`error`。
   - 需要取消支持时，确保断流后不产生部分状态写入或提供幂等 `request_id` 状态核对。
4. **授权海报与简介元数据（延续 `metadata-proposal.md`）**
   - 待独立来源许可与署名审批完成后，由服务端返回已获批 `poster_url`、`poster_alt`、`synopsis` 与 `attribution`。

---

## 4. 本轮可独立实施范围（Phase 5 前端交付）

- 完整双主题深色视觉系统重构与旧色清理（Movies `#0088af`/`#6dfaff`，Anime `#31e5ff`/`#ffc2ee`）。
- 清除普通用户界面中所有 Wikidata QID、原始 `item_key` 与 `Title unavailable` 卡片。
- 独立 `SearchResultsView`（含海报网格、同名年份/片长区分、返回恢复原筛选与滚动、分页加载更多、喜欢与基于 `event_id` 的真实 `undo` 取消喜欢、`mock` 模式全集类型/年份/时长筛选及 `http` 模式诚实待后端支持说明）。
- 全新分层 `WhyThisPanel`（含折叠推荐依据、证据不足自然降级、支持流式属性与停止控制、严格无编造）。
- 升级 `AssistantPanel`（安全白名单 Markdown、可点击片名、内嵌推荐卡片、阶段状态、停止生成、`AbortController` 取消、移动端抽屉精修）。
- 更新 `docs/frontend/progress.md`，完成 4 视口（`1920×1080`、`1440×900`、`1280×720`、`390×844`）浏览器截图核验与全套自动化测试。
