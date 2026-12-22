export const SUPPORTED_SCHEMA_VERSION = '1.0' as const;

export type LabDataMode = 'synthetic' | 'development' | 'full';
export type LabEvaluationMode = 'full_catalog' | 'sampled_negatives';

export type KnownModelId =
  | 'random'
  | 'popularity'
  | 'jaccard'
  | 'tfidf_genres'
  | 'tfidf_title_genres'
  | 'als';

export type MetricKey =
  | 'ndcg_at_10'
  | 'recall_at_10'
  | 'hit_rate_at_10'
  | 'coverage_at_10'
  | 'diversity_at_10';

export interface BenchmarkResultRow {
  model: string;
  feedback_budget: number;
  n_users: number;
  n_labeled: number | null;
  without_labels: number | null;
  ndcg_at_10: number | null;
  recall_at_10: number | null;
  hit_rate_at_10: number | null;
  coverage_at_10: number | null;
  diversity_at_10: number | null;
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  ndcg_ci_low: number | null;
  ndcg_ci_high: number | null;
  ndcg_delta_vs_als: number | null;
  delta_ci_low: number | null;
  delta_ci_high: number | null;
}

export interface BenchmarkReport {
  schema_version: typeof SUPPORTED_SCHEMA_VERSION;
  dataset: string;
  data_mode: LabDataMode;
  run_id: string;
  evaluation_mode: LabEvaluationMode;
  results: BenchmarkResultRow[];
}

export interface MetricDefinition {
  key: MetricKey;
  label: string;
  direction: 'higher' | 'lower';
  directionLabel: string;
  description: string;
  isRatio: boolean;
}

export const METRIC_DEFINITIONS: readonly MetricDefinition[] = [
  {
    key: 'ndcg_at_10',
    label: 'NDCG@10',
    direction: 'higher',
    directionLabel: '越高越好',
    description: '归一化折损累计增益，衡量前 10 位推荐的排序质量，命中位置越靠前得分越高。',
    isRatio: true,
  },
  {
    key: 'recall_at_10',
    label: 'Recall@10',
    direction: 'higher',
    directionLabel: '越高越好',
    description: '前 10 位推荐命中的目标作品占全部留出目标作品的比例。',
    isRatio: true,
  },
  {
    key: 'hit_rate_at_10',
    label: 'HitRate@10',
    direction: 'higher',
    directionLabel: '越高越好',
    description: '前 10 位推荐中至少命中一部留出目标作品的用户比例。',
    isRatio: true,
  },
  {
    key: 'coverage_at_10',
    label: 'Coverage@10',
    direction: 'higher',
    directionLabel: '越高越好',
    description: '实际进入前 10 位推荐的不同作品数占可推荐候选全集的比例。',
    isRatio: true,
  },
  {
    key: 'diversity_at_10',
    label: 'Diversity@10',
    direction: 'higher',
    directionLabel: '越高越好',
    description: '前 10 位推荐列表内部的特征差异程度，避免推荐结果过度同质化。',
    isRatio: true,
  },
] as const;

export const LATENCY_DEFINITIONS = [
  {
    key: 'latency_p50_ms',
    label: 'P50 延迟 (ms)',
    direction: 'lower' as const,
    directionLabel: '越低越好',
    description: '50% 的推荐请求在此时间内完成推理。',
  },
  {
    key: 'latency_p95_ms',
    label: 'P95 延迟 (ms)',
    direction: 'lower' as const,
    directionLabel: '越低越好',
    description: '95% 的推荐请求在此时间内完成推理，反映长尾响应表现。',
  },
] as const;

const KNOWN_MODEL_META: Readonly<Record<KnownModelId, { label: string; color: string }>> = {
  random: { label: 'Random', color: '#94a3b8' },
  popularity: { label: 'Popularity', color: '#f59e0b' },
  jaccard: { label: 'Jaccard', color: '#38bdf8' },
  tfidf_genres: { label: 'TF-IDF (Genres)', color: '#2dd4bf' },
  tfidf_title_genres: { label: 'TF-IDF (Title+Genres)', color: '#a78bfa' },
  als: { label: 'ALS', color: '#f472b6' },
};

