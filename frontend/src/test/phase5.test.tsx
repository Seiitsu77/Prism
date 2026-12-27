import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';
import { I18nProvider } from '../i18n/I18nContext';
import { parseSafeMarkdown } from '../presentation/safeMarkdown';
import { resolveGenrePalette } from '../presentation/genrePalette';
import { resolvePosterSpec } from '../presentation/typographicPoster';
import { WhyThisPanel } from '../components/WhyThisPanel';
import { SafeMessageContent } from '../components/SafeMessageContent';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 5 — Premium Discovery Experience', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('removes legacy amber/gold/brown/orange tones from palettes and typographic posters', () => {
    const legacyHexRe = /#f59e0b|#fde68a|#d97706|#b45309|#d6a449|#c8a675|#b9935c|#8a3d30|#a29568|#1a1103/i;
    for (const genre of ['剧情', '喜剧', '动作', '科幻', '悬疑', '历史', '战争', '心理博弈']) {
      const gp = resolveGenrePalette([genre], 'movie', 'Seed');
      expect(JSON.stringify(gp)).not.toMatch(legacyHexRe);
      const spec = resolvePosterSpec({ itemKey: `movie:wikidata:Q1${genre.length}`, tags: [genre] });
      expect(JSON.stringify(spec.palette)).not.toMatch(legacyHexRe);
    }
  });

  it('parses safe Markdown without dangerouslySetInnerHTML and turns 《Title》 into clickable triggers', async () => {
    const user = userEvent.setup();
    const onTitleClick = vi.fn();
    const raw = '推荐 **两部作品**：\n- 《潮汐轨道》\n- `<script>alert(1)</script>`';
    const blocks = parseSafeMarkdown(raw);
    expect(blocks.map((b) => b.type)).toEqual(['paragraph', 'ul']);

    render(<SafeMessageContent text={raw} onTitleClick={onTitleClick} />);
    expect(screen.queryByRole('script')).not.toBeInTheDocument();
    expect(document.querySelector('script')).toBeNull();
    await user.click(screen.getByRole('button', { name: '《潮汐轨道》' }));
    expect(onTitleClick).toHaveBeenCalledWith('潮汐轨道');
  });

  it('supports full-page SearchResultsView with full-match-set filtering (mock), real undo unlike, and restoring discovery filters', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const mock = new PrismMockServer({ persist: false, delayMs: 0 });
    const client = new PrismApiClient({ mode: 'mock', mockServer: mock });

    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    await user.click(await screen.findByRole('tab', { name: '电影' }));
    await user.click(await screen.findByTestId('filter-chip-科幻'));

    const searchInput = screen.getByTestId('catalog-search-input');
    await user.type(searchInput, '潮汐轨道');

    const view = await screen.findByTestId('search-results-view');
    await waitFor(() => {
      expect(within(view).getByTestId('search-result-count')).toHaveTextContent('共找到 2 部');
    });
    // Filter by year 2023 across the full match set
    await user.selectOptions(within(view).getByTestId('search-filter-year'), '2023');
    expect(await within(view).findByTestId('search-card-movie:mock:tidal-2023')).toBeInTheDocument();
    expect(within(view).queryByTestId('search-card-movie:mock:tidal-2016')).not.toBeInTheDocument();

    // Like -> real Undo via active server event_id
    await user.click(within(view).getByTestId('search-like-movie:mock:tidal-2023'));
    const unlikeBtn = await within(view).findByTestId('search-unlike-movie:mock:tidal-2023');
    await user.click(unlikeBtn);
    expect(await within(view).findByTestId('search-like-movie:mock:tidal-2023')).toBeInTheDocument();

    // Return to discovery cleanly
    await user.click(within(view).getByTestId('search-back-btn'));
    expect(screen.queryByTestId('search-results-view')).not.toBeInTheDocument();
    expect(screen.getByTestId('filter-chip-科幻')).toHaveAttribute('aria-pressed', 'true');
  });

  it('shows honest HTTP full-set filter pending note and renders layered WhyThisPanel with streaming slot', async () => {
    const user = userEvent.setup();
    const onStopStream = vi.fn();

    render(
      <I18nProvider initialLocale="zh-CN">
        <WhyThisPanel
          item={{ item_key: 'movie:w:99', title: '轨道9', score: 0.9, evidence: ['科幻'], minutes: 99 }}
          filters={{ domain: 'movie', themes: [] }}
          metadata={null}
          explanationData={{
            snapshot_id: 's-1',
            item_key: 'movie:w:99',
            category: 'preference',
            reasons: [
              {
                kind: 'preference',
                reference: { item_key: 'movie:w:24', title: '回声湾' },
                evidence: [
                  { field: 'genres', values: ['科幻'] },
                  { field: 'creators', values: [] },
                  { field: 'minutes', values: [99, 104] },
                ],
              },
            ],
          }}
          explanationLoading={false}
          explanationError={null}
          streamingText="正在补充观影体验说明…"
          isStreaming
          onStopStream={onStopStream}
          isSyntheticFixture
        />
      </I18nProvider>,
    );

    const panel = screen.getByTestId('why5-panel');
    expect(panel).toHaveTextContent('合成演示样例');
    expect(panel).toHaveTextContent('为什么适合你');
    expect(panel).toHaveTextContent('与喜欢作品的共同点');
    expect(panel).toHaveTextContent('值得注意的差异');
    expect(panel).toHaveTextContent('有共同的主创');
    expect(panel).not.toHaveTextContent('导演');
    expect(within(panel).getByTestId('why5-evidence-details')).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: '停止' }));
    expect(onStopStream).toHaveBeenCalledTimes(1);
  });

  it('renders honest pending filter notice in HTTP SearchResultsView and supports stopping in-flight chat', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    let chatAborted = false;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 's-p5',
          filters: { domain: 'movie', themes: [] },
          items: [{ item_key: 'movie:w:1', title: '星海', score: 0.9, evidence: ['科幻'], minutes: 100 }],
          display: { locale: 'zh-CN', policy: 'movie-title-1' },
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/search') {
        return jsonResponse({
          search_id: 'srch-http-p5',
          expires_in: 900,
          items: [{ item_key: 'movie:w:2', title: '星海奇旅', release_year: 2022, minutes: 110 }],
          next_cursor: null,
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        return new Promise<Response>((_, reject) => {
          init?.signal?.addEventListener('abort', () => {
            chatAborted = true;
            reject(Object.assign(new Error('Aborted'), { name: 'AbortError' }));
          });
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

    // HTTP search view shows honest pending filter note instead of page-1-only filtering
    await user.type(await screen.findByTestId('catalog-search-input'), '星海');
    expect(await screen.findByTestId('search-filter-pending-note')).toBeInTheDocument();

    // Start slow chat -> wait for >500ms progress pill -> click Stop
    const assistant = screen.getByTestId('assistant-panel');
    await user.type(within(assistant).getByRole('textbox', { name: '发送给 Prism 助手的消息' }), '推荐科幻');
    await user.click(within(assistant).getByRole('button', { name: '发送消息' }));
    const stopBtn = await within(assistant).findByTestId('assistant-stop-btn', undefined, { timeout: 1500 });
    await user.click(stopBtn);
    await waitFor(() => expect(chatAborted).toBe(true));
    expect(await within(assistant).findByText('已停止本次生成。')).toBeInTheDocument();
  });
});
