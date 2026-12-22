import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';
import {
  canCompareProtocols,
  parseBenchmarkReportJson,
  summarizeUserPopulation,
  validateBenchmarkReport,
} from '../lab/reportSchema';
import { buildResultsCsv } from '../lab/csvExport';
import { SYNTHETIC_DEMO_REPORT } from '../lab/syntheticFixture';
import { RecommendationLab } from '../components/lab/RecommendationLab';

function makeValidReport(overrides?: Record<string, unknown>) {
  return {
    schema_version: '1.0',
    dataset: 'MovieLens 32M',
    data_mode: 'development',
    run_id: 'run-dev-01',
    evaluation_mode: 'full_catalog',
    results: [
      {
        model: 'popularity',
        feedback_budget: 5,
        n_users: 500,
        ndcg_at_10: 0.12,
        recall_at_10: 0.18,
        hit_rate_at_10: 0.25,
        coverage_at_10: 0.08,
        diversity_at_10: 0.35,
        latency_p50_ms: 2.1,
        latency_p95_ms: 4.5,
        ndcg_ci_low: 0.1,
        ndcg_ci_high: 0.14,
      },
      {
        model: 'custom_reranker_v2',
        feedback_budget: 5,
        n_users: 500,
        ndcg_at_10: null,
        recall_at_10: null,
        hit_rate_at_10: null,
        coverage_at_10: null,
        diversity_at_10: null,
        latency_p50_ms: 3.0,
        latency_p95_ms: 7.2,
        ndcg_ci_low: null,
        ndcg_ci_high: null,
      },
    ],
    ...overrides,
  };
}

