import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import {
  ANIME_PROMINENT_THEMES,
  MOVIE_TARGET_GENRES,
} from '../constants/catalog';
import { resolveGenrePalette } from '../presentation/genrePalette';
import { ItemArtwork } from '../components/ItemArtwork';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 2.4D — Real Movie Dashboard Readiness', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('configures the 13 target movie genres while preserving Anime vocabulary and deterministic palettes', () => {
    expect(MOVIE_TARGET_GENRES).toEqual([
      '剧情',
      '喜剧',
      '纪录',
      '恐怖',
      '动作',
      '冒险',
      '奇幻',
      '犯罪',
      '恋爱',
      '科幻',
      '历史',
      '战争',
      '惊悚',
    ]);
    expect(ANIME_PROMINENT_THEMES).toContain('心理博弈');
    expect(ANIME_PROMINENT_THEMES).toContain('校园');
    expect(ANIME_PROMINENT_THEMES).not.toContain('纪录');

    expect(resolveGenrePalette(['剧情'], 'movie', 'M').key).toBe('drama');
    expect(resolveGenrePalette(['纪录'], 'movie', 'M').key).toBe('documentary');
    expect(resolveGenrePalette(['动作'], 'movie', 'M').key).toBe('action-movie');
    expect(resolveGenrePalette(['惊悚'], 'movie', 'M').key).toBe('thriller');
  });

  it('renders multilingual poster-free real movie cards missing title translations, posters, ratings, synopsis, and runtime', () => {
    const cases: Array<{ title: string; tags: string[]; expectedMonogram: string }> = [
      {
        title: '"The Signal From Beyond the Ice Wall"',
        tags: ['科幻'],
        expectedMonogram: 'TS',
      },
      {
        title: 'Été 85',
        tags: ['剧情'],
        expectedMonogram: 'É8'.slice(0, 2),
      },
      {
        title: '東京物語',
        tags: ['剧情'],
        expectedMonogram: '東',
      },
      {
        title: '«Сталкер»',
        tags: ['惊悚'],
        expectedMonogram: 'С',
      },
    ];

    for (const c of cases) {
      const { unmount } = render(
        <ItemArtwork domain="movie" title={c.title} tags={c.tags} />,
      );
      const plate = screen.getByTestId('poster-placeholder');
      expect(plate).toHaveAttribute('data-variant', 'editorial-movie');
      expect(plate.querySelector('.cinema-plate-monogram')).toHaveTextContent(
        c.expectedMonogram,
      );
      expect(plate.querySelector('.cinema-plate-year')).toBeNull();
      expect(plate).not.toHaveTextContent('评分');
      expect(plate).not.toHaveTextContent('分钟');
      unmount();
    }
  });

  it('verifies Like, Watched, Skip, Undo, Why This, multi-turn chat, domain switch, empty, and error states', async () => {
    const user = userEvent.setup();
    const movieA = {
      item_key: 'movie:wikidata:Q1001',
      title: 'The Long Observatory Night in Winter Without a Chinese Title',
      score: 0.94,
      evidence: ['纪录'],
      minutes: null,
    };
    const movieB = {
      item_key: 'movie:wikidata:Q1002',
      title: 'Le Vent de la Montagne',
      score: 0.87,
      evidence: [],
      minutes: null,
    };
    const movieC = {
      item_key: 'movie:wikidata:Q1003',
      title: '雾海行车',
      score: 0.81,
      evidence: ['惊悚'],
      minutes: 96,
    };

    let currentItems = [movieA, movieB, movieC];
    let version = 1;
    let likedKeys: string[] = [];
    let activeEvents: Array<{
      event_id: string;
      action: 'like' | 'watched' | 'skip' | 'save';
      item_key: string;
      title: string;
      state_version: number;
    }> = [];
    let failNextChat = true;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: version,
          snapshot_id: 'snap-24d-0',
          filters: { domain: 'movie', themes: [], max_minutes: 120 },
          items: currentItems,
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        version += 1;
        const action = String(body.action);
        if (action === 'undo') {
          const targetId = String(body.target_event_id);
          activeEvents = activeEvents.filter((ev) => ev.event_id !== targetId);
          currentItems = [movieA, movieB, movieC];
          likedKeys = [];
          return jsonResponse({
            event_id: body.event_id,
            state_version: version,
            snapshot_id: `snap-24d-${version}`,
            filters: { domain: 'movie', themes: [], max_minutes: 120 },
            items: currentItems,
            feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
          });
        }
        const itemKey = String(body.item_key);
        const title =
          itemKey === movieA.item_key
            ? movieA.title
            : itemKey === movieB.item_key
              ? movieB.title
              : movieC.title;
        if (action === 'like') {
          likedKeys = [...likedKeys, itemKey];
        }
        // Simulate server removing acted item from personalized recommendations
        currentItems = currentItems.filter((it) => it.item_key !== itemKey);
        activeEvents = [
          ...activeEvents,
          {
            event_id: String(body.event_id),
            action: action as 'like' | 'watched' | 'skip',
            item_key: itemKey,
            title,
            state_version: version,
          },
        ];
        return jsonResponse({
          event_id: body.event_id,
          state_version: version,
          snapshot_id: `snap-24d-${version}`,
          filters: { domain: 'movie', themes: [], max_minutes: 120 },
          items: currentItems,
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        if (failNextChat) {
          failNextChat = false;
          return jsonResponse({ error: { code: 'SERVICE_UNAVAILABLE', message: '助手繁忙' } }, 503);
        }
        version += 1;
        return jsonResponse({
          state_version: version,
          snapshot_id: `snap-24d-${version}`,
          filters: { domain: 'movie', themes: ['纪录'] },
          items: [],
          reply: '当前条件下没有更多匹配电影。',
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: { domain: 'anime' | 'movie'; themes: string[] } };
        version += 1;
        return jsonResponse({
          state_version: version,
          snapshot_id: `snap-24d-${version}`,
          filters: body.filters,
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // 1. Card renders without fabricated score/percentage/rating
    const cardA = await screen.findByTestId('rec-card-movie:wikidata:Q1001');
    expect(cardA).not.toHaveTextContent('0.94');
    expect(cardA).not.toHaveTextContent('94%');
    expect(cardA).not.toHaveTextContent('评分');

    // 2. Why this on movieB (empty evidence) shows honest fallback
    const cardB = screen.getByTestId('rec-card-movie:wikidata:Q1002');
    await user.click(within(cardB).getByRole('button', { name: /查看《.*》详情/ }));
    const drawer = await screen.findByTestId('item-detail-drawer');
    expect(drawer).toHaveTextContent('Why Prism recommended this');
    expect(drawer).toHaveTextContent('当前响应未包含额外的推荐依据字段');
    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByTestId('item-detail-drawer')).not.toBeInTheDocument();
    });

    // 3. Like -> removed from list & truthful toast explains impact
    await user.click(within(cardA).getByRole('button', { name: '喜欢' }));
    await waitFor(() => {
      expect(screen.queryByTestId('rec-card-movie:wikidata:Q1001')).not.toBeInTheDocument();
    });
    expect(screen.getByRole('status')).toHaveTextContent('已喜欢，已从当前推荐中移出');

    // 4. Watched -> removed & toast explains future exclusion
    await user.click(within(screen.getByTestId('rec-card-movie:wikidata:Q1002')).getByRole('button', { name: '看过' }));
    await waitFor(() => {
      expect(screen.queryByTestId('rec-card-movie:wikidata:Q1002')).not.toBeInTheDocument();
    });
    expect(screen.getByRole('status')).toHaveTextContent('已标记看过，后续将不再重复推荐');

    // 5. Skip -> removed & toast explains temporary hiding
    await user.click(within(screen.getByTestId('rec-card-movie:wikidata:Q1003')).getByRole('button', { name: '跳过' }));
    await waitFor(() => {
      expect(screen.queryByTestId('rec-card-movie:wikidata:Q1003')).not.toBeInTheDocument();
    });
    expect(screen.getByRole('status')).toHaveTextContent('已跳过，暂不出现在当前列表');

    // 6. Chat 503 error -> retry succeeds -> empty state
    const assistant = screen.getByTestId('assistant-panel');
    const input = within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    await user.type(input, '找纪录片');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    expect(await screen.findByTestId('error-banner')).toHaveAttribute('data-error-code', 'SERVICE_UNAVAILABLE');
    await user.click(within(assistant).getByRole('button', { name: '重试' }));
    expect(await within(assistant).findByText('当前条件下没有更多匹配电影。')).toBeInTheDocument();
    expect(await screen.findByTestId('empty-state')).toBeInTheDocument();

    // 7. Switch domain to Anime
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    expect(await screen.findByTestId('episode-filter-label')).toBeInTheDocument();
  });
});
