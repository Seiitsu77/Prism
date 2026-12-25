import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { PrismApiClient } from '../api/client';
import { ItemArtwork } from '../components/ItemArtwork';
import {
  resolveDisplayTitles,
  resolveRuntimeMinutes,
  sanitizePosterUrl,
} from '../presentation/mediaMetadata';
import type { MetadataProvider } from '../types/presentation';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 2.3D — Metadata Presentation & Local-Only Decision Flow', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it('sanitizes poster URLs strictly (blocks unapproved remote HTTPS) and falls back to placeholder on image load error', () => {
    // Phase 4 review policy: unapproved remote images MUST NOT load, even over HTTPS.
    expect(sanitizePosterUrl('https://cdn.example.com/posters/movie1.jpg')).toBeNull();
    expect(sanitizePosterUrl('/assets/movie1.jpg')).toBe('/assets/movie1.jpg');
    expect(sanitizePosterUrl('/\\evil.example/x.jpg')).toBeNull();
    expect(sanitizePosterUrl('//evil.example/x.jpg')).toBeNull();
    expect(sanitizePosterUrl('http://insecure.example/x.jpg')).toBeNull();
    expect(sanitizePosterUrl('javascript:alert(1)')).toBeNull();
    expect(sanitizePosterUrl('data:image/png;base64,AAAA')).toBeNull();
    expect(sanitizePosterUrl('')).toBeNull();

    render(
      <ItemArtwork
        posterUrl="/assets/broken.jpg"
        posterAlt="测试海报"
        domain="movie"
        title="测试电影"
      />,
    );
    const img = screen.getByTestId('poster-image');
    expect(img).toHaveAttribute('loading', 'lazy');
    expect(img).toHaveAttribute('alt', '测试海报');

    // Image failure falls back gracefully to local placeholder
    fireEvent.error(img);
    expect(screen.getByTestId('poster-placeholder')).toBeInTheDocument();
  });

  it('resolves localized/original titles and prefers server runtime_minutes', () => {
    expect(
      resolveDisplayTitles(
        { item_key: 'movie:1', title: 'Server Title', score: 0.9, evidence: [], minutes: 95 },
        { localized_title: '本地化译名', original_title: 'Original Name' },
      ),
    ).toEqual({ primaryTitle: '本地化译名', originalTitle: 'Original Name' });

    expect(
      resolveDisplayTitles(
        { item_key: 'movie:2', title: 'Same Title', score: 0.9, evidence: [] },
        { original_title: 'Same Title' },
      ),
    ).toEqual({ primaryTitle: 'Same Title', originalTitle: null });

    expect(
      resolveRuntimeMinutes(
        { item_key: 'movie:3', title: 'T', score: 0.9, evidence: [], minutes: 102 },
        { runtime_minutes: 120 },
      ),
    ).toBe(102);
    expect(
      resolveRuntimeMinutes(
        { item_key: 'movie:4', title: 'T', score: 0.9, evidence: [], minutes: null },
        { runtime_minutes: 118 },
      ),
    ).toBe(118);
  });

  it('never fabricates metadata or attribution in HTTP mode and plugs cleanly into an explicit adapter', async () => {
    const user = userEvent.setup();
    const movie = {
      item_key: 'movie:ext:401',
      title: 'A Long Multilingual Film Title · テスト映画长标题展示',
      score: 0.88,
      evidence: ['悬疑'],
      minutes: 104,
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      jsonResponse({
        state_version: 2,
        snapshot_id: 'snap-meta',
        filters: { domain: 'movie', themes: ['悬疑'] },
        items: [movie],
        feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    const { unmount } = render(<App client={client} />);

    // Default HTTP mode: zero fabricated metadata, zero attribution
    const card = await screen.findByTestId('rec-card-movie:ext:401');
    expect(within(card).getByTestId('poster-placeholder')).toBeInTheDocument();
    await user.click(within(card).getByRole('button', { name: /查看《.*》详情/ }));
    const drawer = await screen.findByTestId('item-detail-drawer');
    expect(within(drawer).queryByTestId('metadata-attribution')).not.toBeInTheDocument();
    expect(within(drawer).getByTestId('detail-metadata-unavailable')).toBeInTheDocument();
    unmount();

    // Explicit approved adapter injected: displays localized/original titles, synopsis, genres, poster & attribution
    const approvedAdapter: MetadataProvider = () => ({
      localized_title: '午夜钟楼',
      original_title: 'Midnight Belfry',
      release_year: 2024,
      description: '一段关于时间与证词的悬疑电影简介（经批准适配器示例）。',
      genres: ['悬疑', '剧情'],
      poster_url: '/posters/midnight-belfry.jpg',
      poster_alt: '午夜钟楼 官方批准海报',
      metadata_source: '示例批准源',
      metadata_attribution: '仅用于前端适配器接口测试',
    });

    render(<App client={client} metadataProvider={approvedAdapter} />);
    const adaptedCard = await screen.findByTestId('rec-card-movie:ext:401');
    expect(within(adaptedCard).getByTestId('poster-image')).toHaveAttribute(
      'src',
      '/posters/midnight-belfry.jpg',
    );
    expect(adaptedCard).toHaveTextContent('午夜钟楼');
    expect(adaptedCard).toHaveTextContent('Midnight Belfry');

    await user.click(within(adaptedCard).getByRole('button', { name: '查看《午夜钟楼》详情' }));
    const adaptedDrawer = await screen.findByTestId('item-detail-drawer');
    expect(within(adaptedDrawer).getByTestId('metadata-attribution')).toHaveTextContent(
      '信息来源：示例批准源',
    );
    expect(adaptedDrawer).toHaveTextContent('一段关于时间与证词的悬疑电影简介');
  });

  it('provides accessible local-only "就看这个" confirmation flow without calling backend or persisting', async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        state_version: 2,
        snapshot_id: 'snap-choose',
        filters: { domain: 'movie', themes: [] },
        display: { locale: 'zh-CN', policy: 'movie-title-1' },
        items: [
          {
            item_key: 'movie:ext:501',
            title: '长夜灯塔',
            score: 0.91,
            evidence: ['悬疑'],
            minutes: 98,
          },
        ],
        feedback: { saved_item_keys: [], liked_item_keys: [], active_events: [] },
      }),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    render(<App client={client} />);

    // Open from card CTA
    const chooseBtn = await screen.findByTestId('choose-btn-movie:ext:501');
    await user.click(chooseBtn);

    const dialog = await screen.findByTestId('choose-this-dialog');
    expect(dialog).toHaveAttribute('role', 'dialog');
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(within(dialog).getByTestId('choose-local-note')).toHaveTextContent('当前页面内存');
    expect(within(dialog).getByTestId('choose-confirm-btn')).toHaveFocus();

    // Confirm local selection -> shows banner & badge, ZERO new network calls, ZERO localStorage write
    await user.click(within(dialog).getByTestId('choose-confirm-btn'));
    await waitFor(() => {
      expect(screen.queryByTestId('choose-this-dialog')).not.toBeInTheDocument();
    });
    expect(screen.getByTestId('chosen-banner')).toHaveTextContent('本次已选定：《长夜灯塔》');
    expect(screen.getByTestId('choose-btn-movie:ext:501')).toHaveTextContent('已选定 · 查看决定');
    expect(fetchSpy).toHaveBeenCalledTimes(1); // initial GET /session only!
    expect(window.localStorage.length).toBe(0);

    // Clear selection from banner
    await user.click(screen.getByTestId('chosen-banner-clear'));
    expect(screen.queryByTestId('chosen-banner')).not.toBeInTheDocument();

    // Open from ItemDetailDrawer and close with Escape
    await user.click(screen.getByRole('button', { name: '查看《长夜灯塔》详情' }));
    const detailDrawer = await screen.findByTestId('item-detail-drawer');
    await user.click(within(detailDrawer).getByTestId('detail-choose-btn'));
    expect(await screen.findByTestId('choose-this-dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByTestId('choose-this-dialog')).not.toBeInTheDocument();
    });
  });
});
