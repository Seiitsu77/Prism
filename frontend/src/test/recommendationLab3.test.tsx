import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import {
  canCompareProtocols,
  computeOracleGap,
  getModelFamilyLabel,
  getPopulationInteractionLabel,
  validateBenchmarkReport,
  type BenchmarkResultRow,
} from '../lab/reportSchema';
import { buildResultsCsv, CSV_HEADERS } from '../lab/csvExport';
import { SYNTHETIC_DEMO_REPORT } from '../lab/syntheticFixture';
import { RecommendationLab } from '../components/lab/RecommendationLab';

function makeRow(overrides?: Partial<BenchmarkResultRow>): BenchmarkResultRow {
  return {
    model: 'als_tuned',
    feedback_budget: 5,
    n_users: 200,
    n_labeled: 184,
    without_labels: 16,
    ndcg_at_10: 0.18,
    recall_at_10: 0.24,
    hit_rate_at_10: 0.35,
    coverage_at_10: 0.39,
    diversity_at_10: 0.44,
    latency_p50_ms: 9.0,
    latency_p95_ms: 18.0,
    ndcg_ci_low: 0.16,
    ndcg_ci_high: 0.2,
    ndcg_delta_vs_als: null,
    delta_ci_low: null,
    delta_ci_high: null,
    model_family: 'collaborative',
    uses_population_interactions: true,
    training_seconds: 100,
    model_size_mb: 48,
    peak_memory_mb: 720,
    ndcg_delta_vs_reference: null,
    delta_vs_reference_ci_low: null,
    delta_vs_reference_ci_high: null,
    recall_at_50: 0.42,
    recall_at_100: 0.56,
    recall_at_200: 0.68,
    hit_rate_at_50: 0.55,
    hit_rate_at_100: 0.68,
    hit_rate_at_200: 0.77,
    oracle_ndcg_at_10_from_50: 0.27,
    oracle_ndcg_at_10_from_100: 0.32,
    oracle_ndcg_at_10_from_200: 0.37,
    ...overrides,
  };
}

