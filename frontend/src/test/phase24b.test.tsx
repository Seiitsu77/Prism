import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { AVAILABLE_THEMES, MOVIE_PROMINENT_THEMES } from '../constants/catalog';
import { resolveGenrePalette } from '../presentation/genrePalette';
import { ItemArtwork } from '../components/ItemArtwork';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 2.4B — Movie Discovery Experience', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('exposes the full 18-term centralized Chinese vocabulary with deterministic genre palettes', () => {
    const expected = [
      '心理博弈',
      '悬疑',
      '推理',
      '科幻',
      '奇幻',
      '冒险',
      '热血',
      '治愈',
      '恋爱',
      '喜剧',
      '日常',
      '校园',
      '运动',
      '音乐',
      '历史',
      '战争',
      '犯罪',
      '恐怖',
    ];
    expect(AVAILABLE_THEMES).toEqual(expected);
    expect(MOVIE_PROMINENT_THEMES).toContain('剧情');
    expect(MOVIE_PROMINENT_THEMES).toContain('纪录');
    expect(MOVIE_PROMINENT_THEMES).toContain('动作');
    expect(MOVIE_PROMINENT_THEMES).toContain('惊悚');
    expect(MOVIE_PROMINENT_THEMES).toContain('科幻');
    expect(MOVIE_PROMINENT_THEMES).toContain('犯罪');

    const scifiPalette = resolveGenrePalette(['科幻'], 'movie', '星环观测者');
    const crimePalette = resolveGenrePalette(['犯罪'], 'movie', '雨夜码头');
    const neutralPalette = resolveGenrePalette([], 'movie', '无标签影片');
    expect(scifiPalette.key).toBe('scifi');
    expect(crimePalette.key).toBe('crime');
    expect(neutralPalette.key).toBe('cinema-neutral');
    // Deterministic across calls
    expect(resolveGenrePalette(['科幻'], 'movie', '星环观测者')).toEqual(scifiPalette);
  });

  it('supports multi-genre selection, OR-match hint, clear all, and cross-domain switch removing max_minutes', async () => {
    const user = userEvent.setup();
    const recommendRequests: Array<{ filters: Record<string, unknown> }> = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-m1',
          filters: { domain: 'movie', themes: [], max_minutes: 120 },
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          items: [
            {
              item_key: 'movie:wikidata:Q900001',
              title: '灯塔里的钟',
              score: 0.91,
              evidence: ['悬疑'],
              minutes: 104,
            },
          ],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: Record<string, unknown> };
        recommendRequests.push(body);
        const themes = (body.filters.themes as string[]) ?? [];
        const isEmpty = themes.includes('恐怖');
        return jsonResponse({
          state_version: 1 + recommendRequests.length,
          snapshot_id: `snap-r-${recommendRequests.length}`,
          filters: body.filters,
          items: isEmpty
            ? []
            : [
                {
                  item_key: 'movie:wikidata:Q900002',
                  title: '轨道回声',
                  score: 0.88,
                  evidence: themes.length > 0 ? [themes[0]] : ['科幻'],
                  minutes: 112,
                },
              ],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // OR-match hint visible on Movie filter bar
    expect(await screen.findByTestId('filter-match-hint')).toHaveTextContent(
      '匹配任意已选主题即可',
    );

    // Movie filter bar now shows strictly the 13 supported movie target genres
    expect(screen.queryByTestId('filter-expand-themes')).not.toBeInTheDocument();

    // Multi-genre selection: 动作 (movie-only) + 科幻 (shared)
    await user.click(screen.getByTestId('filter-chip-动作'));
    await waitFor(() => {
      expect(screen.getByTestId('filter-chip-动作')).toHaveAttribute('aria-pressed', 'true');
    });
    await user.click(screen.getByTestId('filter-chip-科幻'));
    await waitFor(() => {
      expect(screen.getByTestId('filter-match-hint')).toHaveTextContent('已选 2 项');
    });
    expect(recommendRequests[1].filters).toEqual({
      domain: 'movie',
      themes: ['动作', '科幻'],
      max_minutes: 120,
    });

    // Switch domain to Anime -> strips max_minutes AND movie-only 动作, keeps shared 科幻
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    await waitFor(() => {
      expect(recommendRequests).toHaveLength(3);
    });
    expect(recommendRequests[2].filters).toEqual({
      domain: 'anime',
      themes: ['科幻'],
    });
    expect(recommendRequests[2].filters.max_minutes).toBeUndefined();

    // Anime secondary terms still expand cleanly (e.g. 恐怖 / 历史)
    await user.click(screen.getByTestId('filter-expand-themes'));
    expect(screen.getByTestId('filter-chip-恐怖')).toBeInTheDocument();

    // Clear all filters
    await user.click(screen.getByTestId('filter-clear-all'));
    await waitFor(() => {
      expect(recommendRequests).toHaveLength(4);
    });
    expect(recommendRequests[3].filters).toEqual({ domain: 'anime', themes: [] });

    // Switch back to Movie and test empty results recovery
    await user.click(screen.getByRole('tab', { name: '电影' }));
    await user.click(await screen.findByTestId('filter-chip-恐怖'));
    expect(await screen.findByTestId('empty-state')).toHaveTextContent('当前条件下暂无匹配结果');
  });

  it('renders intentional poster-free movie cinema plates without fabricating metadata in HTTP mode', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 1,
        snapshot_id: 'snap-poster-free',
        filters: { domain: 'movie', themes: [] },
        items: [
          {
            item_key: 'movie:wikidata:Q900099',
            title: 'A Very Long Multilingual Cinema Title / とても長い映画タイトル测试超长电影片名展示',
            score: 0.73,
            evidence: ['科幻'],
            minutes: null,
          },
        ],
        feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    const card = await screen.findByTestId('rec-card-movie:wikidata:Q900099');
    const plate = within(card).getByTestId('poster-placeholder');
    expect(plate).toHaveAttribute('data-variant', 'editorial-movie');
    expect(plate).toHaveAttribute('data-palette', 'scifi-cobalt');
    expect(plate).not.toHaveTextContent('暂无海报');
    // Zero fabricated rating / score / percentage / year / runtime
    expect(card).not.toHaveTextContent('0.73');
    expect(card).not.toHaveTextContent('73%');
    expect(card).not.toHaveTextContent('评分');
    expect(card).not.toHaveTextContent('分钟');
    expect(plate.querySelector('.tp-decade')).toBeNull();

    // Open detail drawer and close with Escape (a11y preserved)
    await user.click(within(card).getByRole('button', { name: /查看《.*》详情/ }));
    const drawer = await screen.findByTestId('item-detail-drawer');
    expect(within(drawer).getByTestId('poster-placeholder')).toHaveAttribute(
      'data-variant',
      'editorial-movie',
    );
    expect(within(drawer).getByTestId('detail-metadata-unavailable')).toBeInTheDocument();
    expect(within(drawer).getByTestId('detail-choose-btn')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByTestId('item-detail-drawer')).not.toBeInTheDocument();
    });
  });

  it('displays release year watermark only when release_year is explicitly supplied', () => {
    const { rerender } = render(
      <ItemArtwork domain="movie" title="无年份电影" tags={['悬疑']} />,
    );
    expect(screen.getByTestId('poster-placeholder').querySelector('.tp-decade')).toBeNull();

    rerender(
      <ItemArtwork
        domain="movie"
        title="灯塔里的钟"
        tags={['悬疑']}
        releaseYear={2019}
        runtimeMinutes={104}
      />,
    );
    expect(screen.getByTestId('poster-placeholder').querySelector('.tp-bottom-row')).toHaveTextContent(
      '2019',
    );
    expect(screen.getByTestId('poster-placeholder').querySelector('.tp-decade')).toHaveTextContent(
      '2010s',
    );
    expect(screen.getByTestId('poster-placeholder')).toHaveTextContent('104 分钟');
  });
});
