# Prism 消费者产品就绪评估（Phase 2.3D）

本文档记录 Phase 2.3D 针对真实电影目录接入前的消费者端体验审计、已完成改进以及 Phase 2.4 剩余前端依赖。

## 1. 消费者体验审计结论（首访视角）

| 流程 | 当前状态 | 审计发现与处理 |
| --- | --- | --- |
| 首次引导（Onboarding） | 已就绪 | 支持先选动漫/电影、跳过引导、不选直接继续；已使用服务端权威 `likedKeys.length` 计数并统一 `503`/`409` 错误恢复 |
| 推荐发现与双频道切换 | 已就绪 | 动漫强调集数与主题，电影强调片长、类型与年份；手动切换不触发 `/chat`，保留共享主题与各自滚动位置 |
| 喜欢 / 收藏 / 已看 / 跳过 / 撤销 | 已就绪 | 四类操作语义清晰区分；`active_events` 控制撤销入口；跨域片库操作保留原始 `snapshot_id` |
| 片库与偏好管理 | 已就绪 | 单行 3 标签（`已收藏` / `已喜欢` / `近期偏好`），按频道分组筛选，不推断未经确认的偏好画像 |
| 常驻助手连续性 | 已就绪 | 切换频道不卸载助手，保留对话上下文，提供起步提示与追问建议，诚实说明仅基于当前会话 |
| 最终决策（减少选择疲劳） | 已原型化 | 新增**本地内存态**「就看这个」确认弹窗与顶部提示条，与「喜欢/收藏/已看」视觉和语义完全分离，不发后端事件 |
| 真实电影元数据展示 | 适配器就绪 | 支持安全 `poster_url`（错误回退占位）、本地化/原标题、年份、片长、类型、简介与来源署名；HTTP 模式绝不伪造数据 |
| 空结果与错误恢复 | 已就绪 | 空结果支持放宽限制/重置/切频道；`503` 重试原载荷与原 `event_id`；`409 STALE_STATE` 仅刷新会话 |
| 响应式与无障碍 | 已验证 | 覆盖 `390×844`、`768×1024`、`1440×900`，支持 `Escape` 关闭、焦点回归、`prefers-reduced-motion` 与零页面横向溢出 |

## 2. 真实电影元数据接入准备度

前端已抽离以下可复用展示组件与纯函数，后续接入经批准的后端元数据适配器时只需注入 `metadataProvider`（或映射可选字段）即可完成切换：

- **`MediaPresentationMetadata`**（`frontend/src/types/presentation.ts`）：新增 `localized_title`、`runtime_minutes`、`poster_url`、`poster_alt`、`metadata_source`、`metadata_attribution`。
- **`sanitizePosterUrl`**（`frontend/src/presentation/mediaMetadata.ts`）：仅允许 `https://` 与同源相对路径 `/...`，拦截 `javascript:`、`http://` 与协议相对 URL `//...`。
- **`ItemArtwork`**（`frontend/src/components/ItemArtwork.tsx`）：支持 `loading="lazy"` 图片渲染、加载失败自动回退本地棱镜占位图，并使用 `useId()` 防止多卡片 SVG 渐变 ID 冲突。
- **`MetadataAttribution`**（`frontend/src/components/MetadataAttribution.tsx`）：仅在显式提供 `metadata_source` 或 `metadata_attribution` 时渲染来源署名，HTTP 无元数据模式下绝不展示虚构署名。

> **安全边界**：浏览器绝不直连 TMDB，绝不携带或暴露任何外部模型/元数据 API 密钥。

## 3. 「就看这个」决策原型说明（Local-Only）

- **产品目的**：在「喜欢 / 收藏 / 看过 / 跳过」之外提供明确终点动作，降低用户反复比较的选择疲劳。
- **当前实现边界**：
  - 状态仅保存在 React 组件内存（`chosenSelection`），**不写入 `localStorage`，不调用任何后端接口，不记录分析埋点**。
  - 确认弹窗显式声明：「本次选择仅保存在当前页面内存中，不会写入服务端记录或上传任何统计数据。」
  - 支持从推荐卡片或详情抽屉触发、替换选择、取消选择、`Escape` 关闭与焦点回归。

## 4. Phase 2.4 剩余前端依赖与接口请求

1. **经批准的电影元数据只读字段/端点**（详见 [metadata-proposal.md](./metadata-proposal.md)）：
   - 在推荐项或详情端点返回 `original_title`、`localized_title`、`release_year`、`description`、`genres`、`poster_url`、`poster_alt`、`metadata_source`、`metadata_attribution`。
2. **个人片库跨刷新摘要**：
   - 若需在刷新后直接从片库打开未出现在当前推荐快照中的作品详情，需后端提供只读摘要（如 `GET /api/v2/library`）。
3. **可选的持久化最终选择事件**（如产品后续要求跨设备保留）：
   - 建议独立评估新事件语义（例如 `choose` / `selected_to_watch`），不要复用 `watched` 或 `like`，避免污染推荐排序信号。
4. **引导完成状态跨设备持久化**（可选）：
   - 当前仅在浏览器本地保存无敏感信息的 `prism.onboarding.completed.v1 = 'true'`。
5. **语音输入**：
   - 按规划预留至后续阶段，本期未实现。
