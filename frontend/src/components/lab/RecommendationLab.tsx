import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  Info,
  LineChart as LineChartIcon,
  ScatterChart as ScatterChartIcon,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  ErrorBar,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts';
import {
  formatLatencyValue,
  formatMetricValue,
  formatSignedMetricValue,
  getAvailableBudgets,
  getAvailableModels,
  getModelColor,
  getModelFamilyLabel,
  getModelLabel,
  getModelMetaMap,
  hasModelFamilyMetadata,
  hasPopulationFlagMetadata,
  hasRankingDiagnostics,
  hasResourceMetrics,
  hasRetrievalDiagnostics,
  LATENCY_DEFINITIONS,
  METRIC_DEFINITIONS,
  summarizeLabeledUsers,
  summarizeUnlabeledUsers,
  summarizeUserPopulation,
  type BenchmarkReport,
  type MetricKey,
  type ModelFamily,
} from '../../lab/reportSchema';
import { SYNTHETIC_DEMO_REPORT } from '../../lab/syntheticFixture';
import { ReportImporter } from './ReportImporter';
import { ResultsTable } from './ResultsTable';
import { ResourceEfficiencyCard } from './ResourceEfficiencyCard';
import { ReferenceComparisonCard } from './ReferenceComparisonCard';
import { RetrievalDiagnosticsCard } from './RetrievalDiagnosticsCard';
import { RankingDiagnosticsCard } from './RankingDiagnosticsCard';

interface RecommendationLabProps {
  onBackToDashboard: () => void;
  /** Optional initial report for tests or preloaded demos. */
  initialReport?: BenchmarkReport | null;
}

const DATA_MODE_LABELS: Record<BenchmarkReport['data_mode'], string> = {
  synthetic: 'Synthetic (Illustrative)',
  development: 'Development Subset',
  full: 'Full Dataset',
};

const EVAL_MODE_LABELS: Record<BenchmarkReport['evaluation_mode'], string> = {
  full_catalog: 'Full Catalog',
  sampled_negatives: 'Sampled Negatives',
};

const COMPARISON_METRICS: readonly MetricKey[] = [
  'ndcg_at_10',
  'recall_at_10',
  'hit_rate_at_10',
  'coverage_at_10',
  'diversity_at_10',
];

type FamilyFilter = 'all' | ModelFamily | 'unspecified';
type PopulationFilter = 'all' | 'yes' | 'no' | 'unspecified';

