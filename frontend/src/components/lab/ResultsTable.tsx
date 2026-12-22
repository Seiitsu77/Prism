import { useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, Download } from 'lucide-react';
import {
  formatCountValue,
  formatLatencyValue,
  formatMetricValue,
  formatResourceValue,
  formatSignedMetricValue,
  getModelColor,
  getModelFamilyLabel,
  getModelLabel,
  getPopulationInteractionLabel,
  hasDeltaVsAls,
  hasDeltaVsReference,
  hasLabelBreakdown,
  hasModelFamilyMetadata,
  hasPopulationFlagMetadata,
  hasResourceMetrics,
  type BenchmarkReport,
  type BenchmarkResultRow,
} from '../../lab/reportSchema';
import { downloadReportCsv } from '../../lab/csvExport';

interface ResultsTableProps {
  report: BenchmarkReport;
  visibleModels: ReadonlySet<string>;
}

type SortKey =
  | 'model'
  | 'model_family'
  | 'feedback_budget'
  | 'n_users'
  | 'n_labeled'
  | 'without_labels'
  | 'ndcg_at_10'
  | 'ndcg_delta_vs_als'
  | 'ndcg_delta_vs_reference'
  | 'recall_at_10'
  | 'hit_rate_at_10'
  | 'coverage_at_10'
  | 'diversity_at_10'
  | 'latency_p50_ms'
  | 'latency_p95_ms'
  | 'training_seconds'
  | 'model_size_mb'
  | 'peak_memory_mb';

type SortDirection = 'asc' | 'desc';

interface ColumnDef {
  key: SortKey;
  label: string;
  hint?: string;
  optionalGroup?: 'family' | 'pop' | 'labels' | 'delta_als' | 'delta_ref' | 'resource';
}

function buildColumns(report: BenchmarkReport): ColumnDef[] {
  const refLabel = report.reference_model ? getModelLabel(report.reference_model) : 'Reference';
  const showFamily = hasModelFamilyMetadata(report);
  const showPop = hasPopulationFlagMetadata(report);
  const showLabels = hasLabelBreakdown(report);
  const showDeltaAls = hasDeltaVsAls(report);
  const showDeltaRef = hasDeltaVsReference(report);
  const showResources = hasResourceMetrics(report);

  const all: ColumnDef[] = [
    { key: 'model', label: '模型' },
    { key: 'model_family', label: '能力分类', optionalGroup: 'family' },
    { key: 'feedback_budget', label: '反馈预算' },
    { key: 'n_users', label: '评估用户' },
    { key: 'n_labeled', label: '有标签', optionalGroup: 'labels' },
    { key: 'without_labels', label: '无标签', optionalGroup: 'labels' },
    { key: 'ndcg_at_10', label: 'NDCG@10', hint: '↑' },
    { key: 'ndcg_delta_vs_als', label: 'ΔNDCG vs ALS', hint: '↑', optionalGroup: 'delta_als' },
    {
      key: 'ndcg_delta_vs_reference',
      label: `ΔNDCG vs ${refLabel}`,
      hint: '↑',
      optionalGroup: 'delta_ref',
    },
    { key: 'recall_at_10', label: 'Recall@10', hint: '↑' },
    { key: 'hit_rate_at_10', label: 'HitRate@10', hint: '↑' },
    { key: 'coverage_at_10', label: 'Coverage@10', hint: '↑' },
    { key: 'diversity_at_10', label: 'Diversity@10', hint: '↑' },
    { key: 'latency_p50_ms', label: 'P50', hint: '↓' },
    { key: 'latency_p95_ms', label: 'P95', hint: '↓' },
    { key: 'training_seconds', label: '训练', hint: '↓', optionalGroup: 'resource' },
    { key: 'model_size_mb', label: '体积', hint: '↓', optionalGroup: 'resource' },
    { key: 'peak_memory_mb', label: '峰值内存', hint: '↓', optionalGroup: 'resource' },
  ];

  return all.filter((col) => {
    if (col.optionalGroup === 'family') return showFamily;
    if (col.optionalGroup === 'pop') return showPop;
    if (col.optionalGroup === 'labels') return showLabels;
    if (col.optionalGroup === 'delta_als') return showDeltaAls;
    if (col.optionalGroup === 'delta_ref') return showDeltaRef;
    if (col.optionalGroup === 'resource') return showResources;
    return true;
  });
}

