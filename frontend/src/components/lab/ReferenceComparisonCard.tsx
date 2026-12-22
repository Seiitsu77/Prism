import { useMemo } from 'react';
import { Scale } from 'lucide-react';
import {
  checkReferenceComparability,
  computeReferenceRatio,
  formatMetricValue,
  formatRatioValue,
  formatSignedMetricValue,
  getModelColor,
  getModelLabel,
  type BenchmarkReport,
} from '../../lab/reportSchema';

interface ReferenceComparisonCardProps {
  report: BenchmarkReport;
  visibleModels: ReadonlySet<string>;
  selectedBudget: number;
}

export function ReferenceComparisonCard({
  report,
  visibleModels,
  selectedBudget,
}: ReferenceComparisonCardProps) {
  const referenceModel = report.reference_model;

  const { referenceRow, comparisonRows } = useMemo(() => {
    if (!referenceModel) {
      return { referenceRow: undefined, comparisonRows: [] };
    }
    const rowsAtBudget = report.results.filter((r) => r.feedback_budget === selectedBudget);
    const refRow = rowsAtBudget.find((r) => r.model === referenceModel);
    const visibleRows = rowsAtBudget.filter((r) => visibleModels.has(r.model));

    const items = visibleRows.map((row) => {
      const comparability = checkReferenceComparability(row, refRow);
      const ratioResult = computeReferenceRatio(row, refRow);
      return {
        row,
        comparable: comparability.comparable,
        comparabilityReason: comparability.reason,
        ratio: ratioResult.ratio,
        ratioReason: ratioResult.reason,
        isReference: row.model === referenceModel,
      };
    });

    return { referenceRow: refRow, comparisonRows: items };
  }, [report.results, referenceModel, selectedBudget, visibleModels]);

  if (!referenceModel) {
    return (
      <section
        className="lab-card"
        aria-label="参考模型对比"
        data-testid="lab-reference-card"
      >
        <h2 className="lab-card-title">
          <Scale size={16} />
          <span>参考模型对比</span>
        </h2>
        <p className="lab-card-sub" data-testid="lab-reference-missing">
          当前报告未声明 <code>reference_model</code>。不会自动假设或将 <code>delta_vs_als</code>{' '}
          解释为调优后 ALS 的比较。
        </p>
      </section>
    );
  }

  return (
    <section
      className="lab-card"
      aria-label="参考模型对比"
      data-testid="lab-reference-card"
    >
      <div className="lab-card-head">
        <div>
          <h2 className="lab-card-title">
            <Scale size={16} />
            <span>
              参考模型对比：{getModelLabel(referenceModel)}（预算 {selectedBudget}）
            </span>
          </h2>
          <p className="lab-card-sub">
            比值 = 模型 NDCG@10 ÷ 参考模型 NDCG@10（仅在同一报告、相同预算、人群一致且参考分大于 0 时计算）。
            不凭点估计比值或差值宣称统计等效或显著优劣。
          </p>
        </div>

        <span className="status-pill mono-num" style={{ fontSize: 11 }}>
          参考得分：{formatMetricValue(referenceRow?.ndcg_at_10 ?? null)}
        </span>
      </div>

      <div className="lab-table-scroll">
        <table className="lab-table" data-testid="lab-reference-table">
          <thead>
            <tr>
              <th scope="col">模型</th>
              <th scope="col">NDCG@10</th>
              <th scope="col">相对比值 (÷ {getModelLabel(referenceModel)})</th>
              <th scope="col">ΔNDCG vs {getModelLabel(referenceModel)}</th>
              <th scope="col">95% 配对区间</th>
            </tr>
          </thead>
          <tbody>
            {comparisonRows.length === 0 ? (
              <tr>
                <td colSpan={5} className="lab-table-empty">
                  当前预算下无可见模型记录。
                </td>
              </tr>
            ) : (
              comparisonRows.map(({ row, comparable, comparabilityReason, ratio, ratioReason, isReference }) => (
                <tr key={row.model} data-testid={`lab-ref-row-${row.model}`}>
                  <td>
                    <span className="lab-model-cell">
                      <span
                        className="lab-model-dot"
                        style={{ backgroundColor: getModelColor(row.model) }}
                        aria-hidden="true"
                      />
                      <span>{getModelLabel(row.model)}</span>
                      {isReference && (
                        <span className="status-pill" style={{ fontSize: 9, padding: '1px 6px' }}>
                          参考
                        </span>
                      )}
                    </span>
                  </td>
                  <td className="mono-num">{formatMetricValue(row.ndcg_at_10)}</td>
                  <td className="mono-num" title={ratioReason}>
                    {ratio !== null ? (
                      formatRatioValue(ratio)
                    ) : (
                      <span style={{ color: 'var(--ink-muted)' }}>
                        —{ratioReason ? ` (${ratioReason})` : ''}
                      </span>
                    )}
                  </td>
                  <td className="mono-num" title={!comparable ? comparabilityReason : undefined}>
                    {isReference ? (
                      '—'
                    ) : !comparable ? (
                      <span style={{ color: 'var(--ink-muted)' }}>—</span>
                    ) : (
                      formatSignedMetricValue(row.ndcg_delta_vs_reference)
                    )}
                  </td>
                  <td className="mono-num" title={!comparable ? comparabilityReason : undefined}>
                    {!isReference &&
                    comparable &&
                    row.delta_vs_reference_ci_low !== null &&
                    row.delta_vs_reference_ci_high !== null ? (
                      `[${formatSignedMetricValue(row.delta_vs_reference_ci_low)}, ${formatSignedMetricValue(row.delta_vs_reference_ci_high)}]`
                    ) : (
                      <span style={{ color: 'var(--ink-muted)' }}>—</span>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
