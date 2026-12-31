import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { I18nProvider } from '../i18n/I18nContext';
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

const ECHO_KEY = 'movie:synthetic:Q900023';
const ORBIT_KEY = 'movie:wikidata:Q900018';

const ORBIT_ITEM = {
  item_key: ORBIT_KEY,
  title: 'Orbit 8',
  score: 0.91,
  evidence: ['科幻'],
  episodes: null,
  minutes: 115,
};

describe('Phase 6A R4 — Opt-in POST /api/v2/chat/visibility cross-list reply check', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    mockMatchMedia(false);
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
    mockMatchMedia(false);
  });

  it('never calls /api/v2/chat/visibility when opt-in flag is off (legacy default)', async () => {
    let visibilityCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v2/chat/visibility')) {
        visibilityCalls += 1;
        return jsonResponse({ visible_request_ids: [] });
      }
      if (url.includes('/api/v2/session')) {
        return jsonResponse({
          state_version: 0,
          snapshot_id: null,
          filters: { domain: 'movie', themes: [] },
          items: [],
          display: { locale: 'en', policy: 'movie-title-1' },
        });
      }
      if (url.includes('/api/v2/chat')) {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-b',
          filters: { domain: 'movie', themes: ['科幻'] },
          items: [ORBIT_ITEM],
          display: { locale: 'en', policy: 'movie-title-1' },
          reply: 'Orbit 8 (115 min).',
        });
      }
      return jsonResponse({ items: [] });
    });

    globalThis.fetch = fetchMock as unknown as typeof fetch;
    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const user = userEvent.setup();

    render(
      <I18nProvider initialLocale="en">
        <App client={client} showDevTools={false} enableRecommendationLab={false} />
      </I18nProvider>,
    );

    const composer = await screen.findByLabelText('Message Prism Assistant');
    const sendBtn = screen.getByRole('button', { name: 'Send message' });
    await user.type(composer, 'Recommend sci-fi');
    await user.click(sendBtn);
    await screen.findByText(/Orbit 8 \(115 min\)/);
    await user.type(composer, 'First one runtime?');
    await user.click(sendBtn);
    await waitFor(() => expect(screen.getAllByText(/Orbit 8 \(115 min\)/)).toHaveLength(2));

    expect(visibilityCalls).toBe(0);
  });

  it('redacts cross-list turn A on reply about B (with & without like, EN & ZH, desktop & mobile), preserves user text, B, and undo, persists nothing', async () => {
    for (const cfg of [
      { locale: 'en' as const, mobile: false, withLikeA: true },
      { locale: 'en' as const, mobile: false, withLikeA: false },
      { locale: 'zh-CN' as const, mobile: true, withLikeA: true },
    ]) {
      window.localStorage.setItem('prism.locale.v1', cfg.locale);
      mockMatchMedia(cfg.mobile);

      const chatReqIds: string[] = [];
      const visibilityPayloads: Array<{ request_ids: string[]; cache?: RequestCache }> = [];
      let aRevoked = false;
      let turn = 0;

      const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes('/api/v2/session')) {
          return jsonResponse({
            state_version: cfg.withLikeA ? 1 : 0,
            snapshot_id: null,
            filters: { domain: 'movie', themes: [] },
            items: [],
            display: { locale: cfg.locale, policy: 'movie-title-1' },
            feedback: cfg.withLikeA
              ? {
                  saved_item_keys: [],
                  liked_item_keys: [ECHO_KEY],
                  active_events: [
                    {
                      event_id: 'ev-like-a',
                      action: 'like',
                      item_key: ECHO_KEY,
                      title: 'Echo Bay',
                      state_version: 1,
                    },
                  ],
                }
              : undefined,
          } satisfies SessionState);
        }

        if (url.includes('/api/v2/chat/visibility')) {
          const body = JSON.parse(String(init?.body ?? '{}')) as { request_ids: string[] };
          visibilityPayloads.push({ request_ids: body.request_ids, cache: init?.cache });
          const visible = aRevoked
            ? body.request_ids.filter((id) => id !== chatReqIds[1])
            : [...body.request_ids];
          return jsonResponse({ visible_request_ids: visible });
        }

        if (url.includes('/api/v2/chat')) {
          const body = JSON.parse(String(init?.body ?? '{}')) as { request_id: string };
          chatReqIds.push(body.request_id);
          turn += 1;
          const feedback = cfg.withLikeA
            ? {
                saved_item_keys: [],
                liked_item_keys: [ECHO_KEY],
                active_events: [
                  {
                    event_id: 'ev-like-a',
                    action: 'like' as const,
                    item_key: ECHO_KEY,
                    title: aRevoked ? '' : 'Echo Bay',
                    state_version: 1,
                  },
                ],
              }
            : undefined;

          if (turn === 1) {
            return jsonResponse({
              state_version: cfg.withLikeA ? 2 : 1,
              snapshot_id: 'snap-b',
              filters: { domain: 'movie', themes: ['科幻'] },
              items: [ORBIT_ITEM],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
              reply: 'Recommended sci-fi: Orbit 8 (115 min).',
              feedback,
            });
          }
          if (turn === 2) {
            return jsonResponse({
              state_version: cfg.withLikeA ? 2 : 1,
              snapshot_id: 'snap-b',
              filters: { domain: 'movie', themes: ['科幻'] },
              items: [ORBIT_ITEM],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
              reply: '《Echo Bay》片长 103 分钟。',
              feedback,
            });
          }
          return jsonResponse({
            state_version: cfg.withLikeA ? 2 : 1,
            snapshot_id: 'snap-b',
            filters: { domain: 'movie', themes: ['科幻'] },
            items: [ORBIT_ITEM],
            display: { locale: cfg.locale, policy: 'movie-title-1' },
            reply: 'First pick: Orbit 8 is 115 min.',
            feedback,
          });
        }

        return jsonResponse({ items: [] });
      });

      globalThis.fetch = fetchMock as unknown as typeof fetch;
      const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
      const user = userEvent.setup();

      const { unmount } = render(
        <I18nProvider initialLocale={cfg.locale}>
          <App
            client={client}
            showDevTools={false}
            enableRecommendationLab={false}
            enableChatVisibilityCheck
          />
        </I18nProvider>,
      );

      await screen.findByTestId('candidate-count');
      if (cfg.mobile) {
        await user.click(document.querySelector('.mobile-assistant-fab') as HTMLElement);
      }

      const composer = screen.getByLabelText(
        cfg.locale === 'en' ? 'Message Prism Assistant' : '发送给 Prism 助手的消息',
      );
      const sendBtn = screen.getByRole('button', {
        name: cfg.locale === 'en' ? 'Send message' : '发送消息',
      });

      // Turn 1: recommend sci-fi (B only)
      await user.type(composer, '推荐科幻电影');
      await user.click(sendBtn);
      await screen.findByText(/Recommended sci-fi: Orbit 8/);

      // Turn 2: ask Echo Bay runtime (response items still ONLY B!)
      await user.type(composer, '《回声湾》多长');
      await user.click(sendBtn);
      await screen.findByText(/片长 103 分钟/);

      // Revoke A's display on backend, then ask about B ("第一部多长")
      aRevoked = true;
      await user.type(composer, '第一部多长');
      await user.click(sendBtn);
      await screen.findByText(/First pick: Orbit 8 is 115 min/);

      const assistantPanel = screen.getByTestId('assistant-panel');
      await waitFor(() => {
        expect(assistantPanel).not.toHaveTextContent('103');
        expect(assistantPanel).not.toHaveTextContent('Echo Bay');
      });

      // Verify /chat/visibility sent exact unique request_ids with cache: 'no-store'
      expect(visibilityPayloads.some((p) => p.request_ids.includes(chatReqIds[1]))).toBe(true);
      expect(visibilityPayloads.every((p) => p.cache === 'no-store')).toBe(true);

      // User's own prompts and B's turns remain intact!
      expect(assistantPanel).toHaveTextContent('推荐科幻电影');
      expect(assistantPanel).toHaveTextContent('《回声湾》多长');
      expect(assistantPanel).toHaveTextContent('第一部多长');
      expect(assistantPanel).toHaveTextContent('Recommended sci-fi: Orbit 8 (115 min).');
      expect(assistantPanel).toHaveTextContent('First pick: Orbit 8 is 115 min.');
      expect(within(assistantPanel).getAllByTestId('assistant-redacted-msg')).toHaveLength(1);

      // Chat text & visibility never persisted to browser storage.
      expect(window.localStorage.getItem('prism.chat')).toBeNull();
      expect(window.sessionStorage.length).toBe(0);

      // Undo on liked A still available in Library with neutral title!
      if (cfg.withLikeA) {
        if (cfg.mobile) {
          await user.click(
            screen.getByRole('button', {
              name: cfg.locale === 'en' ? /Close assistant panel/i : /关闭助手面板/,
            }),
          );
        }
        await user.click(screen.getByTestId('open-library-btn'));
        const drawer = await screen.findByTestId('library-drawer');
        await user.click(within(drawer).getByTestId('library-tab-liked'));
        const rowA = within(drawer).getByTestId(`library-item-${ECHO_KEY}`);
        expect(rowA).not.toHaveTextContent('Echo Bay');
        expect(
          within(rowA).getByRole('button', { name: cfg.locale === 'en' ? 'Undo' : '撤销' }),
        ).toBeEnabled();
      }

      unmount();
    }
  });

  it('handles 503 temporary hold -> retry restore, 404 legacy disable, out-of-order responses, and 50+ chunking without losing unrelated messages', async () => {
    let visMode: '503' | 'restore' | 'legacy_404' = '503';
    const visCalls: string[][] = [];
    const slowFirst = deferred<Response>();
    let turn = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/api/v2/session')) {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-b',
          filters: { domain: 'movie', themes: [] },
          items: [ORBIT_ITEM],
          display: { locale: 'en', policy: 'movie-title-1' },
        });
      }
      if (url.includes('/api/v2/chat/visibility')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as { request_ids: string[] };
        visCalls.push(body.request_ids);
        if (visMode === '503') {
          return jsonResponse({ error: { code: 'SERVICE_UNAVAILABLE', message: 'down' } }, 503);
        }
        if (visMode === 'legacy_404') {
          return jsonResponse({ error: { code: 'NOT_FOUND', message: 'missing' } }, 404);
        }
        return jsonResponse({ visible_request_ids: body.request_ids });
      }
      if (url.includes('/api/v2/chat')) {
        turn += 1;
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-b',
          filters: { domain: 'movie', themes: [] },
          items: [ORBIT_ITEM],
          display: { locale: 'en', policy: 'movie-title-1' },
          reply: `Turn-${turn} answer`,
        });
      }
      return jsonResponse({ items: [] });
    });

    globalThis.fetch = fetchMock as unknown as typeof fetch;
    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const user = userEvent.setup();

    const { unmount } = render(
      <I18nProvider initialLocale="en">
        <App
          client={client}
          showDevTools={false}
          enableRecommendationLab={false}
          enableChatVisibilityCheck
        />
      </I18nProvider>,
    );

    const composer = await screen.findByLabelText('Message Prism Assistant');
    const sendBtn = screen.getByRole('button', { name: 'Send message' });

    await user.type(composer, 'Ask 1');
    await user.click(sendBtn);
    await screen.findByText('Turn-1 answer');

    // Trigger visibility 503 via Turn 2 -> Turn-1 temporarily held (hidden), Turn-2 still visible!
    await user.type(composer, 'Ask 2');
    await user.click(sendBtn);
    const panel = screen.getByTestId('assistant-panel');
    await waitFor(() => {
      expect(within(panel).getByTestId('assistant-held-msg')).toBeInTheDocument();
      expect(panel).not.toHaveTextContent('Turn-1 answer');
      expect(panel).toHaveTextContent('Turn-2 answer');
    });

    // Subsequent retry succeeds -> Turn-1 restored cleanly!
    visMode = 'restore';
    await user.type(composer, 'Ask 3');
    await user.click(sendBtn);
    await waitFor(() => {
      expect(within(panel).queryByTestId('assistant-held-msg')).toBeNull();
      expect(panel).toHaveTextContent('Turn-1 answer');
      expect(panel).toHaveTextContent('Turn-2 answer');
      expect(panel).toHaveTextContent('Turn-3 answer');
    });

    // Legacy 404 disables further calls without wiping messages
    visMode = 'legacy_404';
    const callsBeforeLegacy = visCalls.length;
    await user.type(composer, 'Ask 4');
    await user.click(sendBtn);
    await waitFor(() => expect(visCalls.length).toBe(callsBeforeLegacy + 1));
    await user.type(composer, 'Ask 5');
    await user.click(sendBtn);
    await screen.findByText('Turn-5 answer');
    expect(visCalls.length).toBe(callsBeforeLegacy + 1);
    expect(panel).toHaveTextContent('Turn-1 answer');
    unmount();

    // Direct client check: batching/dedupe/out-of-order safety + cap at 50 per request
    const batchSeen: string[][] = [];
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).includes('/api/v2/chat/visibility')) {
        const b = JSON.parse(String(init?.body ?? '{}')) as { request_ids: string[] };
        batchSeen.push(b.request_ids);
        return batchSeen.length === 1 ? slowFirst.promise : jsonResponse({ visible_request_ids: b.request_ids });
      }
      return jsonResponse({ visible_request_ids: [] });
    }) as unknown as typeof fetch;

    const c2 = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const over50 = Array.from({ length: 55 }, (_, i) => `req-${i + 1}`);
    const p1 = c2.checkChatVisibility(['req-dup', 'req-dup', ...over50]);
    expect(batchSeen[0]).toHaveLength(50);
    slowFirst.resolve(jsonResponse({ visible_request_ids: ['req-dup'] }));
    const res1 = await p1;
    expect(res1.visible_request_ids).toEqual(['req-dup']);
  });

  it('chunks >50 historical assistant request_ids into batches of 50 without losing non-target turns', async () => {
    const visBatches: string[][] = [];
    let turn = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/api/v2/session')) {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-b',
          filters: { domain: 'movie', themes: [] },
          items: [ORBIT_ITEM],
          display: { locale: 'en', policy: 'movie-title-1' },
        });
      }
      if (url.includes('/api/v2/chat/visibility')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as { request_ids: string[] };
        visBatches.push(body.request_ids);
        // Keep all visible until turn 52 triggers the 51-ID (50 + 1) split, then hide only the first.
        if (turn < 52) {
          return jsonResponse({ visible_request_ids: body.request_ids });
        }
        return jsonResponse({
          visible_request_ids:
            body.request_ids.length === 50 ? body.request_ids.slice(1) : body.request_ids,
        });
      }
      if (url.includes('/api/v2/chat')) {
        turn += 1;
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-b',
          filters: { domain: 'movie', themes: [] },
          items: [ORBIT_ITEM],
          display: { locale: 'en', policy: 'movie-title-1' },
          reply: `Reply #${turn}`,
        });
      }
      return jsonResponse({ items: [] });
    });

    globalThis.fetch = fetchMock as unknown as typeof fetch;
    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const user = userEvent.setup();

    render(
      <I18nProvider initialLocale="en">
        <App
          client={client}
          showDevTools={false}
          enableRecommendationLab={false}
          enableChatVisibilityCheck
        />
      </I18nProvider>,
    );

    const composer = await screen.findByLabelText('Message Prism Assistant');
    const sendBtn = screen.getByRole('button', { name: 'Send message' });

    // Send 52 turns -> turn 52 triggers visibility check for 51 previous assistant turns (50 + 1).
    for (let i = 1; i <= 52; i += 1) {
      await user.type(composer, `m${i}`);
      await user.click(sendBtn);
      await screen.findByText(`Reply #${i}`);
    }

    await waitFor(() => {
      expect(visBatches.some((b) => b.length === 50)).toBe(true);
      expect(visBatches.some((b) => b.length === 1 && visBatches.indexOf(b) > 0)).toBe(true);
    });
    const panel = screen.getByTestId('assistant-panel');
    await waitFor(() => expect(panel).not.toHaveTextContent(/Reply #1(?!\d)/));
    expect(within(panel).getAllByTestId('assistant-redacted-msg')).toHaveLength(1);
    expect(panel).toHaveTextContent('Reply #52');
  }, 25000);
});