describe('Recommendation Lab schema validation & CSV export', () => {
  it('accepts valid report including unknown model identifiers and null metrics', () => {
    const result = validateBenchmarkReport(makeValidReport());
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.report.results[1].model).toBe('custom_reranker_v2');
      expect(result.report.results[1].ndcg_at_10).toBeNull();
      // Never sum n_users across model rows
      expect(summarizeUserPopulation(result.report)).toBe('500');
    }
  });

  it('rejects invalid JSON', () => {
    const result = parseBenchmarkReportJson('{ broken json');
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.errors[0]).toContain('JSON 解析失败');
    }
  });

  it('rejects unsupported schema versions, invalid modes, out-of-range metrics, inverted CIs, and duplicate rows', () => {
    expect(validateBenchmarkReport(makeValidReport({ schema_version: '2.0' })).ok).toBe(false);
    expect(validateBenchmarkReport(makeValidReport({ data_mode: 'prod' })).ok).toBe(false);
    expect(validateBenchmarkReport(makeValidReport({ evaluation_mode: 'random_mix' })).ok).toBe(false);
    expect(validateBenchmarkReport(makeValidReport({ results: [] })).ok).toBe(false);

    const outOfRange = makeValidReport();
    outOfRange.results[0].ndcg_at_10 = 1.5;
    expect(validateBenchmarkReport(outOfRange).ok).toBe(false);

    const invertedCi = makeValidReport();
    invertedCi.results[0].ndcg_ci_low = 0.25;
    invertedCi.results[0].ndcg_ci_high = 0.1;
    expect(validateBenchmarkReport(invertedCi).ok).toBe(false);

    const invertedLatency = makeValidReport();
    invertedLatency.results[0].latency_p50_ms = 9.0;
    invertedLatency.results[0].latency_p95_ms = 2.0;
    expect(validateBenchmarkReport(invertedLatency).ok).toBe(false);

    const duplicated = makeValidReport();
    duplicated.results.push({ ...duplicated.results[0] });
    expect(validateBenchmarkReport(duplicated).ok).toBe(false);
  });

  it('prevents mixing full_catalog and sampled_negatives protocols', () => {
    const full = validateBenchmarkReport(makeValidReport({ evaluation_mode: 'full_catalog' }));
    const sampled = validateBenchmarkReport(
      makeValidReport({ evaluation_mode: 'sampled_negatives' }),
    );
    expect(full.ok && sampled.ok).toBe(true);
    if (full.ok && sampled.ok) {
      expect(canCompareProtocols(full.report, sampled.report).allowed).toBe(false);
      expect(canCompareProtocols(full.report, full.report).allowed).toBe(true);
    }
  });

  it('exports CSV preserving null as empty strings (never 0) and guarding formula injection', () => {
    const validated = validateBenchmarkReport(
      makeValidReport({ run_id: '=cmd|calc', dataset: 'MovieLens, 32M' }),
    );
    expect(validated.ok).toBe(true);
    if (!validated.ok) return;

    const csv = buildResultsCsv(validated.report);
    const lines = csv.split('\r\n');
    expect(lines).toHaveLength(3);
    // Formula prefix escaped with leading apostrophe & comma quoted
    expect(lines[1]).toContain(",'=cmd|calc,");
    expect(lines[1]).toContain('"MovieLens, 32M"');
    // Null metrics on row 2 (n_labeled, without_labels, ndcg, ci_low, ci_high, delta_als, ci_low, ci_high, delta_ref, ci_low, ci_high, recall, hit, cov, div) remain empty strings, NOT zeros!
    expect(lines[2]).toContain('custom_reranker_v2,,,5,500,,,,,,,,,,,,,,,,3,7.2');
  });

  it('supports backward-compatible schema 1.0 reports without optional label or delta fields', () => {
    const legacy = makeValidReport();
    const res = validateBenchmarkReport(legacy);
    expect(res.ok).toBe(true);
    if (!res.ok) return;

    expect(res.report.results[0].n_labeled).toBeNull();
    expect(res.report.results[0].without_labels).toBeNull();
    expect(res.report.results[0].ndcg_delta_vs_als).toBeNull();
    expect(res.report.results[0].delta_ci_low).toBeNull();
    expect(res.report.results[0].delta_ci_high).toBeNull();

    render(<RecommendationLab onBackToDashboard={() => {}} initialReport={res.report} />);
    expect(screen.queryByTestId('lab-labeled-count')).not.toBeInTheDocument();
    expect(screen.queryByTestId('lab-unlabeled-count')).not.toBeInTheDocument();
    expect(screen.queryByTestId('lab-delta-card')).not.toBeInTheDocument();
    expect(
      within(screen.getByTestId('lab-results-table')).queryByText('ΔNDCG vs ALS'),
    ).not.toBeInTheDocument();
  });

  it('supports negative paired deltas, validates label/delta bounds, and exports negative numbers cleanly in CSV', () => {
    const withOptionals = makeValidReport({
      results: [
        {
          model: 'popularity',
          feedback_budget: 5,
          n_users: 500,
          n_labeled: 460,
          without_labels: 40,
          ndcg_at_10: 0.12,
          recall_at_10: 0.18,
          hit_rate_at_10: 0.25,
          coverage_at_10: 0.08,
          diversity_at_10: 0.35,
          latency_p50_ms: 2.1,
          latency_p95_ms: 4.5,
          ndcg_ci_low: 0.1,
          ndcg_ci_high: 0.14,
          ndcg_delta_vs_als: -0.042,
          delta_ci_low: -0.068,
          delta_ci_high: 0.005,
        },
        {
          model: 'als',
          feedback_budget: 5,
          n_users: 500,
          n_labeled: 460,
          without_labels: 40,
          ndcg_at_10: 0.162,
          recall_at_10: 0.22,
          hit_rate_at_10: 0.31,
          coverage_at_10: 0.4,
          diversity_at_10: 0.45,
          latency_p50_ms: 9.0,
          latency_p95_ms: 18.0,
          ndcg_ci_low: 0.14,
          ndcg_ci_high: 0.185,
          ndcg_delta_vs_als: null,
          delta_ci_low: null,
          delta_ci_high: null,
        },
      ],
    });

    const validRes = validateBenchmarkReport(withOptionals);
    expect(validRes.ok).toBe(true);
    if (!validRes.ok) return;

    // CSV must export negative numbers as raw numbers (-0.042), NOT formula-prefixed '-0.042!
    const csv = buildResultsCsv(validRes.report);
    expect(csv).toContain(',-0.042,-0.068,0.005,');
    expect(csv).not.toContain("'-0.042");
    expect(csv).toContain(',500,460,40,');

    // UI distinguishes n_users, n_labeled, without_labels, and shows paired delta card + table values
    render(<RecommendationLab onBackToDashboard={() => {}} initialReport={validRes.report} />);
    expect(screen.getByTestId('lab-user-count')).toHaveTextContent('500');
    expect(screen.getByTestId('lab-labeled-count')).toHaveTextContent('460');
    expect(screen.getByTestId('lab-unlabeled-count')).toHaveTextContent('40');
    expect(screen.getByTestId('lab-delta-card')).toBeInTheDocument();
    const table = screen.getByTestId('lab-results-table');
    expect(table).toHaveTextContent('-0.042');
    expect(table).toHaveTextContent('[-0.068, +0.005]');

    // Validation rejections
    const labeledExceeds = makeValidReport();
    Object.assign(labeledExceeds.results[0], { n_labeled: 501 });
    expect(validateBenchmarkReport(labeledExceeds).ok).toBe(false);

    const sumExceeds = makeValidReport();
    Object.assign(sumExceeds.results[0], { n_labeled: 400, without_labels: 150 });
    expect(validateBenchmarkReport(sumExceeds).ok).toBe(false);

    const badDeltaRange = makeValidReport();
    Object.assign(badDeltaRange.results[0], { ndcg_delta_vs_als: -1.2 });
    expect(validateBenchmarkReport(badDeltaRange).ok).toBe(false);

    const invertedDeltaCi = makeValidReport();
    Object.assign(invertedDeltaCi.results[0], { delta_ci_low: 0.05, delta_ci_high: -0.02 });
    expect(validateBenchmarkReport(invertedDeltaCi).ok).toBe(false);

    const nonIntLabeled = makeValidReport();
    Object.assign(nonIntLabeled.results[0], { n_labeled: 12.5 });
    expect(validateBenchmarkReport(nonIntLabeled).ok).toBe(false);
  });
});