describe('Phase 2.3B Recommendation Lab 3.0', () => {
  it('validates all 9 optional Phase 2.3B ratio fields and rejects invalid values', () => {
    const valid = {
      schema_version: '1.0',
      dataset: 'MovieLens 32M',
      data_mode: 'development',
      run_id: 'r-23b',
      evaluation_mode: 'full_catalog',
      protocol_id: 'phase_2_3b_v1',
      evaluation_split: 'validation',
      reference_model: 'als_tuned',
      results: [makeRow()],
    };
    expect(validateBenchmarkReport(valid).ok).toBe(true);

    // Reject out-of-range ratios (> 1 or < 0) and non-numbers
    expect(
      validateBenchmarkReport({ ...valid, results: [makeRow({ recall_at_50: 1.1 })] }).ok,
    ).toBe(false);
    expect(
      validateBenchmarkReport({ ...valid, results: [makeRow({ recall_at_100: -0.01 })] }).ok,
    ).toBe(false);
    expect(
      validateBenchmarkReport({ ...valid, results: [makeRow({ hit_rate_at_200: 1.5 })] }).ok,
    ).toBe(false);
    expect(
      validateBenchmarkReport({
        ...valid,
        results: [makeRow({ oracle_ndcg_at_10_from_50: -0.1 })],
      }).ok,
    ).toBe(false);
    expect(
      validateBenchmarkReport({
        ...valid,
        results: [makeRow({ oracle_ndcg_at_10_from_200: 'bad' as unknown as number })],
      }).ok,
    ).toBe(false);
  });

  it('preserves compatibility with legacy reports lacking Phase 2.3B diagnostic fields', () => {
    const legacy = {
      schema_version: '1.0',
      dataset: 'MovieLens 32M',
      data_mode: 'full',
      run_id: 'legacy-v1',
      evaluation_mode: 'full_catalog',
      results: [
        {
          model: 'popularity',
          feedback_budget: 5,
          n_users: 100,
          ndcg_at_10: 0.1,
          recall_at_10: 0.12,
          hit_rate_at_10: 0.2,
          coverage_at_10: 0.08,
          diversity_at_10: 0.3,
          latency_p50_ms: 1.5,
          latency_p95_ms: 3.0,
          ndcg_ci_low: null,
          ndcg_ci_high: null,
        },
      ],
    };

    const parsed = validateBenchmarkReport(legacy);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;

    expect(parsed.report.results[0].recall_at_50).toBeNull();
    expect(parsed.report.results[0].oracle_ndcg_at_10_from_200).toBeNull();

    render(<RecommendationLab onBackToDashboard={() => {}} initialReport={parsed.report} />);
    expect(screen.queryByTestId('lab-retrieval-card')).not.toBeInTheDocument();
    expect(screen.queryByTestId('lab-ranking-card')).not.toBeInTheDocument();
  });

  it('blocks mixing incompatible data_mode values (synthetic vs development vs full)', () => {
    const dev = { ...SYNTHETIC_DEMO_REPORT, data_mode: 'development' as const };
    const full = { ...SYNTHETIC_DEMO_REPORT, data_mode: 'full' as const };
    expect(canCompareProtocols(SYNTHETIC_DEMO_REPORT, dev).allowed).toBe(false);
    expect(canCompareProtocols(dev, full).allowed).toBe(false);
  });

  it('classifies unknown model IDs strictly by metadata rather than model name', () => {
    expect(getModelFamilyLabel(null)).toBe('Unknown');
    expect(getPopulationInteractionLabel(null)).toBe('Unknown');
    expect(getModelFamilyLabel('content')).toBe('Content-based');
    expect(getModelFamilyLabel('collaborative')).toBe('Collaborative filtering');
    expect(getPopulationInteractionLabel(true)).toBe('Uses population interactions');
    expect(getPopulationInteractionLabel(false)).toBe('No population interactions');

    const unknownModelReport = {
      ...SYNTHETIC_DEMO_REPORT,
      results: [
        makeRow({
          model: 'als_mystery_v9', // looks like ALS, but metadata is unknown!
          model_family: null,
          uses_population_interactions: null,
        }),
        makeRow({
          model: 'experimental_hybrid_x',
          model_family: 'hybrid',
          uses_population_interactions: true,
        }),
      ],
    };

    render(<RecommendationLab onBackToDashboard={() => {}} initialReport={unknownModelReport} />);
    const table = screen.getByTestId('lab-results-table');
    expect(table).toHaveTextContent('als_mystery_v9');
    expect(table).toHaveTextContent('Hybrid');
    expect(within(table).getAllByText('Unknown').length).toBeGreaterThanOrEqual(2);
  });

  it('renders Retrieval & Ranking Diagnostics panels with ANN distinction, Oracle caveat, and gap computation', async () => {
    const user = userEvent.setup();
    render(
      <RecommendationLab
        onBackToDashboard={() => {}}
        initialReport={SYNTHETIC_DEMO_REPORT}
      />,
    );

    // Retrieval Diagnostics
    const retrieval = screen.getByTestId('lab-retrieval-card');
    expect(retrieval).toHaveTextContent('Candidate Recall@K');
    expect(retrieval).toHaveTextContent('ANN 索引召回率');
    expect(within(retrieval).getByTestId('lab-retrieval-table')).toHaveTextContent('Recall@200');
    expect(within(retrieval).getByTestId('lab-retrieval-table')).toHaveTextContent('HitRate@200');

    // Switch pool cutoff selector and metric kind
    await user.click(within(retrieval).getByTestId('lab-retrieval-pool-100'));
    expect(within(retrieval).getByTestId('lab-retrieval-pool-100')).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await user.click(within(retrieval).getByRole('button', { name: 'HitRate@K' }));

    // Ranking Diagnostics
    const ranking = screen.getByTestId('lab-ranking-card');
    expect(ranking).toHaveTextContent('假设性上限说明');
    expect(ranking).toHaveTextContent('Oracle NDCG@10');
    expect(ranking).toHaveTextContent('绝不代表任何模型已实现的真实性能');

    // Oracle gap calculation check: als_tuned at budget 5 has actual 0.188, oracle200 0.362 -> +0.174
    const alsRow = SYNTHETIC_DEMO_REPORT.results.find(
      (r) => r.model === 'als_tuned' && r.feedback_budget === 5,
    )!;
    expect(computeOracleGap(alsRow, 200)).toBeCloseTo(0.174, 4);
    expect(within(ranking).getByTestId('lab-ranking-row-als_tuned')).toHaveTextContent('+0.174');

    // Switch Oracle pool to 50 -> gap updates to +0.085
    await user.click(within(ranking).getByTestId('lab-oracle-pool-50'));
    expect(within(ranking).getByTestId('lab-ranking-row-als_tuned')).toHaveTextContent('+0.085');
  });

  it('exports all 9 Phase 2.3B optional columns in CSV and preserves null as empty string', () => {
    expect(CSV_HEADERS).toContain('recall_at_50');
    expect(CSV_HEADERS).toContain('recall_at_100');
    expect(CSV_HEADERS).toContain('recall_at_200');
    expect(CSV_HEADERS).toContain('hit_rate_at_50');
    expect(CSV_HEADERS).toContain('hit_rate_at_100');
    expect(CSV_HEADERS).toContain('hit_rate_at_200');
    expect(CSV_HEADERS).toContain('oracle_ndcg_at_10_from_50');
    expect(CSV_HEADERS).toContain('oracle_ndcg_at_10_from_100');
    expect(CSV_HEADERS).toContain('oracle_ndcg_at_10_from_200');

    const report = {
      ...SYNTHETIC_DEMO_REPORT,
      results: [
        makeRow({
          recall_at_50: 0.42,
          recall_at_100: null,
          oracle_ndcg_at_10_from_200: 0.37,
        }),
      ],
    };
    const csv = buildResultsCsv(report);
    expect(csv).toContain(',0.24,0.42,,0.68,0.35,0.55,0.68,0.77,0.27,0.32,0.37,');
  });

  it('shows unavailable em-dash when retrieval or oracle diagnostics are null', () => {
    const partial = {
      ...SYNTHETIC_DEMO_REPORT,
      results: [
        makeRow({
          model: 'recvae',
          recall_at_50: null,
          recall_at_100: null,
          recall_at_200: 0.5,
          hit_rate_at_50: null,
          hit_rate_at_100: null,
          hit_rate_at_200: null,
          oracle_ndcg_at_10_from_50: null,
          oracle_ndcg_at_10_from_100: null,
          oracle_ndcg_at_10_from_200: null,
          ndcg_at_10: null,
        }),
      ],
    };
    render(<RecommendationLab onBackToDashboard={() => {}} initialReport={partial} />);
    const retrievalTable = screen.getByTestId('lab-retrieval-table');
    expect(retrievalTable).toHaveTextContent('0.500');
    expect(retrievalTable).toHaveTextContent('—');
    expect(retrievalTable).not.toHaveTextContent('0.000');
    expect(screen.queryByTestId('lab-ranking-card')).not.toBeInTheDocument();
  });
});
