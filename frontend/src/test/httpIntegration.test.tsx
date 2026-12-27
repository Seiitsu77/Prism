import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';

const UUID_V4_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Prism HTTP-mode integration regressions', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('hides dev tools and raw technical identifiers in HTTP product UI', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 2,
        snapshot_id: 'snap-server-42',
        filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
        items: [
          {
            item_key: 'movie:ext:101',
            title: '午夜钟楼',
            score: 0.91,
            evidence: ['心理博弈'],
            minutes: 108,
          },
        ],
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    expect(await screen.findByText('午夜钟楼')).toBeInTheDocument();
    // Dev simulation controls must NOT render in HTTP mode
    expect(screen.queryByTestId('dev-tools-toggle')).not.toBeInTheDocument();
    expect(screen.queryByText(/flow\.json/i)).not.toBeInTheDocument();
    expect(screen.queryByText('snap-server-42')).not.toBeInTheDocument();
    // Phase 5 policy: raw item_key / Wikidata QID must NEVER appear in normal user UI.
    expect(screen.queryByText('movie:ext:101')).not.toBeInTheDocument();
    expect(screen.queryByTestId('card-item-key')).not.toBeInTheDocument();
    expect(screen.queryByText(/\/api\/v2/)).not.toBeInTheDocument();
    expect(screen.queryByText(/\/recommend/)).not.toBeInTheDocument();
    expect(screen.queryByText(/SessionState/)).not.toBeInTheDocument();
  });

  it('hydrates from GET /api/v2/session?include=feedback on page reload and restores saved/liked/undo state', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 7,
        snapshot_id: 'snap-reload',
        filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 110 },
        display: { locale: 'zh-CN', policy: 'movie-title-1' },
        items: [
          {
            item_key: 'movie:ext:77',
            title: '玻璃回廊',
            score: 0.86,
            evidence: ['心理博弈'],
            minutes: 96,
          },
        ],
        feedback: {
          saved_item_keys: ['movie:ext:77'],
          liked_item_keys: ['movie:ext:77'],
          active_events: [
            {
              event_id: 'srv-save-77',
              action: 'save',
              item_key: 'movie:ext:77',
              title: '玻璃回廊',
              state_version: 6,
            },
            {
              event_id: 'srv-like-77',
              action: 'like',
              item_key: 'movie:ext:77',
              title: '玻璃回廊',
              state_version: 7,
            },
          ],
        },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    const card = await screen.findByTestId('rec-card-movie:ext:77');
    expect(within(card).getByRole('button', { name: '已收藏' })).toBeInTheDocument();
    expect(within(card).getByRole('button', { name: '已喜欢' })).toBeInTheDocument();
    expect(screen.getByTestId('saved-count')).toHaveTextContent('1');
    expect(screen.getByTestId('liked-count')).toHaveTextContent('1');
    expect(screen.getByTestId('activity-row-srv-save-77')).toBeInTheDocument();
    expect(screen.getByTestId('activity-row-srv-like-77')).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/v2/session?include=feedback',
      expect.objectContaining({ method: 'GET' }),
    );
  });

  it('syncs card indicators from chat feedback without inferring from reply text and restricts Undo to active_events', async () => {
    const user = userEvent.setup();
    const movieItem = {
      item_key: 'movie:ext:9',
      title: '无声棋局',
      score: 0.95,
      evidence: ['心理博弈'],
      minutes: 98,
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 's-chat-1',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          items: [movieItem],
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [],
            active_events: [],
          },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        return jsonResponse({
          state_version: 2,
          snapshot_id: 's-chat-2',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          items: [movieItem],
          // Deliberately generic reply with NO mention of save/like
          reply: '处理完成。',
          event_id: 'srv-chat-ev-1',
          feedback: {
            saved_item_keys: ['movie:ext:9'],
            liked_item_keys: ['movie:ext:9'],
            active_events: [
              {
                event_id: 'srv-chat-ev-1',
                action: 'save',
                item_key: 'movie:ext:9',
                title: '无声棋局',
                state_version: 2,
              },
            ],
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);
    await screen.findByTestId('rec-card-movie:ext:9');

    const assistant = screen.getByTestId('assistant-panel');
    await user.type(
      within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }),
      '帮我记一下这部',
    );
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));

    const updatedCard = await screen.findByTestId('rec-card-movie:ext:9');
    expect(within(updatedCard).getByRole('button', { name: '已收藏' })).toBeInTheDocument();
    expect(within(updatedCard).getByRole('button', { name: '已喜欢' })).toBeInTheDocument();
    expect(within(assistant).getByRole('button', { name: '撤销' })).toBeInTheDocument();
  });

  it('never renders an Undo button for an undo event not listed in active_events', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 's-1',
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        return jsonResponse({
          state_version: 2,
          snapshot_id: 's-2',
          filters: { domain: 'anime', themes: [] },
          items: [],
          reply: '已撤回刚才的变动。',
          // Server returns the undo event's event_id, NOT in active_events
          event_id: 'srv-undo-ev-99',
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [],
            active_events: [],
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);
    await screen.findByTestId('empty-state');

    const assistant = screen.getByTestId('assistant-panel');
    await user.type(
      within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }),
      '撤销刚才的操作',
    );
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));

    expect(await within(assistant).findByText('已撤回刚才的变动。')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '撤销' })).not.toBeInTheDocument();
    expect(within(assistant).queryByText('已撤销')).not.toBeInTheDocument();
  });

  it('handles 404 EVENT_NOT_FOUND gracefully and drops the stale Undo button', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 2,
          snapshot_id: 's-404-ev',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          items: [],
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [],
            active_events: [
              {
                event_id: 'stale-ev-1',
                action: 'watched',
                item_key: 'movie:ext:5',
                title: '旧记录电影',
                state_version: 2,
              },
            ],
          },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        return jsonResponse(
          { error: { code: 'EVENT_NOT_FOUND', message: '找不到可撤销的有效事件' } },
          404,
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    const row = await screen.findByTestId('activity-row-stale-ev-1');
    await user.click(within(row).getByRole('button', { name: '撤销' }));

    const banner = await screen.findByTestId('error-banner');
    expect(banner).toHaveAttribute('data-error-code', 'EVENT_NOT_FOUND');
    expect(banner).toHaveTextContent('该操作已撤销或已失效');
    expect(within(banner).getByRole('button', { name: '刷新当前列表' })).toBeInTheDocument();
    expect(screen.queryByTestId('activity-row-stale-ev-1')).not.toBeInTheDocument();
  });

  it('ignores stale responses including their older feedback payload', async () => {
    const user = userEvent.setup();
    const movieItem = {
      item_key: 'movie:ext:3',
      title: '时钟悖论',
      score: 0.9,
      evidence: ['心理博弈'],
      minutes: 100,
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 5,
          snapshot_id: 's-5',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          items: [movieItem],
          feedback: {
            saved_item_keys: ['movie:ext:3'],
            liked_item_keys: [],
            active_events: [
              {
                event_id: 'ev-5',
                action: 'save',
                item_key: 'movie:ext:3',
                title: '时钟悖论',
                state_version: 5,
              },
            ],
          },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        // Stale v3 response carrying outdated empty feedback
        return jsonResponse({
          state_version: 3,
          snapshot_id: 's-3',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 90 },
          items: [],
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [],
            active_events: [],
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);
    await screen.findByTestId('rec-card-movie:ext:3');
    expect(screen.getByTestId('saved-count')).toHaveTextContent('1');

    // Trigger recommend that returns stale v3
    await user.click(screen.getByRole('button', { name: '≤ 90 分钟' }));

    await waitFor(() => {
      expect(screen.getByTestId('rec-card-movie:ext:3')).toBeInTheDocument();
    });
    expect(screen.getByTestId('saved-count')).toHaveTextContent('1');
    expect(screen.getByTestId('activity-row-ev-5')).toBeInTheDocument();
  });

  it('updates saved, liked, and undo state in HTTP mode and disables/removes Undo after undo', async () => {
    const user = userEvent.setup();
    const sentPayloads: Array<{ path: string; body: Record<string, unknown> }> = [];

    const baseItem = {
      item_key: 'movie:ext:1',
      title: '倒影迷局',
      score: 0.92,
      evidence: ['心理博弈'],
      minutes: 105,
    };

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      sentPayloads.push({ path: url, body });

      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 's-http-1',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          items: [baseItem],
        });
      }

      if (url === '/api/v2/feedback?include=feedback') {
        const action = body.action;
        if (action === 'save') {
          return jsonResponse({
            state_version: 2,
            snapshot_id: 's-http-2',
            filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
            items: [baseItem],
            event_id: body.event_id,
          });
        }
        if (action === 'like') {
          return jsonResponse({
            state_version: 3,
            snapshot_id: 's-http-3',
            filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
            items: [baseItem],
            event_id: body.event_id,
          });
        }
        if (action === 'undo') {
          return jsonResponse({
            state_version: 4,
            snapshot_id: 's-http-4',
            filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
            items: [baseItem],
            event_id: body.event_id,
          });
        }
      }

      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    const card = await screen.findByTestId('rec-card-movie:ext:1');

    // Save item in HTTP mode
    await user.click(within(card).getByRole('button', { name: '收藏' }));
    expect(await screen.findByRole('button', { name: '已收藏' })).toBeInTheDocument();
    expect(screen.getByTestId('saved-count')).toHaveTextContent('1');

    // Like item in HTTP mode (re-query card after loading skeleton transition)
    await user.click(within(screen.getByTestId('rec-card-movie:ext:1')).getByRole('button', { name: '喜欢' }));
    expect(await screen.findByRole('button', { name: '已喜欢' })).toBeInTheDocument();
    expect(screen.getByTestId('liked-count')).toHaveTextContent('1');

    // Collect save & like event IDs and verify uniqueness + UUID format
    const feedbackCalls = sentPayloads.filter((p) => p.path === '/api/v2/feedback?include=feedback');
    const saveEventId = String(feedbackCalls[0].body.event_id);
    const likeEventId = String(feedbackCalls[1].body.event_id);
    expect(saveEventId).toMatch(UUID_V4_RE);
    expect(likeEventId).toMatch(UUID_V4_RE);
    expect(saveEventId).not.toBe(likeEventId);

    // Undo the save action from the Recent Actions list
    const saveRow = screen.getByTestId(`activity-row-${saveEventId}`);
    await user.click(within(saveRow).getByRole('button', { name: '撤销' }));

    await waitFor(() => {
      expect(screen.getByTestId('saved-count')).toHaveTextContent('0');
    });
    const updatedCard = screen.getByTestId('rec-card-movie:ext:1');
    expect(within(updatedCard).getByRole('button', { name: '收藏' })).toBeInTheDocument();
    // Like remains active
    expect(screen.getByTestId('liked-count')).toHaveTextContent('1');
    // Undo button on the undone save row must be removed and replaced with 已撤销
    const updatedSaveRow = screen.getByTestId(`activity-row-${saveEventId}`);
    expect(within(updatedSaveRow).queryByRole('button', { name: '撤销' })).not.toBeInTheDocument();
    expect(within(updatedSaveRow).getByText('已撤销')).toBeInTheDocument();

    const undoCall = sentPayloads[sentPayloads.length - 1];
    expect(undoCall.body.action).toBe('undo');
    expect(undoCall.body.target_event_id).toBe(saveEventId);
    expect(String(undoCall.body.event_id)).toMatch(UUID_V4_RE);
    expect(fetchSpy).toHaveBeenCalledTimes(4);
  });

  it('uses unique UUID request IDs, reuses ID on 503 retry, and never replays IDEMPOTENCY_CONFLICT', async () => {
    const user = userEvent.setup();
    const recommendIds: string[] = [];
    let callCount = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};

      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 0,
          snapshot_id: null,
          filters: { domain: 'anime', themes: [] },
          items: [],
        });
      }

      if (url === '/api/v2/recommend?include=feedback') {
        callCount += 1;
        recommendIds.push(String(body.request_id));
        if (callCount === 1) {
          return jsonResponse(
            { error: { code: 'SERVICE_UNAVAILABLE', message: '服务暂不可用' } },
            503,
          );
        }
        if (callCount === 2) {
          return jsonResponse({
            state_version: 1,
            snapshot_id: 's-r1',
            filters: body.filters,
            items: [],
          });
        }
        if (callCount === 3) {
          return jsonResponse(
            { error: { code: 'IDEMPOTENCY_CONFLICT', message: '请求标识冲突' } },
            409,
          );
        }
      }

      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);
    await screen.findByTestId('empty-state');

    // First manual switch -> 503
    await user.click(screen.getByRole('tab', { name: '电影' }));
    const errBanner = await screen.findByTestId('error-banner');
    expect(errBanner).toHaveAttribute('data-error-code', 'SERVICE_UNAVAILABLE');

    // Retry must preserve EXACT same UUID
    await user.click(within(errBanner).getByRole('button', { name: '重试原请求' }));
    await waitFor(() => {
      expect(screen.queryByTestId('error-banner')).not.toBeInTheDocument();
    });
    expect(recommendIds[0]).toMatch(UUID_V4_RE);
    expect(recommendIds[1]).toBe(recommendIds[0]);

    // Next manual switch -> 409 IDEMPOTENCY_CONFLICT (must use NEW UUID, must NOT allow replay)
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    const conflictBanner = await screen.findByTestId('error-banner');
    expect(conflictBanner).toHaveAttribute('data-error-code', 'IDEMPOTENCY_CONFLICT');
    expect(conflictBanner).toHaveTextContent('请求标识冲突');
    expect(within(conflictBanner).queryByRole('button', { name: '重试原请求' })).not.toBeInTheDocument();
    expect(recommendIds[2]).toMatch(UUID_V4_RE);
    expect(recommendIds[2]).not.toBe(recommendIds[1]);
    // Verify no automatic replay happened
    expect(callCount).toBe(3);
  });

  it('does not inject hardcoded max_episodes=12 when manually switching movie -> anime', async () => {
    const user = userEvent.setup();
    const capturedBodies: Array<Record<string, unknown>> = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 4,
          snapshot_id: 's-any-4',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          items: [],
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const parsed = JSON.parse(String(init?.body)) as Record<string, unknown>;
        capturedBodies.push(parsed);
        return jsonResponse({
          state_version: 5,
          snapshot_id: 's-any-5',
          filters: parsed.filters,
          items: [],
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);
    await screen.findByTestId('minute-filter-label');

    await user.click(screen.getByRole('tab', { name: '动漫' }));
    await screen.findByTestId('episode-filter-label');

    expect(capturedBodies).toHaveLength(1);
    expect(String(capturedBodies[0].request_id)).toMatch(UUID_V4_RE);
    expect(capturedBodies[0].filters).toEqual({
      domain: 'anime',
      themes: ['心理博弈'],
    });
  });
});
