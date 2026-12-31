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
});
