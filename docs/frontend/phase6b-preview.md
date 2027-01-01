# Prism Phase 6B · 今晚看哪部（本地合成试用预览说明）

本预览仅用于 **Phase 6B 本地开发与集成复验**，采用原创合成数据集 `synthetic-prism-6b-v1`。通过 `main.tsx` 中 `import.meta.env.DEV` 动态导入严格隔离，**默认及 HTTP 生产构建 `frontend/dist/` 不包含任何 6B 入口、样式、分包或样例正文**。原 6A 预览（`/?preview=phase6a`）与 R5 保护均完整保留。

## 1. 启动命令与入口

```powershell
# 在仓库根目录执行（无需后端、数据库、模型或额外环境变量）
npm --prefix frontend run dev -- --host 127.0.0.1
```

- **Phase 6B 预览入口**：`http://127.0.0.1:5173/?preview=phase6b`
- **Phase 6A 预览入口（保留）**：`http://127.0.0.1:5173/?preview=phase6a`
- **正式首页（未改动）**：`http://127.0.0.1:5173/`

> 隔离保障：纯 React 内存状态，零 `/api/v2` 与外部请求、零 `localStorage` / `sessionStorage` 写入、零自由文本输入、零假海报、零假评分、零百分比、零来源未明图片。

## 2. S1 → S3 → S4 → S5 复现步骤

| 场景 | 操作 | 预期候选顺序与首选 | 页面重点 |
| --- | --- | --- | --- |
| **S0**（初始） | 打开 `/?preview=phase6b` | `b1, b2, b3, b5`（首选《静水索引》） | 两项确认均未生效；《潮汐档案》独立 Like 与手动 110 分钟独立展示；《长夜回铃》（124 分钟）不在列表。 |
| **S1** | 点击「今晚不想慢热 → 确认」 | `b2, b3`（首选《零点急件》） | 只筛选可核验快开场影片，《雾站》（节奏未知）与《静水索引》（慢开场）未入选。 |
| **S3** | 再点击「喜欢伏笔回收 → 确认」 | `b3, b2`（首选《失拍一秒》） | 顶部出现清晰过渡说明：解释为何首选从《零点急件》变为《失拍一秒》；顾问提及开场断一秒与两声杂音及 98 分钟；点「另一部呢」说明《零点急件》开场追车且无证据断定它没有伏笔；点「为什么推荐」展开「依据」（隐藏 `refs` 与数值）。 |
| **S4** | 在底部「预览模拟区」点击「模拟撤销剧情许可」 | 空（`lead: null`） | 立即卸载剧情梗概、节奏/叙事标注、旧卡与「依据」中的内容对照，依赖旧资料的历史回复替换为中性隐藏提示；显示有行动入口的空状态，绝不静默放宽。 |
| **S5** | 点击空状态「放宽今晚节奏限制」（或顾问快捷「今晚可以慢一点」） | `b1, b2, b3, b5`（首选《静水索引》） | 仅撤回今晚节奏要求；保留「喜欢伏笔回收」、独立 Like 和手动 110 分钟；仅展示基础结构排序，不讲剧情与节奏。 |

- `b4`（124 分钟）与参考片 `f2`（118 分钟）均未进入候选；`b5` 未知节奏未当作快或慢；取消 `f2` 独立 Like 后 `taste` 仍保持 `aria-pressed="true"`，仅暂停参与排序（不误报「已撤回」）。

### 2.1 R1 补充：三态分离与 16 种状态规则

页面将三种状态分开展示（`p6b-state-like` / `p6b-state-taste` / `p6b-state-taste-used`）：

1. **独立 Like**：《潮汐档案》是否处于喜欢状态（`liked.includes('f2')`）
2. **短评偏好确认**：「喜欢伏笔回收」是否保持确认（`taste` / `aria-pressed`）
3. **本轮排序是否使用**：仅当 `taste && hasLikeF2 && evidence` 同时成立时才参与排序

过渡提示（`p6b-transition-reason`）改为按真实用户操作与前后状态/首选差异生成（自带预览与 `resolveTrial` 注入模式一致）；`!tonight && !hasLikeF2` 时返回 `['b5', 'b2', 'b3', 'b1']`（首选《雾站》，不猜测剧情/节奏，明确先后不代表高下）。

另可通过界面直接测试：`S3` 下点击「撤回」任意单项（分别回到 `S1` / `S2`）、点击「撤销本次确认」回到 `S0`、点击「清除派生偏好」、取消独立 Like《潮汐档案》（`taste` 仍确认但暂停参与排序）、重新点赞（不误报重新确认偏好）、模拟迟到旧响应、模拟跨会话/到期、切换深/浅主题（电影 `#ED9874` / `#E9EEB9`）及 `简体中文` / `English`。

## 3. 接入 Claude `render_trial` 输出（供集成负责人复验）

交互层与只读展示层已完全分离：

- **只读展示组件**：`frontend/src/dev/phase6b/Phase6bDisplayView.tsx`
- **类型定义**：`frontend/src/dev/phase6b/types.ts`（`Phase6bRenderTrialOutput`）
- **可替换场景夹具**：`frontend/src/dev/phase6b/fixtures.ts`（`PHASE6B_SCENARIO_FIXTURES`）
- **交互容器**：`frontend/src/dev/phase6b/Phase6bPreview.tsx`（支持传入 `resolveTrial(state, locale)`）

```tsx
import { Phase6bDisplayView } from '../dev/phase6b/Phase6bDisplayView';

// 直接传入 Claude 的 tests/agent/phase6b_advisor.py:render_trial(state, ranked, locale) JSON 输出：
<Phase6bDisplayView
  trial={claudeRenderTrialOutput}
  locale="zh-CN" // 或 "en"
  evidenceActive={state.evidence}
  onRelaxTonight={() => { /* 仅放宽 tonight */ }}
/>
```

> 说明：组件绝不接收 V3 内部 `rows`，不在前端重做排序、推断许可或改写解释；默认折叠「依据」，展开后按「筛选 / 排序 / 内容对照」可读呈现，自动隐藏 `refs`、完整 `item_key` 与数值分数。`evidenceActive === false` 时立即从 DOM 卸载全部剧情、节奏/叙事标签与内容对照条目。

## 4. 生产构建隔离检查命令

```powershell
npm --prefix frontend run build
$env:VITE_PRISM_API_MODE='http'; npm --prefix frontend run build; Remove-Item Env:VITE_PRISM_API_MODE -ErrorAction SilentlyContinue
```

验证结果：`frontend/dist/` 仅含 4 个既有产物，关键词扫描 **`hitCount: 0`**（无 `phase6b`、`Phase6bPreview`、`synthetic-prism-6b-v1` 或任何样例正文/样式）。

> 以上全部为合成试用验证，**不代表真实推荐质量提升或 Linux 性能验收通过**。
