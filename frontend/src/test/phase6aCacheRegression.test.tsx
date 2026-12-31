import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { App } from '../App';
import { I18nProvider } from '../i18n/I18nContext';
import { PrismApiClient } from '../api/client';
import type { SessionState } from '../types/contract';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function deferred<T>() {
  let resolve!: (val: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const ECHO_KEY = 'movie:wikidata:Q900023';
const ORBIT_KEY = 'movie:wikidata:Q900024';
const HEALTHY_SAVED_KEY = 'movie:wikidata:Q900010';

function makeEchoItem(title = 'Echo Bay') {
  return {
    item_key: ECHO_KEY,
    title,
    score: 0.9,
    evidence: ['悬疑'],
    episodes: null,
    minutes: 103,
  };
}

function makeOrbitItem(title = 'Orbit 9') {
  return {
    item_key: ORBIT_KEY,
    title,
    score: 0.85,
    evidence: ['科幻'],
    episodes: null,
    minutes: 112,
  };
}

describe('Phase 6A R1 — Session cache eviction, applySessionState snapshot diff & stale Echo Bay regression', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('evicts stale Echo Bay / 103 min after 404 ITEM_UNAVAILABLE + same-snapshot empty refresh, keeps healthy saves & Undo, avoids empty brackets (ZH & EN)', async () => {
    for (const locale of ['zh-CN', 'en'] as const) {
      window.localStorage.setItem('prism.locale.v1', locale);
      let withdrawn = false;
      const delayedLookup = deferred<Response>();
      let lookupCalls = 0;

      const baseSession: SessionState = {
        state_version: 1,
        snapshot_id: 's_echo',
        filters: { domain: 'movie', themes: [] },
        items: [makeEchoItem(), makeOrbitItem()],
        display: { locale, policy: 'movie-title-1' },
        feedback: {
          saved_item_keys: [HEALTHY_SAVED_KEY],
          liked_item_keys: [],
          active_events: [
            {
              event_id: 'ev-healthy-1',
              action: 'save',
              item_key: HEALTHY_SAVED_KEY,
              title: 'Harbor Signal',
              state_version: 1,
            },
          ],
        },
      };

      const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? 'GET';

        if (url.includes('/api/v2/session') && method === 'GET') {
          if (!withdrawn) {
            return jsonResponse(baseSession);
          }
          // Same snapshot_id and state_version, items emptied, Echo Bay title is "".
          // Healthy unrelated save Harbor Signal keeps its title.
          return jsonResponse({
            state_version: 2,
            snapshot_id: 's_echo',
            filters: { domain: 'movie', themes: [] },
            items: [],
            display: { locale, policy: 'movie-title-1' },
            feedback: {
              saved_item_keys: [HEALTHY_SAVED_KEY, ECHO_KEY],
              liked_item_keys: [],
              active_events: [
                {
                  event_id: 'ev-healthy-1',
                  action: 'save',
                  item_key: HEALTHY_SAVED_KEY,
                  title: 'Harbor Signal',
                  state_version: 1,
                },
                {
                  event_id: 'ev-echo-1',
                  action: 'save',
                  item_key: ECHO_KEY,
                  title: '',
                  state_version: 2,
                },
              ],
            },
          } satisfies SessionState);
        }

        if (url.includes('/api/v2/presentations/lookup')) {
          lookupCalls += 1;
          const body = JSON.parse(String(init?.body ?? '{}')) as { item_keys?: string[] };
          if (body.item_keys?.includes(ECHO_KEY) && !withdrawn) {
            // Return a delayed lookup response that resolves AFTER withdrawal!
            return delayedLookup.promise;
          }
          return jsonResponse({
            items: (body.item_keys ?? [])
              .filter((k) => k === HEALTHY_SAVED_KEY)
              .map((k) => ({
                item_key: k,
                title_zh_cn: '港湾信号',
                title_en: 'Harbor Signal',
                poster_url: null,
              })),
          });
        }

        if (url.includes('/api/v2/feedback') && method === 'POST') {
          const body = JSON.parse(String(init?.body ?? '{}')) as {
            action?: string;
            item_key?: string;
            event_id?: string;
            target_event_id?: string;
          };
          if (body.action === 'save' && body.item_key === ECHO_KEY) {
            return jsonResponse({
              state_version: 2,
              snapshot_id: 's_echo',
              filters: { domain: 'movie', themes: [] },
              items: [makeEchoItem(), makeOrbitItem()],
              display: { locale, policy: 'movie-title-1' },
              event_id: 'ev-echo-1',
              feedback: {
                saved_item_keys: [HEALTHY_SAVED_KEY, ECHO_KEY],
                liked_item_keys: [],
                active_events: [
                  {
                    event_id: 'ev-healthy-1',
                    action: 'save',
                    item_key: HEALTHY_SAVED_KEY,
                    title: 'Harbor Signal',
                    state_version: 1,
                  },
                  {
                    event_id: 'ev-echo-1',
                    action: 'save',
                    item_key: ECHO_KEY,
                    title: 'Echo Bay',
                    state_version: 2,
                  },
                ],
              },
            });
          }
          if (body.action === 'save' && body.item_key === ORBIT_KEY) {
            withdrawn = true;
            return jsonResponse(
              {
                error: {
                  code: 'ITEM_UNAVAILABLE',
                  message: '这部作品现在不能展示，请刷新后再看',
                },
              },
              404,
            );
          }
          if (body.action === 'undo' && body.target_event_id === 'ev-echo-1') {
            return jsonResponse({
              state_version: 3,
              snapshot_id: 's_echo',
              filters: { domain: 'movie', themes: [] },
              items: [],
              display: { locale, policy: 'movie-title-1' },
              event_id: body.event_id,
              feedback: {
                saved_item_keys: [HEALTHY_SAVED_KEY],
                liked_item_keys: [],
                active_events: [
                  {
                    event_id: 'ev-healthy-1',
                    action: 'save',
                    item_key: HEALTHY_SAVED_KEY,
                    title: 'Harbor Signal',
                    state_version: 1,
                  },
                ],
              },
            });
          }
        }

        if (url.includes('/api/v2/explanations')) {
          return jsonResponse({
            snapshot_id: 's_echo',
            item_key: ECHO_KEY,
            category: 'exploration',
            personalized: false,
            reasons: [{ kind: 'exploration', reference: null, evidence: [] }],
          });
        }

        return jsonResponse({ error: { code: 'NOT_FOUND', message: url } }, 404);
      });

      globalThis.fetch = fetchMock as unknown as typeof fetch;
      const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
      const user = userEvent.setup();

      const { unmount } = render(
        <I18nProvider initialLocale={locale}>
          <App client={client} showDevTools={false} enableRecommendationLab={false} />
        </I18nProvider>,
      );

      // Wait for Echo Bay card to appear
      const echoCard = await screen.findByTestId(`rec-card-${ECHO_KEY}`);
      const saveEchoBtn = within(echoCard).getByRole('button', {
        name: locale === 'en' ? 'Save' : '收藏',
      });
      await user.click(saveEchoBtn);
      await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('2'));

      // Click Save on Orbit 9 -> 404 ITEM_UNAVAILABLE
      const orbitCard = screen.getByTestId(`rec-card-${ORBIT_KEY}`);
      await user.click(
        within(orbitCard).getByRole('button', {
          name: locale === 'en' ? 'Save' : '收藏',
        }),
      );
      await screen.findByTestId('error-banner');

      // Click Refresh -> same snapshot_id & state_version, items: [], Echo Bay title: ""
      await user.click(
        screen.getByRole('button', {
          name: locale === 'en' ? 'Refresh list' : '刷新当前列表',
        }),
      );
      await waitFor(() => expect(screen.getByTestId('candidate-count')).toHaveTextContent('0'));

      // Now resolve the delayed presentation lookup response from BEFORE withdrawal!
      if (lookupCalls > 0) {
        delayedLookup.resolve(
          jsonResponse({
            items: [
              {
                item_key: ECHO_KEY,
                title_zh_cn: '回声湾',
                title_en: 'Echo Bay',
                poster_url: null,
              },
            ],
          }),
        );
      }

      // Open Library -> Saved tab
      await user.click(screen.getByTestId('open-library-btn'));
      const drawer = await screen.findByTestId('library-drawer');
      const echoRow = within(drawer).getByTestId(`library-item-${ECHO_KEY}`);
      const healthyRow = within(drawer).getByTestId(`library-item-${HEALTHY_SAVED_KEY}`);

      // Echo Bay title, Chinese title, 103 min, and empty brackets MUST NOT appear!
      expect(echoRow).not.toHaveTextContent('Echo Bay');
      expect(echoRow).not.toHaveTextContent('回声湾');
      expect(echoRow).not.toHaveTextContent('103');
      expect(echoRow).not.toHaveTextContent('《》');
      expect(echoRow).not.toHaveTextContent('“”');
      expect(echoRow).toHaveTextContent(
        locale === 'en' ? 'Title temporarily unavailable' : '作品暂时不能展示',
      );
      // Healthy historical save MUST still be intact!
      expect(healthyRow).toHaveTextContent(locale === 'en' ? 'Harbor Signal' : '港湾信号');
      // Undo button still available for withdrawn saved item!
      expect(
        within(echoRow).getByRole('button', { name: locale === 'en' ? 'Undo' : '撤销' }),
      ).toBeEnabled();

      // Switch to Activity tab -> also no Echo Bay, no 《》 / “”
      await user.click(within(drawer).getByTestId('library-tab-activity'));
      const activityEcho = within(drawer).getByTestId('library-activity-row-ev-echo-1');
      expect(activityEcho).not.toHaveTextContent('Echo Bay');
      expect(activityEcho).not.toHaveTextContent('《》');
      expect(activityEcho).not.toHaveTextContent('“”');

      // Recent activity strip on main page also must not show 《》 or “”
      await user.click(
        within(drawer).getByRole('button', {
          name: locale === 'en' ? /Close/i : /关闭/,
        }),
      );
      expect(document.body.textContent).not.toContain('《》');
      expect(document.body.textContent).not.toContain('“”');

      // Re-open Library and undo ev-echo-1 -> count drops back to 1
      await user.click(screen.getByTestId('open-library-btn'));
      const drawer2 = await screen.findByTestId('library-drawer');
      await user.click(
        within(within(drawer2).getByTestId(`library-item-${ECHO_KEY}`)).getByRole('button', {
          name: locale === 'en' ? 'Undo' : '撤销',
        }),
      );
      await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('1'));

      unmount();
    }
  });

  it('invalidates cached and in-flight explanations on snapshot change / same-snapshot empty without closing a search-opened detail', async () => {
    const delayedExp = deferred<Response>();
    let phase: 'initial' | 'emptied' | 'new_snap' = 'initial';

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/api/v2/session')) {
        if (phase === 'initial') {
          return jsonResponse({
            state_version: 1,
            snapshot_id: 'snap-A',
            filters: { domain: 'movie', themes: [] },
            items: [makeEchoItem()],
            display: { locale: 'en', policy: 'movie-title-1' },
          });
        }
        if (phase === 'emptied') {
          return jsonResponse({
            state_version: 1,
            snapshot_id: 'snap-A',
            filters: { domain: 'movie', themes: [] },
            items: [],
            display: { locale: 'en', policy: 'movie-title-1' },
          });
        }
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-B',
          filters: { domain: 'movie', themes: [] },
          items: [makeOrbitItem()],
          display: { locale: 'en', policy: 'movie-title-1' },
        });
      }
      if (url.includes('/api/v2/explanations')) {
        return delayedExp.promise;
      }
      if (url.includes('/api/v2/search')) {
        return jsonResponse({
          search_id: 'srch-1',
          expires_in: 600,
          items: [
            {
              item_key: ORBIT_KEY,
              title: 'Orbit 9',
              release_year: 2022,
              minutes: 112,
              genres: ['科幻'],
            },
          ],
          facets: { themes: ['科幻'], years: [2022], total: 1 },
          next_cursor: null,
        });
      }
      if (url.includes('/api/v2/presentations/lookup')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as { item_keys?: string[] };
        return jsonResponse({ items: (body.item_keys ?? []).map(() => ({})) });
      }
      return jsonResponse({ error: { code: 'NOT_FOUND', message: url } }, 404);
    });

    globalThis.fetch = fetchMock as unknown as typeof fetch;
    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const user = userEvent.setup();

    render(
      <I18nProvider initialLocale="en">
        <App client={client} showDevTools={false} enableRecommendationLab={false} />
      </I18nProvider>,
    );

    // Open Why This on Echo Bay (in-flight explanation request)
    const echoCard = await screen.findByTestId(`rec-card-${ECHO_KEY}`);
    await user.click(within(echoCard).getByRole('button', { name: /Why this/i }));
    const echoDrawer = await screen.findByTestId('item-detail-drawer');

    // Empty search must NOT trigger withdrawal logic or drop items
    const searchInput = screen.getByTestId('catalog-search-input');
    await user.click(within(echoDrawer).getByRole('button', { name: /Close/i }));
    await user.type(searchInput, 'NothingMatchesHere');
    await screen.findByTestId('search-results-view');
    const searchCard = await screen.findByTestId(`search-card-${ORBIT_KEY}`);
    await user.click(within(searchCard).getByRole('button', { name: 'Details' }));
    const searchDrawer = await screen.findByTestId('item-detail-drawer');
    expect(searchDrawer).toHaveTextContent('Orbit 9');

    // Resolve delayed old explanation from snap-A -> must NOT leak into search detail!
    delayedExp.resolve(
      jsonResponse({
        snapshot_id: 'snap-A',
        item_key: ECHO_KEY,
        category: 'preference',
        personalized: true,
        reasons: [
          {
            kind: 'preference',
            reference: { item_key: HEALTHY_SAVED_KEY, title: 'LEAKED_OLD_TITLE' },
            evidence: [{ field: 'genres', values: ['悬疑'] }],
          },
        ],
      }),
    );

    await waitFor(() => {
      expect(screen.getByTestId('item-detail-drawer')).toHaveTextContent('Orbit 9');
      expect(document.body.textContent).not.toContain('LEAKED_OLD_TITLE');
    });

    // Closing search detail and returning from search confirms candidate list was untouched.
    await user.click(within(searchDrawer).getByRole('button', { name: /Close/i }));
    await user.click(screen.getByTestId('search-back-btn'));
    expect(screen.getByTestId('candidate-count')).toHaveTextContent('1');
  });

  it('keeps valid sibling save Orbit 8 visible when same snapshot empties and hides Echo Bay (both orders, repeated refresh, delayed lookup, restore, undo, ZH & EN)', async () => {
    const SYN_A = 'movie:synthetic:Q900023';
    const WIKI_B = 'movie:wikidata:Q900018';
    const ITEM_C = 'movie:synthetic:Q900099';

    const makeA = () => ({
      item_key: SYN_A,
      title: 'Echo Bay',
      score: 0.91,
      evidence: ['悬疑'],
      episodes: null,
      minutes: 103,
    });
    const makeB = () => ({
      item_key: WIKI_B,
      title: 'Orbit 8',
      score: 0.87,
      evidence: ['科幻'],
      episodes: null,
      minutes: 115,
    });
    const makeC = () => ({
      item_key: ITEM_C,
      title: 'Glass Signal',
      score: 0.8,
      evidence: ['剧情'],
      episodes: null,
      minutes: 96,
    });

    for (const locale of ['zh-CN', 'en'] as const) {
      window.localStorage.setItem('prism.locale.v1', locale);
      let stage:
        | 'normal'
        | 'emptied_no_b_lookup'
        | 'emptied_with_b_lookup'
        | 'b_conflict_nonempty_first'
        | 'b_conflict_empty_first'
        | 'a_restored' = 'normal';
      let recommendCalls = 0;
      const oldDelayedLookup = deferred<Response>();
      let firstBLookupDeferred = true;
      let savedKeysState: string[] = [];
      let activeEventsState: Array<{
        event_id: string;
        action: 'save';
        item_key: string;
        title: string;
        state_version: number;
      }> = [];

      const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? 'GET';

        if (url.includes('/api/v2/recommend')) {
          recommendCalls += 1;
          return jsonResponse({ error: { code: 'UNEXPECTED', message: 'no auto recommend' } }, 500);
        }

        if (url.includes('/api/v2/session') && method === 'GET') {
          if (stage === 'normal') {
            return jsonResponse({
              state_version: 1,
              snapshot_id: 's_mixed',
              filters: { domain: 'movie', themes: [] },
              items: [makeA(), makeB(), makeC()],
              display: { locale, policy: 'movie-title-1' },
              feedback: {
                saved_item_keys: [],
                liked_item_keys: [],
                active_events: [],
              },
            } satisfies SessionState);
          }
          if (stage === 'emptied_no_b_lookup' || stage === 'emptied_with_b_lookup') {
            return jsonResponse({
              state_version: 3,
              snapshot_id: 's_mixed',
              filters: { domain: 'movie', themes: [] },
              items: [],
              display: { locale, policy: 'movie-title-1' },
              feedback: {
                saved_item_keys: savedKeysState,
                liked_item_keys: [],
                active_events: [
                  { event_id: 'ev-a', action: 'save', item_key: SYN_A, title: '', state_version: 2 },
                  {
                    event_id: 'ev-b',
                    action: 'save',
                    item_key: WIKI_B,
                    title: 'Orbit 8',
                    state_version: 3,
                  },
                ],
              },
            } satisfies SessionState);
          }
          if (stage === 'b_conflict_nonempty_first') {
            return jsonResponse({
              state_version: 3,
              snapshot_id: 's_mixed',
              filters: { domain: 'movie', themes: [] },
              items: [],
              display: { locale, policy: 'movie-title-1' },
              feedback: {
                saved_item_keys: savedKeysState,
                liked_item_keys: [],
                active_events: [
                  { event_id: 'ev-a', action: 'save', item_key: SYN_A, title: '', state_version: 2 },
                  {
                    event_id: 'ev-b-title',
                    action: 'save',
                    item_key: WIKI_B,
                    title: 'Orbit 8',
                    state_version: 3,
                  },
                  { event_id: 'ev-b-empty', action: 'save', item_key: WIKI_B, title: '', state_version: 3 },
                ],
              },
            } satisfies SessionState);
          }
          if (stage === 'b_conflict_empty_first') {
            return jsonResponse({
              state_version: 3,
              snapshot_id: 's_mixed',
              filters: { domain: 'movie', themes: [] },
              items: [],
              display: { locale, policy: 'movie-title-1' },
              feedback: {
                saved_item_keys: savedKeysState,
                liked_item_keys: [],
                active_events: [
                  { event_id: 'ev-a', action: 'save', item_key: SYN_A, title: '', state_version: 2 },
                  { event_id: 'ev-b-empty', action: 'save', item_key: WIKI_B, title: '', state_version: 3 },
                  {
                    event_id: 'ev-b-title',
                    action: 'save',
                    item_key: WIKI_B,
                    title: 'Orbit 8',
                    state_version: 3,
                  },
                ],
              },
            } satisfies SessionState);
          }
          // stage === 'a_restored'
          return jsonResponse({
            state_version: 3,
            snapshot_id: 's_mixed',
            filters: { domain: 'movie', themes: [] },
            items: [],
            display: { locale, policy: 'movie-title-1' },
            feedback: {
              saved_item_keys: savedKeysState,
              liked_item_keys: [],
              active_events: [
                {
                  event_id: 'ev-a',
                  action: 'save',
                  item_key: SYN_A,
                  title: 'Echo Bay',
                  state_version: 2,
                },
                {
                  event_id: 'ev-b',
                  action: 'save',
                  item_key: WIKI_B,
                  title: 'Orbit 8',
                  state_version: 3,
                },
              ],
            },
          } satisfies SessionState);
        }

        if (url.includes('/api/v2/presentations/lookup')) {
          const body = JSON.parse(String(init?.body ?? '{}')) as { item_keys?: string[] };
          if (stage === 'normal' && body.item_keys?.includes(WIKI_B) && firstBLookupDeferred) {
            firstBLookupDeferred = false;
            return oldDelayedLookup.promise;
          }
          if (stage === 'emptied_with_b_lookup' && body.item_keys?.includes(WIKI_B)) {
            return jsonResponse({
              items: [
                {
                  item_key: WIKI_B,
                  title_zh_cn: '轨道 8',
                  title_en: 'Orbit 8',
                  poster_url: null,
                },
              ],
            });
          }
          return jsonResponse({ items: [] });
        }

        if (url.includes('/api/v2/feedback') && method === 'POST') {
          const body = JSON.parse(String(init?.body ?? '{}')) as {
            action?: string;
            item_key?: string;
            event_id?: string;
            target_event_id?: string;
          };
          if (body.action === 'save' && body.item_key === SYN_A) {
            savedKeysState = [SYN_A];
            activeEventsState = [
              { event_id: 'ev-a', action: 'save', item_key: SYN_A, title: 'Echo Bay', state_version: 2 },
            ];
            return jsonResponse({
              state_version: 2,
              snapshot_id: 's_mixed',
              filters: { domain: 'movie', themes: [] },
              items: [makeA(), makeB(), makeC()],
              display: { locale, policy: 'movie-title-1' },
              event_id: 'ev-a',
              feedback: {
                saved_item_keys: savedKeysState,
                liked_item_keys: [],
                active_events: activeEventsState,
              },
            });
          }
          if (body.action === 'save' && body.item_key === WIKI_B) {
            savedKeysState = [SYN_A, WIKI_B];
            activeEventsState = [
              { event_id: 'ev-a', action: 'save', item_key: SYN_A, title: 'Echo Bay', state_version: 2 },
              { event_id: 'ev-b', action: 'save', item_key: WIKI_B, title: 'Orbit 8', state_version: 3 },
            ];
            return jsonResponse({
              state_version: 3,
              snapshot_id: 's_mixed',
              filters: { domain: 'movie', themes: [] },
              items: [makeA(), makeB(), makeC()],
              display: { locale, policy: 'movie-title-1' },
              event_id: 'ev-b',
              feedback: {
                saved_item_keys: savedKeysState,
                liked_item_keys: [],
                active_events: activeEventsState,
              },
            });
          }
          if (body.action === 'save' && body.item_key === ITEM_C) {
            stage = 'emptied_no_b_lookup';
            return jsonResponse(
              {
                error: {
                  code: 'ITEM_UNAVAILABLE',
                  message: '这部作品现在不能展示，请刷新后再看',
                },
              },
              404,
            );
          }
          if (body.action === 'undo' && body.target_event_id === 'ev-a') {
            savedKeysState = [WIKI_B];
            return jsonResponse({
              state_version: 4,
              snapshot_id: 's_mixed',
              filters: { domain: 'movie', themes: [] },
              items: [],
              display: { locale, policy: 'movie-title-1' },
              event_id: body.event_id,
              feedback: {
                saved_item_keys: [WIKI_B],
                liked_item_keys: [],
                active_events: [
                  { event_id: 'ev-b', action: 'save', item_key: WIKI_B, title: 'Orbit 8', state_version: 3 },
                ],
              },
            });
          }
        }

        return jsonResponse({ error: { code: 'NOT_FOUND', message: url } }, 404);
      });

      globalThis.fetch = fetchMock as unknown as typeof fetch;
      const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
      const user = userEvent.setup();

      const { unmount } = render(
        <I18nProvider initialLocale={locale}>
          <App client={client} showDevTools={false} enableRecommendationLab={false} />
        </I18nProvider>,
      );

      // Save A (Echo Bay) and B (Orbit 8) from the SAME snapshot s_mixed
      const cardA = await screen.findByTestId(`rec-card-${SYN_A}`);
      await user.click(
        within(cardA).getByRole('button', { name: locale === 'en' ? 'Save' : '收藏' }),
      );
      await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('1'));

      const cardB = screen.getByTestId(`rec-card-${WIKI_B}`);
      await user.click(
        within(cardB).getByRole('button', { name: locale === 'en' ? 'Save' : '收藏' }),
      );
      await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('2'));

      // Save C -> 404 ITEM_UNAVAILABLE -> Refresh
      const cardC = screen.getByTestId(`rec-card-${ITEM_C}`);
      await user.click(
        within(cardC).getByRole('button', { name: locale === 'en' ? 'Save' : '收藏' }),
      );
      await screen.findByTestId('error-banner');
      await user.click(
        screen.getByRole('button', { name: locale === 'en' ? 'Refresh list' : '刷新当前列表' }),
      );
      await waitFor(() => expect(screen.getByTestId('candidate-count')).toHaveTextContent('0'));
      expect(recommendCalls).toBe(0);

      // Resolve old pre-refresh lookup containing STALE title for B -> must be ignored!
      oldDelayedLookup.resolve(
        jsonResponse({
          items: [
            {
              item_key: WIKI_B,
              title_zh_cn: 'STALE_OLD_ORBIT',
              title_en: 'STALE_OLD_ORBIT',
              poster_url: null,
            },
          ],
        }),
      );

      // Open Library -> Saved tab (before fresh B lookup)
      await user.click(screen.getByTestId('open-library-btn'));
      const drawer = await screen.findByTestId('library-drawer');
      const rowA = within(drawer).getByTestId(`library-item-${SYN_A}`);
      const rowB = within(drawer).getByTestId(`library-item-${WIKI_B}`);

      // A is withdrawn: neutral placeholder, NO Echo Bay, NO 103, NO Details, Undo intact
      expect(rowA).not.toHaveTextContent('Echo Bay');
      expect(rowA).not.toHaveTextContent('103');
      expect(rowA).not.toHaveTextContent('《》');
      expect(rowA).toHaveTextContent(
        locale === 'en' ? 'Title temporarily unavailable' : '作品暂时不能展示',
      );
      expect(
        within(rowA).queryByRole('button', { name: locale === 'en' ? /Detail/i : /详情/ }),
      ).toBeNull();
      expect(
        within(rowA).getByRole('button', { name: locale === 'en' ? 'Undo' : '撤销' }),
      ).toBeEnabled();

      // B keeps its valid authoritative title ONLY — NO stale 115 min, NO Details, NO stale lookup!
      expect(rowB).toHaveTextContent('Orbit 8');
      expect(rowB).not.toHaveTextContent('STALE_OLD_ORBIT');
      expect(rowB).not.toHaveTextContent('115');
      expect(
        within(rowB).queryByRole('button', { name: locale === 'en' ? /Detail/i : /详情/ }),
      ).toBeNull();
      expect(
        within(rowB).getByRole('button', { name: locale === 'en' ? 'Undo' : '撤销' }),
      ).toBeEnabled();

      // Activity tab MUST match Saved tab identically
      await user.click(within(drawer).getByTestId('library-tab-activity'));
      expect(within(drawer).getByTestId('library-activity-row-ev-a')).not.toHaveTextContent('Echo Bay');
      expect(within(drawer).getByTestId('library-activity-row-ev-b')).toHaveTextContent('Orbit 8');

      // Undo A while B remains saved
      await user.click(within(drawer).getByTestId('library-tab-saved'));
      await user.click(
        within(within(drawer).getByTestId(`library-item-${SYN_A}`)).getByRole('button', {
          name: locale === 'en' ? 'Undo' : '撤销',
        }),
      );
      await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('1'));

      unmount();

      // Sub-check: conflicting empty + non-empty title for SAME key B in BOTH array orders
      for (const order of ['b_conflict_nonempty_first', 'b_conflict_empty_first'] as const) {
        stage = order;
        savedKeysState = [SYN_A, WIKI_B];
        const sub = render(
          <I18nProvider initialLocale={locale}>
            <App
              client={new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' })}
              showDevTools={false}
              enableRecommendationLab={false}
            />
          </I18nProvider>,
        );
        await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('2'));
        await user.click(screen.getByTestId('open-library-btn'));
        const subDrawer = await screen.findByTestId('library-drawer');
        const subRowB = within(subDrawer).getByTestId(`library-item-${WIKI_B}`);
        expect(subRowB).not.toHaveTextContent('Orbit 8');
        expect(subRowB).toHaveTextContent(
          locale === 'en' ? 'Title temporarily unavailable' : '作品暂时不能展示',
        );
        await user.click(within(subDrawer).getByTestId('library-tab-activity'));
        expect(within(subDrawer).getByTestId('library-activity-row-ev-b-title')).not.toHaveTextContent(
          'Orbit 8',
        );
        sub.unmount();
      }

      // Sub-check: repeated refresh with valid fresh B presentation lookup (ZH: 轨道 8, EN: Orbit 8)
      stage = 'emptied_with_b_lookup';
      savedKeysState = [SYN_A, WIKI_B];
      const freshSub = render(
        <I18nProvider initialLocale={locale}>
          <App
            client={new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' })}
            showDevTools={false}
            enableRecommendationLab={false}
          />
        </I18nProvider>,
      );
      await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('2'));
      await user.click(screen.getByTestId('open-library-btn'));
      const freshDrawer = await screen.findByTestId('library-drawer');
      await waitFor(() => {
        expect(within(freshDrawer).getByTestId(`library-item-${WIKI_B}`)).toHaveTextContent(
          locale === 'en' ? 'Orbit 8' : '轨道 8',
        );
      });
      expect(within(freshDrawer).getByTestId(`library-item-${SYN_A}`)).not.toHaveTextContent(
        'Echo Bay',
      );
      freshSub.unmount();

      // Sub-check: later authoritative response explicitly restores A (no old 103 min!)
      stage = 'a_restored';
      savedKeysState = [SYN_A, WIKI_B];
      const restoredSub = render(
        <I18nProvider initialLocale={locale}>
          <App
            client={new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' })}
            showDevTools={false}
            enableRecommendationLab={false}
          />
        </I18nProvider>,
      );
      await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('2'));
      await user.click(screen.getByTestId('open-library-btn'));
      const restoredDrawer = await screen.findByTestId('library-drawer');
      const restoredA = within(restoredDrawer).getByTestId(`library-item-${SYN_A}`);
      expect(restoredA).toHaveTextContent('Echo Bay');
      expect(restoredA).not.toHaveTextContent('103');
      restoredSub.unmount();
    }
  });
});
