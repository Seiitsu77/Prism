import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { MOVIE_TARGET_GENRES } from '../constants/catalog';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 2.5A — Personalized Onboarding UX', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('guides Movie users through genre selection (without writing feedback), tracks 0->1->3 likes, and clears seed filters on finish', async () => {
    const user = userEvent.setup();
    const movies = [
      { item_key: 'movie:w:1', title: '星海来信', score: 0.9, evidence: ['科幻'], minutes: 105 },
      { item_key: 'movie:w:2', title: '雨夜线索', score: 0.88, evidence: ['犯罪'], minutes: 98 },
      { item_key: 'movie:w:3', title: '深空回声', score: 0.85, evidence: ['科幻'], minutes: 112 },
      { item_key: 'movie:w:4', title: '白昼码头', score: 0.82, evidence: ['剧情'], minutes: 100 },
    ];
    const recommendCalls: Array<Record<string, unknown>> = [];
    const feedbackCalls: Array<Record<string, unknown>> = [];
    let version = 0;
    let likedKeys: string[] = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: version,
          snapshot_id: null,
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as {
          state_version: number;
          filters: { domain: string; themes: string[] };
        };
        recommendCalls.push(body);
        version += 1;
        const pool =
          body.filters.themes.length > 0
            ? movies.filter((m) => m.evidence.some((e) => body.filters.themes.includes(e)))
            : movies;
        return jsonResponse({
          state_version: version,
          snapshot_id: `snap-r-${version}`,
          filters: body.filters,
          items: pool.filter((m) => !likedKeys.includes(m.item_key)),
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [...likedKeys],
            active_events: likedKeys.map((k, idx) => ({
              event_id: `ev-${idx + 1}`,
              action: 'like',
              item_key: k,
              title: movies.find((m) => m.item_key === k)?.title ?? k,
              state_version: idx + 2,
            })),
          },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        feedbackCalls.push(body);
        version += 1;
        likedKeys = [...likedKeys, String(body.item_key)];
        return jsonResponse({
          event_id: body.event_id,
          state_version: version,
          snapshot_id: `snap-f-${version}`,
          filters: { domain: 'movie', themes: ['科幻', '犯罪'] },
          items: movies
            .filter((m) => ['科幻', '犯罪'].some((t) => m.evidence.includes(t)))
            .filter((m) => !likedKeys.includes(m.item_key)),
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [...likedKeys],
            active_events: likedKeys.map((k, idx) => ({
              event_id: `ev-${idx + 1}`,
              action: 'like',
              item_key: k,
              title: movies.find((m) => m.item_key === k)?.title ?? k,
              state_version: idx + 2,
            })),
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // Step 1 -> Step 2 (Movie genres)
    await user.click(await screen.findByTestId('onboarding-choose-movie'));
    expect(await screen.findByTestId('onboarding-flow')).toHaveAttribute('data-step', 'genres');
    for (const genre of MOVIE_TARGET_GENRES) {
      expect(screen.getByTestId(`onboarding-genre-${genre}`)).toBeInTheDocument();
    }

    // Multi-select via click & keyboard (Enter) — ZERO feedback calls!
    await user.click(screen.getByTestId('onboarding-genre-科幻'));
    const crimeChip = screen.getByTestId('onboarding-genre-犯罪');
    crimeChip.focus();
    await user.keyboard('{Enter}');
    expect(crimeChip).toHaveAttribute('aria-pressed', 'true');
    expect(feedbackCalls).toHaveLength(0);
    expect(screen.getByTestId('onboarding-fetch-movies-btn')).toHaveTextContent('已选 2 类');

    // Fetch seed movies with temporary genres
    await user.click(screen.getByTestId('onboarding-fetch-movies-btn'));
    expect(await screen.findByTestId('onboarding-flow')).toHaveAttribute('data-step', 'preferences');
    expect(recommendCalls).toHaveLength(1);
    expect(recommendCalls[0].filters).toEqual({ domain: 'movie', themes: ['科幻', '犯罪'] });
    expect(screen.getByTestId('onboarding-seed-filter-note')).toHaveTextContent('科幻、犯罪');

    // Progress state: 0 likes (empty)
    const progress = screen.getByTestId('onboarding-progress-state');
    expect(progress).toHaveAttribute('data-progress', 'empty');
    expect(progress).not.toHaveTextContent(/训练|模型|%/);

    // Go back to genres and return — selected genres preserved
    await user.click(screen.getByTestId('onboarding-back-genres-btn'));
    expect(screen.getByTestId('onboarding-genre-科幻')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('onboarding-genre-犯罪')).toHaveAttribute('aria-pressed', 'true');
    await user.click(screen.getByTestId('onboarding-fetch-movies-btn'));
    expect(await screen.findByTestId('onboarding-item-movie:w:1')).toBeInTheDocument();

    // Like #1 -> partial (1/3)
    await user.click(screen.getByTestId('onboarding-like-movie:w:1'));
    await waitFor(() => {
      expect(screen.getByTestId('onboarding-progress-state')).toHaveAttribute('data-progress', 'partial');
    });
    expect(screen.getByTestId('onboarding-progress-state')).toHaveTextContent('已选择 1 / 3 部');

    // Like #2 and #3 sequentially -> ready (3/3+)
    await user.click(screen.getByTestId('onboarding-like-movie:w:2'));
    await waitFor(() => expect(feedbackCalls).toHaveLength(2));
    await user.click(screen.getByTestId('onboarding-like-movie:w:3'));
    await waitFor(() => {
      expect(screen.getByTestId('onboarding-progress-state')).toHaveAttribute('data-progress', 'ready');
    });
    expect(screen.getByTestId('onboarding-progress-state')).toHaveTextContent('已选择 3 部');
    expect(screen.getByTestId('onboarding-progress-state')).not.toHaveTextContent(/训练|模型|%/);

    // Complete onboarding -> MUST clear temporary seed filters and request unfiltered personalized recommendations!
    const callsBeforeFinish = recommendCalls.length;
    await user.click(screen.getByTestId('onboarding-continue-btn'));
    await waitFor(() => {
      expect(recommendCalls.length).toBe(callsBeforeFinish + 1);
    });
    expect(recommendCalls[recommendCalls.length - 1]).toMatchObject({
      state_version: version - 1,
      filters: { domain: 'movie', themes: [] },
    });
    expect(window.localStorage.getItem('prism.onboarding.completed.v1')).toBe('true');

    // Clicking personalization note opens LibraryDrawer directly on Liked tab
    const note = await screen.findByTestId('personalization-note');
    await user.click(note);
    const drawer = await screen.findByTestId('library-drawer');
    expect(within(drawer).getByTestId('library-tab-liked')).toHaveAttribute('aria-selected', 'true');
  });

  it('prevents finishing or skipping while a Like request is still in flight', async () => {
    const user = userEvent.setup();
    let resolveLike!: () => void;
    const likeGate = new Promise<void>((resolve) => {
      resolveLike = resolve;
    });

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
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-inflight',
          filters: { domain: 'movie', themes: ['科幻'] },
          items: [{ item_key: 'movie:w:9', title: '光年之外', score: 0.9, evidence: ['科幻'], minutes: 110 }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        await likeGate;
        return jsonResponse({
          event_id: body.event_id,
          state_version: 2,
          snapshot_id: 'snap-inflight',
          filters: { domain: 'movie', themes: ['科幻'] },
          items: [],
          feedback: {
            saved_item_keys: [],
            liked_item_keys: ['movie:w:9'],
            active_events: [
              { event_id: String(body.event_id), action: 'like', item_key: 'movie:w:9', title: '光年之外', state_version: 2 },
            ],
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    await user.click(await screen.findByTestId('onboarding-choose-movie'));
    await user.click(await screen.findByTestId('onboarding-genre-科幻'));
    await user.click(screen.getByTestId('onboarding-fetch-movies-btn'));
    await user.click(await screen.findByTestId('onboarding-like-movie:w:9'));

    // While Like is pending, sync note appears and finish/skip buttons are disabled
    expect(await screen.findByTestId('onboarding-sync-note')).toBeInTheDocument();
    expect(screen.getByTestId('onboarding-continue-btn')).toBeDisabled();
    expect(screen.getByTestId('onboarding-skip-btn')).toBeDisabled();

    // Once Like settles, buttons unlock cleanly
    resolveLike();
    await waitFor(() => {
      expect(screen.getByTestId('onboarding-continue-btn')).not.toBeDisabled();
    });
    expect(screen.getByTestId('onboarding-liked-summary')).toHaveTextContent('已记录 1 项明确喜欢');
  });

  it('offers relax-genre recovery when selected Movie genres return zero candidates, and allows skipping from genres step', async () => {
    const user = userEvent.setup();
    const recommendCalls: Array<{ filters: { domain: string; themes: string[] } }> = [];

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
        const body = JSON.parse(String(init?.body)) as { filters: { domain: string; themes: string[] } };
        recommendCalls.push(body);
        return jsonResponse({
          state_version: recommendCalls.length,
          snapshot_id: `snap-e-${recommendCalls.length}`,
          filters: body.filters,
          items: body.filters.themes.length === 0
            ? [{ item_key: 'movie:w:77', title: '无界之海', score: 0.8, evidence: ['剧情'], minutes: 95 }]
            : [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const { unmount } = render(<App client={client} />);

    await user.click(await screen.findByTestId('onboarding-choose-movie'));
    await user.click(await screen.findByTestId('onboarding-genre-纪录'));
    await user.click(screen.getByTestId('onboarding-fetch-movies-btn'));

    expect(await screen.findByTestId('onboarding-empty-seeds')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '不限类型重新找片' }));
    expect(await screen.findByTestId('onboarding-item-movie:w:77')).toBeInTheDocument();
    expect(recommendCalls[1].filters).toEqual({ domain: 'movie', themes: [] });
    unmount();

    // Skipping directly from genres step sends zero extra requests
    const callsBeforeSkip = recommendCalls.length;
    render(<App client={client} />);
    await user.click(await screen.findByTestId('onboarding-choose-movie'));
    await user.click(await screen.findByTestId('onboarding-skip-btn'));
    expect(recommendCalls.length).toBe(callsBeforeSkip);
    expect(window.localStorage.getItem('prism.onboarding.completed.v1')).toBe('true');
  });
});