export function RecommendationLab({
  onBackToDashboard,
  initialReport = null,
}: RecommendationLabProps) {
  const [report, setReport] = useState<BenchmarkReport | null>(initialReport);
  const [activeMetric, setActiveMetric] = useState<MetricKey>('ndcg_at_10');
  const [showCi, setShowCi] = useState<boolean>(true);
  const [selectedBudget, setSelectedBudget] = useState<number>(5);
  const [familyFilter, setFamilyFilter] = useState<FamilyFilter>('all');
  const [populationFilter, setPopulationFilter] = useState<PopulationFilter>('all');
  const [selectedModels, setSelectedModels] = useState<Set<string>>(() =>
    initialReport ? new Set(getAvailableModels(initialReport)) : new Set(),
  );

  const models = useMemo(() => (report ? getAvailableModels(report) : []), [report]);
  const budgets = useMemo(() => (report ? getAvailableBudgets(report) : []), [report]);
  const modelMetaMap = useMemo(() => (report ? getModelMetaMap(report) : new Map()), [report]);
  const showFamilyFilter = useMemo(() => (report ? hasModelFamilyMetadata(report) : false), [report]);
  const showPopFilter = useMemo(() => (report ? hasPopulationFlagMetadata(report) : false), [report]);
  const showResources = useMemo(() => (report ? hasResourceMetrics(report) : false), [report]);
  const showRetrieval = useMemo(() => (report ? hasRetrievalDiagnostics(report) : false), [report]);
  const showRanking = useMemo(() => (report ? hasRankingDiagnostics(report) : false), [report]);

  useEffect(() => {
    if (!report) return;
    setSelectedModels(new Set(getAvailableModels(report)));
    setFamilyFilter('all');
    setPopulationFilter('all');
    const available = getAvailableBudgets(report);
    if (available.length > 0 && !available.includes(selectedBudget)) {
      setSelectedBudget(available.includes(5) ? 5 : available[available.length - 1]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [report]);

  // Effective visible models intersect manual toggles with family & population interaction filters
  const visibleModels = useMemo(() => {
    const set = new Set<string>();
    for (const modelId of models) {
      if (!selectedModels.has(modelId)) continue;
      const meta = modelMetaMap.get(modelId);
      if (familyFilter !== 'all') {
        const fam = meta?.family ?? 'unspecified';
        if (fam !== familyFilter) continue;
      }
      if (populationFilter !== 'all') {
        const pop: PopulationFilter =
          meta?.usesPopulation === true
            ? 'yes'
            : meta?.usesPopulation === false
              ? 'no'
              : 'unspecified';
        if (pop !== populationFilter) continue;
      }
      set.add(modelId);
    }
    return set;
  }, [models, selectedModels, modelMetaMap, familyFilter, populationFilter]);

  const toggleModel = (modelId: string) => {
    setSelectedModels((prev) => {
      const next = new Set(prev);
      if (next.has(modelId)) {
        next.delete(modelId);
      } else {
        next.add(modelId);
      }
      return next;
    });
  };

  const activeMetricDef =
    METRIC_DEFINITIONS.find((m) => m.key === activeMetric) ?? METRIC_DEFINITIONS[0];

  // B. Cold-Start Performance Curve data (one entry per feedback budget; missing values remain null)
  const curveData = useMemo(() => {
    if (!report) return [];
    const byBudget = new Map<number, Record<string, number | [number, number] | null>>();
    for (const budget of budgets) {
      byBudget.set(budget, { feedback_budget: budget });
    }
    for (const row of report.results) {
      const entry = byBudget.get(row.feedback_budget);
      if (!entry) continue;
      const val = row[activeMetric];
      entry[row.model] = val;
      if (
        activeMetric === 'ndcg_at_10' &&
        val !== null &&
        row.ndcg_ci_low !== null &&
        row.ndcg_ci_high !== null
      ) {
        entry[`${row.model}__err`] = [
          Math.max(0, Number((val - row.ndcg_ci_low).toFixed(4))),
          Math.max(0, Number((row.ndcg_ci_high - val).toFixed(4))),
        ];
      } else {
        entry[`${row.model}__err`] = null;
      }
    }
    return budgets.map((budget) => byBudget.get(budget)!);
  }, [report, budgets, activeMetric]);

  const hasAnyCi = useMemo(() => {
    if (!report || activeMetric !== 'ndcg_at_10') return false;
    return report.results.some(
      (r) =>
        visibleModels.has(r.model) &&
        r.ndcg_at_10 !== null &&
        r.ndcg_ci_low !== null &&
        r.ndcg_ci_high !== null,
    );
  }, [report, visibleModels, activeMetric]);

  // C. Model Comparison data at selected feedback budget
  const comparisonData = useMemo(() => {
    if (!report) return { rows: [], missingModels: [] as string[] };
    const rowsAtBudget = report.results.filter(
      (r) => r.feedback_budget === selectedBudget && visibleModels.has(r.model),
    );
    const missingModels: string[] = [];
    const rows = rowsAtBudget.map((r) => {
      if (r.ndcg_at_10 === null && r.recall_at_10 === null && r.hit_rate_at_10 === null) {
        missingModels.push(getModelLabel(r.model));
      }
      return {
        model: r.model,
        label: getModelLabel(r.model),
        ndcg_at_10: r.ndcg_at_10,
        recall_at_10: r.recall_at_10,
        hit_rate_at_10: r.hit_rate_at_10,
        coverage_at_10: r.coverage_at_10,
        diversity_at_10: r.diversity_at_10,
      };
    });
    return { rows, missingModels };
  }, [report, selectedBudget, visibleModels]);

  // D. Quality vs Latency scatter points at selected feedback budget
  const scatterGroups = useMemo(() => {
    if (!report) return { groups: [], excludedModels: [] as string[] };
    const rowsAtBudget = report.results.filter(
      (r) => r.feedback_budget === selectedBudget && visibleModels.has(r.model),
    );
    const excludedModels: string[] = [];
    const groups: Array<{
      model: string;
      label: string;
      color: string;
      data: Array<{ model: string; x: number; y: number; n_users: number; p50: number | null }>;
    }> = [];

    for (const row of rowsAtBudget) {
      if (row.latency_p95_ms === null || row.ndcg_at_10 === null) {
        excludedModels.push(getModelLabel(row.model));
        continue;
      }
      groups.push({
        model: row.model,
        label: getModelLabel(row.model),
        color: getModelColor(row.model),
        data: [
          {
            model: row.model,
            x: row.latency_p95_ms,
            y: row.ndcg_at_10,
            n_users: row.n_users,
            p50: row.latency_p50_ms,
          },
        ],
      });
    }
    return { groups, excludedModels };
  }, [report, selectedBudget, visibleModels]);

  // Paired ΔNDCG@10 vs ALS at selected feedback budget (shown only when available)
  const deltaData = useMemo(() => {
    if (!report) return { rows: [], hasAnyDelta: false };
    const rowsAtBudget = report.results.filter(
      (r) =>
        r.feedback_budget === selectedBudget &&
        visibleModels.has(r.model) &&
        r.ndcg_delta_vs_als !== null,
    );
    const rows = rowsAtBudget.map((r) => {
      const delta = r.ndcg_delta_vs_als as number;
      const err: [number, number] | null =
        r.delta_ci_low !== null && r.delta_ci_high !== null
          ? [
              Math.max(0, Number((delta - r.delta_ci_low).toFixed(4))),
              Math.max(0, Number((r.delta_ci_high - delta).toFixed(4))),
            ]
          : null;
      return {
        model: r.model,
        label: getModelLabel(r.model),
        color: getModelColor(r.model),
        delta,
        ciLow: r.delta_ci_low,
        ciHigh: r.delta_ci_high,
        err,
      };
    });
    return { rows, hasAnyDelta: rows.length > 0 };
  }, [report, selectedBudget, visibleModels]);

  const labeledSummary = report ? summarizeLabeledUsers(report) : null;
  const unlabeledSummary = report ? summarizeUnlabeledUsers(report) : null;

  return (
    <div className="lab-page" data-testid="recommendation-lab">
      <div className="lab-top-row">
        <div>
          <div className="lab-eyebrow">PRISM · DEVELOPER EVALUATION WORKBENCH</div>
          <h1 className="lab-title">Recommendation Lab</h1>
          <p className="lab-subtitle">
            本地离线实验可视化面板：冷启动曲线、模型对比、质量-延迟权衡与可复现结果导出。
          </p>
        </div>

        <button
          type="button"
          className="icon-btn"
          data-testid="lab-back-btn"
          onClick={onBackToDashboard}
        >
          <ArrowLeft size={14} />
          <span>返回推荐空间</span>
        </button>
      </div>

      {/* Empty state / importer */}
      {!report ? (
        <section className="lab-empty-wrap" data-testid="lab-empty-state">
          <ReportImporter
            activeReport={null}
            onImportReport={(next) => setReport(next)}
            onLoadSynthetic={() => setReport(SYNTHETIC_DEMO_REPORT)}
          />
          <div className="lab-empty-notes">
            <h2 className="lab-card-title" style={{ marginBottom: 6 }}>
              支持的实验报告协议
            </h2>
            <p className="lab-card-sub">
              接收 <code>schema_version: &quot;1.0&quot;</code> 的本地 <code>benchmark_report.json</code>。
              系统会严格校验字段类型与数值边界，不会将 <code>null</code> 转换为 <code>0</code>，也不会混排{' '}
              <code>full_catalog</code> 与 <code>sampled_negatives</code> 评估协议。
            </p>
          </div>
        </section>
      ) : (
        <div className="lab-content">
          {/* Persistent Scientific Integrity Banners */}
          {report.data_mode === 'synthetic' && (
            <div
              className="lab-banner lab-banner--synthetic"
              role="status"
              data-testid="lab-synthetic-banner"
            >
              <AlertTriangle size={18} style={{ flexShrink: 0 }} />
              <div>
                <strong>Illustrative synthetic data — not measured recommendation performance.</strong>
                <div className="lab-banner-sub">
                  以下曲线与表格仅用于界面开发与交互演示，不代表真实数据集效果或统计结论。
                </div>
              </div>
            </div>
          )}

          {report.data_mode === 'development' && (
            <div
              className="lab-banner lab-banner--dev"
              role="status"
              data-testid="lab-dev-banner"
            >
              <Info size={16} style={{ flexShrink: 0 }} />
              <span>
                当前为 <strong>development 子集</strong>结果，不等同于全量数据集评估（full），请勿直接作为最终结论。
              </span>
            </div>
          )}

          {report.evaluation_split === 'validation' && (
            <div
              className="lab-banner lab-banner--dev"
              role="status"
              data-testid="lab-validation-banner"
            >
              <Info size={16} style={{ flexShrink: 0 }} />
              <span>
                <strong>Validation split — not final test results.</strong>{' '}
                当前为验证集结果，仅用于配置对比与诊断，不代表最终测试集结论。
              </span>
            </div>
          )}

          {report.evaluation_mode === 'sampled_negatives' && (
            <div
              className="lab-banner lab-banner--protocol"
              role="status"
              data-testid="lab-sampled-banner"
            >
              <Info size={16} style={{ flexShrink: 0 }} />
              <span>
                评估协议为 <strong>sampled_negatives</strong>（负采样评估），其绝对值不可与{' '}
                <strong>full_catalog</strong>（全量目录排序）直接比较。
              </span>
            </div>
          )}

          {/* Compact Report Switcher / Importer */}
          <ReportImporter
            compact
            activeReport={report}
            onImportReport={(next) => setReport(next)}
            onLoadSynthetic={() => setReport(SYNTHETIC_DEMO_REPORT)}
          />

          {/* A. Experiment Overview */}
          <section className="lab-card" aria-label="实验概览" data-testid="lab-overview">
            <div className="lab-card-head">
              <div>
                <h2 className="lab-card-title">A. 实验概览</h2>
                <p className="lab-card-sub">
                  用户数取自同一评估人群的样本分布，不跨模型行求和。
                </p>
              </div>
            </div>
            <div className="lab-overview-grid">
              <div className="lab-stat">
                <span className="lab-stat-label">数据集</span>
                <span className="lab-stat-value">{report.dataset}</span>
              </div>
              <div className="lab-stat">
                <span className="lab-stat-label">运行 ID (run_id)</span>
                <span className="lab-stat-value mono-num">{report.run_id}</span>
              </div>
              <div className="lab-stat">
                <span className="lab-stat-label">评估协议</span>
                <span className="lab-stat-value">{EVAL_MODE_LABELS[report.evaluation_mode]}</span>
              </div>
              {report.protocol_id && (
                <div className="lab-stat">
                  <span className="lab-stat-label">协议 ID</span>
                  <span className="lab-stat-value mono-num">{report.protocol_id}</span>
                </div>
              )}
              {report.evaluation_split && (
                <div className="lab-stat">
                  <span className="lab-stat-label">评估划分</span>
                  <span className="lab-stat-value" data-testid="lab-eval-split">
                    {report.evaluation_split === 'validation'
                      ? 'Validation (验证集)'
                      : report.evaluation_split === 'test'
                        ? 'Test (测试集)'
                        : report.evaluation_split}
                  </span>
                </div>
              )}
              {report.reference_model && (
                <div className="lab-stat">
                  <span className="lab-stat-label">参考模型</span>
                  <span className="lab-stat-value" data-testid="lab-reference-model">
                    {getModelLabel(report.reference_model)}
                  </span>
                </div>
              )}
              <div className="lab-stat">
                <span className="lab-stat-label">数据模式</span>
                <span className="lab-stat-value">{DATA_MODE_LABELS[report.data_mode]}</span>
              </div>
              <div className="lab-stat">
                <span className="lab-stat-label">评估用户数 (n_users)</span>
                <span className="lab-stat-value mono-num" data-testid="lab-user-count">
                  {summarizeUserPopulation(report)}
                </span>
              </div>
              {labeledSummary !== null && (
                <div className="lab-stat">
                  <span className="lab-stat-label">有标签用户 (n_labeled)</span>
                  <span className="lab-stat-value mono-num" data-testid="lab-labeled-count">
                    {labeledSummary}
                  </span>
                </div>
              )}
              {unlabeledSummary !== null && (
                <div className="lab-stat">
                  <span className="lab-stat-label">无标签用户 (without_labels)</span>
                  <span className="lab-stat-value mono-num" data-testid="lab-unlabeled-count">
                    {unlabeledSummary}
                  </span>
                </div>
              )}
              <div className="lab-stat">
                <span className="lab-stat-label">可用模型</span>
                <span className="lab-stat-value mono-num">{models.length}</span>
              </div>
              <div className="lab-stat">
                <span className="lab-stat-label">反馈预算档位</span>
                <span className="lab-stat-value mono-num">{budgets.join(', ')}</span>
              </div>
            </div>
          </section>

          {/* Shared Controls: Family, Population, Model Toggles & Feedback Budget Selector */}
          <section className="lab-controls-bar" aria-label="模型与预算筛选">
            {showFamilyFilter && (
              <div className="lab-control-group">
                <span className="lab-control-label">模型家族分组</span>
                <div className="lab-chip-row" role="group" aria-label="按模型家族筛选">
                  {(['all', 'collaborative', 'content', 'popularity', 'hybrid', 'unspecified'] as const).map(
                    (fam) => (
                      <button
                        key={fam}
                        type="button"
                        className={`filter-chip ${familyFilter === fam ? 'is-selected' : ''}`}
                        aria-pressed={familyFilter === fam}
                        data-testid={`lab-family-${fam}`}
                        onClick={() => setFamilyFilter(fam)}
                      >
                        {fam === 'all'
                          ? '全部'
                          : fam === 'unspecified'
                            ? 'Unknown'
                            : getModelFamilyLabel(fam)}
                      </button>
                    ),
                  )}
                </div>
              </div>
            )}

            {showPopFilter && (
              <div className="lab-control-group">
                <span className="lab-control-label">群体交互依赖</span>
                <div className="lab-chip-row" role="group" aria-label="按是否使用群体交互筛选">
                  {(
                    [
                      { key: 'all', label: '全部' },
                      { key: 'yes', label: 'Uses population interactions' },
                      { key: 'no', label: 'No population interactions' },
                      { key: 'unspecified', label: 'Unknown' },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.key}
                      type="button"
                      className={`filter-chip ${populationFilter === opt.key ? 'is-selected' : ''}`}
                      aria-pressed={populationFilter === opt.key}
                      data-testid={`lab-pop-${opt.key}`}
                      onClick={() => setPopulationFilter(opt.key)}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="lab-control-group">
              <span className="lab-control-label">模型可见性</span>
              <div className="lab-chip-row">
                {models.map((modelId) => {
                  const active = selectedModels.has(modelId);
                  return (
                    <button
                      key={modelId}
                      type="button"
                      className={`lab-model-chip ${active ? 'is-active' : ''}`}
                      aria-pressed={active}
                      data-testid={`lab-toggle-${modelId}`}
                      onClick={() => toggleModel(modelId)}
                    >
                      <span
                        className="lab-model-dot"
                        style={{ backgroundColor: getModelColor(modelId) }}
                        aria-hidden="true"
                      />
                      <span>{getModelLabel(modelId)}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="lab-control-group">
              <span className="lab-control-label">对比反馈预算</span>
              <div className="lab-chip-row" role="group" aria-label="选择反馈预算">
                {budgets.map((budget) => {
                  const selected = budget === selectedBudget;
                  return (
                    <button
                      key={budget}
                      type="button"
                      className={`filter-chip mono-num ${selected ? 'is-selected' : ''}`}
                      aria-pressed={selected}
                      data-testid={`lab-budget-${budget}`}
                      onClick={() => setSelectedBudget(budget)}
                    >
                      {budget}
                    </button>
                  );
                })}
              </div>
            </div>
          </section>

          {/* B. Cold-Start Performance Curve */}
          <section className="lab-card" aria-label="冷启动性能曲线" data-testid="lab-curve-card">
            <div className="lab-card-head">
              <div>
                <h2 className="lab-card-title">
                  <LineChartIcon size={16} />
                  <span>B. 冷启动性能曲线</span>
                </h2>
                <p className="lab-card-sub">
                  {activeMetricDef.description}（<strong>{activeMetricDef.directionLabel}</strong>）
                  · 缺失点留空不插值 · 仅展示点估计与已提供置信区间，不据此断言统计显著性。
                </p>
              </div>

              <div className="lab-metric-controls">
                <div className="lab-chip-row" role="group" aria-label="选择 Y 轴指标">
                  {METRIC_DEFINITIONS.map((def) => (
                    <button
                      key={def.key}
                      type="button"
                      className={`filter-chip ${activeMetric === def.key ? 'is-selected' : ''}`}
                      aria-pressed={activeMetric === def.key}
                      onClick={() => setActiveMetric(def.key)}
                    >
                      {def.label}
                    </button>
                  ))}
                </div>
                {activeMetric === 'ndcg_at_10' && hasAnyCi && (
                  <button
                    type="button"
                    className={`icon-btn ${showCi ? 'is-active' : ''}`}
                    aria-pressed={showCi}
                    onClick={() => setShowCi((prev) => !prev)}
                  >
                    显示 95% CI
                  </button>
                )}
              </div>
            </div>

            <div className="lab-chart-box">
              <ResponsiveContainer width="100%" height={340}>
                <LineChart data={curveData} margin={{ top: 14, right: 20, left: 4, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                  <XAxis
                    dataKey="feedback_budget"
                    stroke="#8490a8"
                    tick={{ fill: '#b4bdd1', fontSize: 12 }}
                    label={{ value: '可见反馈交互次数', position: 'insideBottom', offset: -4, fill: '#8490a8', fontSize: 11 }}
                  />
                  <YAxis
                    stroke="#8490a8"
                    tick={{ fill: '#b4bdd1', fontSize: 12 }}
                    domain={[0, 'auto']}
                  />
                  <Tooltip
                    contentStyle={{
                      background: 'rgba(11, 15, 26, 0.96)',
                      border: '1px solid rgba(255,255,255,0.16)',
                      borderRadius: 12,
                      fontSize: 12,
                      color: '#f4f6fc',
                    }}
                    formatter={(value, name) => {
                      const num = typeof value === 'number' ? value : null;
                      return [formatMetricValue(num), getModelLabel(String(name ?? ''))];
                    }}
                    labelFormatter={(label) => `反馈预算：${label} 条`}
                  />
                  {models
                    .filter((m) => visibleModels.has(m))
                    .map((modelId) => (
                      <Line
                        key={modelId}
                        type="monotone"
                        dataKey={modelId}
                        name={modelId}
                        stroke={getModelColor(modelId)}
                        strokeWidth={2.2}
                        dot={{ r: 4 }}
                        activeDot={{ r: 6 }}
                        connectNulls={false}
                        isAnimationActive={false}
                      >
                        {activeMetric === 'ndcg_at_10' && showCi && (
                          <ErrorBar
                            dataKey={`${modelId}__err`}
                            width={5}
                            strokeWidth={1.3}
                            stroke={getModelColor(modelId)}
                            direction="y"
                          />
                        )}
                      </Line>
                    ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>

          {/* C & D side-by-side on wide screens */}
          <div className="lab-two-col">
            {/* C. Model Comparison */}
            <section className="lab-card" aria-label="模型横向对比" data-testid="lab-bar-card">
              <div className="lab-card-head">
                <div>
                  <h2 className="lab-card-title">
                    <BarChart3 size={16} />
                    <span>C. 模型对比（预算 {selectedBudget}）</span>
                  </h2>
                  <p className="lab-card-sub">
                    在选定反馈预算下横向对比各项指标（越高越好）。
                  </p>
                </div>
              </div>

              <div className="lab-chart-box">
                <ResponsiveContainer width="100%" height={330}>
                  <BarChart
                    data={comparisonData.rows}
                    margin={{ top: 12, right: 12, left: 0, bottom: 26 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis
                      dataKey="label"
                      stroke="#8490a8"
                      tick={{ fill: '#b4bdd1', fontSize: 10.5 }}
                      interval={0}
                      angle={-18}
                      textAnchor="end"
                    />
                    <YAxis stroke="#8490a8" tick={{ fill: '#b4bdd1', fontSize: 12 }} domain={[0, 1]} />
                    <Tooltip
                      cursor={{ fill: 'rgba(255, 255, 255, 0.055)' }}
                      contentStyle={{
                        background: 'rgba(11, 15, 26, 0.96)',
                        border: '1px solid rgba(255,255,255,0.16)',
                        borderRadius: 12,
                        fontSize: 12,
                        color: '#f4f6fc',
                      }}
                      formatter={(value, name) => {
                        const key = String(name ?? '');
                        const def = METRIC_DEFINITIONS.find((m) => m.key === key);
                        const num = typeof value === 'number' ? value : null;
                        return [formatMetricValue(num), def?.label ?? key];
                      }}
                    />
                    <Legend
                      verticalAlign="top"
                      height={32}
                      iconType="circle"
                      iconSize={8}
                      wrapperStyle={{ fontSize: 11, color: '#b4bdd1' }}
                      formatter={(value) => {
                        const def = METRIC_DEFINITIONS.find((m) => m.key === value);
                        return def?.label ?? value;
                      }}
                    />
                    {COMPARISON_METRICS.map((key, idx) => {
                      const colors = ['#38bdf8', '#a78bfa', '#f472b6', '#2dd4bf', '#f59e0b'];
                      return (
                        <Bar
                          key={key}
                          dataKey={key}
                          fill={colors[idx]}
                          radius={[4, 4, 0, 0]}
                          isAnimationActive={false}
                        />
                      );
                    })}
                  </BarChart>
                </ResponsiveContainer>
              </div>
              {comparisonData.missingModels.length > 0 && (
                <p className="lab-chart-note">
                  预算 {selectedBudget} 下缺少准确性指标的模型：{comparisonData.missingModels.join('、')}（未补零）。
                </p>
              )}
            </section>

            {/* D. Quality vs Latency */}
            <section className="lab-card" aria-label="质量与延迟散点图" data-testid="lab-scatter-card">
              <div className="lab-card-head">
                <div>
                  <h2 className="lab-card-title">
                    <ScatterChartIcon size={16} />
                    <span>D. 质量 vs 延迟（预算 {selectedBudget}）</span>
                  </h2>
                  <p className="lab-card-sub">
                    横轴为 P95 推理延迟（<strong>越低越好</strong>），纵轴为 NDCG@10（<strong>越高越好</strong>），左上角更均衡。
                  </p>
                </div>
              </div>

              <div className="lab-chart-box">
                <ResponsiveContainer width="100%" height={300}>
                  <ScatterChart margin={{ top: 12, right: 20, left: 0, bottom: 16 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis
                      type="number"
                      dataKey="x"
                      name="P95 延迟"
                      unit=" ms"
                      stroke="#8490a8"
                      tick={{ fill: '#b4bdd1', fontSize: 12 }}
                    />
                    <YAxis
                      type="number"
                      dataKey="y"
                      name="NDCG@10"
                      stroke="#8490a8"
                      tick={{ fill: '#b4bdd1', fontSize: 12 }}
                      domain={[0, 'auto']}
                    />
                    <ZAxis range={[90, 90]} />
                    <Tooltip
                      cursor={{ strokeDasharray: '3 3', stroke: 'rgba(255,255,255,0.2)' }}
                      contentStyle={{
                        background: 'rgba(11, 15, 26, 0.96)',
                        border: '1px solid rgba(255,255,255,0.16)',
                        borderRadius: 12,
                        fontSize: 12,
                        color: '#f4f6fc',
                      }}
                      content={({ payload }) => {
                        const pt = payload?.[0]?.payload as
                          | { model: string; x: number; y: number; n_users: number; p50: number | null }
                          | undefined;
                        if (!pt) return null;
                        return (
                          <div className="lab-tooltip">
                            <div className="lab-tooltip-title">{getModelLabel(pt.model)}</div>
                            <div>反馈预算：{selectedBudget} 条</div>
                            <div>NDCG@10：{formatMetricValue(pt.y)}</div>
                            <div>P95 延迟：{formatLatencyValue(pt.x)}</div>
                            <div>P50 延迟：{formatLatencyValue(pt.p50)}</div>
                            <div>用户数：{pt.n_users.toLocaleString()}</div>
                          </div>
                        );
                      }}
                    />
                    {scatterGroups.groups.map((grp) => (
                      <Scatter
                        key={grp.model}
                        name={grp.label}
                        data={grp.data}
                        fill={grp.color}
                        isAnimationActive={false}
                      />
                    ))}
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
              {scatterGroups.excludedModels.length > 0 && (
                <p className="lab-chart-note">
                  缺少延迟或 NDCG@10 而未绘制的模型：{scatterGroups.excludedModels.join('、')}。
                </p>
              )}
            </section>
          </div>

          {/* Phase 2.3B: Retrieval & Ranking Diagnostics (shown only when metrics exist) */}
          {showRetrieval && (
            <RetrievalDiagnosticsCard
              report={report}
              visibleModels={visibleModels}
              budgets={budgets}
              selectedBudget={selectedBudget}
              onSelectBudget={setSelectedBudget}
            />
          )}

          {showRanking && (
            <RankingDiagnosticsCard
              report={report}
              visibleModels={visibleModels}
              selectedBudget={selectedBudget}
            />
          )}

          {/* Resource Efficiency (deduplicated per model, never summed across budgets) */}
          {showResources && (
            <ResourceEfficiencyCard report={report} visibleModels={visibleModels} />
          )}

          {/* Reference Model Comparison (ratio + paired delta vs reference_model) */}
          <ReferenceComparisonCard
            report={report}
            visibleModels={visibleModels}
            selectedBudget={selectedBudget}
          />

          {/* Paired NDCG@10 difference vs ALS (shown only when provided) */}
          {deltaData.hasAnyDelta && (
            <section
              className="lab-card"
              aria-label="相对 ALS 的配对 NDCG 差值"
              data-testid="lab-delta-card"
            >
              <div className="lab-card-head">
                <div>
                  <h2 className="lab-card-title">
                    <span>ΔNDCG@10 vs ALS（配对差值 · 预算 {selectedBudget}）</span>
                  </h2>
                  <p className="lab-card-sub">
                    差值 = 模型 NDCG@10 − ALS NDCG@10（负值表示低于 ALS）。误差棒表示已提供的 95% 配对置信区间；区间跨 0 时不宣称统计学显著差异。
                  </p>
                </div>
              </div>

              <div className="lab-chart-box">
                <ResponsiveContainer width="100%" height={280}>
                  <ComposedChart
                    data={deltaData.rows}
                    margin={{ top: 16, right: 20, left: 4, bottom: 24 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis
                      dataKey="label"
                      stroke="#8490a8"
                      tick={{ fill: '#b4bdd1', fontSize: 11 }}
                      interval={0}
                      angle={-14}
                      textAnchor="end"
                    />
                    <YAxis
                      stroke="#8490a8"
                      tick={{ fill: '#b4bdd1', fontSize: 12 }}
                      tickFormatter={(v) => formatSignedMetricValue(Number(v), 2)}
                    />
                    <ReferenceLine y={0} stroke="rgba(255,255,255,0.45)" strokeDasharray="4 4" />
                    <Tooltip
                      cursor={{ strokeDasharray: '3 3', stroke: 'rgba(255,255,255,0.2)' }}
                      content={({ payload }) => {
                        const pt = payload?.[0]?.payload as
                          | {
                              model: string;
                              delta: number;
                              ciLow: number | null;
                              ciHigh: number | null;
                            }
                          | undefined;
                        if (!pt) return null;
                        return (
                          <div className="lab-tooltip">
                            <div className="lab-tooltip-title">{getModelLabel(pt.model)}</div>
                            <div>ΔNDCG vs ALS：{formatSignedMetricValue(pt.delta)}</div>
                            <div>
                              95% CI：
                              {pt.ciLow !== null && pt.ciHigh !== null
                                ? `[${formatSignedMetricValue(pt.ciLow)}, ${formatSignedMetricValue(pt.ciHigh)}]`
                                : '—'}
                            </div>
                          </div>
                        );
                      }}
                    />
                    <Scatter dataKey="delta" name="ΔNDCG vs ALS" isAnimationActive={false}>
                      {deltaData.rows.map((entry) => (
                        <Cell key={entry.model} fill={entry.color} />
                      ))}
                      <ErrorBar
                        dataKey="err"
                        width={6}
                        strokeWidth={1.4}
                        stroke="#e2e8f0"
                        direction="y"
                      />
                    </Scatter>
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </section>
          )}

          {/* E. Detailed Results Table + CSV Export */}
          <ResultsTable report={report} visibleModels={visibleModels} />

          {/* Metric Definitions Reference */}
          <section className="lab-card" aria-label="指标说明">
            <h2 className="lab-card-title">指标定义与方向说明</h2>
            <div className="lab-defs-grid">
              {METRIC_DEFINITIONS.map((def) => (
                <div key={def.key} className="lab-def-item">
                  <div className="lab-def-head">
                    <strong>{def.label}</strong>
                    <span className="lab-dir-badge lab-dir-badge--high">↑ {def.directionLabel}</span>
                  </div>
                  <p>{def.description}</p>
                </div>
              ))}
              {LATENCY_DEFINITIONS.map((def) => (
                <div key={def.key} className="lab-def-item">
                  <div className="lab-def-head">
                    <strong>{def.label}</strong>
                    <span className="lab-dir-badge lab-dir-badge--low">↓ {def.directionLabel}</span>
                  </div>
                  <p>{def.description}</p>
                </div>
              ))}
              <div className="lab-def-item">
                <div className="lab-def-head">
                  <strong>ΔNDCG vs ALS</strong>
                  <span className="lab-dir-badge lab-dir-badge--high">↑ 越接近/高于 0 越好</span>
                </div>
                <p>相对 ALS 基线的配对 NDCG@10 差值，负值表示低于 ALS；区间跨 0 时不构成显著差异证据。</p>
              </div>
              <div className="lab-def-item">
                <div className="lab-def-head">
                  <strong>n_labeled / without_labels</strong>
                  <span className="lab-dir-badge lab-dir-badge--low">样本口径</span>
                </div>
                <p>区分参与评估的总用户数（n_users）、有留出正标签的用户数与无标签用户数；相关性均值仅在有标签样本上计算。</p>
              </div>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
