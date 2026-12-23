import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { AssistantPanel } from '../components/AssistantPanel';
import { VoiceInputControl, type VoiceInteractionState } from '../components/VoiceInputControl';
import type { Item, SessionState } from '../types/contract';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 2.5B — Skip Cleanup, Agent UI, Voice Scaffold & HTTP UX', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('clears temporary Movie seed filters when skipping onboarding after fetching candidates, while preserving submitted Likes', async () => {
    const user = userEvent.setup();
    const movies: Item[] = [
      { item_key: 'movie:w:101', title: '深空回响', score: 0.91, evidence: ['科幻'], minutes: 118 },
      { item_key: 'movie:w:102', title: '夜行证人', score: 0.87, evidence: ['犯罪'], minutes: 102 },
      { item_key: 'movie:w:103', title: '无声港湾', score: 0.83, evidence: ['剧情'], minutes: 95 },
    ];
    const recommendCalls: Array<{ state_version: number; filters: { domain: string; themes: string[] } }> = [];
    const feedbackCalls: Array<Record<string, unknown>> = [];
    let version = 0;
    let likedKeys: string[] = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: version,
          snapshot_id: null,
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as {
          state_version: number;
          filters: { domain: string; themes: string[] };
        };
        recommendCalls.push(body);
        version += 1;
        const pool =
          body.filters.themes.length > 0
            ? movies.filter((m) => m.evidence.some((e) => body.filters.themes.includes(e)))
            : movies;
        return jsonResponse({
          state_version: version,
          snapshot_id: `snap-r-${version}`,
          filters: body.filters,
          items: pool.filter((m) => !likedKeys.includes(m.item_key)),
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [...likedKeys],
            active_events: likedKeys.map((k, idx) => ({
              event_id: `ev-like-${idx + 1}`,
              action: 'like',
              item_key: k,
              title: movies.find((m) => m.item_key === k)?.title ?? k,
              state_version: 2 + idx,
            })),
          },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        feedbackCalls.push(body);
        version += 1;
        likedKeys = [...likedKeys, String(body.item_key)];
        return jsonResponse({
          event_id: body.event_id,
          state_version: version,
          snapshot_id: `snap-f-${version}`,
          filters: { domain: 'movie', themes: ['科幻', '犯罪'] },
          items: movies
            .filter((m) => ['科幻', '犯罪'].some((t) => m.evidence.includes(t)))
            .filter((m) => !likedKeys.includes(m.item_key)),
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [...likedKeys],
            active_events: likedKeys.map((k, idx) => ({
              event_id: `ev-like-${idx + 1}`,
              action: 'like',
              item_key: k,
              title: movies.find((m) => m.item_key === k)?.title ?? k,
              state_version: 2 + idx,
            })),
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // Choose Movie -> select temporary genres -> fetch seed movies
    await user.click(await screen.findByTestId('onboarding-choose-movie'));
    await user.click(await screen.findByTestId('onboarding-genre-科幻'));
    await user.click(screen.getByTestId('onboarding-genre-犯罪'));
    await user.click(screen.getByTestId('onboarding-fetch-movies-btn'));
    expect(await screen.findByTestId('onboarding-item-movie:w:101')).toBeInTheDocument();

    // Like one movie during onboarding
    await user.click(screen.getByTestId('onboarding-like-movie:w:101'));
    await waitFor(() => expect(feedbackCalls).toHaveLength(1));
    await waitFor(() => {
      expect(screen.getByTestId('onboarding-liked-summary')).toHaveTextContent('已记录 1 项明确喜欢');
    });

    // Skip onboarding -> MUST clear temp genres using latest state_version AND keep the Like
    await user.click(screen.getByTestId('onboarding-skip-btn'));
    await waitFor(() => {
      expect(recommendCalls).toHaveLength(2);
    });
    expect(recommendCalls[1]).toMatchObject({
      state_version: 2,
      filters: { domain: 'movie', themes: [] },
    });
    expect(await screen.findByTestId('personalization-note')).toHaveTextContent('已记录 1 项明确喜欢');
    // Liked item is excluded from active recommendation cards, while remaining preserved in recent activity history.
    expect(screen.queryByRole('heading', { name: '深空回响' })).not.toBeInTheDocument();
    expect(screen.getByText('无声港湾')).toBeInTheDocument();
    expect(screen.getByText('已喜欢《深空回响》')).toBeInTheDocument();
  });

  it('clears server-side temp Movie filters when user backs out to domain step and skips', async () => {
    const user = userEvent.setup();
    const recommendCalls: Array<{ filters: { domain: string; themes: string[] } }> = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 0,
          snapshot_id: null,
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: { domain: string; themes: string[] } };
        recommendCalls.push(body);
        return jsonResponse({
          state_version: recommendCalls.length,
          snapshot_id: `snap-b-${recommendCalls.length}`,
          filters: body.filters,
          items: [{ item_key: 'movie:w:201', title: '灰影边界', score: 0.85, evidence: ['悬疑'] }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    await user.click(await screen.findByTestId('onboarding-choose-movie'));
    await user.click(await screen.findByTestId('onboarding-genre-科幻'));
    await user.click(screen.getByTestId('onboarding-fetch-movies-btn'));
    expect(await screen.findByTestId('onboarding-item-movie:w:201')).toBeInTheDocument();

    // Back -> genres -> domain -> skip
    await user.click(screen.getByTestId('onboarding-back-genres-btn'));
    await user.click(screen.getByRole('button', { name: '重选频道' }));
    await user.click(screen.getByTestId('onboarding-skip-btn'));

    await waitFor(() => expect(recommendCalls).toHaveLength(2));
    expect(recommendCalls[1].filters).toEqual({ domain: 'movie', themes: [] });
  });

  it('sends zero redundant recommend requests when skipping after selecting UI-only genres or unsure mode', async () => {
    const user = userEvent.setup();
    const recommendCalls: Array<{ filters: { domain: string; themes: string[] } }> = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 0,
          snapshot_id: null,
          filters: { domain: 'anime', themes: [] },
          items: [],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: { domain: string; themes: string[] } };
        recommendCalls.push(body);
        return jsonResponse({
          state_version: recommendCalls.length,
          snapshot_id: `snap-u-${recommendCalls.length}`,
          filters: body.filters,
          items: [{ item_key: 'movie:w:301', title: '海岸微光', score: 0.8, evidence: ['剧情'] }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const { unmount } = render(<App client={client} />);

    // Case A: select genres on UI without clicking fetch -> skip
    await user.click(await screen.findByTestId('onboarding-choose-movie'));
    await user.click(await screen.findByTestId('onboarding-genre-科幻'));
    await user.click(screen.getByTestId('onboarding-genre-犯罪'));
    await user.click(screen.getByTestId('onboarding-skip-btn'));
    expect(recommendCalls).toHaveLength(0);
    unmount();

    // Case B: unsure mode (themes: []) -> skip
    window.localStorage.clear();
    render(<App client={client} />);
    await user.click(await screen.findByTestId('onboarding-choose-movie'));
    await user.click(await screen.findByTestId('onboarding-unsure-genres-btn'));
    expect(await screen.findByTestId('onboarding-item-movie:w:301')).toBeInTheDocument();
    await user.click(screen.getByTestId('onboarding-skip-btn'));
    expect(recommendCalls).toHaveLength(1);
    expect(recommendCalls[0].filters).toEqual({ domain: 'movie', themes: [] });
  });

  it('supports AssistantPanel result cue, sync cue, Escape-to-close on mobile, and never exposes voice controls by default', async () => {
    const user = userEvent.setup();
    const onSendMessage = vi.fn();
    const onCloseMobile = vi.fn();
    const session: SessionState = {
      state_version: 2,
      snapshot_id: 'snap-a-2',
      filters: { domain: 'movie', themes: ['科幻'] },
      items: [
        { item_key: 'movie:w:1', title: '测试电影一', score: 0.9, evidence: ['科幻'] },
        { item_key: 'movie:w:2', title: '测试电影二', score: 0.8, evidence: ['科幻'] },
      ],
    };

    render(
      <AssistantPanel
        session={session}
        messages={[
          { id: 'm1', role: 'user', text: '推荐科幻电影', timestamp: '10:00', domain: 'movie' },
          {
            id: 'm2',
            role: 'assistant',
            text: '已为你更新 2 部科幻电影。',
            timestamp: '10:01',
            domain: 'movie',
            snapshot_id: 'snap-a-2',
            state_version: 2,
          },
        ]}
        busy={false}
        activeEventIds={[]}
        mobileOpen
        onSendMessage={onSendMessage}
        onRetryChat={vi.fn()}
        onUndoEvent={vi.fn()}
        onCloseMobile={onCloseMobile}
      />,
    );

    const panel = screen.getByTestId('assistant-panel');
    expect(within(panel).getByTestId('assistant-result-count')).toHaveTextContent('当前推荐 2 部');
    expect(within(panel).getByTestId('assistant-sync-cue')).toHaveTextContent('已同步列表');
    expect(panel).not.toHaveTextContent(/Gemini/i);
    expect(within(panel).queryByTestId('voice-input-control')).not.toBeInTheDocument();

    // Quick follow-up chip sends concise preference message
    await user.click(within(panel).getByRole('button', { name: '放宽片长限制' }));
    expect(onSendMessage).toHaveBeenCalledWith('放宽片长限制');

    // Escape closes mobile drawer cleanly
    const input = within(panel).getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    input.focus();
    await user.keyboard('{Escape}');
    expect(onCloseMobile).toHaveBeenCalledTimes(1);
  });

  it('keeps VoiceInputControl hidden by default and verifies all 5 mock states when explicitly enabled', async () => {
    const user = userEvent.setup();
    const handlers = {
      onStart: vi.fn(),
      onStop: vi.fn(),
      onCancel: vi.fn(),
      onRetry: vi.fn(),
    };

    const { rerender } = render(<VoiceInputControl state="idle" {...handlers} />);
    expect(screen.queryByTestId('voice-input-control')).not.toBeInTheDocument();

    const cases: Array<{
      state: VoiceInteractionState;
      expectedText?: string;
      buttonLabel: string;
      expectedHandler: keyof typeof handlers;
    }> = [
      { state: 'idle', buttonLabel: '开始语音输入', expectedHandler: 'onStart' },
      { state: 'listening', expectedText: '正在聆听…', buttonLabel: '停止语音输入', expectedHandler: 'onStop' },
      { state: 'speaking', expectedText: '正在播报回复…', buttonLabel: '停止语音播报', expectedHandler: 'onStop' },
      { state: 'error', expectedText: '麦克风权限被拒绝', buttonLabel: '重试语音输入', expectedHandler: 'onRetry' },
    ];

    for (const c of cases) {
      rerender(
        <VoiceInputControl
          enabled
          state={c.state}
          errorMessage={c.state === 'error' ? '麦克风权限被拒绝' : null}
          transcriptPreview={c.state === 'listening' ? '想看科幻片' : null}
          {...handlers}
        />,
      );
      const root = screen.getByTestId('voice-input-control');
      expect(root).toHaveAttribute('data-state', c.state);
      if (c.expectedText) {
        expect(root).toHaveTextContent(c.expectedText);
      }
      if (c.state === 'listening') {
        expect(root).toHaveTextContent('想看科幻片');
      }
      if (c.state === 'error') {
        expect(within(root).getByRole('alert')).toBeInTheDocument();
      }
      await user.click(within(root).getByRole('button', { name: c.buttonLabel }));
      expect(handlers[c.expectedHandler]).toHaveBeenCalled();
    }

    // processing state disables trigger and announces status
    rerender(<VoiceInputControl enabled state="processing" {...handlers} />);
    expect(screen.getByTestId('voice-input-control')).toHaveAttribute('data-state', 'processing');
    expect(screen.getByRole('button', { name: '正在识别语音' })).toBeDisabled();
    expect(screen.getByRole('status')).toHaveTextContent('正在处理语音…');
  });

  it('handles real HTTP-mode UX: empty homepage, poster-free long movie title, like removal, undo, domain switch, and refresh recovery', async () => {
    const user = userEvent.setup();
    const longTitle =
      'The Extremely Long Uncut Director Edition of the Quiet Harbor Documentary Across Four Seasons (1998)';
    let version = 1;
    let likedKeys: string[] = [];

    const movieItems: Item[] = [
      { item_key: 'movie:w:long-1', title: longTitle, score: 0.92, evidence: ['纪录', '历史'] },
      { item_key: 'movie:w:2', title: '无海报短片', score: 0.8, evidence: ['剧情'] },
    ];
    const animeItems: Item[] = [
      { item_key: 'anime:s:1', title: '心理迷局', score: 0.88, evidence: ['心理博弈'], episodes: 12 },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: version,
          snapshot_id: version === 1 ? null : `snap-sess-${version}`,
          filters: { domain: 'movie', themes: [] },
          items: version === 1 ? [] : movieItems.filter((m) => !likedKeys.includes(m.item_key)),
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [...likedKeys],
            active_events: likedKeys.map((k, idx) => ({
              event_id: `ev-m-${idx + 1}`,
              action: 'like',
              item_key: k,
              title: movieItems.find((m) => m.item_key === k)?.title ?? k,
              state_version: 2 + idx,
            })),
          },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: { domain: string; themes: string[] } };
        version += 1;
        return jsonResponse({
          state_version: version,
          snapshot_id: `snap-rec-${version}`,
          filters: body.filters,
          items:
            body.filters.domain === 'movie'
              ? movieItems.filter((m) => !likedKeys.includes(m.item_key))
              : animeItems,
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [...likedKeys],
            active_events: likedKeys.map((k, idx) => ({
              event_id: `ev-m-${idx + 1}`,
              action: 'like',
              item_key: k,
              title: movieItems.find((m) => m.item_key === k)?.title ?? k,
              state_version: 2 + idx,
            })),
          },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as {
          event_id: string;
          action: string;
          item_key?: string;
          target_event_id?: string;
        };
        version += 1;
        if (body.action === 'like' && body.item_key) {
          likedKeys = [...likedKeys, body.item_key];
        } else if (body.action === 'undo' && body.target_event_id) {
          likedKeys = [];
        }
        return jsonResponse({
          event_id: body.event_id,
          state_version: version,
          snapshot_id: `snap-fb-${version}`,
          filters: { domain: 'movie', themes: [] },
          items: movieItems.filter((m) => !likedKeys.includes(m.item_key)),
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [...likedKeys],
            active_events: likedKeys.map((k, idx) => ({
              event_id: `ev-m-${idx + 1}`,
              action: 'like',
              item_key: k,
              title: movieItems.find((m) => m.item_key === k)?.title ?? k,
              state_version: 2 + idx,
            })),
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    // Existing returning user (onboarding completed) with empty homepage
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const { unmount } = render(<App client={client} />);

    // Empty homepage renders cleanly with empty state & assistant cue
    expect(await screen.findByTestId('assistant-result-count')).toHaveTextContent('当前无结果');

    // Trigger recommendation load from empty homepage via Anime -> Movie domain switch
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    expect(await screen.findByText('心理迷局')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: '电影' }));
    expect(await screen.findByText(longTitle)).toBeInTheDocument();
    expect(screen.getByTestId('assistant-result-count')).toHaveTextContent('当前推荐 2 部');

    // Poster-free Movie card uses intentional editorial plate with no fabricated <img> poster
    const longCard = screen.getByText(longTitle).closest('article');
    expect(longCard).not.toBeNull();
    expect(longCard?.querySelector('img')).toBeNull();
    expect(within(longCard as HTMLElement).getByTestId('poster-placeholder')).toHaveAttribute(
      'data-variant',
      'editorial-movie',
    );

    // Like removes item from list and updates personalization note
    await user.click(within(longCard as HTMLElement).getByRole('button', { name: '喜欢' }));
    await waitFor(() => {
      expect(screen.queryByText(longTitle)).not.toBeInTheDocument();
    });
    expect(await screen.findByTestId('personalization-note')).toHaveTextContent('已记录 1 项明确喜欢');

    // Domain switch preserves feedback state & updates assistant cue
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    expect(await screen.findByText('心理迷局')).toBeInTheDocument();
    expect(screen.getByTestId('personalization-note')).toHaveTextContent('已记录 1 项明确喜欢');

    // Refresh recovery: remount restores liked state from server session
    unmount();
    render(<App client={client} />);
    expect(await screen.findByTestId('personalization-note')).toHaveTextContent('已记录 1 项明确喜欢');

    // Open Library -> undo the like -> verify item returns when refreshed
    await user.click(screen.getByTestId('personalization-note'));
    const drawer = await screen.findByTestId('library-drawer');
    await user.click(within(drawer).getByRole('button', { name: /撤销/ }));
    await waitFor(() => {
      expect(screen.getByText(longTitle)).toBeInTheDocument();
    });
  });
});
