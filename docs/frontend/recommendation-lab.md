# Recommendation Lab 使用与报告协议说明

**Recommendation Lab** 是 Prism 面向开发者与技术评审者的离线推荐实验可视化面板（Phase 2.2）。所有数据解析、校验与图表渲染均在浏览器本地完成，**不依赖后端 API，也不会上传报告至任何外部服务**。

## 启用方式

Recommendation Lab 默认对普通用户**关闭**，仅在开发/评审时通过环境变量启用：

```powershell
# frontend/.env.local 或命令行临时环境变量
$env:VITE_ENABLE_RECOMMENDATION_LAB = 'true'
npm --prefix frontend run dev
```

启用后顶栏会出现 **Lab** 入口按钮；进入或退出 Lab 时不会卸载常驻的 `Prism 助手`，也不会中断当前推荐会话与频道状态。组件通过 `React.lazy` 按需分包加载，关闭开关时主界面零额外开销。

## 支持的报告格式（`benchmark_report.json`）

当前支持 `schema_version: "1.0"`：

```json
{
  "schema_version": "1.0",
  "dataset": "MovieLens 32M",
  "data_mode": "synthetic",
  "run_id": "example",
  "evaluation_mode": "full_catalog",
  "results": [
    {
      "model": "als",
      "feedback_budget": 5,
      "n_users": 0,
      "ndcg_at_10": null,
      "recall_at_10": null,
      "hit_rate_at_10": null,
      "coverage_at_10": null,
      "diversity_at_10": null,
      "latency_p50_ms": null,
      "latency_p95_ms": null,
      "ndcg_ci_low": null,
      "ndcg_ci_high": null
    }
  ]
}
```

### 字段校验规则
- `schema_version`：必须为 `"1.0"`（其余版本一律拒绝）。
- `dataset`、`run_id`：非空字符串。
- `data_mode`：仅允许 `synthetic`、`development`、`full`。
- `evaluation_mode`：仅允许 `full_catalog`、`sampled_negatives`。
- `results`：非空数组；每条 `(model, feedback_budget)` 组合必须唯一。
- `model`：内置颜色与名称支持 `random`、`popularity`、`jaccard`、`tfidf_genres`、`tfidf_title_genres`、`als`；其余未知模型 ID 会优雅保留并分配稳定的可访问配色。
- 可选用户口径字段（向后兼容，缺省按 `null` 处理）：
  - `n_labeled`、`without_labels`：`null` 或非负整数，且各自 `<= n_users`、`n_labeled + without_labels <= n_users`。
- 可选配对差异字段（向后兼容，缺省按 `null` 处理，支持负值）：
  - `ndcg_delta_vs_als`、`delta_ci_low`、`delta_ci_high`：`null` 或 `[-1, 1]` 内有限数值，且 `delta_ci_low <= delta_ci_high`。
- 比率类指标（`ndcg_at_10`、`recall_at_10`、`hit_rate_at_10`、`coverage_at_10`、`diversity_at_10`、`ndcg_ci_low`、`ndcg_ci_high`）：`null` 或 `[0, 1]` 内有限数值，且 `ndcg_ci_low <= ndcg_ci_high`。
- 延迟指标（`latency_p50_ms`、`latency_p95_ms`）：`null` 或非负有限数值，且 `latency_p50_ms <= latency_p95_ms`。

## 视图与可视化设计（Recharts）

选用 **Recharts** 作为 React 声明式图表库，保持与 Prism 深色光学玻璃设计系统一致，并为每个模型固定跨图表一致的可访问色板：

1. **A. 实验概览**：展示数据集、运行 ID、评估协议、数据模式、评估用户数（取同一评估人群分布，**绝不跨模型求和**）、可用模型数与反馈预算档位。
2. **B. 冷启动性能曲线（LineChart）**：X 轴为可见反馈交互次数（如 `0, 1, 3, 5, 10`），Y 轴可切换 `NDCG@10`、`Recall@10`、`HitRate@10`、`Coverage@10`、`Diversity@10`，支持模型显隐切换与 `NDCG@10` 95% 置信区间误差棒。`connectNulls={false}` 保证缺失点留空不插值。
3. **C. 模型对比（Grouped BarChart）**：在选定反馈预算下横向对比可见模型的各项质量指标，内置顶部图例与深色友好悬停游标，并对缺失准确性指标的模型给出文字说明。
4. **D. 质量 vs 延迟（ScatterChart）**：X 轴为 P95 推理延迟（越低越好），Y 轴为 NDCG@10（越高越好），直观展示质量-延迟权衡；缺少任意一轴数据的模型不绘制并在图注说明。
5. **E. 详细结果表与 CSV 导出**：支持点击/键盘排序（`aria-sort`），缺失值显示为 `—` 并固定排在末尾；CSV 导出遵循 RFC-4180 并将 `null` 保留为空字符串（不转为 `0`），同时防护电子表格公式注入。