const FALLBACK_COLORS = [
  '#60a5fa',
  '#fb923c',
  '#a3e635',
  '#e879f9',
  '#fbbf24',
  '#22d3ee',
  '#f87171',
  '#818cf8',
];

function hashString(input: string): number {
  let hash = 0;
  for (let i = 0; i < input.length; i += 1) {
    hash = (hash * 31 + input.charCodeAt(i)) >>> 0;
  }
  return hash;
}

export function getModelLabel(modelId: string): string {
  if (modelId in KNOWN_MODEL_META) {
    return KNOWN_MODEL_META[modelId as KnownModelId].label;
  }
  return modelId;
}

export function getModelColor(modelId: string): string {
  if (modelId in KNOWN_MODEL_META) {
    return KNOWN_MODEL_META[modelId as KnownModelId].color;
  }
  return FALLBACK_COLORS[hashString(modelId) % FALLBACK_COLORS.length];
}

export function formatMetricValue(value: number | null, digits = 3): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return value.toFixed(digits);
}

export function formatSignedMetricValue(value: number | null, digits = 3): string {
  if (value === null || !Number.isFinite(value)) return '—';
  const prefix = value > 0 ? '+' : '';
  return `${prefix}${value.toFixed(digits)}`;
}

export function formatCountValue(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return value.toLocaleString();
}

export function formatLatencyValue(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return `${value.toFixed(1)} ms`;
}

export interface ValidationFailure {
  ok: false;
  errors: string[];
}

export interface ValidationSuccess {
  ok: true;
  report: BenchmarkReport;
}

export type ValidationResult = ValidationSuccess | ValidationFailure;

const VALID_DATA_MODES: readonly LabDataMode[] = ['synthetic', 'development', 'full'];
const VALID_EVAL_MODES: readonly LabEvaluationMode[] = ['full_catalog', 'sampled_negatives'];

function parseNullableFiniteNumber(
  raw: unknown,
  fieldPath: string,
  errors: string[],
  options?: { min?: number; max?: number },
): number | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (typeof raw !== 'number' || !Number.isFinite(raw)) {
    errors.push(`${fieldPath} 必须为有限数值或 null`);
    return null;
  }
  if (options?.min !== undefined && raw < options.min) {
    errors.push(`${fieldPath} 不能小于 ${options.min}`);
    return null;
  }
  if (options?.max !== undefined && raw > options.max) {
    errors.push(`${fieldPath} 不能大于 ${options.max}`);
    return null;
  }
  return raw;
}

function parseNullableNonNegativeInteger(
  raw: unknown,
  fieldPath: string,
  errors: string[],
): number | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (typeof raw !== 'number' || !Number.isInteger(raw) || raw < 0) {
    errors.push(`${fieldPath} 必须为非负整数或 null`);
    return null;
  }
  return raw;
}

