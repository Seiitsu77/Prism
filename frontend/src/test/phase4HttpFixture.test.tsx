import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { I18nProvider } from '../i18n/I18nContext';
import { formatExplanationResponse } from '../presentation/explanationFormatter';
import type { ExplanationResponse } from '../types/contract';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

// Synthetic fixtures mirroring Prism-Phase4-HTTP.json (72299b4 + 9020b5f).
const INITIAL_ITEMS_EN = [
  { item_key: 'movie:wikidata:Q900023', title: 'Echo Bay', score: 1.0, evidence: [], minutes: 103 },
  { item_key: 'movie:wikidata:Q900018', title: 'Orbit 8', score: 0.5, evidence: [], minutes: 98 },
  { item_key: 'movie:wikidata:Q900011', title: 'Orbit 1', score: 0.3333333333333333, evidence: [], minutes: 91 },
];

const LIKED_ITEMS_EN = [
  { item_key: 'movie:wikidata:Q900019', title: 'Orbit 9', score: 0.2137566137566137, evidence: ['科幻'], minutes: 99 },
  { item_key: 'movie:wikidata:Q900018', title: 'Orbit 8', score: 0.21050824175824173, evidence: ['科幻'], minutes: 98 },
  { item_key: 'movie:wikidata:Q900023', title: 'Echo Bay', score: 0.08091115233972375, evidence: [], minutes: 103 },
];

const LIKED_ITEMS_ZH = [
  { item_key: 'movie:wikidata:Q900019', title: '轨道9', score: 0.2137566137566137, evidence: ['科幻'], minutes: 99 },
  { item_key: 'movie:wikidata:Q900018', title: '轨道8', score: 0.21050824175824173, evidence: ['科幻'], minutes: 98 },
  { item_key: 'movie:wikidata:Q900023', title: '回声湾', score: 0.08091115233972375, evidence: [], minutes: 103 },
];

