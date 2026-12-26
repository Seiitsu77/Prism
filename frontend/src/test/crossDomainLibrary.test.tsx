import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';

const ANIME_ITEM = {
  item_key: 'anime:demo:2',
  title: '纸上迷宫',
  score: 0.8,
  evidence: ['心理博弈'],
  episodes: 12,
};

const MOVIE_ITEM = {
  item_key: 'movie:demo:1',
  title: '倒数第七步',
  score: 0.9,
  evidence: ['心理博弈'],
  minutes: 100,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

/**
 * Minimal real-contract HTTP mock that validates immutable snapshot membership
 * exactly like app/session.py does: feedback with wrong snapshot_id returns 422!
 */
function createSnapshotValidatingFetch(options: {
  initialDomain: 'anime' | 'movie';
  expireSnapshotId?: string;
}) {
  let version = 1;
  const snapshots = new Map<string, { items: Array<typeof ANIME_ITEM | typeof MOVIE_ITEM>; domain: 'anime' | 'movie' }>();
  const saved = new Set<string>();
  const liked = new Set<string>();
  const activeEvents: Array<{
    event_id: string;
    action: 'save' | 'like' | 'watched' | 'skip';
    item_key: string;
    title: string;
    state_version: number;
  }> = [];

  const initialFilters =
    options.initialDomain === 'anime'
      ? { domain: 'anime' as const, themes: ['心理博弈'], max_episodes: 12 }
      : { domain: 'movie' as const, themes: ['心理博弈'], max_minutes: 120 };
  const initialItems = options.initialDomain === 'anime' ? [ANIME_ITEM] : [MOVIE_ITEM];
  const initialSnapId = options.initialDomain === 'anime' ? 'snap-anime-1' : 'snap-movie-1';

  let currentFilters: Record<string, unknown> = initialFilters;
  let currentItems: Array<typeof ANIME_ITEM | typeof MOVIE_ITEM> = initialItems;
  let currentSnapId = initialSnapId;
  snapshots.set(initialSnapId, { items: initialItems, domain: options.initialDomain });

  const feedbackPayload = () => ({
    saved_item_keys: Array.from(saved),
    liked_item_keys: Array.from(liked),
    active_events: [...activeEvents],
  });

  const feedbackBodies: Array<Record<string, unknown>> = [];

  const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};

    if (url.startsWith('/api/v2/session')) {
      return jsonResponse({
        state_version: version,
        snapshot_id: currentSnapId,
        filters: currentFilters,
        items: currentItems,
        display: { locale: 'zh-CN', policy: 'movie-title-1' },
        feedback: feedbackPayload(),
      });
    }

    if (url.startsWith('/api/v2/recommend')) {
      const nextFilters = body.filters as { domain: 'anime' | 'movie'; themes: string[] };
      version += 1;
      currentFilters = nextFilters;
      currentItems = nextFilters.domain === 'anime' ? [ANIME_ITEM] : [MOVIE_ITEM];
      currentSnapId = `snap-${nextFilters.domain}-${version}`;
      snapshots.set(currentSnapId, { items: currentItems, domain: nextFilters.domain });
      return jsonResponse({
        state_version: version,
        snapshot_id: currentSnapId,
        filters: currentFilters,
        items: currentItems,
        feedback: feedbackPayload(),
      });
    }

    if (url.startsWith('/api/v2/feedback')) {
      feedbackBodies.push(body);
      if (body.state_version !== version) {
        return jsonResponse({ error: { code: 'STALE_STATE', message: '请刷新当前列表' } }, 409);
      }

      if (body.action === 'undo') {
        const idx = activeEvents.findIndex((ev) => ev.event_id === body.target_event_id);
        if (idx === -1) {
          return jsonResponse({ error: { code: 'EVENT_NOT_FOUND', message: '事件不存在' } }, 404);
        }
        const [removed] = activeEvents.splice(idx, 1);
        if (removed.action === 'save' && !activeEvents.some((e) => e.action === 'save' && e.item_key === removed.item_key)) {
          saved.delete(removed.item_key);
        }
        if (removed.action === 'like' && !activeEvents.some((e) => e.action === 'like' && e.item_key === removed.item_key)) {
          liked.delete(removed.item_key);
        }
        version += 1;
        currentSnapId = `snap-undo-${version}`;
        snapshots.set(currentSnapId, { items: currentItems, domain: currentFilters.domain as 'anime' | 'movie' });
        return jsonResponse({
          state_version: version,
          snapshot_id: currentSnapId,
          filters: currentFilters,
          items: currentItems,
          event_id: body.event_id,
          feedback: feedbackPayload(),
        });
      }

      const targetSnapId = String(body.snapshot_id);
      if (options.expireSnapshotId && targetSnapId === options.expireSnapshotId) {
        return jsonResponse(
          { error: { code: 'SNAPSHOT_NOT_FOUND', message: '快照不存在或不属于当前会话' } },
          404,
        );
      }

      const snap = snapshots.get(targetSnapId);
      if (!snap) {
        return jsonResponse(
          { error: { code: 'SNAPSHOT_NOT_FOUND', message: '快照不存在或不属于当前会话' } },
          404,
        );
      }

      const targetItem = snap.items.find((it) => it.item_key === body.item_key);
      if (!targetItem) {
        return jsonResponse(
          { error: { code: 'INVALID_PARAMS', message: '作品不在指定快照中' } },
          422,
        );
      }

      version += 1;
      const action = body.action as 'save' | 'like' | 'watched' | 'skip';
      if (action === 'save') saved.add(targetItem.item_key);
      if (action === 'like') liked.add(targetItem.item_key);
      activeEvents.push({
        event_id: String(body.event_id),
        action,
        item_key: targetItem.item_key,
        title: targetItem.title,
        state_version: version,
      });

      currentSnapId = `snap-fb-${version}`;
      snapshots.set(currentSnapId, { items: currentItems, domain: currentFilters.domain as 'anime' | 'movie' });

      return jsonResponse({
        state_version: version,
        snapshot_id: currentSnapId,
        filters: currentFilters,
        items: currentItems,
        event_id: body.event_id,
        feedback: feedbackPayload(),
      });
    }

    throw new Error(`Unexpected URL: ${url}`);
  });

  return { fetchMock, feedbackBodies };
}