export function validateBenchmarkReport(input: unknown): ValidationResult {
  const errors: string[] = [];

  if (input === null || typeof input !== 'object' || Array.isArray(input)) {
    return { ok: false, errors: ['报告根节点必须是 JSON 对象'] };
  }

  const obj = input as Record<string, unknown>;

  if (obj.schema_version !== SUPPORTED_SCHEMA_VERSION) {
    errors.push(
      `不支持的 schema_version: ${JSON.stringify(obj.schema_version)}（仅支持 "${SUPPORTED_SCHEMA_VERSION}"）`,
    );
  }

  if (typeof obj.dataset !== 'string' || !obj.dataset.trim()) {
    errors.push('dataset 必须为非空字符串');
  }

  if (typeof obj.run_id !== 'string' || !obj.run_id.trim()) {
    errors.push('run_id 必须为非空字符串');
  }

  if (!VALID_DATA_MODES.includes(obj.data_mode as LabDataMode)) {
    errors.push(`data_mode 必须为 ${VALID_DATA_MODES.join(' / ')}`);
  }

  if (!VALID_EVAL_MODES.includes(obj.evaluation_mode as LabEvaluationMode)) {
    errors.push(`evaluation_mode 必须为 ${VALID_EVAL_MODES.join(' / ')}`);
  }

  if (!Array.isArray(obj.results) || obj.results.length === 0) {
    errors.push('results 必须为非空数组');
  }

  const results: BenchmarkResultRow[] = [];
  const seenKeys = new Set<string>();

  if (Array.isArray(obj.results)) {
    obj.results.forEach((rawRow, idx) => {
      const prefix = `results[${idx}]`;
      if (rawRow === null || typeof rawRow !== 'object' || Array.isArray(rawRow)) {
        errors.push(`${prefix} 必须是对象`);
        return;
      }

      const row = rawRow as Record<string, unknown>;
      if (typeof row.model !== 'string' || !row.model.trim()) {
        errors.push(`${prefix}.model 必须为非空字符串`);
      }

      if (
        typeof row.feedback_budget !== 'number' ||
        !Number.isInteger(row.feedback_budget) ||
        row.feedback_budget < 0
      ) {
        errors.push(`${prefix}.feedback_budget 必须为非负整数`);
      }

      if (
        typeof row.n_users !== 'number' ||
        !Number.isInteger(row.n_users) ||
        row.n_users < 0
      ) {
        errors.push(`${prefix}.n_users 必须为非负整数`);
      }

      const model = typeof row.model === 'string' ? row.model.trim() : '';
      const budget = typeof row.feedback_budget === 'number' ? row.feedback_budget : -1;
      const comboKey = `${model}::${budget}`;
      if (model && budget >= 0) {
        if (seenKeys.has(comboKey)) {
          errors.push(`检测到重复条目：model="${model}", feedback_budget=${budget}`);
        } else {
          seenKeys.add(comboKey);
        }
      }

      const n_users = typeof row.n_users === 'number' && Number.isInteger(row.n_users) && row.n_users >= 0 ? row.n_users : 0;
      const n_labeled = parseNullableNonNegativeInteger(row.n_labeled, `${prefix}.n_labeled`, errors);
      const without_labels = parseNullableNonNegativeInteger(
        row.without_labels,
        `${prefix}.without_labels`,
        errors,
      );

      if (n_labeled !== null && n_labeled > n_users) {
        errors.push(`${prefix}.n_labeled 不能大于 n_users`);
      }
      if (without_labels !== null && without_labels > n_users) {
        errors.push(`${prefix}.without_labels 不能大于 n_users`);
      }
      if (n_labeled !== null && without_labels !== null && n_labeled + without_labels > n_users) {
        errors.push(`${prefix}.n_labeled + without_labels 不能大于 n_users`);
      }

      const ndcg_at_10 = parseNullableFiniteNumber(row.ndcg_at_10, `${prefix}.ndcg_at_10`, errors, { min: 0, max: 1 });
      const recall_at_10 = parseNullableFiniteNumber(row.recall_at_10, `${prefix}.recall_at_10`, errors, { min: 0, max: 1 });
      const hit_rate_at_10 = parseNullableFiniteNumber(row.hit_rate_at_10, `${prefix}.hit_rate_at_10`, errors, { min: 0, max: 1 });
      const coverage_at_10 = parseNullableFiniteNumber(row.coverage_at_10, `${prefix}.coverage_at_10`, errors, { min: 0, max: 1 });
      const diversity_at_10 = parseNullableFiniteNumber(row.diversity_at_10, `${prefix}.diversity_at_10`, errors, { min: 0, max: 1 });
      const latency_p50_ms = parseNullableFiniteNumber(row.latency_p50_ms, `${prefix}.latency_p50_ms`, errors, { min: 0 });
      const latency_p95_ms = parseNullableFiniteNumber(row.latency_p95_ms, `${prefix}.latency_p95_ms`, errors, { min: 0 });
      const ndcg_ci_low = parseNullableFiniteNumber(row.ndcg_ci_low, `${prefix}.ndcg_ci_low`, errors, { min: 0, max: 1 });
      const ndcg_ci_high = parseNullableFiniteNumber(row.ndcg_ci_high, `${prefix}.ndcg_ci_high`, errors, { min: 0, max: 1 });
      const ndcg_delta_vs_als = parseNullableFiniteNumber(
        row.ndcg_delta_vs_als,
        `${prefix}.ndcg_delta_vs_als`,
        errors,
        { min: -1, max: 1 },
      );
      const delta_ci_low = parseNullableFiniteNumber(
        row.delta_ci_low,
        `${prefix}.delta_ci_low`,
        errors,
        { min: -1, max: 1 },
      );
      const delta_ci_high = parseNullableFiniteNumber(
        row.delta_ci_high,
        `${prefix}.delta_ci_high`,
        errors,
        { min: -1, max: 1 },
      );

      if (ndcg_ci_low !== null && ndcg_ci_high !== null && ndcg_ci_low > ndcg_ci_high) {
        errors.push(`${prefix}.ndcg_ci_low 不能大于 ndcg_ci_high`);
      }

      if (delta_ci_low !== null && delta_ci_high !== null && delta_ci_low > delta_ci_high) {
        errors.push(`${prefix}.delta_ci_low 不能大于 delta_ci_high`);
      }

      if (latency_p50_ms !== null && latency_p95_ms !== null && latency_p50_ms > latency_p95_ms) {
        errors.push(`${prefix}.latency_p50_ms 不能大于 latency_p95_ms`);
      }

      results.push({
        model,
        feedback_budget: typeof row.feedback_budget === 'number' ? row.feedback_budget : 0,
        n_users,
        n_labeled,
        without_labels,
        ndcg_at_10,
        recall_at_10,
        hit_rate_at_10,
        coverage_at_10,
        diversity_at_10,
        latency_p50_ms,
        latency_p95_ms,
        ndcg_ci_low,
        ndcg_ci_high,
        ndcg_delta_vs_als,
        delta_ci_low,
        delta_ci_high,
      });
    });
  }

  if (errors.length > 0) {
    return { ok: false, errors };
  }

  return {
    ok: true,
    report: {
      schema_version: SUPPORTED_SCHEMA_VERSION,
      dataset: (obj.dataset as string).trim(),
      data_mode: obj.data_mode as LabDataMode,
      run_id: (obj.run_id as string).trim(),
      evaluation_mode: obj.evaluation_mode as LabEvaluationMode,
      results,
    },
  };
}

