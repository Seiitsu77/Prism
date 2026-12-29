import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';
import { I18nProvider } from '../i18n/I18nContext';
import { ThemeProvider } from '../theme/ThemeContext';
import { parseSafeMarkdown } from '../presentation/safeMarkdown';
import { resolveGenrePalette } from '../presentation/genrePalette';
import { resolvePosterSpec } from '../presentation/typographicPoster';
import { WhyThisPanel } from '../components/WhyThisPanel';
import { SafeMessageContent } from '../components/SafeMessageContent';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 5 — Premium Discovery Experience & Backend Contract Alignment', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('removes legacy amber/gold/brown/orange tones from palettes and typographic posters', () => {
    const legacyHexRe = /#f59e0b|#fde68a|#d97706|#b45309|#d6a449|#c8a675|#b9935c|#8a3d30|#a29568|#1a1103/i;
    for (const genre of ['剧情', '喜剧', '动作', '科幻', '悬疑', '历史', '战争', '心理博弈']) {
      const gp = resolveGenrePalette([genre], 'movie', 'Seed');
      expect(JSON.stringify(gp)).not.toMatch(legacyHexRe);
      const spec = resolvePosterSpec({ itemKey: `movie:wikidata:Q1${genre.length}`, tags: [genre] });
      expect(JSON.stringify(spec.palette)).not.toMatch(legacyHexRe);
    }
  });

  it('parses safe Markdown without dangerouslySetInnerHTML and turns 《Title》 into clickable triggers', async () => {
    const user = userEvent.setup();
    const onTitleClick = vi.fn();
    const raw = '推荐 **两部作品**：\n- 《潮汐轨道》\n- `<script>alert(1)</script>`';
    const blocks = parseSafeMarkdown(raw);
    expect(blocks.map((b) => b.type)).toEqual(['paragraph', 'ul']);

    render(<SafeMessageContent text={raw} onTitleClick={onTitleClick} />);
    expect(document.querySelector('script')).toBeNull();
    await user.click(screen.getByRole('button', { name: '《潮汐轨道》' }));
    expect(onTitleClick).toHaveBeenCalledWith('潮汐轨道');
  });

  it('supports mock full-page SearchResultsView with shared refine/facets, real undo unlike, and restoring discovery filters', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const mock = new PrismMockServer({ persist: false, delayMs: 0 });
    const client = new PrismApiClient({ mode: 'mock', mockServer: mock });

    render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    await user.click(await screen.findByRole('tab', { name: '电影' }));
    await user.click(await screen.findByTestId('filter-chip-科幻'));

    await user.type(screen.getByTestId('catalog-search-input'), '潮汐轨道');
    const view = await screen.findByTestId('search-results-view');
    await waitFor(() => {
      expect(within(view).getByTestId('search-result-count')).toHaveTextContent('共找到 2 部');
    });

    await user.selectOptions(within(view).getByTestId('search-filter-year'), '2023');
    expect(await within(view).findByTestId('search-card-movie:mock:tidal-2023')).toBeInTheDocument();
    expect(within(view).queryByTestId('search-card-movie:mock:tidal-2016')).not.toBeInTheDocument();

    await user.click(within(view).getByTestId('search-like-movie:mock:tidal-2023'));
    await user.click(await within(view).findByTestId('search-unlike-movie:mock:tidal-2023'));
    expect(await within(view).findByTestId('search-like-movie:mock:tidal-2023')).toBeInTheDocument();

    await user.click(within(view).getByTestId('search-back-btn'));
    expect(screen.queryByTestId('search-results-view')).not.toBeInTheDocument();
    expect(screen.getByTestId('filter-chip-科幻')).toHaveAttribute('aria-pressed', 'true');
  });

  it('sends HTTP refine/facets across 33 -> 13 sci-fi -> 2 <=100 min matches, preserves refine on page 2, and executes page-2 like & undo', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');

    // Synthetic 33 prefix matches: first 13 have theme '科幻', and 2 of those have minutes <= 100.
    const all33 = Array.from({ length: 33 }, (_, i) => {
      const idx = i + 1;
      const isSciFi = idx <= 13;
      const minutes = isSciFi ? (idx <= 2 ? 96 : 128) : 115;
      return {
        item_key: `movie:synth:${idx}`,
        title: `星海 ${idx}`,
        release_year: idx % 2 === 0 ? 2022 : 2020,
        minutes,
        genres: isSciFi ? ['科幻'] : ['剧情'],
      };
    });

    const searchBodies: Array<Record<string, unknown>> = [];
    const feedbackBodies: Array<Record<string, unknown>> = [];
    let stateVersion = 1;
    let likedKeys: string[] = [];
    let activeEvents: Array<{
      event_id: string;
      action: 'like';
      item_key: string;
      title: string;
      state_version: number;
    }> = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: stateVersion,
          snapshot_id: 's-http-33',
          filters: { domain: 'movie', themes: [] },
          items: [{ item_key: 'movie:synth:base', title: '原点', score: 0.9, evidence: ['剧情'], minutes: 100 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
        });
      }
      if (url === '/api/v2/search') {
        const body = JSON.parse(String(init?.body)) as {
          query: string;
          domain: string;
          locale: string;
          limit: number;
          cursor: string | null;
          refine?: { theme?: string; year?: number; max_length?: number };
        };
        searchBodies.push(body);
        expect(body).not.toHaveProperty('filters');
        expect(body).toHaveProperty('refine');

        const offset = body.cursor ? Number(body.cursor) : 0;
        const refine = body.refine ?? {};
        const filtered = all33.filter((item) => {
          if (refine.theme && !item.genres.includes(refine.theme)) return false;
          if (refine.year != null && item.release_year !== refine.year) return false;
          if (refine.max_length != null && item.minutes > refine.max_length) return false;
          return true;
        });
        const page = filtered.slice(offset, offset + body.limit);
        const nextOffset = offset + page.length;
        const pageId = offset === 0 ? `srch-p1-${searchBodies.length}` : `srch-p2-${searchBodies.length}`;
        return jsonResponse({
          search_id: page.length > 0 ? pageId : null,
          expires_in: 900,
          items: page,
          next_cursor: nextOffset < filtered.length ? String(nextOffset) : null,
          facets: {
            themes: ['科幻', '剧情'],
            years: [2022, 2020],
            total: filtered.length,
          },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as {
          event_id: string;
          action: 'like' | 'undo';
          item_key?: string;
          search_id?: string;
          target_event_id?: string;
        };
        feedbackBodies.push(body);
        stateVersion += 1;
        if (body.action === 'like' && body.item_key) {
          likedKeys = [...likedKeys, body.item_key];
          activeEvents = [
            ...activeEvents,
            { event_id: body.event_id, action: 'like', item_key: body.item_key, title: '星海 11', state_version: stateVersion },
          ];
        } else if (body.action === 'undo' && body.target_event_id) {
          likedKeys = [];
          activeEvents = activeEvents.filter((ev) => ev.event_id !== body.target_event_id);
        }
        return jsonResponse({
          event_id: body.event_id,
          state_version: stateVersion,
          snapshot_id: 's-http-33',
          filters: { domain: 'movie', themes: [] },
          items: [{ item_key: 'movie:synth:base', title: '原点', score: 0.9, evidence: ['剧情'], minutes: 100 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    // 1. Initial HTTP search sends refine: {} and gets total = 33
    await user.type(await screen.findByTestId('catalog-search-input'), '星海');
    const view = await screen.findByTestId('search-results-view');
    await waitFor(() => expect(within(view).getByTestId('search-result-count')).toHaveTextContent('共找到 33 部'));
    expect(searchBodies[0].refine).toEqual({});
    expect(searchBodies[0].cursor).toBeNull();

    // 2. Select single-value theme '科幻' -> total = 13, cursor reset to null
    await user.click(within(view).getByTestId('search-filter-theme-科幻'));
    await waitFor(() => expect(within(view).getByTestId('search-result-count')).toHaveTextContent('共找到 13 部'));
    const sciFiReq = searchBodies[searchBodies.length - 1];
    expect(sciFiReq.refine).toEqual({ theme: '科幻' });
    expect(sciFiReq.cursor).toBeNull();

    // 3. Load page 2 -> preserves exact refine: { theme: '科幻' }, gets distinct search_id
    await user.click(within(view).getByTestId('search-view-load-more'));
    const page2Card = await within(view).findByTestId('search-card-movie:synth:11');
    const page2Req = searchBodies[searchBodies.length - 1];
    expect(page2Req.refine).toEqual({ theme: '科幻' });
    expect(page2Req.cursor).toBe('10');
    const page2SearchId = page2Card.getAttribute('data-search-id');
    expect(page2SearchId).toMatch(/^srch-p2-/);

    // 4. Like item on page 2 -> sends page 2's search_id (no snapshot_id), then Undo uses event_id
    await user.click(within(view).getByTestId('search-like-movie:synth:11'));
    const unlikeBtn = await within(view).findByTestId('search-unlike-movie:synth:11');
    expect(feedbackBodies[0].search_id).toBe(page2SearchId);
    expect(feedbackBodies[0]).not.toHaveProperty('snapshot_id');
    const likeEventId = feedbackBodies[0].event_id;

    await user.click(unlikeBtn);
    expect(await within(view).findByTestId('search-like-movie:synth:11')).toBeInTheDocument();
    expect(feedbackBodies[1].action).toBe('undo');
    expect(feedbackBodies[1].target_event_id).toBe(likeEventId);

    // 5. Add max_length: 100 -> clears cursor, total = 2
    await user.selectOptions(within(view).getByTestId('search-filter-length'), '100');
    await waitFor(() => expect(within(view).getByTestId('search-result-count')).toHaveTextContent('共找到 2 部'));
    const lenReq = searchBodies[searchBodies.length - 1];
    expect(lenReq.refine).toEqual({ theme: '科幻', max_length: 100 });
    expect(lenReq.cursor).toBeNull();
  });

  it('opens full-page search from chat catalog_search without mutating session, and blocks stale chat responses', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    let recommendCount = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 4,
          snapshot_id: 'snap-anime-keep',
          filters: { domain: 'anime', themes: ['科幻'], max_episodes: 12 },
          items: [{ item_key: 'anime:s:1', title: '风筝线', score: 0.9, evidence: ['科幻'], episodes: 12 }],
          feedback: { saved_item_keys: [], liked_item_keys: ['anime:s:1'], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        recommendCount += 1;
        return jsonResponse({});
      }
      if (url === '/api/v2/chat?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { message: string };
        if (body.message.includes('过期')) {
          // Stale version strictly older than current 4 -> MUST NOT hijack UI
          return jsonResponse({
            state_version: 2,
            snapshot_id: 'snap-old',
            filters: { domain: 'anime', themes: [] },
            items: [],
            reply: '旧响应',
            catalog_search: { query: '错误劫持', domain: 'movie' },
          });
        }
        return jsonResponse({
          state_version: 4,
          snapshot_id: 'snap-anime-keep',
          filters: { domain: 'anime', themes: ['科幻'], max_episodes: 12 },
          items: [{ item_key: 'anime:s:1', title: '风筝线', score: 0.9, evidence: ['科幻'], episodes: 12 }],
          feedback: { saved_item_keys: [], liked_item_keys: ['anime:s:1'], active_events: [] },
          reply: '帮你打开《星海》的电影搜索结果。',
          catalog_search: { query: '星海', domain: 'movie' },
        });
      }
      if (url === '/api/v2/search') {
        return jsonResponse({
          search_id: 'srch-cat-1',
          expires_in: 900,
          items: [{ item_key: 'movie:s:9', title: '星海纪事', release_year: 2021, minutes: 108 }],
          next_cursor: null,
          facets: { themes: ['科幻'], years: [2021], total: 1 },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    const scroller = await screen.findByTestId('dashboard-scroll-container');
    await screen.findByRole('heading', { name: '风筝线' });
    scroller.scrollTop = 180;
    fireEvent.scroll(scroller);

    const assistant = screen.getByTestId('assistant-panel');
    const input = within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' });

    // Stale chat response with catalog_search must NOT open search view
    await user.type(input, '过期测试');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    await waitFor(() => expect(screen.queryByTestId('search-results-view')).not.toBeInTheDocument());

    // Valid catalog_search opens movie search while preserving anime session & liked count
    await user.type(input, '找找星海电影');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    const searchView = await screen.findByTestId('search-results-view');
    expect(searchView).toHaveAttribute('data-search-domain', 'movie');
    expect(await within(searchView).findByTestId('search-card-movie:s:9')).toBeInTheDocument();
    expect(recommendCount).toBe(0);

    // Back restores original anime tab, list, and scroll position
    await user.click(within(searchView).getByTestId('search-back-btn'));
    expect(screen.queryByTestId('search-results-view')).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: '动漫' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('heading', { name: '风筝线' })).toBeInTheDocument();
    expect(screen.getByTestId('liked-count')).toHaveTextContent('1');
  });

  it('loads /explanations?include=comparison then on-demand ?include=prose, hides null viewing, and preserves base on prose timeout', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const explanationUrls: string[] = [];
    let proseBehavior: 'null' | 'timeout' = 'null';

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-exp-1',
          filters: { domain: 'movie', themes: ['科幻'] },
          items: [{ item_key: 'movie:w:99', title: '轨道9', score: 0.9, evidence: ['科幻'], minutes: 99 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: ['movie:w:24'], active_events: [] },
        });
      }
      if (url.startsWith('/api/v2/explanations')) {
        explanationUrls.push(url);
        if (url.includes('include=prose')) {
          if (proseBehavior === 'timeout') {
            throw Object.assign(new Error('Aborted'), { name: 'AbortError' });
          }
          return jsonResponse({
            snapshot_id: 'snap-exp-1',
            item_key: 'movie:w:99',
            category: 'preference',
            reasons: [
              {
                kind: 'preference',
                reference: { item_key: 'movie:w:24', title: '回声湾' },
                evidence: [{ field: 'genres', values: ['科幻'] }],
                comparison: { pick_only: ['悬疑'], liked_only: ['剧情'], minutes_delta: -5 },
              },
            ],
            prose: {
              ranking: '因与《回声湾》同属科幻而推荐。',
              viewing: null,
              version: 'voice-1',
            },
          });
        }
        return jsonResponse({
          snapshot_id: 'snap-exp-1',
          item_key: 'movie:w:99',
          category: 'preference',
          reasons: [
            {
              kind: 'preference',
              reference: { item_key: 'movie:w:24', title: '回声湾' },
              evidence: [{ field: 'genres', values: ['科幻'] }],
              comparison: { pick_only: ['悬疑'], liked_only: ['剧情'], minutes_delta: -5 },
            },
          ],
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    const card = await screen.findByTestId('rec-card-movie:w:99');
    await user.click(within(card).getByRole('button', { name: /为什么推荐/ }));

    // Stage 1 hits ?include=comparison ONLY and shows comparison marked non-ranking
    const cmp = await screen.findByTestId('why5-comparison-section');
    expect(explanationUrls[0]).toBe('/api/v2/explanations?include=comparison');
    expect(cmp).toHaveTextContent('仅作对照 · 未参与排序');
    expect(cmp).toHaveTextContent('比参照作品短 5 分钟');

    // Stage 2 (viewing === null) hides viewing section completely
    await user.click(screen.getByTestId('why5-viewing-toggle'));
    await waitFor(() => {
      expect(explanationUrls[1]).toBe('/api/v2/explanations?include=comparison&include=prose');
    });
    expect(screen.getByTestId('why5-highlight')).toHaveTextContent('因与《回声湾》同属科幻而推荐。');
    expect(screen.queryByTestId('why5-viewing-section')).not.toBeInTheDocument();

    // Close & reopen to test prose timeout keeping base explanation intact
    await user.keyboard('{Escape}');
    proseBehavior = 'timeout';
    await user.click(within(card).getByRole('button', { name: /为什么推荐/ }));
    await screen.findByTestId('why5-comparison-section');
    await user.click(screen.getByTestId('why5-viewing-toggle'));
    expect(await screen.findByTestId('why5-prose-error')).toHaveTextContent('看点加载超时，已保留基础推荐理由。');
    expect(screen.getByTestId('why5-comparison-section')).toBeInTheDocument();
  });

  it('honestly degrades when legacy backend rejects refine with 422 instead of faking filtered page 1', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const bodies: Array<Record<string, unknown>> = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 's-legacy',
          filters: { domain: 'movie', themes: [] },
          items: [{ item_key: 'movie:w:1', title: '星海', score: 0.9, evidence: ['科幻'], minutes: 100 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/search') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        bodies.push(body);
        if ('refine' in body) {
          return jsonResponse({ error: { code: 'INVALID_REQUEST', message: 'Extra inputs are not permitted' } }, 422);
        }
        return jsonResponse({
          search_id: 'srch-legacy-1',
          expires_in: 900,
          items: [{ item_key: 'movie:w:2', title: '星海奇旅', release_year: 2022, minutes: 110 }],
          next_cursor: null,
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    await user.type(await screen.findByTestId('catalog-search-input'), '星海');
    expect(await screen.findByTestId('search-refine-unsupported-note')).toBeInTheDocument();
    expect(bodies[0]).toHaveProperty('refine');
    expect(bodies[1]).not.toHaveProperty('refine');
  });

  it('renders layered WhyThisPanel with streaming slot', async () => {
    const user = userEvent.setup();
    const onStopStream = vi.fn();

    render(
      <I18nProvider initialLocale="zh-CN">
        <WhyThisPanel
          item={{ item_key: 'movie:w:99', title: '轨道9', score: 0.9, evidence: ['科幻'], minutes: 99 }}
          filters={{ domain: 'movie', themes: [] }}
          metadata={null}
          explanationData={{
            snapshot_id: 's-1',
            item_key: 'movie:w:99',
            category: 'preference',
            reasons: [
              {
                kind: 'preference',
                reference: { item_key: 'movie:w:24', title: '回声湾' },
                evidence: [
                  { field: 'genres', values: ['科幻'] },
                  { field: 'creators', values: [] },
                  { field: 'minutes', values: [99, 104] },
                ],
              },
            ],
          }}
          explanationLoading={false}
          explanationError={null}
          streamingText="正在补充观影体验说明…"
          isStreaming
          onStopStream={onStopStream}
          isSyntheticFixture
        />
      </I18nProvider>,
    );

    const panel = screen.getByTestId('why5-panel');
    expect(panel).toHaveTextContent('合成演示样例');
    expect(panel).toHaveTextContent('有共同的主创');
    expect(panel).not.toHaveTextContent('导演');
    await user.click(within(panel).getByRole('button', { name: '停止' }));
    expect(onStopStream).toHaveBeenCalledTimes(1);
  });
});
