export const SUPPORTED_SCHEMA_VERSION = '1.0' as const;

export type LabDataMode = 'synthetic' | 'development' | 'full';
export type LabEvaluationMode = 'full_catalog' | 'sampled_negatives';
export type ModelFamily = 'collaborative' | 'content' | 'popularity' | 'hybrid';

export type KnownModelId =
  | 'random'
  | 'popularity'
  | 'jaccard'
  | 'tfidf_genres'
  | 'tfidf_title_genres'
  | 'semantic_embedding'
  | 'als'
  | 'als_tuned'
  | 'recvae';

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
  /** Strictly compared against baseline ALS (never reinterpreted as tuned ALS). */
  ndcg_delta_vs_als: number | null;
  delta_ci_low: number | null;
  delta_ci_high: number | null;
  // Optional Phase 2.3A result-row fields
  model_family: ModelFamily | null;
  uses_population_interactions: boolean | null;
  training_seconds: number | null;
  model_size_mb: number | null;
  peak_memory_mb: number | null;
  ndcg_delta_vs_reference: number | null;
  delta_vs_reference_ci_low: number | null;
  delta_vs_reference_ci_high: number | null;
  // Optional Phase 2.3B retrieval & ranking diagnostics fields (nullable ratios in [0, 1])
  recall_at_50: number | null;
  recall_at_100: number | null;
  recall_at_200: number | null;
  hit_rate_at_50: number | null;
  hit_rate_at_100: number | null;
  hit_rate_at_200: number | null;
  oracle_ndcg_at_10_from_50: number | null;
  oracle_ndcg_at_10_from_100: number | null;
  oracle_ndcg_at_10_from_200: number | null;
}

export type CandidatePoolSize = 50 | 100 | 200;
export type RetrievalCutoff = 10 | 50 | 100 | 200;

export const RETRIEVAL_CUTOFFS: readonly RetrievalCutoff[] = [10, 50, 100, 200];
export const CANDIDATE_POOL_SIZES: readonly CandidatePoolSize[] = [50, 100, 200];

export interface BenchmarkReport {
  schema_version: typeof SUPPORTED_SCHEMA_VERSION;
  dataset: string;
  data_mode: LabDataMode;
  run_id: string;
  evaluation_mode: LabEvaluationMode;
  // Optional Phase 2.3A report-level fields
  protocol_id: string | null;
  evaluation_split: string | null;
  reference_model: string | null;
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

export const MODEL_FAMILY_LABELS: Record<ModelFamily, string> = {
  collaborative: 'Collaborative filtering',
  content: 'Content-based',
  popularity: 'Popularity',
  hybrid: 'Hybrid',
};

const KNOWN_MODEL_META: Readonly<Record<KnownModelId, { label: string; color: string }>> = {
  random: { label: 'Random', color: '#94a3b8' },
  popularity: { label: 'Popularity', color: '#f59e0b' },
  jaccard: { label: 'Jaccard', color: '#38bdf8' },
  tfidf_genres: { label: 'TF-IDF (Genres)', color: '#2dd4bf' },
  tfidf_title_genres: { label: 'TF-IDF (Title+Genres)', color: '#a78bfa' },
  semantic_embedding: { label: 'Semantic Embedding', color: '#60a5fa' },
  als: { label: 'ALS', color: '#f472b6' },
  als_tuned: { label: 'ALS (Tuned)', color: '#fb7185' },
  recvae: { label: 'RecVAE', color: '#34d399' },
};

const FALLBACK_COLORS = [
  '#818cf8',
  '#fb923c',
  '#a3e635',
  '#e879f9',
  '#fbbf24',
  '#22d3ee',
  '#f87171',
  '#38bdf8',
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

export function getModelFamilyLabel(family: ModelFamily | null): string {
  if (!family) return 'Unknown';
  return MODEL_FAMILY_LABELS[family];
}

export function getPopulationInteractionLabel(usesPopulation: boolean | null): string {
  if (usesPopulation === true) return 'Uses population interactions';
  if (usesPopulation === false) return 'No population interactions';
  return 'Unknown';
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

export function formatRatioValue(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return `${value.toFixed(2)}×`;
}

export function formatCountValue(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return value.toLocaleString();
}

export function formatLatencyValue(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return `${value.toFixed(1)} ms`;
}

export function formatResourceValue(value: number | null, unit: string): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return `${value.toFixed(value >= 100 ? 0 : 1)} ${unit}`;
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
const VALID_MODEL_FAMILIES: readonly ModelFamily[] = [
  'collaborative',
  'content',
  'popularity',
  'hybrid',
];

function parseNullableOptionalString(
  raw: unknown,
  fieldPath: string,
  errors: string[],
): string | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (typeof raw !== 'string' || !raw.trim()) {
    errors.push(`${fieldPath} 必须为非空字符串或 null`);
    return null;
  }
  return raw.trim();
}

function parseNullableBoolean(
  raw: unknown,
  fieldPath: string,
  errors: string[],
): boolean | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (typeof raw !== 'boolean') {
    errors.push(`${fieldPath} 必须为布尔值或 null`);
    return null;
  }
  return raw;
}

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

function parseNullableModelFamily(
  raw: unknown,
  fieldPath: string,
  errors: string[],
): ModelFamily | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (typeof raw !== 'string' || !VALID_MODEL_FAMILIES.includes(raw as ModelFamily)) {
    errors.push(`${fieldPath} 必须为 ${VALID_MODEL_FAMILIES.join(' / ')} 或 null`);
    return null;
  }
  return raw as ModelFamily;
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