## 科学诚信保障
- `data_mode: "synthetic"` 报告持续展示显眼横幅：**`"Illustrative synthetic data — not measured recommendation performance."`**。
- 明确区分 `development` 子集与 `full` 全量评估。
- 阻止将 `full_catalog` 与 `sampled_negatives` 混排比较（导入异协议报告时会提示并要求显式替换）。
- 永不将 `null` 转换为 `0`，永不静默插值，永不跨模型求和 `n_users`，不凭点估计宣称模型统计学显著更优。

## Recommendation Lab 2.0（Phase 2.3A）扩展字段
- **可选报告级字段**：`protocol_id`、`evaluation_split`（如 `validation` / `test`）、`reference_model`。
- **可选行级字段**：`model_family`（`collaborative | content | popularity | hybrid`）、`uses_population_interactions`（boolean）、`training_seconds`、`model_size_mb`、`peak_memory_mb`、`ndcg_delta_vs_reference`、`delta_vs_reference_ci_low`、`delta_vs_reference_ci_high`。
- **新增内置模型**：`als_tuned`、`recvae`、`semantic_embedding`（保持与 `als`、`tfidf_title_genres`、`popularity` 等兼容及稳定色板）。
- **科学口径**：
  - `ndcg_delta_vs_als` 严格保留为相对基础 `als` 的比较，永不重解释为 `als_tuned`。
  - 参考比值 `model NDCG@10 / reference NDCG@10` 仅在同一报告、同一预算、人数一致且参考分 `> 0` 时计算。
  - 训练耗时等资源指标按模型去重展示，绝不跨反馈预算求和。
  - 验证集（`validation`）持续提示 `Validation split — not final test results.`。

## Recommendation Lab 3.0（Phase 2.3B）召回与排序诊断扩展

继续保持 `schema_version: "1.0"` 向后兼容，新增支持 `protocol_id: "phase_2_3b_v1"`、`evaluation_split: "validation"`、`reference_model: "als_tuned"` 及以下 **9 个可选可空比率字段**（校验范围为 `null` 或 `[0, 1]` 内有限数值，缺省一律归一化为 `null`）：

- **候选召回指标**：
  - `recall_at_50`、`recall_at_100`、`recall_at_200`
  - `hit_rate_at_50`、`hit_rate_at_100`、`hit_rate_at_200`
- **假设性排序上限指标**：
  - `oracle_ndcg_at_10_from_50`、`oracle_ndcg_at_10_from_100`、`oracle_ndcg_at_10_from_200`

### 新增诊断面板与科学约束
1. **Retrieval Diagnostics（`RetrievalDiagnosticsCard.tsx`）**：
   - 支持切换 `Recall@K` / `HitRate@K`、同步反馈预算与候选池截断（`all | 10 | 50 | 100 | 200`）。
   - 提供响应式柱状图与无障碍数值表（`data-testid="lab-retrieval-table"`）。
   - 显式区分**推荐候选召回（Candidate Recall@K，相对留出相关标签）**与 **ANN 索引召回（相对精确向量检索）**，避免概念混淆。
2. **Ranking Diagnostics（`RankingDiagnosticsCard.tsx`）**：
   - 分组柱状图对比实际 `NDCG@10` 与 `Oracle NDCG@10`（候选池 `50 / 100 / 200`），仅当参考模型存在、有值且评估人群完全一致时绘制参考线。
   - 支持切换差距计算候选池（`50 / 100 / 200`），在数值表中展示 `Oracle − Actual` 差距。
   - 持续提示 `Oracle NDCG@10` 是**已有候选池的假设性重排上限**，绝不作为模型已达成性能展示，也不自动断言单一算法能够消除差距。
3. **模型能力分类（`ResultsTable.tsx` & 筛选栏）**：
   - 严格依据报告元数据 `model_family`（`Collaborative filtering` / `Content-based` / `Popularity` / `Hybrid` / `Unknown`）与 `uses_population_interactions`（`Uses population interactions` / `No population interactions` / `Unknown`）展示徽章与筛选，绝不从未知模型 ID 名称猜测能力。
4. **实验对比保护与 CSV 导出**：
   - `canCompareProtocols` 在原有 `evaluation_mode`、`evaluation_split`、`protocol_id` 基础上新增拦截 `data_mode` 不一致（`synthetic` / `development` / `full`）。
   - `buildResultsCsv` 同步导出全部 9 个新可选字段，`null` 保持为空字符串，绝不转成 `0`。
   - 内置合成样例升级为 `run_id: "synthetic-ui-demo-v3"`（`protocol_id: "phase_2_3b_v1"`, `data_mode: "synthetic"`, `evaluation_split: "validation"`），仅用于 UI 开发演示。
