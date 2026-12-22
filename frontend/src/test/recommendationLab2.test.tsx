import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import {
  buildResourceSummary,
  canCompareProtocols,
  computeReferenceRatio,
  getModelColor,
  getModelLabel,
  validateBenchmarkReport,
  type BenchmarkResultRow,
} from '../lab/reportSchema';
import { SYNTHETIC_DEMO_REPORT } from '../lab/syntheticFixture';
import { buildResultsCsv } from '../lab/csvExport';
import { RecommendationLab } from '../components/lab/RecommendationLab';

function baseRow(overrides?: Partial<BenchmarkResultRow>): BenchmarkResultRow {
  return {
    model: 'als',
    feedback_budget: 5,
    n_users: 200,
    n_labeled: 184,
    without_labels: 16,
    ndcg_at_10: 0.16,
    recall_at_10: 0.22,
    hit_rate_at_10: 0.3,
    coverage_at_10: 0.35,
    diversity_at_10: 0.45,
    latency_p50_ms: 8.0,
    latency_p95_ms: 16.0,
    ndcg_ci_low: 0.14,
    ndcg_ci_high: 0.18,
    ndcg_delta_vs_als: null,
    delta_ci_low: null,
    delta_ci_high: null,
    model_family: 'collaborative',
    uses_population_interactions: true,
    training_seconds: 20,
    model_size_mb: 24,
    peak_memory_mb: 480,
    ndcg_delta_vs_reference: null,
    delta_vs_reference_ci_low: null,
    delta_vs_reference_ci_high: null,
    recall_at_50: null,
    recall_at_100: null,
    recall_at_200: null,
    hit_rate_at_50: null,
    hit_rate_at_100: null,
    hit_rate_at_200: null,
    oracle_ndcg_at_10_from_50: null,
    oracle_ndcg_at_10_from_100: null,
    oracle_ndcg_at_10_from_200: null,
    ...overrides,
  };
}

