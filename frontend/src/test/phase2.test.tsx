import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';
import { buildGroundedExplanations } from '../presentation/mediaMetadata';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 2.1 Media Dashboard, Detail Drawer, Library & A11y', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('never displays ranking score as predicted rating or match percentage', async () => {
    const user = userEvent.setup();
    const mock = new PrismMockServer({ persist: false, delayMs: 0 });
    const client = new PrismApiClient({ mode: 'mock', mockServer: mock });
    render(<App client={client} />);

    await screen.findByTestId('empty-state');
    const assistant = screen.getByTestId('assistant-panel');
    await user.type(
      within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }),
      '想看心理博弈类动漫，最多12集',
    );
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));

    const card = await screen.findByTestId('rec-card-anime:demo:2');
    expect(card).toHaveTextContent('纸上迷宫');
    expect(card).toHaveTextContent('Paper Labyrinth');
    expect(card).toHaveTextContent('原创季番 · 已完结');
    expect(card).not.toHaveTextContent('80%');
    expect(card).not.toHaveTextContent('0.80');
    expect(card).not.toHaveTextContent('匹配度');
    expect(card).not.toHaveTextContent('评分');
  });

  it('opens accessible ItemDetailDrawer with grounded explanations, Escape close, and focus restoration', async () => {
    const user = userEvent.setup();
    const mock = new PrismMockServer({ persist: false, delayMs: 0 });
    const client = new PrismApiClient({ mode: 'mock', mockServer: mock });
    render(<App client={client} />);

    await screen.findByTestId('empty-state');
    const assistant = screen.getByTestId('assistant-panel');
    await user.type(
      within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }),
      '想看心理博弈类动漫，最多12集',
    );
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));

    const openBtn = await screen.findByRole('button', { name: '查看《纸上迷宫》详情' });
    openBtn.focus();
    await user.click(openBtn);

    const drawer = await screen.findByTestId('item-detail-drawer');
    expect(drawer).toHaveAttribute('role', 'dialog');
    expect(drawer).toHaveAttribute('aria-modal', 'true');
    // Phase 4: localized explanation heading replaces legacy English string.
    expect(drawer).toHaveTextContent('为什么推荐');
    expect(drawer).toHaveTextContent('心理博弈');
    expect(drawer).toHaveTextContent('全 12 集，位于当前集数上限');
    expect(drawer).toHaveTextContent('原创季番 · 已完结');
    // Close button receives initial focus
    const closeBtn = within(drawer).getByRole('button', { name: '关闭详情' });
    expect(closeBtn).toHaveFocus();

    // Save inside detail drawer updates status & shows undo
    await user.click(within(drawer).getByRole('button', { name: '收藏' }));
    expect(await within(drawer).findByRole('button', { name: '已收藏' })).toBeInTheDocument();
    expect(within(drawer).getByRole('button', { name: '撤销收藏' })).toBeInTheDocument();

    // Escape closes drawer and restores focus to the card artwork trigger
    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByTestId('item-detail-drawer')).not.toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: '查看《纸上迷宫》详情' })).toHaveFocus();
  });

  it('shows graceful placeholders and unavailable state for missing metadata and posters in HTTP mode', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 1,
        snapshot_id: 's-missing',
        filters: { domain: 'movie', themes: [] },
        items: [
          {
            item_key: 'movie:ext:unknown-9',
            title: 'A Very Long Multilingual Title / とても長いタイトルの映画作品测试长标题展示',
            score: 0.77,
            evidence: [],
            minutes: null,
          },
        ],
        feedback: {
          saved_item_keys: [],
          liked_item_keys: [],
          active_events: [],
        },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    const card = await screen.findByTestId('rec-card-movie:ext:unknown-9');
    expect(within(card).getByTestId('poster-placeholder')).toBeInTheDocument();
    expect(card).not.toHaveTextContent('0.77');
    expect(card).not.toHaveTextContent('77%');

    await user.click(within(card).getByRole('button', { name: /查看《.*》详情/ }));
    const drawer = await screen.findByTestId('item-detail-drawer');
    expect(within(drawer).getByTestId('poster-placeholder')).toBeInTheDocument();
    expect(within(drawer).getByTestId('detail-metadata-unavailable')).toBeInTheDocument();
    // Phase 4: honest wording avoids implying causal recommendation evidence.
    expect(drawer).toHaveTextContent('当前响应未包含额外的证据字段');
  });

  it('shows metadata loading skeleton inside detail drawer when metadataLoading is true', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 1,
        snapshot_id: 's-load',
        filters: { domain: 'anime', themes: ['心理博弈'] },
        items: [
          {
            item_key: 'anime:ext:12',
            title: '镜面阶梯',
            score: 0.85,
            evidence: ['心理博弈'],
            episodes: 10,
          },
        ],
        feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} metadataLoading />);

    await user.click(await screen.findByRole('button', { name: '查看《镜面阶梯》详情' }));
    expect(await screen.findByTestId('detail-metadata-loading')).toBeInTheDocument();
  });

  it('renders Personal Library strictly from server feedback without fabricating unavailable titles', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 3,
          snapshot_id: 's-lib',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          items: [],
          feedback: {
            // One item has a server title via active_events; one item only has item_key
            saved_item_keys: ['anime:ext:42', 'movie:ext:88'],
            liked_item_keys: ['anime:ext:42'],
            active_events: [
              {
                event_id: 'ev-save-a',
                action: 'save',
                item_key: 'anime:ext:42',
                title: '星海折纸',
                state_version: 1,
              },
              {
                event_id: 'ev-like-a',
                action: 'like',
                item_key: 'anime:ext:42',
                title: '星海折纸',
                state_version: 2,
              },
            ],
          },
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        return jsonResponse({
          state_version: 4,
          snapshot_id: 's-lib-4',
          filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
          items: [],
          event_id: 'ev-undo-save',
          feedback: {
            saved_item_keys: ['movie:ext:88'],
            liked_item_keys: ['anime:ext:42'],
            active_events: [
              {
                event_id: 'ev-like-a',
                action: 'like',
                item_key: 'anime:ext:42',
                title: '星海折纸',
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

    expect(await screen.findByTestId('library-count-pill')).toHaveTextContent('2');
    await user.click(screen.getByTestId('open-library-btn'));

    const library = await screen.findByTestId('library-drawer');
    expect(library).toHaveAttribute('role', 'dialog');
    expect(library).toHaveAttribute('aria-modal', 'true');

    // Server title shown for anime:ext:42; neutral placeholder shown for movie:ext:88 (no fabrication)
    const itemA = within(library).getByTestId('library-item-anime:ext:42');
    expect(itemA).toHaveTextContent('星海折纸');
    const itemB = within(library).getByTestId('library-item-movie:ext:88');
    expect(itemB).toHaveTextContent('作品详情暂未同步');
    expect(itemB).not.toHaveTextContent('movie:ext:88');
    expect(within(itemB).queryByRole('button', { name: '撤销' })).not.toBeInTheDocument();

    // Undo save on anime:ext:42 from inside library drawer
    await user.click(within(itemA).getByRole('button', { name: '撤销' }));
    await waitFor(() => {
      expect(within(library).queryByTestId('library-item-anime:ext:42')).not.toBeInTheDocument();
    });

    // Switch to Liked tab: anime:ext:42 is still liked
    await user.click(within(library).getByRole('tab', { name: /已喜欢/ }));
    expect(within(library).getByTestId('library-item-anime:ext:42')).toHaveTextContent('星海折纸');

    // Escape closes library drawer
    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByTestId('library-drawer')).not.toBeInTheDocument();
    });
  });

  it('builds grounded explanations strictly from evidence and active filters', () => {
    const lines = buildGroundedExplanations(
      {
        item_key: 'movie:demo:1',
        title: '倒数第七步',
        score: 0.9,
        evidence: ['心理博弈'],
        minutes: 100,
      },
      { domain: 'movie', themes: ['心理博弈'], max_minutes: 120 },
      null,
    );
    expect(lines.map((l) => l.id)).toEqual(['evidence-match', 'theme-filter', 'minute-limit']);
    expect(lines.some((l) => l.text.includes('90%') || l.text.includes('0.9'))).toBe(false);
  });

  it('renders large recommendation lists cleanly without errors', async () => {
    const manyItems = Array.from({ length: 24 }, (_, idx) => ({
      item_key: `anime:ext:${idx + 1}`,
      title: `作品样本 ${idx + 1}`,
      score: 0.5,
      evidence: ['心理博弈'],
      episodes: 12,
    }));

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 1,
        snapshot_id: 's-many',
        filters: { domain: 'anime', themes: ['心理博弈'], max_episodes: 12 },
        items: manyItems,
        feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    expect(await screen.findByText('作品样本 24')).toBeInTheDocument();
    expect(screen.getByTestId('candidate-count')).toHaveTextContent('24');
  });

  it('never writes sensitive application state to localStorage', async () => {
    const setItemSpy = vi.spyOn(Storage.prototype, 'setItem');
    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 0,
        snapshot_id: null,
        filters: { domain: 'anime', themes: [] },
        items: [],
      }),
    );

    render(<App client={client} />);
    await screen.findByTestId('empty-state');
    expect(setItemSpy).not.toHaveBeenCalled();
  });
});