function compareValues(a: BenchmarkResultRow, b: BenchmarkResultRow, key: SortKey, dir: SortDirection): number {
  const va = a[key];
  const vb = b[key];

  // Always place null/missing measurements at the bottom regardless of sort direction.
  if (va === null && vb === null) return 0;
  if (va === null) return 1;
  if (vb === null) return -1;

  if (typeof va === 'string' && typeof vb === 'string') {
    const cmp = va.localeCompare(vb);
    return dir === 'asc' ? cmp : -cmp;
  }

  const diff = (va as number) - (vb as number);
  return dir === 'asc' ? diff : -diff;
}

export function ResultsTable({ report, visibleModels }: ResultsTableProps) {
  const [sortKey, setSortKey] = useState<SortKey>('feedback_budget');
  const [sortDir, setSortDir] = useState<SortDirection>('asc');

  const showFamilyCol = useMemo(() => hasModelFamilyMetadata(report), [report]);
  const showLabelCols = useMemo(() => hasLabelBreakdown(report), [report]);
  const showDeltaAlsCol = useMemo(() => hasDeltaVsAls(report), [report]);
  const showDeltaRefCol = useMemo(() => hasDeltaVsReference(report), [report]);
  const showResourceCols = useMemo(() => hasResourceMetrics(report), [report]);

  const columns = useMemo(() => buildColumns(report), [report]);

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir(
        key === 'model' ||
          key === 'model_family' ||
          key === 'feedback_budget' ||
          key === 'latency_p50_ms' ||
          key === 'latency_p95_ms' ||
          key === 'training_seconds' ||
          key === 'model_size_mb' ||
          key === 'peak_memory_mb'
          ? 'asc'
          : 'desc',
      );
    }
  };

  const sortedRows = useMemo(() => {
    const filtered = report.results.filter((row) => visibleModels.has(row.model));
    return [...filtered].sort((a, b) => {
      const primary = compareValues(a, b, sortKey, sortDir);
      if (primary !== 0) return primary;
      const budgetTie = a.feedback_budget - b.feedback_budget;
      if (budgetTie !== 0) return budgetTie;
      return a.model.localeCompare(b.model);
    });
  }, [report.results, visibleModels, sortKey, sortDir]);

  return (
    <section className="lab-card" aria-label="详细实验结果表">
      <div className="lab-card-head">
        <div>
          <h2 className="lab-card-title">详细实验结果表（聚合指标）</h2>
          <p className="lab-card-sub">
            缺失值显示为 <code>—</code>（绝不转为 0）。用户数表示各行独立评估人群，不可跨模型求和。
          </p>
        </div>

        <button
          type="button"
          className="accent-btn"
          data-testid="lab-export-csv-btn"
          onClick={() => downloadReportCsv(report)}
        >
          <Download size={14} />
          <span>导出 CSV</span>
        </button>
      </div>

      <div className="lab-table-scroll">
        <table className="lab-table" data-testid="lab-results-table">
          <thead>
            <tr>
              {columns.map((col) => {
                const isSorted = sortKey === col.key;
                const ariaSort = isSorted
                  ? sortDir === 'asc'
                    ? 'ascending'
                    : 'descending'
                  : 'none';

                return (
                  <th key={col.key} scope="col" aria-sort={ariaSort}>
                    <button
                      type="button"
                      className={`lab-sort-btn ${isSorted ? 'is-sorted' : ''}`}
                      onClick={() => handleSort(col.key)}
                    >
                      <span>{col.label}</span>
                      {col.hint && <span className="lab-dir-hint">{col.hint}</span>}
                      {isSorted ? (
                        sortDir === 'asc' ? (
                          <ArrowUp size={12} />
                        ) : (
                          <ArrowDown size={12} />
                        )
                      ) : (
                        <ArrowUpDown size={11} style={{ opacity: 0.4 }} />
                      )}
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {sortedRows.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="lab-table-empty">
                  当前未勾选任何模型，请在上方开启至少一个模型进行展示。
                </td>
              </tr>
            ) : (
              sortedRows.map((row) => {
                const hasCi = row.ndcg_ci_low !== null && row.ndcg_ci_high !== null;
                const hasDeltaCi = row.delta_ci_low !== null && row.delta_ci_high !== null;
                const hasRefCi =
                  row.delta_vs_reference_ci_low !== null &&
                  row.delta_vs_reference_ci_high !== null;
                return (
                  <tr key={`${row.model}::${row.feedback_budget}`}>
                    <td>
                      <span className="lab-model-cell">
                        <span
                          className="lab-model-dot"
                          style={{ backgroundColor: getModelColor(row.model) }}
                          aria-hidden="true"
                        />
                        <span>{getModelLabel(row.model)}</span>
                      </span>
                    </td>
                    {showFamilyCol && (
                      <td>
                        <div className="lab-cap-badges">
                          <span className="lab-cap-badge">{getModelFamilyLabel(row.model_family)}</span>
                          <span
                            className={`lab-cap-badge ${
                              row.uses_population_interactions === true
                                ? 'lab-cap-badge--pop'
                                : row.uses_population_interactions === false
                                  ? 'lab-cap-badge--solo'
                                  : ''
                            }`}
                          >
                            {getPopulationInteractionLabel(row.uses_population_interactions)}
                          </span>
                        </div>
                      </td>
                    )}
                    <td className="mono-num">{row.feedback_budget}</td>
                    <td className="mono-num">{row.n_users.toLocaleString()}</td>
                    {showLabelCols && (
                      <>
                        <td className="mono-num">{formatCountValue(row.n_labeled)}</td>
                        <td className="mono-num">{formatCountValue(row.without_labels)}</td>
                      </>
                    )}
                    <td className="mono-num">
                      <span>{formatMetricValue(row.ndcg_at_10)}</span>
                      {hasCi && (
                        <span className="lab-ci-sub">
                          [{formatMetricValue(row.ndcg_ci_low)}, {formatMetricValue(row.ndcg_ci_high)}]
                        </span>
                      )}
                    </td>
                    {showDeltaAlsCol && (
                      <td className="mono-num">
                        <span>{formatSignedMetricValue(row.ndcg_delta_vs_als)}</span>
                        {hasDeltaCi && (
                          <span className="lab-ci-sub">
                            [{formatSignedMetricValue(row.delta_ci_low)},{' '}
                            {formatSignedMetricValue(row.delta_ci_high)}]
                          </span>
                        )}
                      </td>
                    )}
                    {showDeltaRefCol && (
                      <td className="mono-num">
                        <span>{formatSignedMetricValue(row.ndcg_delta_vs_reference)}</span>
                        {hasRefCi && (
                          <span className="lab-ci-sub">
                            [{formatSignedMetricValue(row.delta_vs_reference_ci_low)},{' '}
                            {formatSignedMetricValue(row.delta_vs_reference_ci_high)}]
                          </span>
                        )}
                      </td>
                    )}
                    <td className="mono-num">{formatMetricValue(row.recall_at_10)}</td>
                    <td className="mono-num">{formatMetricValue(row.hit_rate_at_10)}</td>
                    <td className="mono-num">{formatMetricValue(row.coverage_at_10)}</td>
                    <td className="mono-num">{formatMetricValue(row.diversity_at_10)}</td>
                    <td className="mono-num">{formatLatencyValue(row.latency_p50_ms)}</td>
                    <td className="mono-num">{formatLatencyValue(row.latency_p95_ms)}</td>
                    {showResourceCols && (
                      <>
                        <td className="mono-num">{formatResourceValue(row.training_seconds, 's')}</td>
                        <td className="mono-num">{formatResourceValue(row.model_size_mb, 'MB')}</td>
                        <td className="mono-num">{formatResourceValue(row.peak_memory_mb, 'MB')}</td>
                      </>
                    )}
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