describe('Recommendation Lab UI & feature flag', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('keeps Recommendation Lab hidden when disabled by default', async () => {
    const client = new PrismApiClient({
      mode: 'mock',
      mockServer: new PrismMockServer({ persist: false, delayMs: 0 }),
    });
    render(<App client={client} enableRecommendationLab={false} />);
    await screen.findByTestId('empty-state');
    expect(screen.queryByTestId('open-lab-btn')).not.toBeInTheDocument();
  });

  it('opens Lab without unmounting assistant or interrupting active session state', async () => {
    const user = userEvent.setup();
    const client = new PrismApiClient({
      mode: 'mock',
      mockServer: new PrismMockServer({ persist: false, delayMs: 0 }),
    });
    render(<App client={client} enableRecommendationLab />);
    await screen.findByTestId('empty-state');

    const assistant = screen.getByTestId('assistant-panel');
    await user.type(
      within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }),
      '想看心理博弈类动漫，最多12集',
    );
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();

    // Open Recommendation Lab
    await user.click(screen.getByTestId('open-lab-btn'));
    expect(await screen.findByTestId('recommendation-lab')).toBeInTheDocument();

    // Return to dashboard: session card AND assistant conversation are preserved!
    await user.click(screen.getByTestId('lab-back-btn'));
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    expect(within(screen.getByTestId('assistant-panel')).getByText('试试《纸上迷宫》。')).toBeInTheDocument();
  });

  it('imports valid JSON, rejects invalid JSON, blocks protocol mismatch, toggles models, and shows synthetic notice', async () => {
    const user = userEvent.setup();
    render(<RecommendationLab onBackToDashboard={() => {}} />);

    expect(screen.getByTestId('lab-empty-state')).toBeInTheDocument();

    // Load synthetic fixture -> persistent mandatory notice MUST appear
    await user.click(screen.getByRole('button', { name: '加载合成演示报告' }));
    expect(await screen.findByTestId('lab-synthetic-banner')).toHaveTextContent(
      'Illustrative synthetic data — not measured recommendation performance.',
    );
    // Population count stays 200 (never summed across 6 models × 5 budgets = 6000!)
    expect(screen.getByTestId('lab-user-count')).toHaveTextContent('200');

    // Toggle ALS off -> verify ALS row leaves results table
    const alsToggle = screen.getByTestId('lab-toggle-als');
    await user.click(alsToggle);
    expect(alsToggle).toHaveAttribute('aria-pressed', 'false');
    expect(within(screen.getByTestId('lab-results-table')).queryByText('ALS')).not.toBeInTheDocument();

    // Feedback budget selection updates comparison header
    await user.click(screen.getByTestId('lab-budget-10'));
    expect(screen.getByTestId('lab-bar-card')).toHaveTextContent('预算 10');

    // Upload invalid JSON -> shows validation error and preserves current report
    const fileInput = screen.getByTestId('lab-file-input');
    const badFile = new File(['{not-json'], 'bad.json', { type: 'application/json' });
    await user.upload(fileInput, badFile);
    expect(await screen.findByTestId('lab-import-error')).toHaveTextContent('JSON 解析失败');

    // Upload sampled_negatives report while full_catalog is active -> blocks mixing!
    const sampledFile = new File(
      [JSON.stringify(makeValidReport({ evaluation_mode: 'sampled_negatives' }))],
      'sampled.json',
      { type: 'application/json' },
    );
    await user.upload(fileInput, sampledFile);
    expect(await screen.findByTestId('lab-protocol-mismatch')).toHaveTextContent(
      '禁止混排不同评估协议',
    );
    expect(screen.getByTestId('lab-overview')).toHaveTextContent('Full Catalog');

    // Explicitly replace -> sampled banner appears, synthetic banner clears
    await user.click(screen.getByRole('button', { name: '替换当前报告' }));
    await waitFor(() => {
      expect(screen.queryByTestId('lab-synthetic-banner')).not.toBeInTheDocument();
    });
    expect(screen.getByTestId('lab-sampled-banner')).toBeInTheDocument();
    expect(screen.getByTestId('lab-dev-banner')).toBeInTheDocument();
  });

  it('displays null metrics as em-dash and never converts them to zero', () => {
    render(
      <RecommendationLab
        onBackToDashboard={() => {}}
        initialReport={{
          ...SYNTHETIC_DEMO_REPORT,
          results: SYNTHETIC_DEMO_REPORT.results.filter(
            (r) => r.model === 'als' && r.feedback_budget === 0,
          ),
        }}
      />,
    );

    const table = screen.getByTestId('lab-results-table');
    expect(table).toHaveTextContent('ALS');
    expect(table).toHaveTextContent('—');
    expect(table).not.toHaveTextContent('0.000');
  });
});
