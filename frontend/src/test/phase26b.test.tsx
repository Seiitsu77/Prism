import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { lookupPresentations } from '../api/presentations';
import { I18nProvider } from '../i18n/I18nContext';
import {
  batches,
  displaySecondaryTitle,
  displayTitle,
  selectLocale,
  type DisplayItem,
} from '../presentation/bilingualTitles';
import { RecommendationCard } from '../components/RecommendationCard';
import type { Item } from '../types/contract';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

// Mirrors Prism-26B/sample.json synthetic fixtures strictly for isolated tests.
const SAMPLE_DISPLAY_ITEMS: DisplayItem[] = [
  { item_key: 'movie:wikidata:Q900001', title_zh_cn: '回声之城', title_en: 'City of Echoes', poster_url: null },
  { item_key: 'movie:wikidata:Q900002', title_zh_cn: null, title_en: 'Harbor in June', poster_url: null },
  { item_key: 'movie:wikidata:Q900003', title_zh_cn: '夜班列车', title_en: null, poster_url: null },
  { item_key: 'movie:wikidata:Q900004', title_zh_cn: null, title_en: null, poster_url: null },
];

describe('Phase 2.6B — Global i18n, Bilingual Movie Titles & 2:3 Poster Cards', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('implements bilingualTitles.ts strictly matching Prism-26B test_titles.mjs', () => {
    const expectedCn = ['回声之城', 'Harbor in June', '夜班列车', '片名待补'];
    const expectedEn = ['City of Echoes', 'Harbor in June', '夜班列车', 'Title unavailable'];

    SAMPLE_DISPLAY_ITEMS.forEach((entry, idx) => {
      const legacy = { item_key: entry.item_key, title: 'legacy' };
      expect(displayTitle(legacy, 'zh-CN', entry)).toBe(expectedCn[idx]);
      expect(displayTitle(legacy, 'en', entry)).toBe(expectedEn[idx]);
      // Mismatched entry key must never leak another card's title
      expect(
        displayTitle(legacy, 'zh-CN', SAMPLE_DISPLAY_ITEMS[(idx + 1) % SAMPLE_DISPLAY_ITEMS.length]),
      ).toBe('legacy');
      expect(displayTitle(legacy, 'en')).toBe('legacy');
    });

    expect(displaySecondaryTitle(SAMPLE_DISPLAY_ITEMS[0], 'zh-CN', SAMPLE_DISPLAY_ITEMS[0])).toBe('City of Echoes');
    // Phase 4 policy: English cards must NOT display a Chinese subtitle.
    expect(displaySecondaryTitle(SAMPLE_DISPLAY_ITEMS[0], 'en', SAMPLE_DISPLAY_ITEMS[0])).toBeNull();
    expect(displaySecondaryTitle(SAMPLE_DISPLAY_ITEMS[1], 'zh-CN', SAMPLE_DISPLAY_ITEMS[1])).toBeNull();

    expect(selectLocale('en', 'zh-CN')).toBe('en');
    expect(selectLocale('zh-CN', 'en-US')).toBe('zh-CN');
    expect(selectLocale(null, 'en-US')).toBe('en');
    expect(selectLocale(null, 'zh')).toBe('zh-CN');
    expect(selectLocale(null, 'zh-CN')).toBe('zh-CN');

    const keys = Array.from({ length: 51 }, (_, i) => `movie:wikidata:Q${i + 1}`);
    expect(batches([...keys, keys[1], 'anime:fake:6', 'movie:wikidata:Q0']).map((b) => b.item_keys.length)).toEqual([
      50, 1,
    ]);
  });

  it('batches presentation lookup requests, preserves confirmed-missing null pairs, and isolates HTTP failures', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return jsonResponse({
        items: [SAMPLE_DISPLAY_ITEMS[0], SAMPLE_DISPLAY_ITEMS[3]],
      });
    });

    const res = await lookupPresentations(
      [
        'movie:wikidata:Q900001',
        'movie:wikidata:Q900004',
        'movie:wikidata:Q999999', // omitted by server
        'anime:demo:1', // ignored
      ],
      { mode: 'http' },
    );

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(res.failed).toBe(false);
    expect(res.entries['movie:wikidata:Q900001']).toEqual(SAMPLE_DISPLAY_ITEMS[0]);
    expect(res.entries['movie:wikidata:Q900004']).toEqual(SAMPLE_DISPLAY_ITEMS[3]);
    expect(res.entries['movie:wikidata:Q999999']).toBeUndefined();

    // HTTP failure marks failed: true without throwing
    fetchSpy.mockResolvedValueOnce(jsonResponse({ error: 'down' }, 503));
    const failed = await lookupPresentations(['movie:wikidata:Q900001'], { mode: 'http' });
    expect(failed.failed).toBe(true);
    expect(failed.entries).toEqual({});
  });

  it('re-requests /recommend with new locale on language switch, remembers locale, keeps backend filter keys Chinese, and leaves chat text verbatim', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');

    const recommendBodies: Array<Record<string, unknown>> = [];
    let chatCalls = 0;
    let feedbackCalls = 0;
    let lookupCalls = 0;

    const movies: Item[] = [
      { item_key: 'movie:wikidata:Q900001', title: 'Legacy Echoes', score: 0.9, evidence: ['科幻'] },
      { item_key: 'movie:wikidata:Q900002', title: 'Legacy Harbor', score: 0.85, evidence: ['剧情'] },
      { item_key: 'movie:wikidata:Q900003', title: 'Legacy Train', score: 0.82, evidence: ['犯罪'] },
      { item_key: 'movie:wikidata:Q900004', title: 'Legacy Mystery', score: 0.8, evidence: ['历史'] },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-26b',
          filters: { domain: 'movie', themes: [] },
          items: movies,
          feedback: {
            saved_item_keys: ['movie:wikidata:Q900001'],
            liked_item_keys: [],
            active_events: [
              {
                event_id: 'ev-save-1',
                action: 'save',
                item_key: 'movie:wikidata:Q900001',
                title: 'Legacy Echoes',
                state_version: 2,
              },
            ],
          },
        });
      }
      if (url === '/api/v2/presentations/lookup') {
        lookupCalls += 1;
        return jsonResponse({ items: SAMPLE_DISPLAY_ITEMS });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        recommendBodies.push(body);
        return jsonResponse({
          state_version: 2 + recommendBodies.length,
          snapshot_id: `snap-26b-filtered-${recommendBodies.length}`,
          filters: body.filters,
          items: movies,
          feedback: {
            saved_item_keys: ['movie:wikidata:Q900001'],
            liked_item_keys: [],
            active_events: [],
          },
        });
      }
      if (url === '/api/v2/chat?include=feedback') {
        chatCalls += 1;
        return jsonResponse({
          state_version: 4,
          snapshot_id: 'snap-26b-chat',
          filters: { domain: 'movie', themes: ['科幻'] },
          items: movies,
          reply: '已按你的中文描述筛选科幻电影。',
        });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        feedbackCalls += 1;
        return jsonResponse({ event_id: 'x', state_version: 5, snapshot_id: 's', filters: { domain: 'movie', themes: [] }, items: movies });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const { unmount } = render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    // Phase 5 policy: confirmed-untitled ("片名待补" / "Title unavailable") cards are hidden.
    expect(await screen.findByRole('heading', { name: '回声之城' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Harbor in June' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '夜班列车' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: '片名待补' })).not.toBeInTheDocument();

    // Verify item order preserved exactly among displayable titles
    const headingsZh = screen
      .getByTestId('cards-grid-movie')
      .querySelectorAll('.rec-title');
    expect(Array.from(headingsZh).map((el) => el.textContent)).toEqual([
      '回声之城',
      'Harbor in June',
      '夜班列车',
    ]);

    // Send a Chinese user chat message before switching language
    const input = screen.getByRole('textbox', { name: '发送给 Prism 助手的消息' });
    await user.type(input, '想看科幻电影');
    await user.click(screen.getByRole('button', { name: '发送消息' }));
    expect(await screen.findByText('已按你的中文描述筛选科幻电影。')).toBeInTheDocument();

    // Record exact draft and network call counts before toggling language
    await user.type(input, 'draft-note');
    const callsBeforeSwitch = {
      recommend: recommendBodies.length,
      chat: chatCalls,
      feedback: feedbackCalls,
      lookup: lookupCalls,
    };

    // Switch to English!
    await user.click(screen.getByTestId('locale-toggle-btn'));
    expect(document.documentElement.lang).toBe('en');
    expect(window.localStorage.getItem('prism.locale.v1')).toBe('en');

    // Phase 4 review policy: switching language on a movie session re-requests
    // POST /recommend with the new locale; lookup stays zero extra calls.
    expect(screen.getByRole('heading', { name: 'City of Echoes' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Harbor in June' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '夜班列车' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Title unavailable' })).not.toBeInTheDocument();
    await waitFor(() => expect(recommendBodies.length).toBe(callsBeforeSwitch.recommend + 1));
    expect(recommendBodies[recommendBodies.length - 1].locale).toBe('en');
    expect(chatCalls).toBe(callsBeforeSwitch.chat);
    expect(feedbackCalls).toBe(callsBeforeSwitch.feedback);
    expect(lookupCalls).toBe(callsBeforeSwitch.lookup);

    // Draft input, user chat message, and historical assistant reply stay untouched & verbatim
    expect(screen.getByRole('textbox', { name: 'Message Prism Assistant' })).toHaveValue('draft-note');
    expect(screen.getByText('想看科幻电影')).toBeInTheDocument();
    expect(screen.getByText('已按你的中文描述筛选科幻电影。')).toBeInTheDocument();
    // Assistant honestly states chat parsing currently supports Chinese prompts only
    expect(screen.getByTestId('assistant-en-caveat')).toHaveTextContent(/Chinese prompts only/i);

    // Clicking translated English genre filter ("Crime") MUST send original Chinese key ("犯罪") to backend!
    await user.click(screen.getByTestId('filter-chip-犯罪'));
    expect(screen.getByTestId('filter-chip-犯罪')).toHaveTextContent('Crime');
    await waitFor(() => expect(recommendBodies.length).toBe(callsBeforeSwitch.recommend + 2));
    expect((recommendBodies[recommendBodies.length - 1].filters as { themes: string[] }).themes).toContain('犯罪');

    // Saved preference persists across remount/reload
    unmount();
    render(
      <I18nProvider>
        <App client={client} />
      </I18nProvider>,
    );
    expect(await screen.findByRole('heading', { name: 'City of Echoes' })).toBeInTheDocument();
    expect(document.documentElement.lang).toBe('en');
  });

  it('drops omitted localized data after a fresh lookup and renders feedback in the current locale', async () => {
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    const user = userEvent.setup();
    const movie = { item_key: 'movie:wikidata:Q900001', title: 'Legacy Echoes', score: 1, evidence: [] };
    const another = { ...movie, item_key: 'movie:wikidata:Q900002', title: 'Legacy Harbor' };
    const state = {
      state_version: 1, snapshot_id: 'before', filters: { domain: 'movie', themes: [] },
      items: [movie], feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
    };
    let withdrawn = false;
    let version = 1;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') return jsonResponse(state);
      if (url === '/api/v2/presentations/lookup') {
        return jsonResponse({ items: withdrawn ? [] : [SAMPLE_DISPLAY_ITEMS[0]] });
      }
      if (url === '/api/v2/feedback?include=feedback') {
        const { event_id } = JSON.parse(String(init?.body));
        version += 1;
        return jsonResponse({ ...state, state_version: version, event_id });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const reqBody = JSON.parse(String(init?.body)) as { filters: { themes: string[] } };
        if (reqBody.filters.themes.includes('犯罪')) {
          withdrawn = true;
        }
        version += 1;
        return jsonResponse({
          ...state, state_version: version, snapshot_id: withdrawn ? 'after' : 'before',
          items: withdrawn ? [movie, another] : [movie],
          filters: reqBody.filters,
        });
      }
      throw new Error('Unexpected request ' + url);
    });
    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<I18nProvider initialLocale="en"><App client={client} /></I18nProvider>);
    await screen.findByRole('heading', { name: 'City of Echoes' });
    const card = within(screen.getByTestId('rec-card-' + movie.item_key));
    await user.click(card.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Saved “City of Echoes” to your watchlist.')).toBeInTheDocument();
    await user.click(screen.getByTestId('locale-toggle-btn'));
    expect(screen.getByText('《回声之城》已收藏，已加入待看片库')).toBeInTheDocument();
    await user.click(screen.getByTestId('filter-chip-犯罪'));
    expect(await screen.findByRole('heading', { name: 'Legacy Echoes' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: '回声之城' })).not.toBeInTheDocument();
  });

  it('prevents stale presentation lookup responses from overwriting newer movie titles', async () => {
    window.localStorage.setItem('prism.onboarding.completed.v1', 'true');
    let resolveSlowLookup!: (res: Response) => void;
    const slowGate = new Promise<Response>((resolve) => {
      resolveSlowLookup = resolve;
    });
    let lookupCount = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v2/session?include=feedback') {
        return jsonResponse({
          state_version: 1,
          snapshot_id: 'snap-1',
          filters: { domain: 'movie', themes: [] },
          items: [{ item_key: 'movie:wikidata:Q900001', title: 'Old Title', score: 0.9, evidence: ['剧情'] }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/recommend?include=feedback') {
        const body = JSON.parse(String(init?.body)) as { filters: { domain: string; themes: string[] } };
        return jsonResponse({
          state_version: 2,
          snapshot_id: 'snap-2',
          filters: body.filters,
          items: [{ item_key: 'movie:wikidata:Q900002', title: 'New Harbor', score: 0.88, evidence: ['剧情'] }],
          feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
        });
      }
      if (url === '/api/v2/presentations/lookup') {
        lookupCount += 1;
        if (lookupCount === 1) {
          return slowGate;
        }
        return jsonResponse({ items: [SAMPLE_DISPLAY_ITEMS[1]] });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(
      <I18nProvider initialLocale="zh-CN">
        <App client={client} />
      </I18nProvider>,
    );

    expect(await screen.findByRole('heading', { name: 'Old Title' })).toBeInTheDocument();
    // Trigger newer recommend list before slow lookup #1 finishes
    fireEvent.click(screen.getByTestId('filter-chip-剧情'));
    expect(await screen.findByRole('heading', { name: 'Harbor in June' })).toBeInTheDocument();

    // Now resolve the stale slow lookup #1 — it must NOT overwrite newer state
    resolveSlowLookup(jsonResponse({ items: [SAMPLE_DISPLAY_ITEMS[0]] }));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByRole('heading', { name: 'Harbor in June' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: '回声之城' })).not.toBeInTheDocument();
  });

  it('renders 2:3 movie poster image cleanly and falls back to typographic plate on image load error', () => {
    const item: Item = {
      item_key: 'movie:wikidata:Q900001',
      title: 'Legacy Echoes',
      score: 0.9,
      evidence: ['科幻'],
    };
    const entryWithPoster: DisplayItem = {
      item_key: 'movie:wikidata:Q900001',
      title_zh_cn: '回声之城',
      title_en: 'City of Echoes',
      poster_url: '/synthetic-poster.svg',
    };

    render(
      <I18nProvider initialLocale="en">
        <RecommendationCard
          item={item}
          rank={1}
          domain="movie"
          metadata={null}
          displayEntry={entryWithPoster}
          snapshotId="snap-poster"
          busy={false}
          isSaved={false}
          isLiked={false}
          onFeedback={vi.fn()}
          onOpenDetail={vi.fn()}
        />
      </I18nProvider>,
    );

    const card = screen.getByTestId('rec-card-movie:wikidata:Q900001');
    const img = within(card).getByTestId('poster-image');
    expect(img).toHaveAttribute('src', '/synthetic-poster.svg');
    expect(img).toHaveAttribute('alt', 'City of Echoes poster');

    // Simulate broken poster load — must fall back cleanly with zero broken <img>
    fireEvent.error(img);
    expect(within(card).queryByTestId('poster-image')).not.toBeInTheDocument();
    expect(within(card).getByTestId('poster-placeholder')).toHaveAttribute(
      'data-variant',
      'editorial-movie',
    );
    expect(within(card).getByRole('heading', { name: 'City of Echoes' })).toBeInTheDocument();
  });
});
