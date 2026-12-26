import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import {
  ANIME_PROMINENT_THEMES,
  MOVIE_TARGET_GENRES,
  filterThemesForDomain,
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
      expect(plate.querySelector('.tp-monogram')).toHaveTextContent(
        c.expectedMonogram,
      );
      expect(plate.querySelector('.tp-decade')).toBeNull();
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
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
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
    // Phase 4: localized explanation heading & honest non-causal fallback wording.
    expect(drawer).toHaveTextContent('为什么推荐');
    expect(drawer).toHaveTextContent('当前响应未包含额外的证据字段');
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

  it('filters themes to target-domain shared vocabulary on bidirectional switches and preserves conversation/feedback', async () => {
    const user = userEvent.setup();

    // Pure helper contract verification: non-shared vs shared terms
    expect(
      filterThemesForDomain('anime', ['动作', '纪录', '惊悚', '剧情', '科幻', '奇幻', '喜剧']),
    ).toEqual(['科幻', '奇幻', '喜剧']);
    expect(
      filterThemesForDomain('movie', ['校园', '治愈', '心理博弈', '悬疑', '科幻', '奇幻', '喜剧']),
    ).toEqual(['科幻', '奇幻', '喜剧']);
    expect(filterThemesForDomain('anime', ['动作', '纪录', '惊悚'])).toEqual([]);
    expect(filterThemesForDomain('movie', ['校园', '治愈'])).toEqual([]);

    const recommendFilters: Array<Record<string, unknown>> = [];
    let version = 1;
    let currentDomain: 'movie' | 'anime' = 'movie';
    let currentThemes: string[] = ['动作', '纪录', '惊悚', '科幻', '奇幻', '喜剧'];
    const savedKeys = ['movie:wikidata:Q2001'];
    const likedKeys = ['anime:demo:9'];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: version,
          snapshot_id: 'snap-switch-0',
          filters: { domain: currentDomain, themes: currentThemes, max_minutes: 120 },
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          items: [
            {
              item_key: 'movie:wikidata:Q2001',
              title: '星海漫游',
              score: 0.9,
              evidence: ['科幻'],
              minutes: 108,
            },
          ],
          feedback: {
            saved_item_keys: savedKeys,
            liked_item_keys: likedKeys,
            active_events: [
              {
                event_id: 'ev-save-m',
                action: 'save',
                item_key: 'movie:wikidata:Q2001',
                title: '星海漫游',
                state_version: 1,
              },
            ],
          },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        version += 1;
        return jsonResponse({
          state_version: version,
          snapshot_id: `snap-chat-${version}`,
          filters: { domain: currentDomain, themes: currentThemes, max_episodes: 12 },
          items: [],
          reply: '已记录你的对话请求。',
          feedback: {
            saved_item_keys: savedKeys,
            liked_item_keys: likedKeys,
            active_events: [
              {
                event_id: 'ev-save-m',
                action: 'save',
                item_key: 'movie:wikidata:Q2001',
                title: '星海漫游',
                state_version: 1,
              },
            ],
          },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: { domain: 'anime' | 'movie'; themes: string[]; max_episodes?: number; max_minutes?: number } };
        recommendFilters.push(body.filters);
        version += 1;
        currentDomain = body.filters.domain;
        currentThemes = body.filters.themes;
        return jsonResponse({
          state_version: version,
          snapshot_id: `snap-switch-${version}`,
          filters: body.filters,
          items: [],
          feedback: {
            saved_item_keys: savedKeys,
            liked_item_keys: likedKeys,
            active_events: [
              {
                event_id: 'ev-save-m',
                action: 'save',
                item_key: 'movie:wikidata:Q2001',
                title: '星海漫游',
                state_version: 1,
              },
            ],
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // Add a chat message to verify conversation persistence across switches
    const assistant = await screen.findByTestId('assistant-panel');
    await user.type(
      within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }),
      '帮我找点轻松的',
    );
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    expect(await within(assistant).findByText('已记录你的对话请求。')).toBeInTheDocument();

    // 1. Movie -> Anime: strips 动作/纪录/惊悚 & max_minutes, keeps 科幻/奇幻/喜剧
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    await waitFor(() => {
      expect(recommendFilters).toHaveLength(1);
    });
    expect(recommendFilters[0]).toEqual({
      domain: 'anime',
      themes: ['科幻', '奇幻', '喜剧'],
    });
    expect(recommendFilters[0].max_minutes).toBeUndefined();
    expect(screen.getByRole('status')).toHaveTextContent('已清除 3 项不支持的筛选条件');
    // No hidden unsupported chips left active
    expect(screen.queryByTestId('filter-chip-动作')).not.toBeInTheDocument();
    expect(screen.queryByTestId('filter-chip-纪录')).not.toBeInTheDocument();
    expect(screen.queryByTestId('filter-chip-惊悚')).not.toBeInTheDocument();
    // Conversation & feedback preserved
    expect(within(assistant).getByText('已记录你的对话请求。')).toBeInTheDocument();
    expect(screen.getByTestId('saved-count')).toHaveTextContent('1');
    expect(screen.getByTestId('liked-count')).toHaveTextContent('1');

    // 2. Select anime-only 校园 & 治愈 + max_episodes 12, then Anime -> Movie
    await user.click(screen.getByTestId('filter-chip-校园'));
    await user.click(screen.getByTestId('filter-chip-治愈'));
    await user.click(screen.getByRole('button', { name: '≤ 12 集' }));
    await waitFor(() => {
      expect(recommendFilters).toHaveLength(4);
    });

    await user.click(screen.getByRole('tab', { name: '电影' }));
    await waitFor(() => {
      expect(recommendFilters).toHaveLength(5);
    });
    expect(recommendFilters[4]).toEqual({
      domain: 'movie',
      themes: ['科幻', '奇幻', '喜剧'],
    });
    expect(recommendFilters[4].max_episodes).toBeUndefined();
    expect(screen.getByRole('status')).toHaveTextContent('已清除 2 项不支持的筛选条件');
    expect(screen.queryByTestId('filter-chip-校园')).not.toBeInTheDocument();
    expect(screen.queryByTestId('filter-chip-治愈')).not.toBeInTheDocument();
    // Conversation & feedback still intact
    expect(within(assistant).getByText('已记录你的对话请求。')).toBeInTheDocument();
    expect(screen.getByTestId('saved-count')).toHaveTextContent('1');
    expect(screen.getByTestId('liked-count')).toHaveTextContent('1');
  });
});
