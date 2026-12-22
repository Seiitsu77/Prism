import { useMemo, useState } from 'react';
import { AlertTriangle, Info, SearchCheck } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  formatMetricValue,
  getHitRateAtCutoff,
  getModelColor,
  getModelLabel,
  getRecallAtCutoff,
  partitionRowsByPopulation,
  RETRIEVAL_CUTOFFS,
  type BenchmarkReport,
  type BenchmarkResultRow,
  type RetrievalCutoff,
} from '../../lab/reportSchema';

interface RetrievalDiagnosticsCardProps {
  report: BenchmarkReport;
  visibleModels: ReadonlySet<string>;
  budgets: readonly number[];
  selectedBudget: number;
  onSelectBudget: (budget: number) => void;
}

type RetrievalMetricKind = 'recall' | 'hit_rate';
type PoolSelection = 'all' | RetrievalCutoff;

const CUTOFF_COLORS: Record<RetrievalCutoff, string> = {
  10: '#38bdf8',
  50: '#a78bfa',
  100: '#34d399',
  200: '#f59e0b',
};

export function RetrievalDiagnosticsCard({
  report,
  visibleModels,
  budgets,
  selectedBudget,
  onSelectBudget,
}: RetrievalDiagnosticsCardProps) {
  const [metricKind, setMetricKind] = useState<RetrievalMetricKind>('recall');
  const [poolSelection, setPoolSelection] = useState<PoolSelection>('all');

  const partition = useMemo(() => {
    const allAtBudget = report.results.filter((row) => row.feedback_budget === selectedBudget);
    const visibleAtBudget = allAtBudget.filter((row) => visibleModels.has(row.model));
    return partitionRowsByPopulation(allAtBudget, visibleAtBudget, report.reference_model);
  }, [report.reference_model, report.results, selectedBudget, visibleModels]);

  const activeCutoffs: readonly RetrievalCutoff[] =
    poolSelection === 'all' ? RETRIEVAL_CUTOFFS : [poolSelection];

  const metricLabel = metricKind === 'recall' ? 'Recall' : 'HitRate';

  const renderGroupContent = (
    rows: readonly BenchmarkResultRow[],
    tableTestId: string,
  ) => {
    const chartData = rows.map((row) => ({
      model: row.model,
      label: getModelLabel(row.model),
      color: getModelColor(row.model),
      k10: metricKind === 'recall' ? row.recall_at_10 : row.hit_rate_at_10,
      k50: metricKind === 'recall' ? row.recall_at_50 : row.hit_rate_at_50,
      k100: metricKind === 'recall' ? row.recall_at_100 : row.hit_rate_at_100,
      k200: metricKind === 'recall' ? row.recall_at_200 : row.hit_rate_at_200,
    }));

    return (
      <>
        <div className="lab-chart-box">
          <ResponsiveContainer width="100%" height={330}>
            <BarChart data={chartData} margin={{ top: 12, right: 16, left: 0, bottom: 52 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
              <XAxis
                dataKey="label"
                stroke="#8490a8"
                tick={{ fill: '#b4bdd1', fontSize: 10.5 }}
                interval={0}
                angle={-16}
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
                  const num = typeof value === 'number' ? value : null;
                  const cutoffLabel = String(name ?? '').replace('k', '@');
                  return [formatMetricValue(num), `${metricLabel}${cutoffLabel}`];
                }}
              />
              <Legend
                verticalAlign="top"
                iconType="circle"
                iconSize={8}
                itemSorter={null}
                wrapperStyle={{ fontSize: 11, color: '#b4bdd1', paddingBottom: 12, lineHeight: '1.6' }}
                formatter={(value) => `${metricLabel}${String(value).replace('k', '@')}`}
              />
              {activeCutoffs.map((cutoff) => {
                const key = `k${cutoff}` as const;
                return (
                  <Bar
                    key={`${poolSelection}-${cutoff}`}
                    dataKey={key}
                    fill={CUTOFF_COLORS[cutoff]}
                    radius={[4, 4, 0, 0]}
                    isAnimationActive={false}
                  >
                    {poolSelection !== 'all' &&
                      chartData.map((entry) => <Cell key={entry.model} fill={entry.color} />)}
                  </Bar>
                );
              })}
            </BarChart>
          </ResponsiveContainer>
        </div>

        {/* Accessible Numeric Table */}
        <div className="lab-table-scroll">
          <table className="lab-table" data-testid={tableTestId}>
            <thead>
              <tr>
                <th scope="col">模型</th>
                <th scope="col">Recall@10</th>
                <th scope="col">Recall@50</th>
                <th scope="col">Recall@100</th>
                <th scope="col">Recall@200</th>
                <th scope="col">HitRate@10</th>
                <th scope="col">HitRate@50</th>
                <th scope="col">HitRate@100</th>
                <th scope="col">HitRate@200</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.model}>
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
                  {RETRIEVAL_CUTOFFS.map((c) => (
                    <td key={`r-${c}`} className="mono-num">
                      {formatMetricValue(getRecallAtCutoff(row, c))}
                    </td>
                  ))}
                  {RETRIEVAL_CUTOFFS.map((c) => (
                    <td key={`h-${c}`} className="mono-num">
                      {formatMetricValue(getHitRateAtCutoff(row, c))}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </>
    );
  };

  return (
    <section
      className="lab-card"
      aria-label="候选召回诊断"
      data-testid="lab-retrieval-card"
    >
      <div className="lab-card-head">
        <div>
          <h2 className="lab-card-title">
            <SearchCheck size={16} />
            <span>Retrieval Diagnostics · 候选召回诊断（预算 {selectedBudget}）</span>
          </h2>
          <p className="lab-card-sub">
            对比各模型在不同候选池截断（K = 10 / 50 / 100 / 200）下的{' '}
            {metricLabel}@K（<strong>越高越好</strong>），缺失指标保留为空缺（<code>—</code>），绝不补零。
          </p>
        </div>

        <div className="lab-metric-controls">
          <div className="lab-chip-row" role="group" aria-label="选择召回指标类型">
            <button
              type="button"
              className={`filter-chip ${metricKind === 'recall' ? 'is-selected' : ''}`}
              aria-pressed={metricKind === 'recall'}
              onClick={() => setMetricKind('recall')}
            >
              Recall@K
            </button>
            <button
              type="button"
              className={`filter-chip ${metricKind === 'hit_rate' ? 'is-selected' : ''}`}
              aria-pressed={metricKind === 'hit_rate'}
              onClick={() => setMetricKind('hit_rate')}
            >
              HitRate@K
            </button>
          </div>
        </div>
      </div>

      {/* Scientific distinction: recommendation recall vs ANN index recall */}
      <div className="lab-banner lab-banner--dev" role="note" data-testid="lab-recall-distinction">
        <Info size={16} style={{ flexShrink: 0 }} />
        <span>
          <strong>口径说明：</strong>此处的 <strong>Candidate Recall@K / HitRate@K</strong>{' '}
          衡量<strong>推荐候选集相对留出真实正标签的召回率</strong>，与向量检索系统中的{' '}
          <strong>ANN 索引召回率（相对精确向量搜索的近似率）</strong>完全不同，不可混淆。
        </span>
      </div>

      {/* Synchronized Feedback Budget & Candidate Pool Size Selectors */}
      <div className="lab-controls-bar" style={{ padding: '10px 14px' }}>
        <div className="lab-control-group">
          <span className="lab-control-label">反馈预算</span>
          <div className="lab-chip-row" role="group" aria-label="召回诊断反馈预算">
            {budgets.map((budget) => (
              <button
                key={budget}
                type="button"
                className={`filter-chip mono-num ${selectedBudget === budget ? 'is-selected' : ''}`}
                aria-pressed={selectedBudget === budget}
                onClick={() => onSelectBudget(budget)}
              >
                {budget}
              </button>
            ))}
          </div>
        </div>

        <div className="lab-control-group">
          <span className="lab-control-label">候选池截断 (K)</span>
          <div className="lab-chip-row" role="group" aria-label="选择候选池大小">
            {(['all', 10, 50, 100, 200] as const).map((opt) => (
              <button
                key={String(opt)}
                type="button"
                className={`filter-chip mono-num ${poolSelection === opt ? 'is-selected' : ''}`}
                aria-pressed={poolSelection === opt}
                data-testid={`lab-retrieval-pool-${opt}`}
                onClick={() => setPoolSelection(opt)}
              >
                {opt === 'all' ? '全部对比' : `@${opt}`}
              </button>
            ))}
          </div>
        </div>
      </div>

      {partition.hasPopulationMismatch && partition.warningMessage && (
        <div
          className="lab-banner lab-banner--protocol"
          role="alert"
          data-testid="lab-retrieval-population-warning"
        >
          <AlertTriangle size={16} style={{ flexShrink: 0 }} />
          <span>{partition.warningMessage}</span>
        </div>
      )}

      {partition.groups.length === 0 ? (
        <p className="lab-chart-note">当前预算下无可见模型记录。</p>
      ) : !partition.hasPopulationMismatch ? (
        renderGroupContent(partition.groups[0].rows, 'lab-retrieval-table')
      ) : (
        <div className="lab-pop-groups" data-testid="lab-retrieval-pop-groups">
          {partition.groups.map((group, idx) => (
            <div
              key={group.key}
              className={`lab-pop-group ${group.matchesReference ? '' : 'lab-pop-group--mismatch'}`}
              data-testid={`lab-retrieval-group-${group.key}`}
            >
              <div className="lab-pop-group-head">
                <span className="lab-pop-group-title mono-num">
                  人群组 {idx + 1} · {group.label}
                </span>
                {partition.referenceRow ? (
                  <span
                    className={`lab-pop-badge ${
                      group.matchesReference ? 'lab-pop-badge--ok' : 'lab-pop-badge--warn'
                    }`}
                  >
                    {group.matchesReference
                      ? `与参考模型 ${getModelLabel(partition.referenceRow.model)} 人群一致`
                      : `与参考模型人群不一致 · 仅独立查看`}
                  </span>
                ) : (
                  <span className="lab-pop-badge lab-pop-badge--warn">
                    独立人群 · 禁止跨组横向对比
                  </span>
                )}
              </div>
              {renderGroupContent(group.rows, `lab-retrieval-group-table-${group.key}`)}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