describe('Phase 2.1.1 Cross-Domain Library Feedback Fixes', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('Anime saved -> Movie active -> Anime liked uses originating anime snapshot, latest state_version, and anime filters', async () => {
    const user = userEvent.setup();
    const { feedbackBodies } = createSnapshotValidatingFetch({ initialDomain: 'anime' });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // 1. Save anime recommendation (snap-anime-1, state_version 1)
    const animeCard = await screen.findByTestId('rec-card-anime:demo:2');
    await user.click(within(animeCard).getByRole('button', { name: '收藏' }));
    expect(await screen.findByTestId('saved-count')).toHaveTextContent('1');

    // 2. Switch to Movie domain (state_version -> 3, active snapshot becomes snap-movie-3)
    await user.click(screen.getByRole('tab', { name: '电影' }));
    await screen.findByTestId('rec-card-movie:demo:1');

    // 3. Open Personal Library -> open saved Anime detail drawer
    await user.click(screen.getByTestId('open-library-btn'));
    const library = await screen.findByTestId('library-drawer');
    await user.click(
      within(within(library).getByTestId('library-item-anime:demo:2')).getByRole('button', {
        name: '查看详情',
      }),
    );

    const drawer = await screen.findByTestId('item-detail-drawer');
    // Grounded explanation MUST reflect originating ANIME filters (episodes), NOT active movie filters!
    expect(drawer).toHaveTextContent('全 12 集，位于当前集数上限（不超过 12 集）内');

    // 4. Click Like in Anime detail drawer while Movie is active
    await user.click(within(drawer).getByRole('button', { name: '喜欢' }));
    expect(await within(drawer).findByRole('button', { name: '已喜欢' })).toBeInTheDocument();
    expect(screen.queryByTestId('error-banner')).not.toBeInTheDocument();

    const likeCall = feedbackBodies[1];
    expect(likeCall.action).toBe('like');
    expect(likeCall.item_key).toBe('anime:demo:2');
    // Must use latest originating anime snapshot (snap-fb-2, produced by Save), NOT active movie snapshot (snap-movie-3)!
    expect(likeCall.snapshot_id).toBe('snap-fb-2');
    expect(likeCall.snapshot_id).not.toBe('snap-movie-3');
    // Must use latest accepted state_version (3)!
    expect(likeCall.state_version).toBe(3);
  });

  it('Movie saved -> Anime active -> Movie liked uses originating movie snapshot, latest state_version, and movie filters', async () => {
    const user = userEvent.setup();
    const { feedbackBodies } = createSnapshotValidatingFetch({ initialDomain: 'movie' });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // 1. Save movie recommendation (snap-movie-1, state_version 1)
    const movieCard = await screen.findByTestId('rec-card-movie:demo:1');
    await user.click(within(movieCard).getByRole('button', { name: '收藏' }));
    expect(await screen.findByTestId('saved-count')).toHaveTextContent('1');

    // 2. Switch to Anime domain
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    await screen.findByTestId('rec-card-anime:demo:2');

    // 3. Open Library -> open saved Movie detail drawer
    await user.click(screen.getByTestId('open-library-btn'));
    const library = await screen.findByTestId('library-drawer');
    await user.click(
      within(within(library).getByTestId('library-item-movie:demo:1')).getByRole('button', {
        name: '查看详情',
      }),
    );

    const drawer = await screen.findByTestId('item-detail-drawer');
    // Grounded explanation MUST reflect originating MOVIE filters (minutes), NOT active anime filters!
    expect(drawer).toHaveTextContent('片长 100 分钟，位于当前片长上限（不超过 120 分钟）内');

    // 4. Like movie while Anime is active
    await user.click(within(drawer).getByRole('button', { name: '喜欢' }));
    expect(await within(drawer).findByRole('button', { name: '已喜欢' })).toBeInTheDocument();
    expect(screen.queryByTestId('error-banner')).not.toBeInTheDocument();

    const likeCall = feedbackBodies[1];
    expect(likeCall.action).toBe('like');
    expect(likeCall.item_key).toBe('movie:demo:1');
    // Must use latest originating movie snapshot (snap-fb-2, produced by Save), NOT active anime snapshot (snap-anime-3)!
    expect(likeCall.snapshot_id).toBe('snap-fb-2');
    expect(likeCall.snapshot_id).not.toBe('snap-anime-3');
    expect(likeCall.state_version).toBe(3);
  });

  it('supports cross-domain watched and skip actions from Library using originating snapshots', async () => {
    const user = userEvent.setup();
    const { feedbackBodies } = createSnapshotValidatingFetch({ initialDomain: 'anime' });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // Save anime, switch to movie
    const animeCard = await screen.findByTestId('rec-card-anime:demo:2');
    await user.click(within(animeCard).getByRole('button', { name: '收藏' }));
    await user.click(screen.getByRole('tab', { name: '电影' }));
    await screen.findByTestId('rec-card-movie:demo:1');

    // Open saved anime from Library and mark watched
    await user.click(screen.getByTestId('open-library-btn'));
    let library = await screen.findByTestId('library-drawer');
    await user.click(
      within(within(library).getByTestId('library-item-anime:demo:2')).getByRole('button', {
        name: '查看详情',
      }),
    );
    let drawer = await screen.findByTestId('item-detail-drawer');
    await user.click(within(drawer).getByRole('button', { name: '看过' }));

    await waitFor(() => {
      expect(screen.queryByTestId('item-detail-drawer')).not.toBeInTheDocument();
    });
    expect(feedbackBodies[1]).toMatchObject({
      action: 'watched',
      item_key: 'anime:demo:2',
      snapshot_id: 'snap-fb-2',
      state_version: 3,
    });
    // Current movie list remains intact
    expect(screen.getByTestId('rec-card-movie:demo:1')).toBeInTheDocument();

    // Open saved anime from Library again and click skip
    await user.click(screen.getByTestId('open-library-btn'));
    library = await screen.findByTestId('library-drawer');
    await user.click(
      within(within(library).getByTestId('library-item-anime:demo:2')).getByRole('button', {
        name: '查看详情',
      }),
    );
    drawer = await screen.findByTestId('item-detail-drawer');
    await user.click(within(drawer).getByRole('button', { name: '跳过' }));

    await waitFor(() => {
      expect(screen.queryByTestId('item-detail-drawer')).not.toBeInTheDocument();
    });
    expect(feedbackBodies[2]).toMatchObject({
      action: 'skip',
      item_key: 'anime:demo:2',
      snapshot_id: 'snap-fb-2',
      state_version: 4,
    });
  });

  it('handles library refresh with incomplete item metadata without fabricating details or wrong snapshots', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 5,
        snapshot_id: 'snap-movie-5',
        filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
        items: [MOVIE_ITEM],
        feedback: {
          saved_item_keys: ['anime:ext:missing-meta'],
          liked_item_keys: [],
          active_events: [
            {
              event_id: 'ev-save-only',
              action: 'save',
              item_key: 'anime:ext:missing-meta',
              title: '远端已收藏动漫',
              state_version: 2,
            },
          ],
        },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);
    await screen.findByTestId('rec-card-movie:demo:1');

    await user.click(screen.getByTestId('open-library-btn'));
    const library = await screen.findByTestId('library-drawer');
    const row = within(library).getByTestId('library-item-anime:ext:missing-meta');

    expect(row).toHaveTextContent('远端已收藏动漫');
    // No snapshot/item object available after reload -> cannot open detail with wrong movie snapshot
    expect(within(row).queryByRole('button', { name: '查看详情' })).not.toBeInTheDocument();
    // Event-based Undo remains available
    expect(within(row).getByRole('button', { name: '撤销' })).toBeInTheDocument();
  });

  it('gracefully disables snapshot actions on expired snapshot 404 while preserving state and event-based undo', async () => {
    const user = userEvent.setup();
    const feedbackBodies: Array<Record<string, unknown>> = [];

    let version = 1;
    let saved = ['anime:demo:2'];
    let activeEvents = [
      {
        event_id: 'ev-saved-1',
        action: 'save' as const,
        item_key: 'anime:demo:2',
        title: '纸上迷宫',
        state_version: 1,
      },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      if (url.startsWith('/api/v2/session')) {
        return jsonResponse({
          state_version: version,
          snapshot_id: 'snap-anime-1',
          filters: { domain: 'anime', themes: ['心理博弈'], max_episodes: 12 },
          items: [ANIME_ITEM],
          feedback: { saved_item_keys: saved, liked_item_keys: [], active_events: activeEvents },
        });
      }
      if (url.startsWith('/api/v2/recommend')) {
        version += 1;
        return jsonResponse({
          state_version: version,
          snapshot_id: 'snap-movie-2',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          items: [MOVIE_ITEM],
          feedback: { saved_item_keys: saved, liked_item_keys: [], active_events: activeEvents },
        });
      }
      if (url.startsWith('/api/v2/feedback')) {
        feedbackBodies.push(body);
        if (body.action === 'like') {
          return jsonResponse(
            { error: { code: 'SNAPSHOT_NOT_FOUND', message: '快照已过期' } },
            404,
          );
        }
        if (body.action === 'undo') {
          version += 1;
          saved = [];
          activeEvents = [];
          return jsonResponse({
            state_version: version,
            snapshot_id: 'snap-movie-3',
            filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
            items: [MOVIE_ITEM],
            event_id: body.event_id,
            feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
          });
        }
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    const freshClient = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={freshClient} />);
    await screen.findByTestId('rec-card-anime:demo:2');

    await user.click(screen.getByRole('tab', { name: '电影' }));
    await screen.findByTestId('rec-card-movie:demo:1');

    await user.click(screen.getByTestId('open-library-btn'));
    const library = await screen.findByTestId('library-drawer');
    await user.click(
      within(within(library).getByTestId('library-item-anime:demo:2')).getByRole('button', {
        name: '查看详情',
      }),
    );

    const drawer = await screen.findByTestId('item-detail-drawer');
    // Attempt Like -> server responds 404 SNAPSHOT_NOT_FOUND for snap-anime-1
    await user.click(within(drawer).getByRole('button', { name: '喜欢' }));

    expect(await screen.findByTestId('detail-snapshot-unavailable')).toBeInTheDocument();
    expect(within(drawer).getByRole('button', { name: '看过' })).toBeDisabled();
    expect(within(drawer).getByRole('button', { name: '已收藏' })).toBeDisabled();
    expect(within(drawer).getByRole('button', { name: '喜欢' })).toBeDisabled();
    expect(within(drawer).getByRole('button', { name: '跳过' })).toBeDisabled();

    // State NOT corrupted: saved count stays 1, current movie list stays intact
    expect(screen.getByTestId('saved-count')).toHaveTextContent('1');
    expect(screen.getByTestId('rec-card-movie:demo:1')).toBeInTheDocument();

    // Event-based Undo button MUST stay enabled and succeed
    const undoBtn = within(drawer).getByRole('button', { name: '撤销收藏' });
    expect(undoBtn).toBeEnabled();
    await user.click(undoBtn);

    await waitFor(() => {
      expect(screen.getByTestId('saved-count')).toHaveTextContent('0');
    });
    expect(feedbackBodies[1]).toMatchObject({
      action: 'undo',
      target_event_id: 'ev-saved-1',
    });
  });
});
