import { useMemo, useState } from 'react';
import { AlertTriangle, Layers } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  CANDIDATE_POOL_SIZES,
  computeOracleGap,
  formatMetricValue,
  formatSignedMetricValue,
  getModelColor,
  getModelLabel,
  partitionRowsByPopulation,
  type BenchmarkReport,
  type BenchmarkResultRow,
  type CandidatePoolSize,
} from '../../lab/reportSchema';

interface RankingDiagnosticsCardProps {
  report: BenchmarkReport;
  visibleModels: ReadonlySet<string>;
  selectedBudget: number;
}

export function RankingDiagnosticsCard({
  report,
  visibleModels,
  selectedBudget,
}: RankingDiagnosticsCardProps) {
  const [selectedPool, setSelectedPool] = useState<CandidatePoolSize>(200);

  const { partition, referenceLabel } = useMemo(() => {
    const allAtBudget = report.results.filter((row) => row.feedback_budget === selectedBudget);
    const visibleAtBudget = allAtBudget.filter((row) => visibleModels.has(row.model));
    const popPartition = partitionRowsByPopulation(
      allAtBudget,
      visibleAtBudget,
      report.reference_model,
    );
    return {
      partition: popPartition,
      referenceLabel: report.reference_model ? getModelLabel(report.reference_model) : null,
    };
  }, [report.reference_model, report.results, selectedBudget, visibleModels]);

  const renderGroupContent = (
    rows: readonly BenchmarkResultRow[],
    tableTestId: string,
    allowReferenceLine: boolean,
  ) => {
    const chartData = rows.map((row) => ({
      model: row.model,
      label: getModelLabel(row.model),
      actual: row.ndcg_at_10,
      oracle50: row.oracle_ndcg_at_10_from_50,
      oracle100: row.oracle_ndcg_at_10_from_100,
      oracle200: row.oracle_ndcg_at_10_from_200,
    }));

    const tableRows = rows.map((row) => ({
      row,
      oracle50: row.oracle_ndcg_at_10_from_50,
      oracle100: row.oracle_ndcg_at_10_from_100,
      oracle200: row.oracle_ndcg_at_10_from_200,
      gap: computeOracleGap(row, selectedPool),
    }));

    const referenceLineValue =
      allowReferenceLine && partition.referenceRow && partition.referenceRow.ndcg_at_10 !== null
        ? partition.referenceRow.ndcg_at_10
        : null;

    return (
      <>
        <div className="lab-chart-box">
          <ResponsiveContainer width="100%" height={350}>
            <BarChart data={chartData} margin={{ top: 14, right: 20, left: 0, bottom: 56 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
              <XAxis
                dataKey="label"
                stroke="#8490a8"
                tick={{ fill: '#b4bdd1', fontSize: 10.5 }}
                interval={0}
                angle={-16}
                textAnchor="end"
              />
              <YAxis stroke="#8490a8" tick={{ fill: '#b4bdd1', fontSize: 12 }} domain={[0, 'auto']} />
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
                  const map: Record<string, string> = {
                    actual: 'Actual NDCG@10',
                    oracle50: 'Oracle@10 (Pool 50 · 上限)',
                    oracle100: 'Oracle@10 (Pool 100 · 上限)',
                    oracle200: 'Oracle@10 (Pool 200 · 上限)',
                  };
                  return [formatMetricValue(num), map[String(name ?? '')] ?? String(name)];
                }}
              />
              <Legend
                verticalAlign="top"
                iconType="circle"
                iconSize={8}
                itemSorter={null}
                wrapperStyle={{ fontSize: 11, color: '#b4bdd1', paddingBottom: 14, lineHeight: '1.6' }}
                formatter={(value) => {
                  const map: Record<string, string> = {
                    actual: 'Actual NDCG@10',
                    oracle50: 'Oracle (Pool 50)',
                    oracle100: 'Oracle (Pool 100)',
                    oracle200: 'Oracle (Pool 200)',
                  };
                  return map[String(value)] ?? value;
                }}
              />
              {referenceLineValue !== null && referenceLabel && (
                <ReferenceLine
                  y={referenceLineValue}
                  stroke="#fb7185"
                  strokeDasharray="5 4"
                  strokeWidth={1.5}
                  label={{
                    value: `${referenceLabel}: ${formatMetricValue(referenceLineValue)}`,
                    position: 'insideTopRight',
                    fill: '#fecdd3',
                    fontSize: 10,
                  }}
                />
              )}
              <Bar dataKey="actual" fill="#38bdf8" radius={[4, 4, 0, 0]} isAnimationActive={false} />
              <Bar dataKey="oracle50" fill="#a78bfa" fillOpacity={0.78} radius={[4, 4, 0, 0]} isAnimationActive={false} />
              <Bar dataKey="oracle100" fill="#34d399" fillOpacity={0.78} radius={[4, 4, 0, 0]} isAnimationActive={false} />
              <Bar dataKey="oracle200" fill="#f59e0b" fillOpacity={0.78} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        {/* Accessible Numeric Summary Table */}
        <div className="lab-table-scroll">
          <table className="lab-table" data-testid={tableTestId}>
            <thead>
              <tr>
                <th scope="col">模型</th>
                <th scope="col">Actual NDCG@10</th>
                <th scope="col">Oracle (Pool 50)</th>
                <th scope="col">Oracle (Pool 100)</th>
                <th scope="col">Oracle (Pool 200)</th>
                <th scope="col">Gap (Pool {selectedPool} − Actual)</th>
              </tr>
            </thead>
            <tbody>
              {tableRows.map(({ row, oracle50, oracle100, oracle200, gap }) => (
                <tr key={row.model} data-testid={`lab-ranking-row-${row.model}`}>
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
                  <td className="mono-num">{formatMetricValue(row.ndcg_at_10)}</td>
                  <td className="mono-num">{formatMetricValue(oracle50)}</td>
                  <td className="mono-num">{formatMetricValue(oracle100)}</td>
                  <td className="mono-num">{formatMetricValue(oracle200)}</td>
                  <td className="mono-num">{formatSignedMetricValue(gap)}</td>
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
      aria-label="排序诊断"
      data-testid="lab-ranking-card"
    >
      <div className="lab-card-head">
        <div>
          <h2 className="lab-card-title">
            <Layers size={16} />
            <span>Ranking Diagnostics · 排序诊断（预算 {selectedBudget}）</span>
          </h2>
          <p className="lab-card-sub">
            对比实际 <code>NDCG@10</code> 与不同候选池（50 / 100 / 200）的假设性重排上限{' '}
            <code>Oracle NDCG@10</code>，并计算 <code>Oracle − Actual</code> 排序差距。
          </p>
        </div>

        <div className="lab-control-group" style={{ alignItems: 'flex-end' }}>
          <span className="lab-control-label">差距计算候选池</span>
          <div className="lab-chip-row" role="group" aria-label="选择 Oracle 候选池大小">
            {CANDIDATE_POOL_SIZES.map((pool) => (
              <button
                key={pool}
                type="button"
                className={`filter-chip mono-num ${selectedPool === pool ? 'is-selected' : ''}`}
                aria-pressed={selectedPool === pool}
                data-testid={`lab-oracle-pool-${pool}`}
                onClick={() => setSelectedPool(pool)}
              >
                Pool {pool}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Mandatory scientific caveat about Oracle NDCG */}
      <div
        className="lab-banner lab-banner--protocol"
        role="note"
        data-testid="lab-oracle-caveat"
      >
        <AlertTriangle size={16} style={{ flexShrink: 0 }} />
        <span>
          <strong>假设性上限说明：</strong>
          <code>Oracle NDCG@10</code> 仅表示在现有候选池内执行<strong>理想重排</strong>
          可达到的理论上限（hypothetical upper bound），<strong>绝不代表任何模型已实现的真实性能</strong>；
          本面板不自动断言某一特定算法可以消除该差距。
        </span>
      </div>

      {partition.hasPopulationMismatch && partition.warningMessage && (
        <div
          className="lab-banner lab-banner--protocol"
          role="alert"
          data-testid="lab-ranking-population-warning"
        >
          <AlertTriangle size={16} style={{ flexShrink: 0 }} />
          <span>{partition.warningMessage}</span>
        </div>
      )}

      {partition.groups.length === 0 ? (
        <p className="lab-chart-note">当前预算下无可见模型记录。</p>
      ) : !partition.hasPopulationMismatch ? (
        renderGroupContent(
          partition.groups[0].rows,
          'lab-ranking-table',
          partition.groups[0].matchesReference,
        )
      ) : (
        <div className="lab-pop-groups" data-testid="lab-ranking-pop-groups">
          {partition.groups.map((group, idx) => (
            <div
              key={group.key}
              className={`lab-pop-group ${group.matchesReference ? '' : 'lab-pop-group--mismatch'}`}
              data-testid={`lab-ranking-group-${group.key}`}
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
                      ? `与参考模型 ${getModelLabel(partition.referenceRow.model)} 人群一致（含参考线）`
                      : `与参考模型人群不一致 · 已抑制参考线`}
                  </span>
                ) : (
                  <span className="lab-pop-badge lab-pop-badge--warn">
                    独立人群 · 禁止跨组横向对比
                  </span>
                )}
              </div>
              {renderGroupContent(
                group.rows,
                `lab-ranking-group-table-${group.key}`,
                group.matchesReference,
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
