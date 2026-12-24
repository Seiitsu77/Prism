import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { I18nProvider } from '../i18n/I18nContext';
import type { Item } from '../types/contract';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 3A — Assistant Clarity, Delayed Progress & Server-Confirmed Diffs', () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('keeps the current list visible during chat, hides progress under 500ms, shows brief/long progress on slow waits, and avoids model claims', async () => {
    let resolveChat!: (res: Response) => void;
    const slowChatGate = new Promise<Response>((resolve) => {
      resolveChat = resolve;
    });
    const animeItems: Item[] = [
      { item_key: 'anime:demo:1', title: '星轨迷局', score: 0.9, evidence: ['科幻'], episodes: 12 },
    ];
    let chatCallCount = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-a1',
          filters: { domain: 'anime', themes: ['科幻'], max_episodes: 12 },
          items: animeItems,
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        chatCallCount += 1;
        return slowChatGate;
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    expect(await screen.findByRole('heading', { name: '星轨迷局' })).toBeInTheDocument();

    // Activate fake timers ONLY after initial session hydration
    vi.useFakeTimers();

    const input = screen.getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    fireEvent.change(input, { target: { value: '推荐悬疑电影' } });
    fireEvent.submit(input.closest('form') as HTMLFormElement);
    // Rapid duplicate submit must be ignored
    fireEvent.submit(input.closest('form') as HTMLFormElement);
    expect(chatCallCount).toBe(1);

    // Current list MUST stay visible (zero loading skeleton flash!)
    expect(screen.getByRole('heading', { name: '星轨迷局' })).toBeInTheDocument();
    expect(screen.queryByTestId('loading-skeleton')).not.toBeInTheDocument();
    // Under 500ms: NO progress indicator flicker
    expect(screen.queryByTestId('assistant-progress')).not.toBeInTheDocument();

    // At 500ms: brief progress appears (honest, no model name)
    act(() => {
      vi.advanceTimersByTime(500);
    });
    const shortProgress = screen.getByTestId('assistant-progress');
    expect(shortProgress).toHaveAttribute('data-wait-phase', '1');
    expect(shortProgress).toHaveTextContent('正在整理条件…');
    expect(shortProgress).not.toHaveTextContent(/Qwen|Gemini|GPT|LLM/i);

    // At 4000ms: patient reassurance message appears
    act(() => {
      vi.advanceTimersByTime(3500);
    });
    const longProgress = screen.getByTestId('assistant-progress');
    expect(longProgress).toHaveAttribute('data-wait-phase', '2');
    expect(longProgress).toHaveTextContent('还在处理中，请稍候…');

    // Resolve request -> progress clears cleanly
    await act(async () => {
      resolveChat(
        jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-m1',
          filters: { domain: 'movie', themes: ['悬疑'], max_minutes: 119 },
          items: [{ item_key: 'movie:w:1', title: '雨夜回声', score: 0.9, evidence: ['悬疑'], minutes: 105 }],
          reply: '已切换至电影并限制 119 分钟以内。',
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        }),
      );
      await Promise.resolve();
      await Promise.resolve();
    });

    vi.useRealTimers();
    expect(screen.queryByTestId('assistant-progress')).not.toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: '雨夜回声' })).toBeInTheDocument();
  });

  it('highlights only server-confirmed changed pills, drops old domain unit, and leaves clarification no-op untouched with no toast or sync cue', async () => {
    const user = userEvent.setup();
    const animeItems: Item[] = [
      { item_key: 'anime:demo:1', title: '星轨迷局', score: 0.9, evidence: ['科幻'], episodes: 12 },
    ];
    const movieItems: Item[] = [
      { item_key: 'movie:w:1', title: '雨夜回声', score: 0.9, evidence: ['科幻'], minutes: 108 },
      { item_key: 'movie:w:2', title: '玻璃港口', score: 0.85, evidence: ['科幻'], minutes: 96 },
    ];
    let step = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-a1',
          filters: { domain: 'anime', themes: ['科幻'], max_episodes: 12 },
          items: animeItems,
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        step += 1;
        if (step === 1) {
          // Anime (<=12 eps, sci-fi) -> Movie (<=119 min, sci-fi)
          return jsonResponse({
            state_version: 2,
            snapshot_id: 'snap-m1',
            filters: { domain: 'movie', themes: ['科幻'], max_minutes: 119 },
            items: movieItems,
            reply: '已切换到电影频道，保留科幻，片长上限 119 分钟。',
            feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
          });
        }
        // Step 2: Clarification question ("如果收藏第二部会怎样？") — zero state/snapshot/filter/event change!
        return jsonResponse({
          state_version: 3,
          snapshot_id: 'snap-m1',
          filters: { domain: 'movie', themes: ['科幻'], max_minutes: 119 },
          items: movieItems,
          reply: '只是询问不会修改收藏；确认要收藏时请明确说明。',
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

    expect(await screen.findByTestId('ctx-pill-episodes')).toHaveTextContent('≤ 12 eps');

    // Switch Anime -> Movie via chat
    const input = screen.getByRole('textbox', { name: 'Message Prism Assistant' });
    await user.type(input, 'Same vibe, but make it a movie under two hours.');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    expect(await screen.findByRole('heading', { name: '雨夜回声' })).toBeInTheDocument();
    // Old anime episode unit dropped cleanly; movie + minute + count pills highlighted; unchanged #Sci-Fi NOT highlighted
    expect(screen.queryByTestId('ctx-pill-episodes')).not.toBeInTheDocument();
    expect(screen.getByTestId('ctx-pill-domain')).toHaveAttribute('data-changed', 'true');
    expect(screen.getByTestId('ctx-pill-minutes')).toHaveAttribute('data-changed', 'true');
    expect(screen.getByTestId('ctx-pill-minutes')).toHaveTextContent('≤ 119 min');
    expect(screen.getByTestId('ctx-pill-theme-科幻')).not.toHaveAttribute('data-changed');
    // Server reply preserved verbatim (not auto-translated in English UI)
    expect(screen.getByText('已切换到电影频道，保留科幻，片长上限 119 分钟。')).toBeInTheDocument();
    expect(screen.getAllByTestId('assistant-sync-cue')).toHaveLength(1);

    // Step 2: Clarification — original list stays unchanged, NO sync cue added, NO toast
    await user.type(input, '如果收藏第二部会怎样？');
    await user.click(screen.getByRole('button', { name: 'Send message' }));
    expect(await screen.findByText('只是询问不会修改收藏；确认要收藏时请明确说明。')).toBeInTheDocument();
    expect(screen.getAllByTestId('assistant-sync-cue')).toHaveLength(1);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '雨夜回声' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '玻璃港口' })).toBeInTheDocument();
  });

  it('recovers cleanly from 503 retry (restoring draft & keeping request_id) and 409 STALE_STATE (no auto-replay)', async () => {
    const user = userEvent.setup();
    const sentRequests: Array<{ request_id: string; state_version: number }> = [];
    let attempt = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: attempt >= 2 ? 5 : 1,
          snapshot_id: 'snap-s1',
          filters: { domain: 'anime', themes: ['科幻'] },
          items: [{ item_key: 'anime:demo:1', title: '星轨迷局', score: 0.9, evidence: ['科幻'], episodes: 12 }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        attempt += 1;
        const body = JSON.parse(String(init?.body)) as { request_id: string; state_version: number };
        sentRequests.push(body);
        if (attempt === 1) {
          return jsonResponse(
            { error: { code: 'SERVICE_UNAVAILABLE', message: '服务暂不可用' } },
            503,
          );
        }
        if (attempt === 2) {
          return jsonResponse({
            state_version: 2,
            snapshot_id: 'snap-s2',
            filters: { domain: 'anime', themes: ['悬疑'] },
            items: [{ item_key: 'anime:demo:2', title: '暗室推理', score: 0.88, evidence: ['悬疑'], episodes: 10 }],
            reply: '已更新为悬疑动漫。',
            feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
          });
        }
        return jsonResponse(
          { error: { code: 'STALE_STATE', message: '状态过期' } },
          409,
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    expect(await screen.findByRole('heading', { name: '星轨迷局' })).toBeInTheDocument();

    // 503 failure restores draft and offers inline retry with exact original request_id
    const input = screen.getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    await user.type(input, '想看悬疑动漫');
    await user.click(screen.getByRole('button', { name: '发送消息' }));

    const retryBtn = await screen.findByRole('button', { name: '重试' });
    expect(screen.queryByTestId('assistant-progress')).not.toBeInTheDocument();
    expect(input).toHaveValue('想看悬疑动漫');

    await user.click(retryBtn);
    expect(await screen.findByRole('heading', { name: '暗室推理' })).toBeInTheDocument();
    expect(sentRequests[1].request_id).toBe(sentRequests[0].request_id);

    // 409 STALE_STATE shows refresh option, NEVER auto-replays
    await user.clear(input);
    await user.type(input, '换成电影');
    await user.click(screen.getByRole('button', { name: '发送消息' }));

    const alert = await screen.findByTestId('error-banner');
    expect(alert).toHaveAttribute('data-error-code', 'STALE_STATE');
    expect(screen.queryByRole('button', { name: '重试' })).not.toBeInTheDocument();
    expect(sentRequests).toHaveLength(3);

    await user.click(within(alert).getByRole('button', { name: '刷新当前列表' }));
    await waitFor(() => expect(screen.queryByTestId('error-banner')).not.toBeInTheDocument());
    expect(sentRequests).toHaveLength(3);
  });

  it('ignores stale late chat response without overwriting newer state', async () => {
    const user = userEvent.setup();
    let resolveSlow!: (res: Response) => void;
    const slowGate = new Promise<Response>((resolve) => {
      resolveSlow = resolve;
    });
    let call = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-1',
          filters: { domain: 'anime', themes: [] },
          items: [{ item_key: 'anime:demo:1', title: '初始作品', score: 0.9, evidence: [] }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        call += 1;
        if (call === 1) return slowGate;
        return jsonResponse({
          state_version: 5,
          snapshot_id: 'snap-5',
          filters: { domain: 'movie', themes: ['犯罪'] },
          items: [{ item_key: 'movie:w:5', title: '最新影片', score: 0.9, evidence: ['犯罪'] }],
          reply: '已更新到最新版本。',
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        return jsonResponse({
          state_version: 4,
          snapshot_id: 'snap-4',
          filters: { domain: 'movie', themes: ['犯罪'] },
          items: [{ item_key: 'movie:w:4', title: '较新影片', score: 0.9, evidence: ['犯罪'] }],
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

    expect(await screen.findByRole('heading', { name: '初始作品' })).toBeInTheDocument();
    const input = screen.getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    await user.type(input, '旧请求');
    await user.click(screen.getByRole('button', { name: '发送消息' }));

    // Resolve with an older state_version (0) relative to current (1)
    await act(async () => {
      resolveSlow(
        jsonResponse({
          state_version: 0,
          snapshot_id: 'snap-0',
          filters: { domain: 'movie', themes: ['恐怖'] },
          items: [{ item_key: 'movie:w:0', title: '过期影片', score: 0.5, evidence: ['恐怖'] }],
          reply: '这是过期回复',
        }),
      );
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(await screen.findByText('已忽略较旧的响应，保留当前最新列表')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '初始作品' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: '过期影片' })).not.toBeInTheDocument();
  });
});
