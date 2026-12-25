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
      if (url === '/api/v2/explanations') {
        return jsonResponse({ error: { code: 'NOT_FOUND', message: 'not ready' } }, 404);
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
    expect(within(card).getByTestId('card-item-key')).toHaveTextContent('movie:wikidata:Q4242');

    // Click "为什么推荐" -> opens detail drawer separated into Why this & Synopsis (no fabricated preference).
    await user.click(within(card).getByTestId('why-btn-movie:wikidata:Q4242'));
    const drawer = await screen.findByTestId('item-detail-drawer');
    expect(within(drawer).getByTestId('detail-why-section')).toHaveTextContent('为什么推荐');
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

    // Search homonymous "潮汐轨道" -> returns both 2016 and 2023 with distinct item_keys
    await user.type(searchInput, '潮汐轨道');
    const popover = await screen.findByTestId('catalog-search-results');
    const tidal2016 = await within(popover).findByTestId('search-result-movie:mock:tidal-2016');
    const tidal2023 = within(popover).getByTestId('search-result-movie:mock:tidal-2023');
    expect(tidal2016).toHaveTextContent('2016');
    expect(tidal2016).toHaveTextContent('movie:mock:tidal-2016');
    expect(tidal2023).toHaveTextContent('2023');
    expect(tidal2023).toHaveTextContent('movie:mock:tidal-2023');

    // Searching alone MUST NOT alter state_version or likedCount
    expect(client.getLastAcceptedVersion()).toBe(versionBefore);
    expect(screen.getByTestId('liked-count')).toHaveTextContent('0');

    // Like the 2023 version via search_id (mock mode only) -> increments version & records like
    await user.click(within(tidal2023).getByTestId('search-like-movie:mock:tidal-2023'));
    await waitFor(() => expect(screen.getByTestId('liked-count')).toHaveTextContent('1'));
    expect(client.getLastAcceptedVersion()).toBe(versionBefore + 1);

    // Esc closes search popover cleanly
    searchInput.focus();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('catalog-search-results')).not.toBeInTheDocument());

    // Undo restores liked count to 0
    await user.click(screen.getByTestId('personalization-note'));
    const lib = await screen.findByTestId('library-drawer');
    await user.click(within(lib).getByRole('button', { name: '撤销' }));
    await waitFor(() => expect(screen.getByTestId('liked-count')).toHaveTextContent('0'));
  });

  it('keeps search Like disabled in HTTP mode and shows honest backend-pending state on 404/501', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');

    let returnSearchResults = false;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-http-search',
          filters: { domain: 'movie', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/search') {
        if (!returnSearchResults) {
          return jsonResponse({ error: { code: 'NOT_FOUND', message: 'not implemented' } }, 404);
        }
        return jsonResponse({
          search_id: 'srv-srch-1',
          items: [
            {
              item_key: 'movie:wikidata:Q777',
              title: '远航者',
              title_zh_cn: '远航者',
              title_en: 'Voyager',
              year: 2021,
              minutes: 102,
            },
          ],
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    expect(client.canLikeFromSearch).toBe(false);

    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    const input = await screen.findByTestId('catalog-search-input');
    await user.type(input, '远航者');
    expect(await screen.findByTestId('catalog-search-unavailable')).toHaveTextContent(
      '全片库搜索接口待后端上线',
    );

    // Even if /api/v2/search returns items, HTTP mode must NOT open the Like button until search_id feedback is negotiated.
    returnSearchResults = true;
    await user.clear(input);
    await user.type(input, '远航');
    const row = await screen.findByTestId('search-result-movie:wikidata:Q777');
    expect(row).toHaveTextContent('2021');
    expect(row).toHaveTextContent('movie:wikidata:Q777');
    expect(screen.getByTestId('catalog-search-like-pending')).toBeInTheDocument();
    expect(within(row).queryByTestId('search-like-movie:wikidata:Q777')).not.toBeInTheDocument();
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