export function parseBenchmarkReportJson(rawText: string): ValidationResult {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    return { ok: false, errors: ['JSON 解析失败：请检查文件内容是否为合法 JSON'] };
  }
  return validateBenchmarkReport(parsed);
}

/**
 * Compute distinct user count summary without ever summing counts across model rows.
 */
function summarizeNumericField(values: Array<number | null>): string | null {
  const counts = Array.from(
    new Set(values.filter((v): v is number => v !== null && Number.isFinite(v))),
  ).sort((a, b) => a - b);
  if (counts.length === 0) return null;
  if (counts.length === 1) return counts[0].toLocaleString();
  return `${counts[0].toLocaleString()}–${counts[counts.length - 1].toLocaleString()}`;
}

export function summarizeUserPopulation(report: BenchmarkReport): string {
  return summarizeNumericField(report.results.map((r) => r.n_users)) ?? '0';
}

export function summarizeLabeledUsers(report: BenchmarkReport): string | null {
  return summarizeNumericField(report.results.map((r) => r.n_labeled));
}

export function summarizeUnlabeledUsers(report: BenchmarkReport): string | null {
  return summarizeNumericField(report.results.map((r) => r.without_labels));
}

export function hasLabelBreakdown(report: BenchmarkReport): boolean {
  return report.results.some((r) => r.n_labeled !== null || r.without_labels !== null);
}

export function hasDeltaVsAls(report: BenchmarkReport): boolean {
  return report.results.some(
    (r) =>
      r.ndcg_delta_vs_als !== null || r.delta_ci_low !== null || r.delta_ci_high !== null,
  );
}

export function getAvailableModels(report: BenchmarkReport): string[] {
  const seen = new Set<string>();
  const models: string[] = [];
  for (const row of report.results) {
    if (!seen.has(row.model)) {
      seen.add(row.model);
      models.push(row.model);
    }
  }
  return models;
}

export function getAvailableBudgets(report: BenchmarkReport): number[] {
  return Array.from(new Set(report.results.map((r) => r.feedback_budget))).sort((a, b) => a - b);
}

export function canCompareProtocols(
  base: BenchmarkReport,
  candidate: BenchmarkReport,
): { allowed: boolean; reason?: string } {
  if (base.evaluation_mode !== candidate.evaluation_mode) {
    return {
      allowed: false,
      reason: `评估协议不一致：当前为 ${base.evaluation_mode}，新报告为 ${candidate.evaluation_mode}，禁止混排比较。`,
    };
  }
  return { allowed: true };
}
