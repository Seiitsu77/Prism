import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { I18nProvider } from '../i18n/I18nContext';
import { ThemeProvider } from '../theme/ThemeContext';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function mockMatchMedia(mobile: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: mobile && query.includes('max-width'),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

describe('Phase 5 Round 2 — Homonym title clicks, mobile drawer reveal & search like toast', () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockMatchMedia(false);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    mockMatchMedia(false);
  });

  it('does not blindly open the first homonym on plain-text 《Title》 clicks in chat (ZH & EN, duplicate links, cross-page)', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');

    const bay2001 = {
      item_key: 'movie:wikidata:Q900023',
      title: 'Echo Bay',
      release_year: 2001,
      minutes: 103,
      genres: ['Drama'],
    };
    const bay2002 = {
      item_key: 'movie:wikidata:Q900024',
      title: 'Echo Bay',
      release_year: 2002,
      minutes: 104,
      genres: ['Drama'],
    };
    const baySameYear = {
      item_key: 'movie:wikidata:Q900025',
      title: 'Echo Bay',
      release_year: 2002,
      minutes: 118,
      genres: ['Mystery'],
    };

    const feedbackBodies: Array<Record<string, unknown>> = [];
    const searchBodies: Array<Record<string, unknown>> = [];
    let version = 1;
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
          state_version: version,
          snapshot_id: 'snap-r2-en',
          filters: { domain: 'movie', themes: [] },
          items: [
            { item_key: bay2001.item_key, title: 'Echo Bay', score: 0.92, evidence: ['剧情'], minutes: 103 },
          ],
          display: { locale: 'en', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        return jsonResponse({
          state_version: version,
          snapshot_id: 'snap-r2-en',
          filters: { domain: 'movie', themes: [] },
          items: [
            { item_key: bay2001.item_key, title: 'Echo Bay', score: 0.92, evidence: ['剧情'], minutes: 103 },
          ],
          display: { locale: 'en', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
          reply: 'Found 2 matching titles: 《Echo Bay》 (2001) and 《Echo Bay》 (2002). Which one?',
          catalog_search: { query: 'Echo Bay', domain: 'movie' },
        });
      }
      if (url === '/api/v2/search') {
        const body = JSON.parse(String(init?.body)) as { cursor: string | null; query: string };
        searchBodies.push(body);
        if (!body.cursor) {
          return jsonResponse({
            search_id: 'srch-r2-p1',
            expires_in: 900,
            items: [bay2001],
            next_cursor: '1',
            facets: { themes: ['Drama', 'Mystery'], years: [2002, 2001], total: 3 },
          });
        }
        return jsonResponse({
          search_id: 'srch-r2-p2',
          expires_in: 900,
          items: [bay2002, baySameYear],
          next_cursor: null,
          facets: { themes: ['Drama', 'Mystery'], years: [2002, 2001], total: 3 },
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
        version += 1;
        if (body.action === 'like' && body.item_key) {
          likedKeys = [...likedKeys, body.item_key];
          activeEvents = [
            ...activeEvents,
            { event_id: body.event_id, action: 'like', item_key: body.item_key, title: 'Echo Bay', state_version: version },
          ];
        } else if (body.action === 'undo' && body.target_event_id) {
          likedKeys = [];
          activeEvents = activeEvents.filter((ev) => ev.event_id !== body.target_event_id);
        }
        return jsonResponse({
          event_id: body.event_id,
          state_version: version,
          snapshot_id: 'snap-r2-en',
          filters: { domain: 'movie', themes: [] },
          items: [
            { item_key: bay2001.item_key, title: 'Echo Bay', score: 0.92, evidence: ['剧情'], minutes: 103 },
          ],
          display: { locale: 'en', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: likedKeys, active_events: activeEvents },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <ThemeProvider>
        <I18nProvider initialLocale="en">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    const assistant = await screen.findByTestId('assistant-panel');
    await screen.findByTestId('rec-card-movie:wikidata:Q900023');

    await user.type(within(assistant).getByRole('textbox', { name: 'Message Prism Assistant' }), 'Find Echo Bay');
    await user.click(within(assistant).getByRole('button', { name: 'Send message' }));

    const searchView = await screen.findByTestId('search-results-view');
    await within(searchView).findByTestId('search-card-movie:wikidata:Q900023');

    // Clicking the SECOND plain-text 《Echo Bay》 link in chat must NOT open Q900023 detail drawer!
    const titleButtons = within(assistant).getAllByRole('button', { name: '《Echo Bay》' });
    expect(titleButtons.length).toBe(2);
    await user.click(titleButtons[1]);
    expect(screen.queryByTestId('item-detail-drawer')).not.toBeInTheDocument();
    expect(screen.getByTestId('search-results-view')).toBeInTheDocument();
    expect(feedbackBodies).toHaveLength(0);

    // Load page 2 where 2002 Q900024 (104 min) and same-year 2002 Q900025 (118 min) live
    await user.click(within(searchView).getByTestId('search-view-load-more'));
    const card2002 = await within(searchView).findByTestId('search-card-movie:wikidata:Q900024');
    const cardSameYear = await within(searchView).findByTestId('search-card-movie:wikidata:Q900025');
    expect(card2002).toHaveTextContent('2002');
    expect(card2002).toHaveTextContent('104 min');
    expect(cardSameYear).toHaveTextContent('2002');
    expect(cardSameYear).toHaveTextContent('118 min');
    expect(card2002).toHaveAttribute('data-search-id', 'srch-r2-p2');

    // Opening the 2002 card opens Q900024 (104 min), NOT Q900023!
    await user.click(within(card2002).getByRole('button', { name: 'Details' }));
    const drawer = await screen.findByTestId('item-detail-drawer');
    expect(drawer).toHaveAttribute('data-item-key', 'movie:wikidata:Q900024');
    expect(drawer).toHaveTextContent('104 min');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('item-detail-drawer')).not.toBeInTheDocument());

    // Liking Q900024 from page 2 uses srch-r2-p2, does NOT mark Q900023 liked,
    // and toast must NOT falsely say "removed it from this list"!
    await user.click(within(card2002).getByTestId('search-like-movie:wikidata:Q900024'));
    await waitFor(() => expect(feedbackBodies).toHaveLength(1));
    expect(feedbackBodies[0].item_key).toBe('movie:wikidata:Q900024');
    expect(feedbackBodies[0].search_id).toBe('srch-r2-p2');
    expect(feedbackBodies[0]).not.toHaveProperty('snapshot_id');
    expect(within(screen.getByTestId('search-card-movie:wikidata:Q900023')).getByTestId('search-like-movie:wikidata:Q900023')).toBeInTheDocument();

    const toast = await screen.findByRole('status');
    expect(toast).not.toHaveTextContent(/removed it from this list/i);
    expect(toast).toHaveTextContent(/Echo Bay/);

    // Undo restores Q900024 cleanly using the exact like event_id
    await user.click(within(card2002).getByTestId('search-unlike-movie:wikidata:Q900024'));
    await waitFor(() => expect(feedbackBodies).toHaveLength(2));
    expect(feedbackBodies[1].action).toBe('undo');
    expect(feedbackBodies[1].target_event_id).toBe(feedbackBodies[0].event_id);
  });

  it('closes mobile assistant drawer on confirmed catalog_search and title clicks, while preserving draft and return state', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    mockMatchMedia(true);

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-mob-1',
          filters: { domain: 'anime', themes: ['Sci-Fi'], max_episodes: 12 },
          items: [{ item_key: 'anime:s:1', title: 'Kite Line', score: 0.9, evidence: ['科幻'], episodes: 12 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: ['anime:s:1'], active_events: [] },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-mob-1',
          filters: { domain: 'anime', themes: ['Sci-Fi'], max_episodes: 12 },
          items: [{ item_key: 'anime:s:1', title: 'Kite Line', score: 0.9, evidence: ['科幻'], episodes: 12 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: ['anime:s:1'], active_events: [] },
          reply: '找到 2 部：《回声湾》',
          catalog_search: { query: '回声湾', domain: 'movie' },
        });
      }
      if (url === '/api/v2/search') {
        return jsonResponse({
          search_id: 'srch-mob-1',
          expires_in: 900,
          items: [{ item_key: 'movie:w:24', title: '回声湾', release_year: 2002, minutes: 104 }],
          next_cursor: null,
          facets: { themes: ['剧情'], years: [2002], total: 1 },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const { container } = render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    const scroller = await screen.findByTestId('dashboard-scroll-container');
    await screen.findByRole('heading', { name: 'Kite Line' });
    scroller.scrollTop = 160;
    fireEvent.scroll(scroller);

    // Open mobile assistant drawer
    await user.click(screen.getByRole('button', { name: '打开 Prism 助手' }));
    const rail = container.querySelector('.prism-assistant-rail');
    expect(rail).toHaveClass('is-mobile-open');

    const assistant = screen.getByTestId('assistant-panel');
    await user.type(within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }), '找找回声湾');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));

    // Search view loads AND mobile drawer MUST close automatically so user sees results!
    const searchView = await screen.findByTestId('search-results-view');
    await within(searchView).findByTestId('search-card-movie:w:24');
    await waitFor(() => expect(rail).not.toHaveClass('is-mobile-open'));
    expect(document.activeElement).toBe(within(searchView).getByTestId('search-results-heading'));

    // Reopen drawer -> ordinary Q&A and failed chat MUST keep drawer open
    await user.click(screen.getByRole('button', { name: '打开 Prism 助手' }));
    expect(rail).toHaveClass('is-mobile-open');
    const composer = within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    await user.type(composer, '保留草稿');
    await user.click(within(assistant).getByRole('button', { name: '《回声湾》' }));
    await waitFor(() => expect(rail).not.toHaveClass('is-mobile-open'));
    expect(composer).toHaveValue('保留草稿');

    // Back restores original anime tab, list, liked count, and scrollTop
    await user.click(within(searchView).getByTestId('search-back-btn'));
    expect(screen.queryByTestId('search-results-view')).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: '动漫' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByTestId('liked-count')).toHaveTextContent('1');
  });

  it('keeps mobile assistant drawer open on ordinary Q&A, failed chat, and stale chat responses', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    mockMatchMedia(true);
    let chatMode: 'qa' | 'fail' | 'stale' = 'qa';

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 5,
          snapshot_id: 'snap-keep-open',
          filters: { domain: 'movie', themes: [] },
          items: [{ item_key: 'movie:w:1', title: '原点', score: 0.9, evidence: ['剧情'], minutes: 100 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        if (chatMode === 'fail') {
          return jsonResponse({ error: { code: 'SERVICE_UNAVAILABLE', message: '暂不可用' } }, 503);
        }
        if (chatMode === 'stale') {
          return jsonResponse({
            state_version: 2,
            snapshot_id: 'snap-old',
            filters: { domain: 'movie', themes: [] },
            items: [],
            reply: '过期响应',
            catalog_search: { query: '错误劫持', domain: 'movie' },
          });
        }
        return jsonResponse({
          state_version: 5,
          snapshot_id: 'snap-keep-open',
          filters: { domain: 'movie', themes: [] },
          items: [{ item_key: 'movie:w:1', title: '原点', score: 0.9, evidence: ['剧情'], minutes: 100 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
          reply: '普通问答回复，不打开搜索。',
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const { container } = render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    await screen.findByRole('heading', { name: '原点' });
    await user.click(screen.getByRole('button', { name: '打开 Prism 助手' }));
    const rail = container.querySelector('.prism-assistant-rail');
    const assistant = screen.getByTestId('assistant-panel');
    const composer = within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' });

    // Ordinary Q&A keeps drawer open
    await user.type(composer, '你好');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    expect(await within(assistant).findByText('普通问答回复，不打开搜索。')).toBeInTheDocument();
    expect(rail).toHaveClass('is-mobile-open');

    // Failed chat keeps drawer open
    chatMode = 'fail';
    await user.type(composer, '失败测试');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    await waitFor(() => expect(within(assistant).getByRole('button', { name: '重试' })).toBeInTheDocument());
    expect(rail).toHaveClass('is-mobile-open');

    // Stale chat with catalog_search must NOT close drawer or open search
    chatMode = 'stale';
    await user.clear(composer);
    await user.type(composer, '过期测试');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    await waitFor(() => expect(screen.queryByTestId('search-results-view')).not.toBeInTheDocument());
    expect(rail).toHaveClass('is-mobile-open');
  });
});
