# Prism Phase 6C · 让用户看见一句偏好怎样改变推荐（本地合成预览说明）

本预览仅用于 **Phase 6C 本地开发与集成复验**，复用 `synthetic-prism-6b-v1` 合成数据集。通过 `main.tsx` 中 `import.meta.env.DEV` 动态导入严格隔离，**默认及 HTTP 生产构建 `frontend/dist/` 不包含任何 6C 入口、样式、分包或样例正文**。原 6A（`/?preview=phase6a`）、6B（`/?preview=phase6b`）与正式首页（`/`）均完整保留。

> 所有影片、短评、剧情摘录、剧透补充与编辑部署名均为原创虚构样例，**不含真实片库、Wikipedia 外链、真实用户输入、网络请求、存储写入、模型调用或额外依赖**。

## 1. 启动与入口

```powershell
# 在仓库根目录执行（无需后端、数据库、模型或环境变量）
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

- **Phase 6C 预览入口**：`http://127.0.0.1:5173/?preview=phase6c`
- **切回 Phase 6B 对照**：页头右侧点击「对照 6B」（`/?preview=phase6b`）
- **Phase 6A 预览入口（保留）**：`http://127.0.0.1:5173/?preview=phase6a`
- **正式首页（未改动）**：`http://127.0.0.1:5173/`

## 2. 本地组件导入路径与挂载示例

- **交互容器**：`frontend/src/dev/phase6c/Phase6cPreview.tsx`（导出 `Phase6cPreview`）
- **只读展示层**：`frontend/src/dev/phase6c/Phase6cDisplayView.tsx`（导出 `Phase6cDisplayView`）
- **确定性 64 组夹具表**：`frontend/src/dev/phase6c/fixtures.ts`（`lookupPhase6cFixture(state, locale, variant)`）
- **类型定义**：`frontend/src/dev/phase6c/types.ts`（`Phase6cRenderTrialOutput`、`Phase6cTrialState`、`Phase6cVariant`）

```tsx
import { Phase6cPreview } from '../dev/phase6c/Phase6cPreview';
import type {
  Phase6cLocale,
  Phase6cRenderTrialOutput,
  Phase6cTrialState,
  Phase6cVariant,
} from '../dev/phase6c/types';

// 同步注入（匹配 Claude tests/agent/phase6c_advisor.py:render_trial(state, ranked, locale, variant)）：
function resolveTrial(
  state: Phase6cTrialState,
  locale: Phase6cLocale,
  variant: Phase6cVariant,
): Phase6cRenderTrialOutput {
  return claudeOutputsByFullInput[keyOf(state, locale, variant)];
}

<Phase6cPreview resolveTrial={resolveTrial} />

// 可选：可控延迟异步注入（用于验证切组/撤回/撤权时旧结果不复活）：
<Phase6cPreview resolveTrialAsync={async (state, locale, variant) => deferredFor(state, locale, variant)} />
```

## 3. 推荐点击步骤（核心差异演示）

1. **初始进入（无点赞、无确认、≤ 110 分钟、剧情可用、默认「没有点赞也参考已确认偏好」）**：显示 `雾站 → 零点急件 → 失拍一秒 → 静水索引`，明确先后不代表强弱，不猜测《雾站》剧情与节奏。
2. **先确认「今晚不想慢热」**：筛选后仅保留两部已核验快开场影片（`零点急件 → 失拍一秒`），`长夜回铃`（124 分钟）与《雾站》（节奏未知）均未入选。
3. **再确认「喜欢伏笔回收」**：无点赞情况下直接将《失拍一秒》提前（`失拍一秒 → 零点急件`），标签显示「按你的短评偏好」。
4. **切到「沿用原排序」**：偏好、喜欢与片长上限不变，候选相同，但顺序切回 `零点急件 → 失拍一秒`；切回「没有点赞也参考已确认偏好」立即恢复 `失拍一秒 → 零点急件`。
5. **点赞《潮汐档案》再取消**：
   - 在「今晚不想慢热」开启时（`0111 ↔ 1111`），首位均保持《失拍一秒》，过渡说明准确写出「首位仍是《失拍一秒》」，理由与依据在「你喜欢过的电影」与「你确认过的偏好」之间切换。
   - 在「今晚不想慢热」关闭时（`0101 ↔ 1101`），首位会在《失拍一秒》与《静水索引》之间切换，过渡说明如实写出「首位从 A 变为 B」，绝不误写「首位未变」。