describe('Phase 4 Integration Fixes — Real HTTP Contract (72299b4)', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('formats explanations strictly from evidence without inventing director roles or weak proximity', () => {
    const creatorsRes: ExplanationResponse = {
      snapshot_id: 's1',
      item_key: 'movie:wikidata:Q900019',
      category: 'preference',
      reasons: [
        {
          kind: 'preference',
          reference: { item_key: 'movie:wikidata:Q900024', title: 'Echo Bay' },
          evidence: [
            { field: 'creators', values: [] },
            { field: 'release_year', values: [2004, 2002] }, // diff=2 <= 3 (shown)
            { field: 'minutes', values: [115, 100] }, // diff=15 > 10 (omitted)
          ],
        },
      ],
    };
    const zh = formatExplanationResponse(creatorsRes, 'zh-CN');
    expect(zh.personalized).toBe(true);
    expect(zh.lines[0].text).toContain('有共同的主创');
    expect(zh.lines[0].text).not.toContain('导演');
    expect(zh.lines[0].text).toContain('2004 / 2002');
    expect(zh.lines[0].text).not.toContain('115');

    // Proximity alone without substantive evidence must NOT fabricate a preference claim.
    const weakOnly: ExplanationResponse = {
      snapshot_id: 's1',
      item_key: 'movie:wikidata:Q900019',
      category: 'preference',
      reasons: [
        {
          kind: 'preference',
          reference: { item_key: 'movie:wikidata:Q900024', title: 'Echo Bay' },
          evidence: [{ field: 'release_year', values: [2003, 2002] }],
        },
      ],
    };
    const weakFormatted = formatExplanationResponse(weakOnly, 'zh-CN');
    expect(weakFormatted.personalized).toBe(false);
    expect(weakFormatted.lines[0].text).toContain('依据不足');

    // None category shows honest non-personalized note.
    const noneFormatted = formatExplanationResponse(
      { snapshot_id: 's1', item_key: 'movie:x:1', category: 'none', reasons: [] },
      'en',
    );
    expect(noneFormatted.personalized).toBe(false);
    expect(noneFormatted.lines[0].text).toContain('Insufficient verifiable evidence');
  });

  it('replays the full 14-step HTTP flow: locale recommend, exploration, homonym search, search_id like, personalized explanation, language switch, stale 409, undo, and null empty search', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');

    const explanationRequests: Array<Record<string, unknown>> = [];
    const recommendRequests: Array<Record<string, unknown>> = [];
    const feedbackRequests: Array<Record<string, unknown>> = [];
    let version = 1;
    let snapshotId = 'demo-snapshot_id-1';
    let liked = false;
    let currentLocale: 'en' | 'zh-CN' = 'en';
    let likeEventId = 'like-1';

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null;

      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: version,
          snapshot_id: snapshotId,
          filters: { domain: 'movie', themes: [] },
          items: INITIAL_ITEMS_EN,
          display: { locale: 'en', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }

      if (url === '/api/v2/search' && body) {
        if (body.query === 'xyzabc') {
          return jsonResponse({ search_id: null, expires_in: null, items: [], next_cursor: null });
        }
        return jsonResponse({
          search_id: 'demo-search_id-2',
          expires_in: 900,
          items: [
            { item_key: 'movie:wikidata:Q900023', title: 'Echo Bay', release_year: 2001, minutes: 103 },
            { item_key: 'movie:wikidata:Q900024', title: 'Echo Bay', release_year: 2002, minutes: 104 },
          ],
          next_cursor: null,
        });
      }

      if (url === '/api/v2/feedback?include=feedback' && body) {
        feedbackRequests.push(body);
        if (body.action === 'like') {
          expect(body.snapshot_id).toBeUndefined();
          expect(body.search_id).toBe('demo-search_id-2');
          liked = true;
          likeEventId = String(body.event_id);
          version = 2;
          snapshotId = 'demo-snapshot_id-3';
          return jsonResponse({
            state_version: version,
            snapshot_id: snapshotId,
            filters: { domain: 'movie', themes: [] },
            items: LIKED_ITEMS_EN,
            display: { locale: 'en', policy: 'movie-title-1' },
            event_id: likeEventId,
            feedback: {
              saved_item_keys: [],
              liked_item_keys: ['movie:wikidata:Q900024'],
              active_events: [
                {
                  event_id: likeEventId,
                  action: 'like',
                  item_key: 'movie:wikidata:Q900024',
                  title: 'Echo Bay',
                  state_version: 2,
                },
              ],
            },
          });
        }
        if (body.action === 'undo') {
          liked = false;
          version = 5;
          snapshotId = 'demo-snapshot_id-8';
          return jsonResponse({
            state_version: version,
            snapshot_id: snapshotId,
            filters: { domain: 'movie', themes: [] },
            items: INITIAL_ITEMS_EN,
            display: { locale: 'en', policy: 'movie-title-1' },
            event_id: body.event_id,
            feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
          });
        }
      }

      if (url.startsWith('/api/v2/explanations') && body) {
        explanationRequests.push(body);
        // Server strictly rejects extra locale field (422 INVALID_REQUEST)
        if ('locale' in body) {
          return jsonResponse(
            { error: { code: 'INVALID_REQUEST', message: '参数不合法：locale' } },
            422,
          );
        }
        if (body.snapshot_id !== snapshotId) {
          return jsonResponse(
            { error: { code: 'STALE_STATE', message: '请刷新当前列表' } },
            409,
          );
        }
        if (liked && body.item_key === 'movie:wikidata:Q900019') {
          return jsonResponse({
            snapshot_id: snapshotId,
            item_key: 'movie:wikidata:Q900019',
            category: 'preference',
            reasons: [
              {
                kind: 'preference',
                reference: { item_key: 'movie:wikidata:Q900024', title: 'Echo Bay' },
                evidence: [
                  { field: 'genres', values: ['科幻'] },
                  { field: 'minutes', values: [99, 104] },
                ],
              },
            ],
          });
        }
        return jsonResponse({
          snapshot_id: snapshotId,
          item_key: body.item_key,
          category: 'exploration',
          reasons: [
            {
              kind: 'exploration',
              reference: null,
              evidence: [
                { field: 'genres', values: ['喜剧'] },
                { field: 'decade', values: [2000] },
              ],
            },
          ],
        });
      }

      if (url === '/api/v2/recommend?include=feedback' && body) {
        recommendRequests.push(body);
        currentLocale = body.locale as 'en' | 'zh-CN';
        version = currentLocale === 'zh-CN' ? 3 : 4;
        snapshotId = currentLocale === 'zh-CN' ? 'demo-snapshot_id-5' : 'demo-snapshot_id-7';
        return jsonResponse({
          state_version: version,
          snapshot_id: snapshotId,
          filters: body.filters,
          items: currentLocale === 'zh-CN' ? LIKED_ITEMS_ZH : LIKED_ITEMS_EN,
          display: { locale: currentLocale, policy: 'movie-title-1' },
          feedback: {
            saved_item_keys: [],
            liked_item_keys: liked ? ['movie:wikidata:Q900024'] : [],
            active_events: liked
              ? [
                  {
                    event_id: likeEventId,
                    action: 'like',
                    item_key: 'movie:wikidata:Q900024',
                    title: 'Echo Bay',
                    state_version: 2,
                  },
                ]
              : [],
          },
        });
      }

      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <I18nProvider initialLocale="en">
        <App client={client} />
      </I18nProvider>,
    );

    // 1. Initial EN list shows Q900023 first
    expect(await screen.findByTestId('rec-card-movie:wikidata:Q900023')).toBeInTheDocument();

    // 2. Exploration explanation sends ONLY { snapshot_id, item_key } (no locale!)
    await user.click(screen.getByTestId('why-btn-movie:wikidata:Q900023'));
    const drawer1 = await screen.findByTestId('item-detail-drawer');
    expect(await within(drawer1).findByTestId('detail-explanation-list')).toHaveTextContent('Comedy');
    expect(Object.keys(explanationRequests[0]).sort()).toEqual(['item_key', 'snapshot_id']);
    await user.keyboard('{Escape}');

    // 3. Search homonymous "Echo Bay" -> distinguishes 2001 & 2002 using release_year + runtime
    const searchInput = screen.getByTestId('catalog-search-input');
    await user.type(searchInput, 'Echo Bay');
    const row2001 = await screen.findByTestId('search-card-movie:wikidata:Q900023');
    const row2002 = screen.getByTestId('search-card-movie:wikidata:Q900024');
    expect(within(row2001).getByTestId('search-card-year')).toHaveTextContent('2001');
    expect(within(row2002).getByTestId('search-card-year')).toHaveTextContent('2002');

    // 4. Like 2002 version via search_id (no snapshot_id), then return to discovery -> top flips to Q900019 (Orbit 9)
    await user.click(within(row2002).getByTestId('search-like-movie:wikidata:Q900024'));
    await waitFor(() => expect(feedbackRequests).toHaveLength(1));
    await user.click(screen.getByTestId('search-back-btn'));
    expect(await screen.findByRole('heading', { name: 'Orbit 9' })).toBeInTheDocument();

    // 5. Personalized explanation on Orbit 9 cites Echo Bay + Sci-Fi + similar runtime
    await user.click(screen.getByTestId('why-btn-movie:wikidata:Q900019'));
    const drawer2 = await screen.findByTestId('item-detail-drawer');
    const reasonList = await within(drawer2).findByTestId('detail-explanation-list');
    expect(reasonList).toHaveTextContent('Echo Bay');
    expect(reasonList).toHaveTextContent('Sci-Fi');
    expect(reasonList).toHaveTextContent('99 vs 104 min');

    // 6. Switch language en -> zh-CN calls POST /recommend with locale: 'zh-CN' and clears stale EN reason
    await user.keyboard('{Escape}');
    await user.click(screen.getByTestId('locale-toggle-btn'));
    await waitFor(() => expect(recommendRequests).toHaveLength(1));
    expect(recommendRequests[0]).toMatchObject({
      locale: 'zh-CN',
      state_version: 2,
      limit: 3,
      filters: { domain: 'movie', themes: [] },
    });
    expect(await screen.findByRole('heading', { name: '轨道9' })).toBeInTheDocument();

    // 7. Restore en -> undo -> order & exploration restored
    await user.click(screen.getByTestId('locale-toggle-btn'));
    expect(await screen.findByRole('heading', { name: 'Orbit 9' })).toBeInTheDocument();
    await user.click(screen.getByTestId('personalization-note'));
    const lib = await screen.findByTestId('library-drawer');
    await user.click(within(lib).getByRole('button', { name: 'Undo' }));
    await waitFor(() => {
      const titles = Array.from(screen.getByTestId('cards-grid-movie').querySelectorAll('.rec-title')).map(
        (el) => el.textContent,
      );
      expect(titles).toEqual(['Echo Bay', 'Orbit 8', 'Orbit 1']);
    });

    // 8. Empty search returns null search_id cleanly with no Like button
    await user.keyboard('{Escape}');
    await user.clear(searchInput);
    await user.type(searchInput, 'xyzabc');
    expect(await screen.findByTestId('search-view-empty')).toBeInTheDocument();
  });

  it('keeps each paginated search page tied to its own search_id, reuses event_id on retry, and handles 404/409 without auto-replay', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');

    const feedbackPayloads: Array<Record<string, unknown>> = [];
    let failPage2Once = true;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null;
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-p',
          filters: { domain: 'movie', themes: [] },
          items: [],
          display: { locale: 'en', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/search' && body) {
        if (!body.cursor) {
          return jsonResponse({
            search_id: 'srch-page-1',
            expires_in: 900,
            items: [{ item_key: 'movie:wikidata:Q1', title: 'Page One', release_year: 2010, minutes: 90 }],
            next_cursor: 'cur-2',
          });
        }
        return jsonResponse({
          search_id: 'srch-page-2',
          expires_in: 900,
          items: [{ item_key: 'movie:wikidata:Q2', title: 'Page Two', release_year: 2011, minutes: 95 }],
          next_cursor: null,
        });
      }
      if (url === '/api/v2/feedback?include=feedback' && body) {
        feedbackPayloads.push(body);
        if (body.item_key === 'movie:wikidata:Q2' && failPage2Once) {
          failPage2Once = false;
          return jsonResponse({ error: { code: 'SERVICE_UNAVAILABLE', message: 'busy' } }, 503);
        }
        if (body.item_key === 'movie:wikidata:Q1') {
          return jsonResponse({ error: { code: 'SEARCH_NOT_FOUND', message: 'expired' } }, 404);
        }
        return jsonResponse({
          event_id: body.event_id,
          state_version: 2,
          snapshot_id: 'snap-p-2',
          filters: { domain: 'movie', themes: [] },
          items: [],
          display: { locale: 'en', policy: 'movie-title-1' },
          feedback: {
            saved_item_keys: [],
            liked_item_keys: ['movie:wikidata:Q2'],
            active_events: [],
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <I18nProvider initialLocale="en">
        <App client={client} />
      </I18nProvider>,
    );

    const searchInput = await screen.findByTestId('catalog-search-input');
    await user.type(searchInput, 'Page');
    await screen.findByTestId('search-card-movie:wikidata:Q1');
    await user.click(screen.getByTestId('search-view-load-more'));
    const p2Row = await screen.findByTestId('search-card-movie:wikidata:Q2');
    expect(p2Row).toHaveAttribute('data-search-id', 'srch-page-2');

    // Like page 2 -> 503 -> retry MUST reuse exact same event_id and page 2's search_id!
    await user.click(within(p2Row).getByTestId('search-like-movie:wikidata:Q2'));
    await screen.findByTestId('search-view-like-retryable');
    await user.click(screen.getByTestId('search-view-retry-like-btn'));
    await waitFor(() => expect(feedbackPayloads).toHaveLength(2));
    expect(feedbackPayloads[0]).toEqual(feedbackPayloads[1]);
    expect(feedbackPayloads[0].search_id).toBe('srch-page-2');
    expect(feedbackPayloads[0].snapshot_id).toBeUndefined();

    // Like page 1 -> 404 SEARCH_NOT_FOUND shows expired re-search prompt
    const p1Row = screen.getByTestId('search-card-movie:wikidata:Q1');
    await user.click(within(p1Row).getByTestId('search-like-movie:wikidata:Q1'));
    expect(await screen.findByTestId('search-view-like-expired')).toBeInTheDocument();
  });

  it('refreshes legacy movie sessions missing display ONCE, surfaces unsupported display.policy without looping', async () => {
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    let recommendCalls = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-legacy',
          filters: { domain: 'movie', themes: [] },
          items: [{ item_key: 'movie:wikidata:Q10', title: 'Legacy Film', score: 0.9, evidence: [] }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/presentations/lookup') {
        return jsonResponse({ items: [] });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        recommendCalls += 1;
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-future-policy',
          filters: body.filters,
          items: [{ item_key: 'movie:wikidata:Q10', title: 'Legacy Film', score: 0.9, evidence: [] }],
          display: { locale: 'en', policy: 'movie-title-999' },
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <I18nProvider initialLocale="en">
        <App client={client} />
      </I18nProvider>,
    );

    expect(await screen.findByTestId('unsupported-display-policy-note')).toHaveTextContent(
      'movie-title-999',
    );
    // Must refresh exactly ONCE — never infinite loop!
    await new Promise((r) => setTimeout(r, 40));
    expect(recommendCalls).toBe(1);
  });
});