  const protocol_id = parseNullableOptionalString(obj.protocol_id, 'protocol_id', errors);
  const evaluation_split = parseNullableOptionalString(
    obj.evaluation_split,
    'evaluation_split',
    errors,
  );
  const reference_model = parseNullableOptionalString(
    obj.reference_model,
    'reference_model',
    errors,
  );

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

      const n_users =
        typeof row.n_users === 'number' && Number.isInteger(row.n_users) && row.n_users >= 0
          ? row.n_users
          : 0;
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

      // Phase 2.3A optional fields
      const model_family = parseNullableModelFamily(row.model_family, `${prefix}.model_family`, errors);
      const uses_population_interactions = parseNullableBoolean(
        row.uses_population_interactions,
        `${prefix}.uses_population_interactions`,
        errors,
      );
      const training_seconds = parseNullableFiniteNumber(
        row.training_seconds,
        `${prefix}.training_seconds`,
        errors,
        { min: 0 },
      );
      const model_size_mb = parseNullableFiniteNumber(
        row.model_size_mb,
        `${prefix}.model_size_mb`,
        errors,
        { min: 0 },
      );
      const peak_memory_mb = parseNullableFiniteNumber(
        row.peak_memory_mb,
        `${prefix}.peak_memory_mb`,
        errors,
        { min: 0 },
      );
      const ndcg_delta_vs_reference = parseNullableFiniteNumber(
        row.ndcg_delta_vs_reference,
        `${prefix}.ndcg_delta_vs_reference`,
        errors,
        { min: -1, max: 1 },
      );
      const delta_vs_reference_ci_low = parseNullableFiniteNumber(
        row.delta_vs_reference_ci_low,
        `${prefix}.delta_vs_reference_ci_low`,
        errors,
        { min: -1, max: 1 },
      );
      const delta_vs_reference_ci_high = parseNullableFiniteNumber(
        row.delta_vs_reference_ci_high,
        `${prefix}.delta_vs_reference_ci_high`,
        errors,
        { min: -1, max: 1 },
      );

      if (
        delta_vs_reference_ci_low !== null &&
        delta_vs_reference_ci_high !== null &&
        delta_vs_reference_ci_low > delta_vs_reference_ci_high
      ) {
        errors.push(`${prefix}.delta_vs_reference_ci_low 不能大于 delta_vs_reference_ci_high`);
      }

