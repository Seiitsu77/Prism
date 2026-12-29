import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';
import { I18nProvider } from '../i18n/I18nContext';
import {
  containsCjk,
  displaySecondaryTitle,
  isPendingLocalizedTitle,
} from '../presentation/bilingualTitles';
import type { Item } from '../types/contract';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 4 — Dark Theme, Full-Catalog Search, Disambiguation, Explanations & Honest Capabilities', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('prevents Chinese subtitle on English cards and masks pending CJK legacy titles while lookup is in flight', () => {
    const entry = {
      item_key: 'movie:wikidata:Q900001',
      title_zh_cn: '回声之城',
      title_en: 'City of Echoes',
      poster_url: null,
    };
    expect(displaySecondaryTitle(entry, 'zh-CN', entry)).toBe('City of Echoes');
    expect(displaySecondaryTitle(entry, 'en', entry)).toBeNull();

    expect(containsCjk('回声之城')).toBe(true);
    expect(containsCjk('City of Echoes')).toBe(false);

    // Pending lookup in English mode masks legacy Chinese title so it does not flash Chinese.
    expect(
      isPendingLocalizedTitle(
        { item_key: 'movie:wikidata:Q900001', title: '回声之城' },
        'en',
        undefined,
        true,
      ),
    ).toBe(true);
    // Settled lookup or non-CJK legacy title or zh-CN mode are never masked.
    expect(
      isPendingLocalizedTitle(
        { item_key: 'movie:wikidata:Q900001', title: '回声之城' },
        'en',
        entry,
        true,
      ),
    ).toBe(false);
    expect(
      isPendingLocalizedTitle(
        { item_key: 'movie:wikidata:Q900001', title: 'Legacy Echoes' },
        'en',
        undefined,
        true,
      ),
    ).toBe(false);
    expect(
      isPendingLocalizedTitle(
        { item_key: 'movie:wikidata:Q900001', title: '回声之城' },
        'en',
        undefined,
        false,
      ),
    ).toBe(false);
  });

  it('renders runtime exactly once per movie card, exposes item_key and "为什么推荐", and states EN chat caveat once', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');

    const movie: Item = {
      item_key: 'movie:wikidata:Q4242',
      title: '轨道回声',
      score: 0.9,
      evidence: ['科幻'],
      minutes: 96,
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-p4',
          filters: { domain: 'movie', themes: [] },
          items: [movie],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/presentations/lookup') {
        return jsonResponse({
          items: [
            {
              item_key: 'movie:wikidata:Q4242',
              title_zh_cn: '轨道回声',
              title_en: 'Orbital Echo',
              poster_url: null,
            },
          ],
        });
      }
      if (url.startsWith('/api/v2/explanations')) {
        return jsonResponse({
          snapshot_id: 'snap-p4',
          item_key: 'movie:wikidata:Q4242',
          category: 'exploration',
          reasons: [
            {
              kind: 'exploration',
              reference: null,
              evidence: [{ field: 'genres', values: ['科幻'] }],
            },
          ],
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    const card = await screen.findByTestId('rec-card-movie:wikidata:Q4242');
    // Runtime appears exactly once on the card (no duplicate corner/poster badge).
    expect(within(card).getAllByText(/96 分钟/)).toHaveLength(1);
    // Phase 5 policy: no raw item_key / Wikidata QID shown in normal user UI.
    expect(card).not.toHaveTextContent('movie:wikidata:Q4242');
    expect(card).toHaveAttribute('data-item-key', 'movie:wikidata:Q4242');

    // Click "为什么推荐" -> opens detail drawer separated into Why this & Synopsis (no fabricated preference).
    await user.click(within(card).getByTestId('why-btn-movie:wikidata:Q4242'));
    const drawer = await screen.findByTestId('item-detail-drawer');
    expect(within(drawer).getByTestId('detail-why-section')).toHaveTextContent('为什么推荐');
    expect(await within(drawer).findByTestId('detail-explanation-list')).toHaveTextContent('科幻');
    expect(within(drawer).getByTestId('detail-why-section')).toHaveTextContent('不代表个人偏好');
    expect(within(drawer).getByTestId('detail-metadata-unavailable')).toHaveTextContent('暂无获准展示的剧情简介');
    await user.keyboard('{Escape}');

    // Switch to English: Chinese-prompt caveat appears ONCE in assistant panel, zero Chinese subtitle on card.
    await user.click(screen.getByTestId('locale-toggle-btn'));
    const cardEn = screen.getByTestId('rec-card-movie:wikidata:Q4242');
    expect(within(cardEn).getByRole('heading', { name: 'Orbital Echo' })).toBeInTheDocument();
    expect(cardEn).not.toHaveTextContent('轨道回声');

    const assistant = screen.getByTestId('assistant-panel');
    const caveatMatches = assistant.textContent?.match(/Chinese prompts only/gi) ?? [];
    expect(caveatMatches).toHaveLength(1);
  });

  it('supports mock full-catalog search with "/" focus, Esc dismiss, homonym disambiguation, zero mutation on search, search_id Like, and undo', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const mock = new PrismMockServer({ persist: false, delayMs: 0 });
    const client = new PrismApiClient({ mode: 'mock', mockServer: mock });

    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    // Switch to Movie so search targets movie catalog
    await user.click(await screen.findByRole('tab', { name: '电影' }));
    await waitFor(() => expect(screen.getByTestId('candidate-count')).toHaveTextContent('2'));
    const versionBefore = client.getLastAcceptedVersion();

    // Global "/" focuses the persistent search bar
    await user.keyboard('/');
    const searchInput = screen.getByTestId('catalog-search-input');
    expect(searchInput).toHaveFocus();

    // Search homonymous "潮汐轨道" -> full-page SearchResultsView distinguishes 2016 vs 2023 by year & runtime (no raw item_key).
    await user.type(searchInput, '潮汐轨道');
    const searchView = await screen.findByTestId('search-results-view');
    const tidal2016 = await within(searchView).findByTestId('search-card-movie:mock:tidal-2016');
    const tidal2023 = within(searchView).getByTestId('search-card-movie:mock:tidal-2023');
    expect(tidal2016).toHaveTextContent('2016');
    expect(tidal2016).not.toHaveTextContent('movie:mock:tidal-2016');
    expect(tidal2023).toHaveTextContent('2023');
    expect(tidal2023).not.toHaveTextContent('movie:mock:tidal-2023');

    // Searching alone MUST NOT alter state_version or likedCount
    expect(client.getLastAcceptedVersion()).toBe(versionBefore);
    expect(screen.queryByTestId('liked-count')).not.toBeInTheDocument();

    // Like the 2023 version via search_id (mock mode) -> increments version & records like
    await user.click(within(tidal2023).getByTestId('search-like-movie:mock:tidal-2023'));
    await waitFor(() => expect(client.getLastAcceptedVersion()).toBe(versionBefore + 1));
    expect(await within(searchView).findByTestId('search-unlike-movie:mock:tidal-2023')).toBeInTheDocument();

    // Esc exits full-page search and returns to discovery cleanly
    searchInput.focus();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('search-results-view')).not.toBeInTheDocument());
    expect(screen.getByTestId('liked-count')).toHaveTextContent('1');

    // Undo restores liked count to 0
    await user.click(screen.getByTestId('personalization-note'));
    const lib = await screen.findByTestId('library-drawer');
    await user.click(within(lib).getByRole('button', { name: '撤销' }));
    await waitFor(() => expect(screen.getByTestId('liked-count')).toHaveTextContent('0'));
  });

  it('enables search Like in HTTP mode with release_year, omits snapshot_id, and handles 404/501 gracefully', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');

    let returnSearchResults = false;
    const feedbackPayloads: Array<Record<string, unknown>> = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-http-search',
          filters: { domain: 'movie', themes: [] },
          items: [],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/search') {
        if (!returnSearchResults) {
          return jsonResponse({ error: { code: 'NOT_FOUND', message: 'not implemented' } }, 404);
        }
        return jsonResponse({
          search_id: 'srv-srch-1',
          expires_in: 900,
          items: [
            {
              item_key: 'movie:wikidata:Q777',
              title: '远航者',
              release_year: 2021,
              minutes: 102,
            },
          ],
          next_cursor: null,
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        feedbackPayloads.push(body);
        return jsonResponse({
          event_id: body.event_id,
          state_version: 2,
          snapshot_id: 'snap-after-search-like',
          filters: { domain: 'movie', themes: [] },
          items: [],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: {
            saved_item_keys: [],
            liked_item_keys: ['movie:wikidata:Q777'],
            active_events: [
              {
                event_id: String(body.event_id),
                action: 'like',
                item_key: 'movie:wikidata:Q777',
                title: '远航者',
                state_version: 2,
              },
            ],
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    expect(client.canLikeFromSearch).toBe(true);

    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    const input = await screen.findByTestId('catalog-search-input');
    await user.type(input, '远航者');
    expect(await screen.findByTestId('search-view-unavailable')).toHaveTextContent(
      '全片库搜索接口待后端上线',
    );

    // Once /api/v2/search returns items with release_year and search_id, HTTP Like works and omits snapshot_id.
    returnSearchResults = true;
    await user.clear(input);
    await user.type(input, '远航');
    const row = await screen.findByTestId('search-card-movie:wikidata:Q777');
    expect(within(row).getByTestId('search-card-year')).toHaveTextContent('2021');
    expect(row).not.toHaveTextContent('movie:wikidata:Q777');
    await user.click(within(row).getByTestId('search-like-movie:wikidata:Q777'));
    await waitFor(() => expect(feedbackPayloads).toHaveLength(1));
    expect(feedbackPayloads[0]).toMatchObject({
      action: 'like',
      item_key: 'movie:wikidata:Q777',
      search_id: 'srv-srch-1',
      state_version: 1,
    });
    expect(feedbackPayloads[0].snapshot_id).toBeUndefined();
    expect(await within(screen.getByTestId('search-results-view')).findByTestId('search-unlike-movie:wikidata:Q777')).toBeInTheDocument();
  });

  it('shows "动漫片库还在准备中" with a Back to Movies button when real HTTP anime catalog is empty', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const recommendDomains: string[] = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: null,
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: { domain: string } };
        recommendDomains.push(body.filters.domain);
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-back-movies',
          filters: { domain: 'movie', themes: [] },
          items: [
            { item_key: 'movie:wikidata:Q88', title: '海风剧场', score: 0.9, evidence: ['剧情'], minutes: 95 },
          ],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    const preparing = await screen.findByTestId('empty-state');
    expect(preparing).toHaveAttribute('data-state', 'anime-preparing');
    expect(preparing).toHaveTextContent('动漫片库还在准备中');
    await user.click(within(preparing).getByTestId('back-to-movies-btn'));
    expect(await screen.findByRole('heading', { name: '海风剧场' })).toBeInTheDocument();
    expect(recommendDomains).toEqual(['movie']);
  });
});