describe('Recommendation Lab 2.0 schema, models & scientific rules', () => {
  it('supports new model IDs with clear labels and stable colors', () => {
    expect(getModelLabel('als_tuned')).toBe('ALS (Tuned)');
    expect(getModelLabel('recvae')).toBe('RecVAE');
    expect(getModelLabel('semantic_embedding')).toBe('Semantic Embedding');
    expect(getModelLabel('tfidf_title_genres')).toBe('TF-IDF (Title+Genres)');
    expect(getModelColor('als')).not.toBe(getModelColor('als_tuned'));
    expect(getModelColor('recvae')).toBe(getModelColor('recvae'));
  });

  it('rejects invalid Phase 2.3A optional fields and negative CIs inversion', () => {
    const base = {
      schema_version: '1.0',
      dataset: 'MovieLens 32M',
      data_mode: 'development',
      run_id: 'r-23a',
      evaluation_mode: 'full_catalog',
      protocol_id: 'ml32m-v2',
      evaluation_split: 'validation',
      reference_model: 'als_tuned',
      results: [baseRow()],
    };

    expect(validateBenchmarkReport(base).ok).toBe(true);

    // Invalid model_family
    expect(
      validateBenchmarkReport({
        ...base,
        results: [baseRow({ model_family: 'magic' as unknown as 'hybrid' })],
      }).ok,
    ).toBe(false);

    // Non-boolean uses_population_interactions
    expect(
      validateBenchmarkReport({
        ...base,
        results: [baseRow({ uses_population_interactions: 'yes' as unknown as boolean })],
      }).ok,
    ).toBe(false);

    // Negative resource metric
    expect(
      validateBenchmarkReport({
        ...base,
        results: [baseRow({ training_seconds: -1 })],
      }).ok,
    ).toBe(false);
    expect(
      validateBenchmarkReport({
        ...base,
        results: [baseRow({ model_size_mb: -0.5 })],
      }).ok,
    ).toBe(false);
    expect(
      validateBenchmarkReport({
        ...base,
        results: [baseRow({ peak_memory_mb: -10 })],
      }).ok,
    ).toBe(false);

    // Inverted reference CI
    expect(
      validateBenchmarkReport({
        ...base,
        results: [
          baseRow({
            ndcg_delta_vs_reference: -0.02,
            delta_vs_reference_ci_low: 0.01,
            delta_vs_reference_ci_high: -0.04,
          }),
        ],
      }).ok,
    ).toBe(false);

    // Valid negative reference delta & CI spanning 0
    const negRes = validateBenchmarkReport({
      ...base,
      results: [
        baseRow({
          ndcg_delta_vs_reference: -0.024,
          delta_vs_reference_ci_low: -0.045,
          delta_vs_reference_ci_high: 0.004,
        }),
      ],
    });
    expect(negRes.ok).toBe(true);
    if (negRes.ok) {
      const csv = buildResultsCsv(negRes.report);
      expect(csv).toContain(',-0.024,-0.045,0.004,');
      expect(csv).not.toContain("'-0.024");
    }
  });

  it('never sums training_seconds across feedback budgets in resource summary', () => {
    const summary = buildResourceSummary(
      SYNTHETIC_DEMO_REPORT,
      new Set(['als_tuned', 'recvae']),
    );
    const alsTuned = summary.find((s) => s.model === 'als_tuned');
    const recvae = summary.find((s) => s.model === 'recvae');
    expect(alsTuned?.training_seconds).toBe(118.4);
    expect(recvae?.training_seconds).toBe(264.0);
  });

  it('guards reference ratio calculation for missing ref, zero ref score, and mismatched population', () => {
    const model = baseRow({ model: 'recvae', ndcg_at_10: 0.2, n_users: 200, n_labeled: 184 });

    // Missing reference row
    expect(computeReferenceRatio(model, undefined).ratio).toBeNull();

    // Zero reference score
    const zeroRef = baseRow({ model: 'als_tuned', ndcg_at_10: 0, n_users: 200, n_labeled: 184 });
    expect(computeReferenceRatio(model, zeroRef).ratio).toBeNull();
    expect(computeReferenceRatio(model, zeroRef).reason).toContain('为 0');

    // Mismatched population
    const diffUsers = baseRow({ model: 'als_tuned', ndcg_at_10: 0.16, n_users: 150, n_labeled: 140 });
    expect(computeReferenceRatio(model, diffUsers).ratio).toBeNull();

    const diffLabeled = baseRow({ model: 'als_tuned', ndcg_at_10: 0.16, n_users: 200, n_labeled: 170 });
    expect(computeReferenceRatio(model, diffLabeled).ratio).toBeNull();

    // Missing model score
    const nullModel = baseRow({ model: 'recvae', ndcg_at_10: null, n_users: 200, n_labeled: 184 });
    const validRef = baseRow({ model: 'als_tuned', ndcg_at_10: 0.16, n_users: 200, n_labeled: 184 });
    expect(computeReferenceRatio(nullModel, validRef).ratio).toBeNull();

    // Valid ratio
    expect(computeReferenceRatio(model, validRef).ratio).toBeCloseTo(1.25, 5);
  });

  it('blocks mixing validation vs test splits or different protocol_ids', () => {
    const valReport = { ...SYNTHETIC_DEMO_REPORT, evaluation_split: 'validation' };
    const testReport = { ...SYNTHETIC_DEMO_REPORT, evaluation_split: 'test' };
    expect(canCompareProtocols(valReport, testReport).allowed).toBe(false);

    const otherProto = { ...SYNTHETIC_DEMO_REPORT, protocol_id: 'other-proto' };
    expect(canCompareProtocols(valReport, otherProto).allowed).toBe(false);
  });

  it('renders validation notice, resource card, reference ratio, and family/population filtering', async () => {
    const user = userEvent.setup();
    render(
      <RecommendationLab
        onBackToDashboard={() => {}}
        initialReport={SYNTHETIC_DEMO_REPORT}
      />,
    );

    // Clear scientific labels
    expect(screen.getByTestId('lab-synthetic-banner')).toHaveTextContent(
      'Illustrative synthetic data — not measured recommendation performance.',
    );
    expect(screen.getByTestId('lab-validation-banner')).toHaveTextContent(
      'Validation split — not final test results.',
    );
    expect(screen.getByTestId('lab-reference-model')).toHaveTextContent('ALS (Tuned)');
    expect(screen.getByTestId('lab-resource-card')).toBeInTheDocument();

    // Reference comparison ratio at budget 5: recvae (0.196) / als_tuned (0.188) = 1.04×
    const refCard = screen.getByTestId('lab-reference-card');
    expect(within(refCard).getByTestId('lab-ref-row-recvae')).toHaveTextContent('1.04×');
    expect(within(refCard).getByTestId('lab-ref-row-recvae')).toHaveTextContent('+0.008');

    // Never conflates delta_vs_als with als_tuned
    const resultsTable = screen.getByTestId('lab-results-table');
    expect(within(resultsTable).getByText('ΔNDCG vs ALS')).toBeInTheDocument();
    expect(within(resultsTable).getByText('ΔNDCG vs ALS (Tuned)')).toBeInTheDocument();

    // Filter by Content family -> removes collaborative models (RecVAE, ALS, ALS (Tuned))
    await user.click(screen.getByTestId('lab-family-content'));
    expect(within(resultsTable).getAllByText('Semantic Embedding')).toHaveLength(5);
    expect(within(resultsTable).queryByText('RecVAE')).not.toBeInTheDocument();
    expect(within(resultsTable).queryByText('Popularity')).not.toBeInTheDocument();

    // Switch back to All, filter by uses_population_interactions = yes
    await user.click(screen.getByTestId('lab-family-all'));
    await user.click(screen.getByTestId('lab-pop-yes'));
    expect(within(resultsTable).getAllByText('RecVAE')).toHaveLength(5);
    expect(within(resultsTable).queryByText('Semantic Embedding')).not.toBeInTheDocument();
  });

  it('handles missing reference_model cleanly without reinterpreting delta_vs_als', () => {
    render(
      <RecommendationLab
        onBackToDashboard={() => {}}
        initialReport={{
          ...SYNTHETIC_DEMO_REPORT,
          reference_model: null,
          evaluation_split: 'test',
        }}
      />,
    );

    expect(screen.queryByTestId('lab-validation-banner')).not.toBeInTheDocument();
    expect(screen.getByTestId('lab-eval-split')).toHaveTextContent('Test (测试集)');
    expect(screen.getByTestId('lab-reference-missing')).toHaveTextContent('未声明');
    expect(screen.getByTestId('lab-reference-missing')).toHaveTextContent('delta_vs_als');
  });

  it('suppresses paired delta and CI in ReferenceComparisonCard when reference row is missing or populations differ', () => {
    render(
      <RecommendationLab
        onBackToDashboard={() => {}}
        initialReport={{
          ...SYNTHETIC_DEMO_REPORT,
          reference_model: 'als_tuned',
          results: [
            // Missing reference row at budget 5!
            baseRow({
              model: 'recvae',
              feedback_budget: 5,
              n_users: 200,
              n_labeled: 184,
              ndcg_at_10: 0.19,
              ndcg_delta_vs_reference: 0.012,
              delta_vs_reference_ci_low: -0.005,
              delta_vs_reference_ci_high: 0.029,
            }),
          ],
        }}
      />,
    );

    const missingRefRow = within(screen.getByTestId('lab-reference-card')).getByTestId(
      'lab-ref-row-recvae',
    );
    expect(missingRefRow).toHaveTextContent('参考模型在当前预算缺少记录');
    expect(missingRefRow).not.toHaveTextContent('+0.012');
    expect(missingRefRow).not.toHaveTextContent('[-0.005, +0.029]');
  });

  it('suppresses paired delta and CI when evaluation populations are incompatible', () => {
    render(
      <RecommendationLab
        onBackToDashboard={() => {}}
        initialReport={{
          ...SYNTHETIC_DEMO_REPORT,
          reference_model: 'als_tuned',
          results: [
            baseRow({
              model: 'als_tuned',
              feedback_budget: 5,
              n_users: 200,
              n_labeled: 184,
              ndcg_at_10: 0.18,
            }),
            baseRow({
              model: 'recvae',
              feedback_budget: 5,
              n_users: 200,
              n_labeled: 170, // incompatible labeled population!
              ndcg_at_10: 0.19,
              ndcg_delta_vs_reference: 0.01,
              delta_vs_reference_ci_low: -0.01,
              delta_vs_reference_ci_high: 0.03,
            }),
          ],
        }}
      />,
    );

    const mismatchRow = within(screen.getByTestId('lab-reference-card')).getByTestId(
      'lab-ref-row-recvae',
    );
    expect(mismatchRow).toHaveTextContent('有标签用户数不一致');
    expect(mismatchRow).not.toHaveTextContent('+0.010');
    expect(mismatchRow).not.toHaveTextContent('[-0.010, +0.030]');
  });

  it('suppresses ratio on zero reference score while keeping valid paired delta and CI', () => {
    render(
      <RecommendationLab
        onBackToDashboard={() => {}}
        initialReport={{
          ...SYNTHETIC_DEMO_REPORT,
          reference_model: 'als_tuned',
          results: [
            baseRow({
              model: 'als_tuned',
              feedback_budget: 5,
              n_users: 200,
              n_labeled: 184,
              ndcg_at_10: 0,
            }),
            baseRow({
              model: 'recvae',
              feedback_budget: 5,
              n_users: 200,
              n_labeled: 184,
              ndcg_at_10: 0.05,
              ndcg_delta_vs_reference: 0.05,
              delta_vs_reference_ci_low: 0.02,
              delta_vs_reference_ci_high: 0.08,
            }),
          ],
        }}
      />,
    );

    const zeroRefRow = within(screen.getByTestId('lab-reference-card')).getByTestId(
      'lab-ref-row-recvae',
    );
    // Ratio suppressed due to division by zero
    expect(zeroRefRow).toHaveTextContent('参考模型 NDCG@10 为 0，无法计算比值');
    expect(zeroRefRow).not.toHaveTextContent('×');
    // Paired delta and CI remain visible because difference against 0 is mathematically valid!
    expect(zeroRefRow).toHaveTextContent('+0.050');
    expect(zeroRefRow).toHaveTextContent('[+0.020, +0.080]');
  });
});
