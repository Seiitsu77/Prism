import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';

function createTestClient(persist = false) {
  const mock = new PrismMockServer({ persist, delayMs: 0 });
  return new PrismApiClient({ mode: 'mock', mockServer: mock });
}

describe('Prism App UI integration (mock mode)', () => {
  it('completes cross-domain conversation, undo, and manual switch using UUID request/event IDs', async () => {
    const user = userEvent.setup();
    const client = createTestClient();
    const chatSpy = vi.spyOn(client, 'chat');
    const recommendSpy = vi.spyOn(client, 'recommend');
    const feedbackSpy = vi.spyOn(client, 'feedback');

    render(<App client={client} />);

    expect(await screen.findByTestId('empty-state')).toBeInTheDocument();
    expect(screen.getByTestId('candidate-count')).toHaveTextContent('0');
    expect(screen.getByTestId('episode-filter-label')).toBeInTheDocument();

    const assistant = screen.getByTestId('assistant-panel');
    const input = within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    const sendBtn = within(assistant).getByRole('button', { name: '发送消息' });

    // Step 1: anime search via composer
    await user.type(input, '想看心理博弈类动漫，最多12集');
    await user.click(sendBtn);
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    expect(screen.getByTestId('candidate-count')).toHaveTextContent('1');
    expect(
      within(assistant)
        .getAllByText((_, el) => el?.tagName === 'P' && el.textContent === '试试《纸上迷宫》。')
        .length,
    ).toBe(1);
    expect(within(assistant).getByRole('button', { name: '《纸上迷宫》' })).toBeInTheDocument();

    // Phase 5 policy: hide internal item_key from normal user UI (retain data attribute for DOM/testing).
    const animeCard = screen.getByTestId('rec-card-anime:demo:2');
    expect(animeCard).toHaveAttribute('data-item-key', 'anime:demo:2');
    expect(within(animeCard).queryByTestId('card-item-key')).not.toBeInTheDocument();
    expect(animeCard).not.toHaveTextContent('anime:demo:2');

    // Step 2: switch to movie via conversation
    await user.type(input, '换成电影，两小时以内');
    await user.click(sendBtn);
    expect(await screen.findByTestId('cards-grid-movie')).toBeInTheDocument();
    expect(screen.getByTestId('rec-card-movie:demo:1')).toBeInTheDocument();
    expect(screen.getByTestId('rec-card-movie:demo:2')).toBeInTheDocument();
    expect(screen.queryByTestId('episode-filter-label')).not.toBeInTheDocument();
    expect(screen.getByTestId('minute-filter-label')).toBeInTheDocument();
    // Persistent assistant preserves prior conversation
    expect(
      within(assistant).getAllByText(
        (_, el) => el?.tagName === 'P' && el.textContent === '试试《纸上迷宫》。',
      ).length,
    ).toBe(1);
    expect(within(assistant).getByText('找到两部电影。')).toBeInTheDocument();

    // Step 3: mark 2nd movie watched via conversation
    await user.type(input, '第二个看过了');
    await user.click(sendBtn);
    await waitFor(() => {
      expect(screen.queryByTestId('rec-card-movie:demo:2')).not.toBeInTheDocument();
    });
    expect(screen.getByTestId('rec-card-movie:demo:1')).toBeInTheDocument();

    // Step 4: undo via assistant inline button, then verify Undo button is removed
    await user.click(within(assistant).getByRole('button', { name: '撤销' }));
    expect(await screen.findByTestId('rec-card-movie:demo:2')).toBeInTheDocument();
    expect(within(assistant).queryByRole('button', { name: '撤销' })).not.toBeInTheDocument();
    expect(within(assistant).getByText('已撤销')).toBeInTheDocument();

    // Step 5: manual domain switch back to anime calls /recommend ONLY without hardcoded max_episodes
    const chatCountBeforeSwitch = chatSpy.mock.calls.length;
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    expect(await screen.findByTestId('cards-grid-anime')).toBeInTheDocument();
    expect(screen.getByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    expect(chatSpy.mock.calls.length).toBe(chatCountBeforeSwitch);
    expect(recommendSpy).toHaveBeenCalledTimes(1);

    const lastRecommendArg = recommendSpy.mock.calls[0][0];
    expect(lastRecommendArg.request_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i,
    );
    expect(lastRecommendArg.request_id).not.toBe('q4');
    expect(lastRecommendArg.filters).toEqual({
      domain: 'anime',
      themes: ['心理博弈'],
    });
    expect(lastRecommendArg.filters.max_episodes).toBeUndefined();

    // Verify all chat request IDs and undo event ID are unique UUIDs (never q1/q2/q3/e2)
    const chatIds = chatSpy.mock.calls.map((call) => call[0].request_id);
    expect(new Set(chatIds).size).toBe(chatIds.length);
    for (const id of chatIds) {
      expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i);
    }
    const undoId = feedbackSpy.mock.calls[0][0].event_id;
    expect(undoId).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i);
    expect(undoId).not.toBe('e2');
  });

  it('preserves independent scroll position when switching domains', async () => {
    const user = userEvent.setup();
    const client = createTestClient();
    render(<App client={client} />);

    const scroller = await screen.findByTestId('dashboard-scroll-container');
    await screen.findByTestId('empty-state');

    scroller.scrollTop = 240;
    fireEvent.scroll(scroller);

    await user.click(screen.getByRole('tab', { name: '电影' }));
    await waitFor(() => {
      expect(screen.getByTestId('minute-filter-label')).toBeInTheDocument();
    });
    expect(scroller.scrollTop).toBe(0);

    scroller.scrollTop = 110;
    fireEvent.scroll(scroller);

    await user.click(screen.getByRole('tab', { name: '动漫' }));
    await waitFor(() => {
      expect(screen.getByTestId('episode-filter-label')).toBeInTheDocument();
    });
    expect(scroller.scrollTop).toBe(240);
  });

  it('shows empty state with relax-constraint actions when no items match', async () => {
    const user = userEvent.setup();
    const client = createTestClient();
    render(<App client={client} />);

    await screen.findByTestId('empty-state');

    await user.click(screen.getByRole('tab', { name: '电影' }));
    await user.click(await screen.findByRole('button', { name: '≤ 90 分钟' }));

    const empty = await screen.findByTestId('empty-state');
    expect(empty).toHaveTextContent('当前条件下暂无匹配结果');

    await user.click(within(empty).getByRole('button', { name: '放宽片长限制' }));
    expect(await screen.findByTestId('rec-card-movie:demo:1')).toBeInTheDocument();
    expect(screen.getByTestId('rec-card-movie:demo:2')).toBeInTheDocument();
  });

  it('handles STALE_STATE refresh, IDEMPOTENCY_CONFLICT no-retry, and 503 idempotent retry', async () => {
    const user = userEvent.setup();
    const client = createTestClient();
    const chatSpy = vi.spyOn(client, 'chat');
    render(<App client={client} />);

    await screen.findByTestId('empty-state');
    const assistant = screen.getByTestId('assistant-panel');
    const input = within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    const sendBtn = within(assistant).getByRole('button', { name: '发送消息' });

    // 1. STALE_STATE 409 -> refresh shown, retry NOT shown
    client.setMockFault('stale_409');
    await user.type(input, '想看心理博弈类动漫，最多12集');
    await user.click(sendBtn);
    const staleBanner = await screen.findByTestId('error-banner');
    expect(staleBanner).toHaveAttribute('data-error-code', 'STALE_STATE');
    expect(within(staleBanner).getByRole('button', { name: '刷新当前列表' })).toBeInTheDocument();
    expect(within(staleBanner).queryByRole('button', { name: '重试原请求' })).not.toBeInTheDocument();

    await user.click(within(staleBanner).getByRole('button', { name: '刷新当前列表' }));
    await waitFor(() => {
      expect(screen.queryByTestId('error-banner')).not.toBeInTheDocument();
    });

    // 2. IDEMPOTENCY_CONFLICT 409 -> distinct message, NO retry button anywhere
    client.setMockFault('idempotency_conflict_409');
    await user.type(input, '想看心理博弈类动漫，最多12集');
    await user.click(sendBtn);
    const conflictBanner = await screen.findByTestId('error-banner');
    expect(conflictBanner).toHaveAttribute('data-error-code', 'IDEMPOTENCY_CONFLICT');
    expect(conflictBanner).toHaveTextContent('请求标识冲突');
    expect(within(conflictBanner).queryByRole('button', { name: '重试原请求' })).not.toBeInTheDocument();
    expect(within(assistant).queryByRole('button', { name: '重试' })).not.toBeInTheDocument();

    await user.click(within(conflictBanner).getByRole('button', { name: '刷新当前列表' }));
    await waitFor(() => {
      expect(screen.queryByTestId('error-banner')).not.toBeInTheDocument();
    });

    // 3. 503 SERVICE_UNAVAILABLE -> Retry reuses EXACT same UUID request_id
    client.setMockFault('unavailable_503');
    await user.type(input, '想看心理博弈类动漫，最多12集');
    await user.click(sendBtn);
    const errBanner = await screen.findByTestId('error-banner');
    expect(errBanner).toHaveAttribute('data-error-code', 'SERVICE_UNAVAILABLE');

    const failedRequestId = chatSpy.mock.calls[chatSpy.mock.calls.length - 1][0].request_id;
    await user.click(within(errBanner).getByRole('button', { name: '重试原请求' }));
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();

    const retriedRequestId = chatSpy.mock.calls[chatSpy.mock.calls.length - 1][0].request_id;
    expect(retriedRequestId).toBe(failedRequestId);
  });

  it('restores mock session state across remount/refresh via sessionStorage', async () => {
    window.sessionStorage.clear();
    const user = userEvent.setup();
    const firstClient = createTestClient(true);
    const { unmount } = render(<App client={firstClient} />);

    await screen.findByTestId('empty-state');
    const assistant = screen.getByTestId('assistant-panel');
    await user.type(
      within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }),
      '想看心理博弈类动漫，最多12集',
    );
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    unmount();

    const secondClient = createTestClient(true);
    render(<App client={secondClient} />);
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    expect(screen.getByTestId('candidate-count')).toHaveTextContent('1');
    window.sessionStorage.clear();
  });
});
