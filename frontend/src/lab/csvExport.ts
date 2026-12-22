import type { BenchmarkReport } from './reportSchema';

function escapeCsvCell(value: string | number | boolean | null): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'number') {
    return Number.isFinite(value) ? String(value) : '';
  }
  let str = value;
  // Protect string cells against spreadsheet formula injection without mangling numeric deltas.
  if (/^[=+\-@\t\r]/.test(str)) {
    str = `'${str}`;
  }
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export const CSV_HEADERS = [
  'schema_version',
  'dataset',
  'data_mode',
  'run_id',
  'evaluation_mode',
  'protocol_id',
  'evaluation_split',
  'reference_model',
  'model',
  'model_family',
  'uses_population_interactions',
  'feedback_budget',
  'n_users',
  'n_labeled',
  'without_labels',
  'ndcg_at_10',
  'ndcg_ci_low',
  'ndcg_ci_high',
  'ndcg_delta_vs_als',
  'delta_ci_low',
  'delta_ci_high',
  'ndcg_delta_vs_reference',
  'delta_vs_reference_ci_low',
  'delta_vs_reference_ci_high',
  'recall_at_10',
  'recall_at_50',
  'recall_at_100',
  'recall_at_200',
  'hit_rate_at_10',
  'hit_rate_at_50',
  'hit_rate_at_100',
  'hit_rate_at_200',
  'oracle_ndcg_at_10_from_50',
  'oracle_ndcg_at_10_from_100',
  'oracle_ndcg_at_10_from_200',
  'coverage_at_10',
  'diversity_at_10',
  'latency_p50_ms',
  'latency_p95_ms',
  'training_seconds',
  'model_size_mb',
  'peak_memory_mb',
] as const;

/**
 * Serialize aggregate report rows to RFC-4180 CSV.
 * Missing (null) values remain empty strings — never converted to 0.
 */
export function buildResultsCsv(report: BenchmarkReport): string {
  const lines: string[] = [CSV_HEADERS.join(',')];

  for (const row of report.results) {
    lines.push(
      [
        report.schema_version,
        report.dataset,
        report.data_mode,
        report.run_id,
        report.evaluation_mode,
        report.protocol_id,
        report.evaluation_split,
        report.reference_model,
        row.model,
        row.model_family,
        row.uses_population_interactions,
        row.feedback_budget,
        row.n_users,
        row.n_labeled,
        row.without_labels,
        row.ndcg_at_10,
        row.ndcg_ci_low,
        row.ndcg_ci_high,
        row.ndcg_delta_vs_als,
        row.delta_ci_low,
        row.delta_ci_high,
        row.ndcg_delta_vs_reference,
        row.delta_vs_reference_ci_low,
        row.delta_vs_reference_ci_high,
        row.recall_at_10,
        row.recall_at_50,
        row.recall_at_100,
        row.recall_at_200,
        row.hit_rate_at_10,
        row.hit_rate_at_50,
        row.hit_rate_at_100,
        row.hit_rate_at_200,
        row.oracle_ndcg_at_10_from_50,
        row.oracle_ndcg_at_10_from_100,
        row.oracle_ndcg_at_10_from_200,
        row.coverage_at_10,
        row.diversity_at_10,
        row.latency_p50_ms,
        row.latency_p95_ms,
        row.training_seconds,
        row.model_size_mb,
        row.peak_memory_mb,
      ]
        .map(escapeCsvCell)
        .join(','),
    );
  }

  return lines.join('\r\n');
}

export function downloadReportCsv(report: BenchmarkReport): void {
  const csv = buildResultsCsv(report);
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const safeRunId = report.run_id.replace(/[^a-zA-Z0-9_-]/g, '_');
  const link = document.createElement('a');
  link.href = url;
  link.download = `prism-benchmark-${safeRunId}.csv`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
