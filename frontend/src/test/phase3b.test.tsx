import { act, render, screen, waitFor, within } from '@testing-library/react';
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

describe('Phase 3B — First-Visit Movie Flow, Honest Feedback Labels & Mock AI Preview', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('prioritizes Movies on a brand-new HTTP session, lands on Movies when skipped (zero /chat), and honors manual Anime choice', async () => {
    const user = userEvent.setup();
    const recommendBodies: Array<{ filters: { domain: string; themes: string[] } }> = [];
    let chatCalls = 0;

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
        recommendBodies.push(body);
        return jsonResponse({
          state_version: recommendBodies.length,
          snapshot_id: `snap-${recommendBodies.length}`,
          filters: body.filters,
          items:
            body.filters.domain === 'movie'
              ? [{ item_key: 'movie:w:1', title: '海边放映厅', score: 0.9, evidence: ['剧情'], minutes: 98 }]
              : [{ item_key: 'anime:s:1', title: '折纸剧场', score: 0.88, evidence: ['奇幻'], episodes: 12 }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        chatCalls += 1;
        return jsonResponse({});
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const { unmount } = render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    const flow = await screen.findByTestId('onboarding-flow');
    expect(flow).toHaveAttribute('data-step', 'domain');
    expect(within(flow).getByTestId('onboarding-http-movie-hint')).toBeInTheDocument();
    // Movie card renders FIRST in HTTP mode, Anime and Skip remain clearly visible
    const domainButtons = within(flow).getAllByRole('button').filter((el) =>
      ['onboarding-choose-movie', 'onboarding-choose-anime'].includes(el.getAttribute('data-testid') ?? ''),
    );
    expect(domainButtons[0]).toHaveAttribute('data-testid', 'onboarding-choose-movie');
    expect(domainButtons[1]).toHaveAttribute('data-testid', 'onboarding-choose-anime');

    // No AI settings menu, key input, TV/Game, or voice button on production HTTP UI
    expect(screen.queryByTestId('dev-tools-toggle')).not.toBeInTheDocument();
    expect(screen.queryByTestId('ai-settings-preview')).not.toBeInTheDocument();
    expect(screen.queryByTestId('voice-input-control')).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /TV|Game|游戏|电视剧/i })).not.toBeInTheDocument();

    // Skipping directly from step 1 loads Movies via /recommend (zero /chat)
    await user.click(within(flow).getByTestId('onboarding-skip-btn'));
    expect(await screen.findByRole('heading', { name: '海边放映厅' })).toBeInTheDocument();
    expect(recommendBodies).toHaveLength(1);
    expect(recommendBodies[0].filters).toEqual({ domain: 'movie', themes: [] });
    expect(chatCalls).toBe(0);
    unmount();

    // Fresh visitor manually choosing Anime lands cleanly on Anime (NOT pulled back to Movie)
    window.localStorage.clear();
    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );
    await user.click(await screen.findByTestId('onboarding-choose-anime'));
    expect(await screen.findByTestId('onboarding-item-anime:s:1')).toBeInTheDocument();
    expect(recommendBodies[recommendBodies.length - 1].filters.domain).toBe('anime');
  });

  it('keeps an existing non-empty Anime session untouched on reload and shows honest tag labels with independent Like/Save/Undo', async () => {
    const user = userEvent.setup();
    const animeItems: Item[] = [
      { item_key: 'anime:s:10', title: '风筝与印章', score: 0.91, evidence: ['奇幻'], episodes: 12 },
    ];
    let version = 3;
    let likedKeys: string[] = [];
    let savedKeys: string[] = [];
    let activeEvents: Array<{ event_id: string; action: 'like' | 'save'; item_key: string; title: string; state_version: number }> = [];
    let feedbackFailOnce = true;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: version,
          snapshot_id: 'snap-anime-keep',
          filters: { domain: 'anime', themes: ['奇幻'], max_episodes: 12 },
          items: animeItems,
          feedback: {
            saved_item_keys: [...savedKeys],
            liked_item_keys: [...likedKeys],
            active_events: [...activeEvents],
          },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const body = JSON.parse(String(init?.body)) as {
          event_id: string;
          action: 'like' | 'save' | 'undo';
          item_key?: string;
          target_event_id?: string;
        };
        if (body.action === 'like' && feedbackFailOnce) {
          feedbackFailOnce = false;
          return jsonResponse({ error: { code: 'SERVICE_UNAVAILABLE', message: '暂不可用' } }, 503);
        }
        version += 1;
        if (body.action === 'like' && body.item_key) {
          likedKeys = [body.item_key];
          activeEvents = [
            ...activeEvents,
            { event_id: body.event_id, action: 'like', item_key: body.item_key, title: '风筝与印章', state_version: version },
          ];
        } else if (body.action === 'save' && body.item_key) {
          savedKeys = [body.item_key];
          activeEvents = [
            ...activeEvents,
            { event_id: body.event_id, action: 'save', item_key: body.item_key, title: '风筝与印章', state_version: version },
          ];
        } else if (body.action === 'undo' && body.target_event_id) {
          likedKeys = [];
          activeEvents = activeEvents.filter((ev) => ev.event_id !== body.target_event_id);
        }
        return jsonResponse({
          event_id: body.event_id,
          state_version: version,
          snapshot_id: 'snap-anime-keep',
          filters: { domain: 'anime', themes: ['奇幻'], max_episodes: 12 },
          items: animeItems,
          feedback: {
            saved_item_keys: [...savedKeys],
            liked_item_keys: [...likedKeys],
            active_events: [...activeEvents],
          },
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

    // Reload keeps Anime session intact (never pulled to Movie, no onboarding)
    expect(await screen.findByRole('heading', { name: '风筝与印章' })).toBeInTheDocument();
    expect(screen.queryByTestId('onboarding-flow')).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: '动漫' })).toHaveAttribute('aria-selected', 'true');

    // Card shows honest "相关标签" (never fake percentage or rating)
    const card = screen.getByTestId('rec-card-anime:s:10');
    expect(card).toHaveTextContent('相关标签');
    expect(card).not.toHaveTextContent(/%|匹配度|评分/);

    // Failed Like (503) must NOT fake liked state
    await user.click(within(card).getByRole('button', { name: '喜欢' }));
    const banner = await screen.findByTestId('error-banner');
    expect(screen.getByTestId('liked-count')).toHaveTextContent('0');

    // Retry succeeds -> likedCount=1, savedCount stays 0 (independent!)
    await user.click(within(banner).getByRole('button', { name: '重试原请求' }));
    await waitFor(() => expect(screen.getByTestId('liked-count')).toHaveTextContent('1'));
    expect(screen.getByTestId('saved-count')).toHaveTextContent('0');

    // Undo via Library restores likedCount=0 cleanly, then close drawer via Escape
    await user.click(screen.getByTestId('personalization-note'));
    const drawer = await screen.findByTestId('library-drawer');
    await user.click(within(drawer).getByRole('button', { name: '撤销' }));
    await waitFor(() => expect(screen.getByTestId('liked-count')).toHaveTextContent('0'));
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('library-drawer')).not.toBeInTheDocument());

    // Switching language to English updates labels cleanly without losing session or assistant
    await user.click(screen.getByTestId('locale-toggle-btn'));
    const cardEn = screen.getByTestId('rec-card-anime:s:10');
    expect(within(cardEn).getByText('Related tags')).toBeInTheDocument();
    expect(screen.getByTestId('assistant-panel')).toBeInTheDocument();
  });

  it('keeps AI settings preview strictly mock-only, secret-free, zero-network, and keyboard-accessible', async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, 'fetch');
    const storageBefore = JSON.stringify(window.localStorage);

    const client = new PrismApiClient({ mode: 'mock' });
    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} showDevTools />
      </I18nProvider>,
    );

    const devToggle = await screen.findByTestId('dev-tools-toggle');
    await user.click(devToggle);
    await user.click(await screen.findByTestId('open-ai-preview-btn'));

    const dialog = await screen.findByTestId('ai-settings-preview');
    expect(dialog).toHaveAttribute('data-preview-state', 'basic');
    expect(dialog).toHaveTextContent('模拟预览');
    // Zero editable password / secret key inputs anywhere inside dialog
    expect(dialog.querySelector('input[type="password"]')).toBeNull();
    expect(dialog.querySelector('input')).toBeNull();

    await user.click(within(dialog).getByTestId('ai-preview-open-providers'));
    expect(dialog).toHaveAttribute('data-preview-state', 'providers');

    vi.useFakeTimers();
    await act(async () => {
      within(dialog).getByTestId('ai-preview-simulate-connect').click();
    });
    expect(dialog).toHaveAttribute('data-preview-state', 'connecting');

    act(() => {
      vi.advanceTimersByTime(400);
    });
    expect(dialog).toHaveAttribute('data-preview-state', 'error');

    vi.useRealTimers();
    await user.click(within(dialog).getByTestId('ai-preview-recover-basic'));
    expect(dialog).toHaveAttribute('data-preview-state', 'basic');

    // Escape closes dialog and restores focus to opener
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('ai-settings-preview')).not.toBeInTheDocument());
    expect(devToggle).toHaveFocus();

    // Zero network calls and zero localStorage mutations from preview
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(JSON.stringify(window.localStorage)).toBe(storageBefore);
  });
});
