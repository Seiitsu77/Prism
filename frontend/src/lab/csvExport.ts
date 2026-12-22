import type { BenchmarkReport } from './reportSchema';

function escapeCsvCell(value: string | number | null): string {
  if (value === null || value === undefined) return '';
  let str = String(value);
  // Protect against spreadsheet formula injection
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
  'model',
  'feedback_budget',
  'n_users',
  'ndcg_at_10',
  'ndcg_ci_low',
  'ndcg_ci_high',
  'recall_at_10',
  'hit_rate_at_10',
  'coverage_at_10',
  'diversity_at_10',
  'latency_p50_ms',
  'latency_p95_ms',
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
        row.model,
        row.feedback_budget,
        row.n_users,
        row.ndcg_at_10,
        row.ndcg_ci_low,
        row.ndcg_ci_high,
        row.recall_at_10,
        row.hit_rate_at_10,
        row.coverage_at_10,
        row.diversity_at_10,
        row.latency_p50_ms,
        row.latency_p95_ms,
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
