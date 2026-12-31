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

const ORBIT_KEY = 'movie:wikidata:Q900018';
const ECHO_KEY = 'movie:synthetic:Q900023';
const HEALTHY_KEY = 'movie:wikidata:Q900050';

const ORBIT_ITEM = {
  item_key: ORBIT_KEY,
  title: 'Orbit 8',
  score: 0.92,
  evidence: ['科幻'],
  episodes: null,
  minutes: 115,
};

const ECHO_ITEM = {
  item_key: ECHO_KEY,
  title: 'Echo Bay',
  score: 0.89,
  evidence: ['悬疑'],
  episodes: null,
  minutes: 103,
};

const HEALTHY_ITEM = {
  item_key: HEALTHY_KEY,
  title: 'Harbor Light',
  score: 0.84,
  evidence: ['剧情'],
  episodes: null,
  minutes: 98,
};

describe('Phase 6A R3 — Redact revoked assistant replies, cards, and follow-up turns without NLP', () => {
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

  it('reproduces exact integration flow: redacts both card turn and no-card follow-up turn while preserving user text & valid saved B (EN & ZH, desktop & mobile drawer)', async () => {
    for (const cfg of [
      { locale: 'en' as const, mobile: false, withSavedB: true },
      { locale: 'zh-CN' as const, mobile: true, withSavedB: true },
      { locale: 'en' as const, mobile: false, withSavedB: false },
    ]) {
      window.localStorage.setItem('prism.locale.v1', cfg.locale);
      mockMatchMedia(cfg.mobile);

      let stage: 'healthy' | 'revoked' = 'healthy';
      let chatCalls = 0;
      let savedOrbit = false;
      const savedKeys = () => (savedOrbit ? [ORBIT_KEY] : []);
      const activeEvents = () =>
        savedOrbit
          ? [
              {
                event_id: 'ev-orbit-save',
                action: 'save' as const,
                item_key: ORBIT_KEY,
                title: 'Orbit 8',
                state_version: 2,
              },
            ]
          : [];

      const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? 'GET';

        if (url.includes('/api/v2/session') && method === 'GET') {
          if (stage === 'healthy') {
            return jsonResponse({
              state_version: 0,
              snapshot_id: null,
              filters: { domain: 'movie', themes: [] },
              items: [],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
            } satisfies SessionState);
          }
          return jsonResponse({
            state_version: savedOrbit ? 2 : 1,
            snapshot_id: 'snap-rev',
            filters: { domain: 'movie', themes: [], max_minutes: 120 },
            items: [],
            display: { locale: cfg.locale, policy: 'movie-title-1' },
            feedback: cfg.withSavedB
              ? {
                  saved_item_keys: savedKeys(),
                  liked_item_keys: [],
                  active_events: activeEvents(),
                }
              : undefined,
          } satisfies SessionState);
        }

        if (url.includes('/api/v2/chat') && method === 'POST') {
          chatCalls += 1;
          if (chatCalls === 1) {
            return jsonResponse({
              state_version: 1,
              snapshot_id: 'snap-rev',
              filters: { domain: 'movie', themes: [], max_minutes: 120 },
              items: [ORBIT_ITEM, ECHO_ITEM],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
              reply: 'Recommended Orbit 8 (115 min) and Echo Bay (103 min).',
            });
          }
          // Turn 2: no inline cards returned (listChanged === false), same snapshot_id!
          return jsonResponse({
            state_version: savedOrbit ? 2 : 1,
            snapshot_id: 'snap-rev',
            filters: { domain: 'movie', themes: [], max_minutes: 120 },
            items: [ORBIT_ITEM, ECHO_ITEM],
            display: { locale: cfg.locale, policy: 'movie-title-1' },
            reply: '《Echo Bay》片长 103 分钟。',
          });
        }

        if (url.includes('/api/v2/feedback') && method === 'POST') {
          const body = JSON.parse(String(init?.body ?? '{}')) as {
            action?: string;
            item_key?: string;
          };
          if (body.action === 'save' && body.item_key === ORBIT_KEY) {
            savedOrbit = true;
            return jsonResponse({
              state_version: 2,
              snapshot_id: 'snap-rev',
              filters: { domain: 'movie', themes: [], max_minutes: 120 },
              items: [ORBIT_ITEM, ECHO_ITEM],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
              event_id: 'ev-orbit-save',
              feedback: {
                saved_item_keys: savedKeys(),
                liked_item_keys: [],
                active_events: activeEvents(),
              },
            });
          }
          if (body.action === 'like' && body.item_key === ECHO_KEY) {
            stage = 'revoked';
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
        }

        if (url.includes('/api/v2/explanations')) {
          return jsonResponse({
            snapshot_id: 'snap-rev',
            item_key: ECHO_KEY,
            category: 'exploration',
            reasons: [{ kind: 'exploration', reference: null, evidence: [] }],
          });
        }

        if (url.includes('/api/v2/presentations/lookup')) {
          return jsonResponse({ items: [] });
        }

        return jsonResponse({ error: { code: 'NOT_FOUND', message: url } }, 404);
      });

      globalThis.fetch = fetchMock as unknown as typeof fetch;
      const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
      const user = userEvent.setup();

      const { unmount } = render(
        <I18nProvider initialLocale={cfg.locale}>
          <App client={client} showDevTools={false} enableRecommendationLab={false} />
        </I18nProvider>,
      );

      // Wait for initial session load
      await screen.findByTestId('candidate-count');

      // On mobile, open assistant drawer first
      if (cfg.mobile) {
        await user.click(document.querySelector('.mobile-assistant-fab') as HTMLElement);
      }

      const composer = screen.getByLabelText(
        cfg.locale === 'en' ? 'Message Prism Assistant' : '发送给 Prism 助手的消息',
      );
      const sendBtn = screen.getByRole('button', {
        name: cfg.locale === 'en' ? 'Send message' : '发送消息',
      });

      // Turn 1: "推荐两小时以内的电影"
      await user.type(composer, '推荐两小时以内的电影');
      await user.click(sendBtn);
      await screen.findByTestId(`assistant-card-${ECHO_KEY}`);

      // Optional save on Orbit 8 (to verify B remains saved & titled while A is revoked)
      if (cfg.withSavedB) {
        const orbitCard = await screen.findByTestId(`rec-card-${ORBIT_KEY}`);
        await user.click(
          within(orbitCard).getByRole('button', {
            name: cfg.locale === 'en' ? 'Save' : '收藏',
          }),
        );
        await waitFor(() => expect(screen.getByTestId('saved-count')).toHaveTextContent('1'));
      }

      // Turn 2: "第二部多长" -> reply has NO inline card!
      await user.type(composer, '第二部多长');
      await user.click(sendBtn);
      await screen.findByText(/片长 103 分钟/);

      // On narrow viewport, collapse assistant drawer before refresh
      if (cfg.mobile) {
        await user.click(
          screen.getByRole('button', {
            name: cfg.locale === 'en' ? /Close assistant panel/i : /关闭助手面板/,
          }),
        );
      }

      // Click Like on old Echo Bay card -> 404 ITEM_UNAVAILABLE -> Refresh inside banner
      const echoCard = await screen.findByTestId(`rec-card-${ECHO_KEY}`);
      await user.click(
        within(echoCard).getByRole('button', {
          name: cfg.locale === 'en' ? 'Like' : '喜欢',
        }),
      );
      await screen.findByTestId('error-banner');
      await user.click(
        screen.getByRole('button', {
          name: cfg.locale === 'en' ? 'Refresh list' : '刷新当前列表',
        }),
      );
      await waitFor(() => expect(screen.getByTestId('candidate-count')).toHaveTextContent('0'));

      // Never replay /chat to probe permissions!
      expect(chatCalls).toBe(2);

      // Reopen assistant drawer on mobile after refresh
      if (cfg.mobile) {
        await user.click(document.querySelector('.mobile-assistant-fab') as HTMLElement);
      }

      const assistantRail = screen.getByTestId('assistant-panel');

      // BOTH assistant replies, Echo Bay card, 103 min, and clickable title MUST be gone!
      expect(assistantRail).not.toHaveTextContent('Echo Bay');
      expect(assistantRail).not.toHaveTextContent('103');
      expect(within(assistantRail).queryByTestId(`assistant-card-${ECHO_KEY}`)).toBeNull();
      expect(within(assistantRail).queryByTestId(`assistant-card-${ORBIT_KEY}`)).toBeNull();
      expect(within(assistantRail).getAllByTestId('assistant-redacted-msg').length).toBeGreaterThanOrEqual(2);
      expect(assistantRail).toHaveTextContent(
        cfg.locale === 'en'
          ? 'Content from this reply is hidden because a referenced title is currently unavailable.'
          : '该条回复引用的作品当前已停用，内容已隐藏。',
      );

      // User's original messages remain verbatim!
      expect(assistantRail).toHaveTextContent('推荐两小时以内的电影');
      expect(assistantRail).toHaveTextContent('第二部多长');

      // When Orbit 8 was saved, it remains in Library with title ONLY (no stale 115 min / details).
      if (cfg.withSavedB) {
        if (cfg.mobile) {
          await user.click(
            screen.getByRole('button', {
              name: cfg.locale === 'en' ? /Close assistant panel/i : /关闭助手面板/,
            }),
          );
        }
        await user.click(screen.getByTestId('open-library-btn'));
        const drawer = await screen.findByTestId('library-drawer');
        const orbitRow = within(drawer).getByTestId(`library-item-${ORBIT_KEY}`);
        expect(orbitRow).toHaveTextContent('Orbit 8');
        expect(orbitRow).not.toHaveTextContent('115');
        expect(
          within(orbitRow).queryByRole('button', {
            name: cfg.locale === 'en' ? /Detail/i : /详情/,
          }),
        ).toBeNull();
      }

      unmount();
    }
  });

  it('redacts prior-snapshot assistant turn referencing explicitly withdrawn item_key, keeps unrelated chat, blocks stale delayed chat, and never wipes on normal switch/empty search', async () => {
    const delayedChat = deferred<Response>();
    let phase: 'snap0' | 'snap1' | 'snap1_withdrawn' = 'snap0';
    let chatTurn = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? 'GET';

      if (url.includes('/api/v2/session') && method === 'GET') {
        if (phase === 'snap0') {
          return jsonResponse({
            state_version: 0,
            snapshot_id: null,
            filters: { domain: 'movie', themes: [] },
            items: [],
            display: { locale: 'en', policy: 'movie-title-1' },
          });
        }
        return jsonResponse({
          state_version: 3,
          snapshot_id: 'snap-1',
          filters: { domain: 'movie', themes: [] },
          items: [HEALTHY_ITEM],
          display: { locale: 'en', policy: 'movie-title-1' },
          feedback: {
            saved_item_keys: [ECHO_KEY],
            liked_item_keys: [],
            active_events: [
              {
                event_id: 'ev-echo-save',
                action: 'save',
                item_key: ECHO_KEY,
                title: '',
                state_version: 3,
              },
            ],
          },
        });
      }

      if (url.includes('/api/v2/chat') && method === 'POST') {
        chatTurn += 1;
        if (chatTurn === 1) {
          // Prior snapshot snap-0 includes Echo Bay
          return jsonResponse({
            state_version: 1,
            snapshot_id: 'snap-0',
            filters: { domain: 'movie', themes: [] },
            items: [ECHO_ITEM],
            display: { locale: 'en', policy: 'movie-title-1' },
            reply: 'Earlier pick: Echo Bay (103 min).',
          });
        }
        if (chatTurn === 2) {
          // Different unrelated snapshot snap-1 with Harbor Light
          return jsonResponse({
            state_version: 2,
            snapshot_id: 'snap-1',
            filters: { domain: 'movie', themes: [] },
            items: [HEALTHY_ITEM],
            display: { locale: 'en', policy: 'movie-title-1' },
            reply: 'Fresh unrelated pick: Harbor Light (98 min).',
          });
        }
        // Delayed chat turn 3 that resolves AFTER withdrawal!
        return delayedChat.promise;
      }

      if (url.includes('/api/v2/feedback') && method === 'POST') {
        phase = 'snap1_withdrawn';
        return jsonResponse(
          { error: { code: 'ITEM_UNAVAILABLE', message: 'unavailable' } },
          404,
        );
      }

      if (url.includes('/api/v2/search')) {
        return jsonResponse({
          search_id: null,
          expires_in: null,
          items: [],
          next_cursor: null,
          facets: { themes: [], years: [], total: 0 },
        });
      }

      if (url.includes('/api/v2/presentations/lookup')) {
        return jsonResponse({ items: [] });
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

    const composer = await screen.findByLabelText('Message Prism Assistant');
    const sendBtn = screen.getByRole('button', { name: 'Send message' });

    // Turn 1: snap-0 with Echo Bay
    await user.type(composer, 'First ask');
    await user.click(sendBtn);
    await screen.findByTestId(`assistant-card-${ECHO_KEY}`);

    // Turn 2: normal switch to snap-1 with Harbor Light -> must NOT redact Turn 1 yet!
    await user.type(composer, 'Switch movie');
    await user.click(sendBtn);
    await screen.findByTestId(`assistant-card-${HEALTHY_KEY}`);
    expect(screen.getByTestId(`assistant-card-${ECHO_KEY}`)).toBeInTheDocument();

    // Empty search must NOT redact either turn!
    const searchInput = screen.getByTestId('catalog-search-input');
    await user.type(searchInput, 'NoSuchTitle');
    await screen.findByTestId('search-view-empty');
    await user.click(screen.getByTestId('search-back-btn'));
    expect(screen.getByTestId(`assistant-card-${ECHO_KEY}`)).toBeInTheDocument();
    expect(screen.getByTestId(`assistant-card-${HEALTHY_KEY}`)).toBeInTheDocument();

    // Click Like on Harbor Light -> 404 -> Refresh returns explicit empty title for ECHO_KEY
    const healthyCard = await screen.findByTestId(`rec-card-${HEALTHY_KEY}`);
    await user.click(within(healthyCard).getByRole('button', { name: 'Like' }));
    await screen.findByTestId('error-banner');
    await user.click(screen.getByRole('button', { name: 'Refresh list' }));
    await waitFor(() =>
      expect(screen.queryByTestId(`assistant-card-${ECHO_KEY}`)).toBeNull(),
    );

    // Prior snapshot Echo Bay turn is redacted, while unrelated Harbor Light turn stays intact!
    const assistantRail = screen.getByTestId('assistant-panel');
    expect(assistantRail).not.toHaveTextContent('Echo Bay');
    expect(assistantRail).not.toHaveTextContent('103');
    expect(within(assistantRail).getByTestId(`assistant-card-${HEALTHY_KEY}`)).toBeInTheDocument();
    expect(assistantRail).toHaveTextContent('Harbor Light');

    // Delayed stale chat response containing withdrawn ECHO_KEY must NOT resurrect it!
    await user.type(composer, 'Late ask');
    await user.click(sendBtn);
    delayedChat.resolve(
      jsonResponse({
        state_version: 2,
        snapshot_id: 'snap-0',
        filters: { domain: 'movie', themes: [] },
        items: [ECHO_ITEM],
        display: { locale: 'en', policy: 'movie-title-1' },
        reply: 'Stale Echo Bay (103 min) reply.',
      }),
    );
    await waitFor(() => {
      expect(assistantRail).not.toHaveTextContent('Stale Echo Bay');
      expect(within(assistantRail).queryByTestId(`assistant-card-${ECHO_KEY}`)).toBeNull();
    });
  });
});
