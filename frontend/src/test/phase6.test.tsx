import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';
import { I18nProvider } from '../i18n/I18nContext';
import { ThemeProvider } from '../theme/ThemeContext';
import { PrismLogo } from '../components/PrismLogo';

describe('Phase 6 — Isometric Logo, Dual Theme, Liquid Glass & FLIP Theatre', () => {
  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.removeAttribute('data-theme');
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.documentElement.removeAttribute('data-theme');
  });

  it('renders Isometric folded-glass PrismLogo responding to both domain and theme', () => {
    const { container, rerender } = render(
      <PrismLogo domain="movie" theme="dark" size={32} />,
    );
    const svgDarkMovie = container.querySelector('svg');
    expect(svgDarkMovie).toHaveAttribute('data-domain', 'movie');
    expect(svgDarkMovie).toHaveAttribute('data-theme', 'dark');
    expect(container.querySelectorAll('path').length).toBe(6);

    rerender(<PrismLogo domain="anime" theme="light" size={32} />);
    const svgLightAnime = container.querySelector('svg');
    expect(svgLightAnime).toHaveAttribute('data-domain', 'anime');
    expect(svgLightAnime).toHaveAttribute('data-theme', 'light');
    expect(container.innerHTML).toContain('#f062bd');
    expect(container.innerHTML).toContain('#00b4d8');
  });

  it('toggles dark/light theme from HeaderBar, persists preference, and updates logo and root attribute', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const client = new PrismApiClient({
      mode: 'mock',
      mockServer: new PrismMockServer({ persist: false, delayMs: 0 }),
    });

    const { container } = render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    const shell = container.querySelector('.prism-shell');
    expect(shell).toHaveAttribute('data-theme', 'dark');
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');

    await user.click(screen.getByTestId('theme-toggle-btn'));
    expect(shell).toHaveAttribute('data-theme', 'light');
    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
    expect(window.localStorage.getItem('prism.theme.v1')).toBe('light');
    expect(container.querySelector('.prism-logo-svg')).toHaveAttribute('data-theme', 'light');
  });

  it('opens shared-element theatre showcase with poster stage on card click and closes cleanly on Escape', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const client = new PrismApiClient({
      mode: 'mock',
      mockServer: new PrismMockServer({ persist: false, delayMs: 0 }),
    });

    render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    const assistant = await screen.findByTestId('assistant-panel');
    await user.type(within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }), '换成电影，两小时以内');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));

    const card = await screen.findByTestId('rec-card-movie:demo:1');
    await user.click(within(card).getByRole('button', { name: /为什么推荐/ }));

    expect(await screen.findByTestId('item-detail-drawer')).toBeInTheDocument();
    expect(screen.getByTestId('theatre-poster-stage')).toBeInTheDocument();

    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByTestId('item-detail-drawer')).not.toBeInTheDocument();
    });
  });

  it('renders 5-bar optical thinking equalizer while assistant response is pending', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const client = new PrismApiClient({
      mode: 'mock',
      mockServer: new PrismMockServer({ persist: false, delayMs: 0 }),
    });
    vi.spyOn(client, 'chat').mockImplementation(
      () => new Promise(() => { /* keep pending */ }),
    );

    render(
      <ThemeProvider>
        <I18nProvider initialLocale="zh-CN">
          <App client={client} />
        </I18nProvider>
      </ThemeProvider>,
    );

    const assistant = await screen.findByTestId('assistant-panel');
    await user.type(within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }), '推荐科幻');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));

    const glow = await within(assistant).findByTestId('assistant-thinking-glow', undefined, { timeout: 1500 });
    expect(glow.querySelectorAll('.prism-equalizer i').length).toBe(5);
    expect(assistant).toHaveClass('is-thinking');
  });
});
