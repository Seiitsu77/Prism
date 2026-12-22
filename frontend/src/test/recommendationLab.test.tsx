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
    // Null metrics on row 2 (7 columns) remain empty strings, NOT zeros!
    expect(lines[2]).toContain('custom_reranker_v2,5,500,,,,,,,,3,7.2');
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