      // Phase 2.3B optional retrieval & ranking diagnostics fields
      const recall_at_50 = parseNullableFiniteNumber(row.recall_at_50, `${prefix}.recall_at_50`, errors, { min: 0, max: 1 });
      const recall_at_100 = parseNullableFiniteNumber(row.recall_at_100, `${prefix}.recall_at_100`, errors, { min: 0, max: 1 });
      const recall_at_200 = parseNullableFiniteNumber(row.recall_at_200, `${prefix}.recall_at_200`, errors, { min: 0, max: 1 });
      const hit_rate_at_50 = parseNullableFiniteNumber(row.hit_rate_at_50, `${prefix}.hit_rate_at_50`, errors, { min: 0, max: 1 });
      const hit_rate_at_100 = parseNullableFiniteNumber(row.hit_rate_at_100, `${prefix}.hit_rate_at_100`, errors, { min: 0, max: 1 });
      const hit_rate_at_200 = parseNullableFiniteNumber(row.hit_rate_at_200, `${prefix}.hit_rate_at_200`, errors, { min: 0, max: 1 });
      const oracle_ndcg_at_10_from_50 = parseNullableFiniteNumber(
        row.oracle_ndcg_at_10_from_50,
        `${prefix}.oracle_ndcg_at_10_from_50`,
        errors,
        { min: 0, max: 1 },
      );
      const oracle_ndcg_at_10_from_100 = parseNullableFiniteNumber(
        row.oracle_ndcg_at_10_from_100,
        `${prefix}.oracle_ndcg_at_10_from_100`,
        errors,
        { min: 0, max: 1 },
      );
      const oracle_ndcg_at_10_from_200 = parseNullableFiniteNumber(
        row.oracle_ndcg_at_10_from_200,
        `${prefix}.oracle_ndcg_at_10_from_200`,
        errors,
        { min: 0, max: 1 },
      );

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
        model_family,
        uses_population_interactions,
        training_seconds,
        model_size_mb,
        peak_memory_mb,
        ndcg_delta_vs_reference,
        delta_vs_reference_ci_low,
        delta_vs_reference_ci_high,
        recall_at_50,
        recall_at_100,
        recall_at_200,
        hit_rate_at_50,
        hit_rate_at_100,
        hit_rate_at_200,
        oracle_ndcg_at_10_from_50,
        oracle_ndcg_at_10_from_100,
        oracle_ndcg_at_10_from_200,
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
      protocol_id,
      evaluation_split,
      reference_model,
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

export function hasDeltaVsReference(report: BenchmarkReport): boolean {
  return report.results.some(
    (r) =>
      r.ndcg_delta_vs_reference !== null ||
      r.delta_vs_reference_ci_low !== null ||
      r.delta_vs_reference_ci_high !== null,
  );
}

export function hasModelFamilyMetadata(report: BenchmarkReport): boolean {
  return report.results.some((r) => r.model_family !== null);
}

export function hasPopulationFlagMetadata(report: BenchmarkReport): boolean {
  return report.results.some((r) => r.uses_population_interactions !== null);
}

export function hasResourceMetrics(report: BenchmarkReport): boolean {
  return report.results.some(
    (r) =>
      r.training_seconds !== null || r.model_size_mb !== null || r.peak_memory_mb !== null,
  );
}

export function hasRetrievalDiagnostics(report: BenchmarkReport): boolean {
  return report.results.some(
    (r) =>
      r.recall_at_50 !== null ||
      r.recall_at_100 !== null ||
      r.recall_at_200 !== null ||
      r.hit_rate_at_50 !== null ||
      r.hit_rate_at_100 !== null ||
      r.hit_rate_at_200 !== null,
  );
}

export function hasRankingDiagnostics(report: BenchmarkReport): boolean {
  return report.results.some(
    (r) =>
      r.oracle_ndcg_at_10_from_50 !== null ||
      r.oracle_ndcg_at_10_from_100 !== null ||
      r.oracle_ndcg_at_10_from_200 !== null,
  );
}

export function getRecallAtCutoff(row: BenchmarkResultRow, cutoff: RetrievalCutoff): number | null {
  if (cutoff === 10) return row.recall_at_10;
  if (cutoff === 50) return row.recall_at_50;
  if (cutoff === 100) return row.recall_at_100;
  return row.recall_at_200;
}

export function getHitRateAtCutoff(row: BenchmarkResultRow, cutoff: RetrievalCutoff): number | null {
  if (cutoff === 10) return row.hit_rate_at_10;
  if (cutoff === 50) return row.hit_rate_at_50;
  if (cutoff === 100) return row.hit_rate_at_100;
  return row.hit_rate_at_200;
}

export function getOracleNdcgForPool(
  row: BenchmarkResultRow,
  poolSize: CandidatePoolSize,
): number | null {
  if (poolSize === 50) return row.oracle_ndcg_at_10_from_50;
  if (poolSize === 100) return row.oracle_ndcg_at_10_from_100;
  return row.oracle_ndcg_at_10_from_200;
}

export function computeOracleGap(
  row: BenchmarkResultRow,
  poolSize: CandidatePoolSize,
): number | null {
  const oracle = getOracleNdcgForPool(row, poolSize);
  if (oracle === null || row.ndcg_at_10 === null) return null;
  return Number((oracle - row.ndcg_at_10).toFixed(4));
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

export function getModelMetaMap(
  report: BenchmarkReport,
): Map<string, { family: ModelFamily | null; usesPopulation: boolean | null }> {
  const map = new Map<string, { family: ModelFamily | null; usesPopulation: boolean | null }>();
  for (const row of report.results) {
    if (!map.has(row.model)) {
      map.set(row.model, {
        family: row.model_family,
        usesPopulation: row.uses_population_interactions,
      });
    } else {
      const existing = map.get(row.model)!;
      if (existing.family === null && row.model_family !== null) {
        existing.family = row.model_family;
      }
      if (existing.usesPopulation === null && row.uses_population_interactions !== null) {
        existing.usesPopulation = row.uses_population_interactions;
      }
    }
  }
  return map;
}

export interface ResourceModelRow {
  model: string;
  label: string;
  color: string;
  training_seconds: number | null;
  model_size_mb: number | null;
  peak_memory_mb: number | null;
}

/**
 * Deduplicate resource measurements to ONE entry per model.
 * Never sums training_seconds, model_size_mb, or peak_memory_mb across feedback budgets.
 */
export function buildResourceSummary(
  report: BenchmarkReport,
  visibleModels: ReadonlySet<string>,
): ResourceModelRow[] {
  const byModel = new Map<string, ResourceModelRow>();
  for (const row of report.results) {
    if (!visibleModels.has(row.model)) continue;
    const existing = byModel.get(row.model);
    if (!existing) {
      byModel.set(row.model, {
        model: row.model,
        label: getModelLabel(row.model),
        color: getModelColor(row.model),
        training_seconds: row.training_seconds,
        model_size_mb: row.model_size_mb,
        peak_memory_mb: row.peak_memory_mb,
      });
      continue;
    }
    if (existing.training_seconds === null && row.training_seconds !== null) {
      existing.training_seconds = row.training_seconds;
    }
    if (existing.model_size_mb === null && row.model_size_mb !== null) {
      existing.model_size_mb = row.model_size_mb;
    }
    if (existing.peak_memory_mb === null && row.peak_memory_mb !== null) {
      existing.peak_memory_mb = row.peak_memory_mb;
    }
  }
  return Array.from(byModel.values());
}

export interface ReferenceComparabilityResult {
  comparable: boolean;
  reason?: string;
}

/**
 * Shared population compatibility check reused across ReferenceComparisonCard,
 * RetrievalDiagnosticsCard, and RankingDiagnosticsCard.
 * Matches when n_users are equal and, if both rows provide n_labeled, n_labeled are equal.
 */
export function checkPopulationMatch(
  row: BenchmarkResultRow,
  baselineRow: BenchmarkResultRow,
): ReferenceComparabilityResult {
  if (row.n_users !== baselineRow.n_users) {
    return { comparable: false, reason: '评估总人数不一致，不展示比较指标' };
  }
  if (
    row.n_labeled !== null &&
    baselineRow.n_labeled !== null &&
    row.n_labeled !== baselineRow.n_labeled
  ) {
    return { comparable: false, reason: '有标签用户数不一致，不展示比较指标' };
  }
  return { comparable: true };
}

/**
 * Determine whether a row is comparable to the reference row at the same budget
 * in the same report (reference present and evaluation populations compatible).
 */
export function checkReferenceComparability(
  row: BenchmarkResultRow,
  referenceRow: BenchmarkResultRow | undefined,
): ReferenceComparabilityResult {
  if (!referenceRow) {
    return { comparable: false, reason: '参考模型在当前预算缺少记录' };
  }
  return checkPopulationMatch(row, referenceRow);
}

export interface PopulationGroup {
  key: string;
  n_users: number;
  n_labeled: number | null;
  label: string;
  rows: BenchmarkResultRow[];
  matchesReference: boolean;
  mismatchReason?: string;
}

export interface PopulationPartition {
  hasPopulationMismatch: boolean;
  referenceModel: string | null;
  referenceRow: BenchmarkResultRow | undefined;
  referenceMissing: boolean;
  groups: PopulationGroup[];
  warningMessage: string | null;
}

function formatPopulationLabel(nUsers: number, nLabeled: number | null): string {
  return nLabeled !== null
    ? `n_users = ${nUsers.toLocaleString()}, n_labeled = ${nLabeled.toLocaleString()}`
    : `n_users = ${nUsers.toLocaleString()}`;
}

/**
 * Partition visible rows at a single feedback budget into compatible evaluation populations.
 * Never treats rows with conflicting n_users or n_labeled as directly comparable.
 */
export function partitionRowsByPopulation(
  allRowsAtBudget: readonly BenchmarkResultRow[],
  visibleRowsAtBudget: readonly BenchmarkResultRow[],
  referenceModel: string | null | undefined,
): PopulationPartition {
  const normalizedRef = referenceModel ?? null;
  const referenceRow = normalizedRef
    ? allRowsAtBudget.find((row) => row.model === normalizedRef)
    : undefined;
  const referenceMissing = Boolean(normalizedRef && !referenceRow);

  // Detect any pairwise population contradiction among visible rows or against the reference row.
  let hasPopulationMismatch = false;
  let mismatchKind: 'n_users' | 'n_labeled' | 'both' | null = null;
  const recordMismatch = (reason: string | undefined) => {
    hasPopulationMismatch = true;
    if (reason?.includes('评估总人数')) {
      mismatchKind = mismatchKind === 'n_labeled' || mismatchKind === 'both' ? 'both' : 'n_users';
    } else if (reason?.includes('有标签用户数')) {
      mismatchKind = mismatchKind === 'n_users' || mismatchKind === 'both' ? 'both' : 'n_labeled';
    }
  };

  for (let i = 0; i < visibleRowsAtBudget.length; i += 1) {
    const rowA = visibleRowsAtBudget[i];
    if (referenceRow) {
      const refCheck = checkPopulationMatch(rowA, referenceRow);
      if (!refCheck.comparable) {
        recordMismatch(refCheck.reason);
      }
    }
    for (let j = i + 1; j < visibleRowsAtBudget.length; j += 1) {
      const pairCheck = checkPopulationMatch(rowA, visibleRowsAtBudget[j]);
      if (!pairCheck.comparable) {
        recordMismatch(pairCheck.reason);
      }
    }
  }

  // Only split into separate population groups when an actual conflict exists so
  // legacy reports mixing null and non-null n_labeled on the same n_users stay unified.
  if (!hasPopulationMismatch) {
    const first = visibleRowsAtBudget[0];
    const singleGroup: PopulationGroup[] =
      visibleRowsAtBudget.length === 0
        ? []
        : [
            {
              key: first ? `${first.n_users}::${first.n_labeled ?? 'na'}` : 'empty',
              n_users: first.n_users,
              n_labeled: first.n_labeled,
              label: formatPopulationLabel(first.n_users, first.n_labeled),
              rows: [...visibleRowsAtBudget],
              matchesReference: Boolean(
                referenceRow &&
                  visibleRowsAtBudget.every((r) => checkPopulationMatch(r, referenceRow).comparable),
              ),
            },
          ];

    return {
      hasPopulationMismatch: false,
      referenceModel: normalizedRef,
      referenceRow,
      referenceMissing,
      groups: singleGroup,
      warningMessage: null,
    };
  }

  const groupMap = new Map<string, PopulationGroup>();
  for (const row of visibleRowsAtBudget) {
    const key = `${row.n_users}::${row.n_labeled ?? 'na'}`;
    let group = groupMap.get(key);
    if (!group) {
      const refCheck = referenceRow ? checkPopulationMatch(row, referenceRow) : null;
      group = {
        key,
        n_users: row.n_users,
        n_labeled: row.n_labeled,
        label: formatPopulationLabel(row.n_users, row.n_labeled),
        rows: [],
        matchesReference: Boolean(refCheck?.comparable),
        mismatchReason: refCheck && !refCheck.comparable ? refCheck.reason : undefined,
      };
      groupMap.set(key, group);
    }
    group.rows.push(row);
  }

  const groups = Array.from(groupMap.values()).sort((a, b) => {
    if (a.matchesReference !== b.matchesReference) {
      return a.matchesReference ? -1 : 1;
    }
    if (a.n_users !== b.n_users) return a.n_users - b.n_users;
    return (a.n_labeled ?? -1) - (b.n_labeled ?? -1);
  });

  const detail =
    mismatchKind === 'both'
      ? '评估总人数（n_users）与有标签用户数（n_labeled）均存在差异'
      : mismatchKind === 'n_labeled'
        ? '有标签用户数（n_labeled）存在差异'
        : '评估总人数（n_users）存在差异';

  const warningMessage = `检测到当前预算存在不兼容的评估人群（${detail}）。已按人群拆分为 ${groups.length} 个独立视图以供单独查看，禁止直接横向比较不同人群的指标。`;

  return {
    hasPopulationMismatch: true,
    referenceModel: normalizedRef,
    referenceRow,
    referenceMissing,
    groups,
    warningMessage,
  };
}

export interface ReferenceRatioResult {
  ratio: number | null;
  reason?: string;
}

/**
 * Calculate model NDCG@10 / reference NDCG@10 ONLY when:
 * - reference model row exists at the same feedback budget in the same report
 * - evaluation populations match (n_users and, when both provided, n_labeled)
 * - both NDCG@10 values are non-null and reference NDCG@10 > 0
 */
export function computeReferenceRatio(
  row: BenchmarkResultRow,
  referenceRow: BenchmarkResultRow | undefined,
): ReferenceRatioResult {
  const comparability = checkReferenceComparability(row, referenceRow);
  if (!comparability.comparable || !referenceRow) {
    return { ratio: null, reason: comparability.reason };
  }
  if (referenceRow.ndcg_at_10 === null) {
    return { ratio: null, reason: '参考模型 NDCG@10 缺失' };
  }
  if (referenceRow.ndcg_at_10 <= 0) {
    return { ratio: null, reason: '参考模型 NDCG@10 为 0，无法计算比值' };
  }
  if (row.ndcg_at_10 === null) {
    return { ratio: null, reason: '当前模型 NDCG@10 缺失' };
  }
  return { ratio: row.ndcg_at_10 / referenceRow.ndcg_at_10 };
}

export function canCompareProtocols(
  base: BenchmarkReport,
  candidate: BenchmarkReport,
): { allowed: boolean; reason?: string } {
  if (base.data_mode !== candidate.data_mode) {
    return {
      allowed: false,
      reason: `数据模式不一致：当前为 ${base.data_mode}，新报告为 ${candidate.data_mode}，禁止混排比较。`,
    };
  }
  if (base.evaluation_mode !== candidate.evaluation_mode) {
    return {
      allowed: false,
      reason: `评估协议不一致：当前为 ${base.evaluation_mode}，新报告为 ${candidate.evaluation_mode}，禁止混排比较。`,
    };
  }
  if (
    base.evaluation_split &&
    candidate.evaluation_split &&
    base.evaluation_split !== candidate.evaluation_split
  ) {
    return {
      allowed: false,
      reason: `评估划分不一致：当前为 ${base.evaluation_split}，新报告为 ${candidate.evaluation_split}，禁止将验证集与测试集混排比较。`,
    };
  }
  if (base.protocol_id && candidate.protocol_id && base.protocol_id !== candidate.protocol_id) {
    return {
      allowed: false,
      reason: `实验协议 ID 不一致：当前为 ${base.protocol_id}，新报告为 ${candidate.protocol_id}，禁止混排比较。`,
    };
  }
  return { allowed: true };
}
