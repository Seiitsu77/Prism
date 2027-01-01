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

describe('Phase 6A R5 — Separate card eviction, temporary hold, and confirmed redaction', () => {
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

  it('keeps t3 & t4 approved text while redacting t1 & t2 after same-snapshot empty refresh (EN desktop & ZH mobile)', async () => {
    for (const cfg of [
      { locale: 'en' as const, mobile: false },
      { locale: 'zh-CN' as const, mobile: true },
    ]) {
      window.localStorage.setItem('prism.locale.v1', cfg.locale);
      mockMatchMedia(cfg.mobile);

      const greetingText = `你好，我可以按你的心情推荐电影（${cfg.locale}）。`;
      const chatReqIds: string[] = [];
      let revoked = false;
      let chatCalls = 0;
      const visAfterRevoke = deferred<Response>();
      const visPayloads: string[][] = [];

      const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? 'GET';

        if (url.includes('/api/v2/session') && method === 'GET') {
          if (!revoked) {
            return jsonResponse({
              state_version: 0,
              snapshot_id: null,
              filters: { domain: 'movie', themes: [] },
              items: [],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
            } satisfies SessionState);
          }
          return jsonResponse({
            state_version: 1,
            snapshot_id: 'snap-r5',
            filters: { domain: 'movie', themes: [], max_minutes: 120 },
            items: [],
            display: { locale: cfg.locale, policy: 'movie-title-1' },
          } satisfies SessionState);
        }

        if (url.includes('/api/v2/chat/visibility') && method === 'POST') {
          const body = JSON.parse(String(init?.body ?? '{}')) as { request_ids: string[] };
          visPayloads.push(body.request_ids);
          if (!revoked) {
            return jsonResponse({ visible_request_ids: body.request_ids });
          }
          return visAfterRevoke.promise;
        }

        if (url.includes('/api/v2/chat') && method === 'POST') {
          const body = JSON.parse(String(init?.body ?? '{}')) as { request_id: string };
          chatReqIds.push(body.request_id);
          chatCalls += 1;
          if (chatCalls === 1) {
            return jsonResponse({
              state_version: 1,
              snapshot_id: 'snap-r5',
              filters: { domain: 'movie', themes: [], max_minutes: 120 },
              items: [ORBIT_ITEM, ECHO_ITEM],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
              reply: '为你推荐 Orbit 8（115 分钟）和 Echo Bay（103 分钟）。',
            });
          }
          if (chatCalls === 2) {
            return jsonResponse({
              state_version: 1,
              snapshot_id: 'snap-r5',
              filters: { domain: 'movie', themes: [], max_minutes: 120 },
              items: [ORBIT_ITEM, ECHO_ITEM],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
              reply: '《Echo Bay》片长 103 分钟。',
            });
          }
          if (chatCalls === 3) {
            return jsonResponse({
              state_version: 1,
              snapshot_id: 'snap-r5',
              filters: { domain: 'movie', themes: [], max_minutes: 120 },
              items: [ORBIT_ITEM, ECHO_ITEM],
              display: { locale: cfg.locale, policy: 'movie-title-1' },
              reply: '《Orbit 8》片长 115 分钟。',
            });
          }
          return jsonResponse({
            state_version: 1,
            snapshot_id: 'snap-r5',
            filters: { domain: 'movie', themes: [], max_minutes: 120 },
            items: [ORBIT_ITEM, ECHO_ITEM],
            display: { locale: cfg.locale, policy: 'movie-title-1' },
            reply: greetingText,
          });
        }

        if (url.includes('/api/v2/feedback') && method === 'POST') {
          revoked = true;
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

      // 4 turns belonging to snap-r5
      await user.type(composer, '推荐两小时以内的电影');
      await user.click(sendBtn);
      await screen.findByTestId(`assistant-card-${ECHO_KEY}`);

      await user.type(composer, '第二部多长');
      await user.click(sendBtn);
      await screen.findByText(/片长 103 分钟/);

      await user.type(composer, '第一部多长');
      await user.click(sendBtn);
      await screen.findByText(/片长 115 分钟/);

      await user.type(composer, '你好');
      await user.click(sendBtn);
      await screen.findByText(greetingText);

      if (cfg.mobile) {
        await user.click(
          screen.getByRole('button', {
            name: cfg.locale === 'en' ? /Close assistant panel/i : /关闭助手面板/,
          }),
        );
      }

      // Like old A card -> 404 ITEM_UNAVAILABLE -> in-app Refresh (no browser reload)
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

      if (cfg.mobile) {
        await user.click(document.querySelector('.mobile-assistant-fab') as HTMLElement);
      }

      const panel = screen.getByTestId('assistant-panel');

      // While /chat/visibility is still IN-FLIGHT: 0 old cards, 0 leaked risky text!
      expect(within(panel).queryByTestId(`assistant-card-${ECHO_KEY}`)).toBeNull();
      expect(within(panel).queryByTestId(`assistant-card-${ORBIT_KEY}`)).toBeNull();
      expect(panel).not.toHaveTextContent('Echo Bay');
      expect(panel).not.toHaveTextContent('103');
      expect(panel).not.toHaveTextContent('Orbit 8');
      expect(panel).not.toHaveTextContent('115');
      expect(panel).not.toHaveTextContent(greetingText);

      // Verify /chat/visibility received all 4 real request_ids [t1, t2, t3, t4]
      expect(visPayloads[visPayloads.length - 1]).toEqual(chatReqIds);

      // Now resolve visibility allowing ONLY t3 and t4
      visAfterRevoke.resolve(
        jsonResponse({ visible_request_ids: [chatReqIds[2], chatReqIds[3]] }),
      );

      await waitFor(() => {
        expect(within(panel).getAllByTestId('assistant-redacted-msg')).toHaveLength(2);
        expect(panel).toHaveTextContent('片长 115 分钟。');
        expect(panel).toHaveTextContent(greetingText);
      });

      // t1 & t2 remain hidden; 0 old cards; all 4 user messages intact; /chat never replayed!
      expect(panel).not.toHaveTextContent('Echo Bay');
      expect(panel).not.toHaveTextContent('103');
      expect(within(panel).queryByTestId(`assistant-card-${ECHO_KEY}`)).toBeNull();
      expect(within(panel).queryByTestId(`assistant-card-${ORBIT_KEY}`)).toBeNull();
      expect(panel).toHaveTextContent('推荐两小时以内的电影');
      expect(panel).toHaveTextContent('第二部多长');
      expect(panel).toHaveTextContent('第一部多长');
      expect(panel).toHaveTextContent('你好');
      expect(chatCalls).toBe(4);

      unmount();
    }
  });

  it('keeps risky text hidden on 503 then recovers t3/t4 on retry, and redacts riskHeld turns on legacy 404 fallback', async () => {
    for (const fallbackMode of ['503_then_ok', 'legacy_404'] as const) {
      let revoked = false;
      let visAttempt = 0;
      let chatCalls = 0;
      const chatReqIds: string[] = [];

      const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? 'GET';

        if (url.includes('/api/v2/session') && method === 'GET') {
          return jsonResponse({
            state_version: revoked ? 1 : 0,
            snapshot_id: revoked ? 'snap-r5' : null,
            filters: { domain: 'movie', themes: [] },
            items: [],
            display: { locale: 'en', policy: 'movie-title-1' },
          });
        }
        if (url.includes('/api/v2/chat/visibility') && method === 'POST') {
          const body = JSON.parse(String(init?.body ?? '{}')) as { request_ids: string[] };
          if (!revoked) {
            return jsonResponse({ visible_request_ids: body.request_ids });
          }
          visAttempt += 1;
          if (fallbackMode === 'legacy_404') {
            return jsonResponse({ error: { code: 'NOT_FOUND', message: 'missing' } }, 404);
          }
          if (visAttempt === 1) {
            return jsonResponse({ error: { code: 'SERVICE_UNAVAILABLE', message: 'down' } }, 503);
          }
          return jsonResponse({ visible_request_ids: [chatReqIds[1]] });
        }
        if (url.includes('/api/v2/chat') && method === 'POST') {
          const body = JSON.parse(String(init?.body ?? '{}')) as { request_id: string };
          chatReqIds.push(body.request_id);
          chatCalls += 1;
          return jsonResponse({
            state_version: 1,
            snapshot_id: 'snap-r5',
            filters: { domain: 'movie', themes: [] },
            items: [ORBIT_ITEM, ECHO_ITEM],
            display: { locale: 'en', policy: 'movie-title-1' },
            reply: chatCalls === 1 ? '《Echo Bay》片长 103 分钟。' : '《Orbit 8》片长 115 分钟。',
          });
        }
        if (url.includes('/api/v2/feedback') && method === 'POST') {
          revoked = true;
          return jsonResponse({ error: { code: 'ITEM_UNAVAILABLE', message: 'unavailable' } }, 404);
        }
        if (url.includes('/api/v2/recommend') && method === 'POST') {
          return jsonResponse({
            state_version: 1,
            snapshot_id: 'snap-r5',
            filters: { domain: 'movie', themes: [] },
            items: [],
            display: { locale: 'en', policy: 'movie-title-1' },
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
      await user.type(composer, 'A runtime');
      await user.click(sendBtn);
      await screen.findByText(/片长 103 分钟/);

      await user.type(composer, 'B runtime');
      await user.click(sendBtn);
      await screen.findByText(/片长 115 分钟/);

      // Trigger 404 ITEM_UNAVAILABLE -> Refresh
      const echoCard = await screen.findByTestId(`rec-card-${ECHO_KEY}`);
      await user.click(within(echoCard).getByRole('button', { name: 'Like' }));
      await screen.findByTestId('error-banner');
      await user.click(screen.getByRole('button', { name: 'Refresh list' }));
      await waitFor(() => expect(screen.getByTestId('candidate-count')).toHaveTextContent('0'));

      const panel = screen.getByTestId('assistant-panel');

      if (fallbackMode === 'legacy_404') {
        // Legacy backend must downgrade riskHeld turns to permanent redaction (NEVER default-allow!).
        await waitFor(() => {
          expect(within(panel).getAllByTestId('assistant-redacted-msg')).toHaveLength(2);
        });
        expect(panel).not.toHaveTextContent('Echo Bay');
        expect(panel).not.toHaveTextContent('Orbit 8');
      } else {
        // 503 keeps both hidden temporarily (held), NOT permanently redacted.
        await waitFor(() => {
          expect(within(panel).getAllByTestId('assistant-held-msg')).toHaveLength(2);
        });
        expect(panel).not.toHaveTextContent('Echo Bay');
        expect(panel).not.toHaveTextContent('Orbit 8');

        // Retry via Recommend again button -> t1 redacted, t2 pure text restored, 0 old cards!
        await user.click(screen.getByTestId('re-recommend-btn'));
        await waitFor(() => {
          expect(within(panel).getAllByTestId('assistant-redacted-msg')).toHaveLength(1);
          expect(panel).toHaveTextContent('片长 115 分钟。');
        });
        expect(panel).not.toHaveTextContent('Echo Bay');
        expect(within(panel).queryByTestId(`assistant-card-${ORBIT_KEY}`)).toBeNull();
      }

      unmount();
    }
  });
});
