import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';
import { buildGroundedExplanations } from '../presentation/mediaMetadata';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 2.3C — Personalized Consumer Experience & Onboarding', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('completes first-time onboarding with Movie selection and strictly sequential likes', async () => {
    const user = userEvent.setup();
    const feedbackPayloads: Array<Record<string, unknown>> = [];
    const movieItems = [
      {
        item_key: 'movie:ext:1',
        title: '雾港钟表匠',
        score: 0.91,
        evidence: ['悬疑'],
        minutes: 108,
      },
      {
        item_key: 'movie:ext:2',
        title: '第七封回信',
        score: 0.87,
        evidence: ['剧情'],
        minutes: 96,
      },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 0,
          snapshot_id: null,
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: { domain: string } };
        expect(body.filters.domain).toBe('movie');
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-onboard-movie',
          filters: { domain: 'movie', themes: [] },
          items: movieItems,
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        feedbackPayloads.push(body);
        const step = feedbackPayloads.length;
        // Brief async delay to catch any non-sequential race condition
        await new Promise((r) => setTimeout(r, step === 1 ? 30 : 5));
        const likedKeys = feedbackPayloads.map((p) => String(p.item_key));
        return jsonResponse({
          event_id: body.event_id,
          state_version: 1 + step,
          snapshot_id: 'snap-onboard-movie',
          filters: { domain: 'movie', themes: [] },
          items: movieItems,
          feedback: {
            saved_item_keys: [],
            liked_item_keys: likedKeys,
            active_events: feedbackPayloads.map((p, idx) => ({
              event_id: String(p.event_id),
              action: 'like',
              item_key: String(p.item_key),
              title: idx === 0 ? '雾港钟表匠' : '第七封回信',
              state_version: 2 + idx,
            })),
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // Step 1: Choose Movie
    const step1 = await screen.findByTestId('onboarding-flow');
    expect(step1).toHaveAttribute('data-step', 'domain');
    await user.click(screen.getByTestId('onboarding-choose-movie'));

    // Step 2: Seed items appear bound to server snapshot
    expect(await screen.findByTestId('onboarding-seed-grid')).toBeInTheDocument();
    expect(screen.getByTestId('onboarding-item-movie:ext:1')).toBeInTheDocument();

    // Click both likes back-to-back -> must execute SEQUENTIALLY with incremented state_version
    await user.click(screen.getByTestId('onboarding-like-movie:ext:1'));
    await user.click(screen.getByTestId('onboarding-like-movie:ext:2'));

    await waitFor(() => {
      expect(feedbackPayloads).toHaveLength(2);
    });
    expect(feedbackPayloads[0].state_version).toBe(1);
    expect(feedbackPayloads[0].snapshot_id).toBe('snap-onboard-movie');
    expect(feedbackPayloads[1].state_version).toBe(2);
    expect(feedbackPayloads[1].snapshot_id).toBe('snap-onboard-movie');
    expect(feedbackPayloads[0].event_id).not.toBe(feedbackPayloads[1].event_id);

    // Wait for UI sync & finish onboarding
    expect(await screen.findByText('已记录 2 项明确喜欢')).toBeInTheDocument();
    await user.click(screen.getByTestId('onboarding-continue-btn'));

    expect(window.localStorage.getItem('prism.onboarding.completed.v1')).toBe('true');
    expect(screen.queryByTestId('onboarding-flow')).not.toBeInTheDocument();
    expect(screen.getByTestId('rec-card-movie:ext:1')).toBeInTheDocument();
    expect(screen.getByTestId('personalization-note')).toHaveTextContent('已记录 2 项明确喜欢');
  });

  it('allows skipping onboarding immediately and persists dismissal across reloads', async () => {
    const user = userEvent.setup();
    const client = new PrismApiClient({
      mode: 'mock',
      mockServer: new PrismMockServer({ persist: false, delayMs: 0 }),
    });

    const { unmount } = render(<App client={client} />);
    expect(await screen.findByTestId('onboarding-flow')).toBeInTheDocument();
    await user.click(screen.getByTestId('onboarding-skip-btn'));

    expect(screen.queryByTestId('onboarding-flow')).not.toBeInTheDocument();
    expect(window.localStorage.getItem('prism.onboarding.completed.v1')).toBe('true');
    unmount();

    // Reload: onboarding must not appear again
    render(<App client={client} />);
    await screen.findByTestId('empty-state');
    expect(screen.queryByTestId('onboarding-flow')).not.toBeInTheDocument();
  });

  it('allows continuing onboarding without selecting any items', async () => {
    const user = userEvent.setup();
    const client = new PrismApiClient({
      mode: 'mock',
      mockServer: new PrismMockServer({ persist: false, delayMs: 0 }),
    });

    render(<App client={client} />);
    await user.click(await screen.findByTestId('onboarding-choose-anime'));
    expect(await screen.findByTestId('onboarding-continue-btn')).toHaveTextContent(
      '继续进入发现空间',
    );
    await user.click(screen.getByTestId('onboarding-continue-btn'));
    expect(screen.queryByTestId('onboarding-flow')).not.toBeInTheDocument();
  });

  it('never blocks returning sessions with onboarding even when localStorage is empty', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 3,
        snapshot_id: 'snap-returning',
        filters: { domain: 'movie', themes: ['心理博弈'] },
        items: [
          {
            item_key: 'movie:ext:88',
            title: '镜面列车',
            score: 0.9,
            evidence: ['心理博弈'],
            minutes: 102,
          },
        ],
        feedback: {
          saved_item_keys: ['movie:ext:88'],
          liked_item_keys: [],
          active_events: [],
        },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    expect(await screen.findByTestId('rec-card-movie:ext:88')).toBeInTheDocument();
    expect(screen.queryByTestId('onboarding-flow')).not.toBeInTheDocument();
  });

  it('handles onboarding empty results and API failures gracefully with retry', async () => {
    const user = userEvent.setup();
    let recCalls = 0;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 0,
          snapshot_id: null,
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        recCalls += 1;
        if (recCalls === 1) {
          return jsonResponse({ error: { code: 'SERVICE_UNAVAILABLE', message: '暂时繁忙' } }, 503);
        }
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-empty',
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    await user.click(await screen.findByTestId('onboarding-choose-anime'));
    expect(await screen.findByTestId('onboarding-error')).toBeInTheDocument();

    // Retry returns empty items -> graceful empty seed recovery
    await user.click(within(screen.getByTestId('onboarding-error')).getByRole('button', { name: '重试' }));
    expect(await screen.findByTestId('onboarding-empty-seeds')).toBeInTheDocument();
  });

  it('provides observable Taste & Preference management with domain grouping, distinct actions, and undo', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 5,
          snapshot_id: 'snap-pref',
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: {
            saved_item_keys: ['anime:ext:1', 'movie:ext:2'],
            liked_item_keys: ['anime:ext:1'],
            active_events: [
              {
                event_id: 'ev-save-a1',
                action: 'save',
                item_key: 'anime:ext:1',
                title: '纸上迷宫',
                state_version: 2,
              },
              {
                event_id: 'ev-like-a1',
                action: 'like',
                item_key: 'anime:ext:1',
                title: '纸上迷宫',
                state_version: 3,
              },
              {
                event_id: 'ev-save-m2',
                action: 'save',
                item_key: 'movie:ext:2',
                title: '雾港钟表匠',
                state_version: 4,
              },
              {
                event_id: 'ev-watch-m9',
                action: 'watched',
                item_key: 'movie:ext:9',
                title: '午夜钟楼',
                state_version: 5,
              },
            ],
          },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        return jsonResponse({
          event_id: 'ev-undo-1',
          state_version: 6,
          snapshot_id: 'snap-pref',
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: {
            saved_item_keys: ['anime:ext:1', 'movie:ext:2'],
            liked_item_keys: [],
            active_events: [
              {
                event_id: 'ev-save-a1',
                action: 'save',
                item_key: 'anime:ext:1',
                title: '纸上迷宫',
                state_version: 2,
              },
              {
                event_id: 'ev-save-m2',
                action: 'save',
                item_key: 'movie:ext:2',
                title: '雾港钟表匠',
                state_version: 4,
              },
              {
                event_id: 'ev-watch-m9',
                action: 'watched',
                item_key: 'movie:ext:9',
                title: '午夜钟楼',
                state_version: 5,
              },
            ],
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    await user.click(await screen.findByTestId('open-library-btn'));
    const drawer = await screen.findByTestId('library-drawer');

    // Cross-domain grouping & honest transparency note
    expect(within(drawer).getByTestId('library-transparency-note')).toHaveTextContent(
      '不会自动视为「喜欢」',
    );
    expect(within(drawer).getByTestId('library-group-anime')).toHaveTextContent('纸上迷宫');
    expect(within(drawer).getByTestId('library-group-movie')).toHaveTextContent('雾港钟表匠');

    // Domain filter
    await user.click(within(drawer).getByTestId('library-domain-filter-movie'));
    expect(within(drawer).queryByText('纸上迷宫')).not.toBeInTheDocument();
    expect(within(drawer).getByText('雾港钟表匠')).toBeInTheDocument();

    // Recent preferences tab distinguishes watched/save/like
    await user.click(within(drawer).getByTestId('library-tab-activity'));
    expect(within(drawer).getByTestId('library-activity-row-ev-watch-m9')).toHaveTextContent('已看');
    expect(within(drawer).getByTestId('library-activity-row-ev-like-a1')).toHaveTextContent('喜欢');
    expect(within(drawer).getByTestId('library-activity-row-ev-save-a1')).toHaveTextContent('收藏');

    // Undo like event from activity tab
    await user.click(
      within(within(drawer).getByTestId('library-activity-row-ev-like-a1')).getByRole('button', {
        name: '撤销',
      }),
    );
    await waitFor(() => {
      expect(within(drawer).queryByTestId('library-activity-row-ev-like-a1')).not.toBeInTheDocument();
    });
  });

  it('keeps grounded explanations truthful and avoids unsupported claims', () => {
    const withGenre = buildGroundedExplanations(
      {
        item_key: 'movie:ext:1',
        title: '雾港钟表匠',
        score: 0.9,
        evidence: ['悬疑', '心理博弈'],
        minutes: 108,
      },
      { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
      { genres: ['悬疑', '剧情'], themes: ['心理博弈'] },
    );

    const joined = withGenre.map((line) => line.text).join(' ');
    expect(joined).toContain('悬疑、心理博弈');
    expect(joined).toContain('类型包含「悬疑」');
    expect(joined).toContain('108 分钟');
    expect(joined).not.toMatch(/相似|协同|Gemini|你之前喜欢|匹配度|%/i);

    const fallback = buildGroundedExplanations(
      { item_key: 'movie:ext:2', title: '无依据作品', score: 0.5, evidence: [], minutes: null },
      { domain: 'movie', themes: [] },
      null,
    );
    expect(fallback).toHaveLength(1);
    expect(fallback[0].id).toBe('fallback');
  });

  it('shows starter & follow-up assistant prompts without claiming a live Gemini connection', async () => {
    const user = userEvent.setup();
    const client = new PrismApiClient({
      mode: 'mock',
      mockServer: new PrismMockServer({ persist: false, delayMs: 0 }),
    });

    render(<App client={client} />);
    const assistant = screen.getByTestId('assistant-panel');
    expect(assistant).not.toHaveTextContent(/Gemini/i);
    expect(await within(assistant).findByTestId('assistant-starters')).toBeInTheDocument();

    // Send a starter prompt
    await user.click(
      within(assistant).getByRole('button', { name: '想看心理博弈类动漫，最多12集' }),
    );
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    expect(within(assistant).getByTestId('assistant-followups')).toBeInTheDocument();

    // Switch domain manually -> conversation preserved & followups update
    await user.click(screen.getByRole('tab', { name: '电影' }));
    await waitFor(() => {
      expect(within(assistant).getByText('换成动漫频道')).toBeInTheDocument();
    });
    expect(within(assistant).getByText('试试《纸上迷宫》。')).toBeInTheDocument();
  });
});