6. **异步失败与重试保护（`resolveTrialAsync`）**：等待或刷新失败时立即撤下旧顺序、卡片、模式、依据、当前回复、剧透与署名，禁用「为什么 / 另一部呢」，提供清晰的「重试」按钮（不伪装成无匹配结果、不回滚用户选择、不自动放宽条件）；迟到旧请求（含 `A → B → A` 乱序与同步抛错）绝不覆盖新结果。
7. **查看依据、署名与剧透**：点击「查看依据」展开筛选/顺序说明/资料摘录（隐藏 `refs` 与内部编号）；展开「资料署名与修订」查看虚构署名、修订号、许可与修改说明；点击「展开剧透」按需展开（默认折叠）。
8. **点击「只撤回短评偏好」**：仅撤回 `taste`，立即回到《零点急件》；今晚快开场筛选与喜欢状态不变。
9. **重新确认后点击「撤下剧情资料」**：立即清空剧情摘录、剧透、署名、依据内容及此前引用剧情的顾问回复（**保留用户自己的提问记录**），进入空状态；再点「今晚可以慢一点」进入无剧情版基础片单（`雾站 → 零点急件 → 失拍一秒 → 静水索引`），不会自动恢复任何 Like。

## 4. 两组差异矩阵（`synthetic-prism-6b-v1`）

| 状态（Like/taste/tonight/evidence） | 沿用原排序（`control`） | 没有点赞也参考已确认偏好（`direct`） | `preference_mode`（`control` / `direct`） |
| --- | --- | --- | --- |
| `0111` | `b2, b3` | **`b3, b2`** | `none` / **`direct`** |
| `0101` | `b5, b2, b3, b1` | **`b3, b1, b5, b2`** | `none` / **`direct`** |
| `0011` | `b2, b3` | `b2, b3` | `none` / `none` |
| `0001` | `b5, b2, b3, b1` | `b5, b2, b3, b1` | `none` / `none` |
| `0110` | 空 | 空 | `none` / `none` |
| `0100` | `b5, b2, b3, b1` | `b5, b2, b3, b1` | `none` / `none` |
| `1111` | `b3, b2` | `b3, b2` | `reference` / `reference` |
| `1101` | `b1, b3, b2, b5` | `b1, b3, b2, b5` | `reference` / `reference` |

> 说明：全部 16 种状态 × 2 实验组 × 2 语言共 **64 组**均按完整输入键直接查表返回，前端绝不做排序或分数计算。只有 `0111` 与 `0101` 在两个实验组之间改变候选顺序。

## 5. 移动端与生产隔离说明

- 窄屏（`390×844`）采用**独立全宽底栏**（`p6c-mobile-bar`），底部预留完整安全空间（`padding-bottom: calc(92px + env(safe-area-inset-bottom))`），避免覆盖片长、查看依据或操作按钮；打开抽屉后背景设置 `inert`，支持 `Tab`/`Shift+Tab` 焦点循环与 `Escape` 关闭并归还焦点。
- **生产构建隔离**：`npm --prefix frontend run build` 与 `VITE_PRISM_API_MODE=http` 双模式构建产物仅含 4 个既有文件，关键词扫描 **`hitCount: 0`**。
- **能力边界**：本试验仅覆盖固定候选集内的合成演示，**不代表真实冷启动质量提升、候选召回改进、开放式语言理解、真实数据许可获批或上线验收通过**。
