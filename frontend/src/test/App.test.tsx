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

describe('Prism App UI integration', () => {
  it('completes the full contracts/flow.json cross-domain journey with persistent assistant', async () => {
    const user = userEvent.setup();
    const client = createTestClient();
    const chatSpy = vi.spyOn(client, 'chat');
    const recommendSpy = vi.spyOn(client, 'recommend');

    render(<App client={client} />);

    // Initial v0 anime empty state
    expect(await screen.findByTestId('empty-state')).toBeInTheDocument();
    expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v0');
    expect(screen.getByTestId('episode-filter-label')).toBeInTheDocument();

    const assistant = screen.getByTestId('assistant-panel');

    // Step 1: q1 -> 纸上迷宫
    await user.click(within(assistant).getByRole('button', { name: /想看心理博弈类动漫，最多12集/ }));
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v1');
    expect(screen.getByTestId('snapshot-id-badge')).toHaveTextContent('s1');
    expect(within(assistant).getByText('试试《纸上迷宫》。')).toBeInTheDocument();

    // Step 2: q2 -> movie domain, hides episode filter, shows minute filter & widescreen grid
    await user.click(within(assistant).getByRole('button', { name: /换成电影，两小时以内/ }));
    expect(await screen.findByTestId('cards-grid-movie')).toBeInTheDocument();
    expect(screen.getByTestId('rec-card-movie:demo:1')).toBeInTheDocument();
    expect(screen.getByTestId('rec-card-movie:demo:2')).toBeInTheDocument();
    expect(screen.queryByTestId('episode-filter-label')).not.toBeInTheDocument();
    expect(screen.getByTestId('minute-filter-label')).toBeInTheDocument();
    expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v2');
    // Assistant panel stays mounted with prior reply preserved
    expect(within(assistant).getByText('试试《纸上迷宫》。')).toBeInTheDocument();
    expect(within(assistant).getByText('找到两部电影。')).toBeInTheDocument();

    // Step 3: q3 -> 第二个看过了 removes movie:demo:2, keeps movie:demo:1
    await user.click(within(assistant).getByRole('button', { name: /第二个看过了/ }));
    await waitFor(() => {
      expect(screen.queryByTestId('rec-card-movie:demo:2')).not.toBeInTheDocument();
    });
    expect(screen.getByTestId('rec-card-movie:demo:1')).toBeInTheDocument();
    expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v3');

    // Step 4: Undo e1 via inline undo button on assistant message
    await user.click(within(assistant).getByRole('button', { name: '撤销' }));
    expect(await screen.findByTestId('rec-card-movie:demo:2')).toBeInTheDocument();
    expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v4');

    // Step 5: Manual tab switch back to anime calls /recommend ONLY (NOT /chat)
    const chatCountBeforeSwitch = chatSpy.mock.calls.length;
    await user.click(screen.getByRole('tab', { name: '动漫' }));
    expect(await screen.findByTestId('cards-grid-anime')).toBeInTheDocument();
    expect(screen.getByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v5');
    expect(chatSpy.mock.calls.length).toBe(chatCountBeforeSwitch);
    expect(recommendSpy).toHaveBeenCalledTimes(1);
    expect(recommendSpy).toHaveBeenLastCalledWith(
      expect.objectContaining({
        request_id: 'q4',
        filters: { domain: 'anime', themes: ['心理博弈'], max_episodes: 12 },
      }),
    );
  });

  it('preserves independent scroll position when switching domains', async () => {
    const user = userEvent.setup();
    const client = createTestClient();
    render(<App client={client} />);

    const scroller = await screen.findByTestId('dashboard-scroll-container');
    await waitFor(() => {
      expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v0');
    });

    // Scroll Anime view to 240px
    scroller.scrollTop = 240;
    fireEvent.scroll(scroller);

    // Switch to Movie -> resets Movie to 0
    await user.click(screen.getByRole('tab', { name: '电影' }));
    await waitFor(() => {
      expect(screen.getByTestId('minute-filter-label')).toBeInTheDocument();
    });
    expect(scroller.scrollTop).toBe(0);

    // Scroll Movie view to 110px
    scroller.scrollTop = 110;
    fireEvent.scroll(scroller);

    // Switch back to Anime -> restores 240px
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

    await waitFor(() => {
      expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v0');
    });

    // Switch to Movie and restrict to ≤ 90 minutes (all demo movies are 100 min)
    await user.click(screen.getByRole('tab', { name: '电影' }));
    await user.click(await screen.findByRole('button', { name: '≤ 90 分钟' }));

    const empty = await screen.findByTestId('empty-state');
    expect(empty).toHaveTextContent('当前条件下暂无匹配结果');

    // Relax minute limit restores both demo movies
    await user.click(within(empty).getByRole('button', { name: '放宽片长限制' }));
    expect(await screen.findByTestId('rec-card-movie:demo:1')).toBeInTheDocument();
    expect(screen.getByTestId('rec-card-movie:demo:2')).toBeInTheDocument();
  });

  it('handles 409 STALE_STATE conflict refresh and 503 retry recovery', async () => {
    const user = userEvent.setup();
    const client = createTestClient();
    render(<App client={client} />);

    await waitFor(() => {
      expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v0');
    });

    // Inject 409 STALE_STATE
    client.setMockFault('stale_409');
    await user.click(screen.getByRole('button', { name: /想看心理博弈类动漫，最多12集/ }));

    const conflictBanner = await screen.findByTestId('error-banner');
    expect(conflictBanner).toHaveTextContent('STALE_STATE');

    // Refresh session clears banner
    await user.click(within(conflictBanner).getByRole('button', { name: '重新读取会话' }));
    await waitFor(() => {
      expect(screen.queryByTestId('error-banner')).not.toBeInTheDocument();
    });

    // Inject 503 SERVICE_UNAVAILABLE and click Retry
    client.setMockFault('unavailable_503');
    await user.click(screen.getByRole('button', { name: /想看心理博弈类动漫，最多12集/ }));
    const errBanner = await screen.findByTestId('error-banner');
    expect(errBanner).toHaveTextContent('SERVICE_UNAVAILABLE');

    await user.click(within(errBanner).getByRole('button', { name: '重试原请求' }));
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
  });

  it('restores mock session state across remount/refresh via sessionStorage', async () => {
    window.sessionStorage.clear();
    const user = userEvent.setup();
    const firstClient = createTestClient(true);
    const { unmount } = render(<App client={firstClient} />);

    await waitFor(() => {
      expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v0');
    });

    await user.click(screen.getByRole('button', { name: /想看心理博弈类动漫，最多12集/ }));
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    unmount();

    // Fresh client & mount simulates browser reload
    const secondClient = createTestClient(true);
    render(<App client={secondClient} />);
    expect(await screen.findByTestId('rec-card-anime:demo:2')).toBeInTheDocument();
    expect(screen.getByTestId('state-version-badge')).toHaveTextContent('v1');
    window.sessionStorage.clear();
  });
});
