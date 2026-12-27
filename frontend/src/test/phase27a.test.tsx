import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../i18n/I18nContext';
import {
  buildPosterMonogram,
  formatDecade,
  resolvePosterSpec,
  type PosterVariant,
} from '../presentation/typographicPoster';
import type { DisplayItem } from '../presentation/bilingualTitles';
import type { Item } from '../types/contract';
import { RecommendationCard } from '../components/RecommendationCard';
import { ItemDetailDrawer } from '../components/ItemDetailDrawer';

// 12 synthetic fixture films covering bilingual, EN-only, zh-CN-only, double-missing,
// ultra-long EN, ultra-long zh-CN, diverse genres, no metadata, real poster URL, and broken URL.
const SYNTHETIC_TWELVE_MOVIES: Array<{
  item: Item;
  display?: DisplayItem;
  year?: number | null;
}> = [
  {
    item: { item_key: 'movie:wikidata:Q910001', title: 'Echoes of Glass', score: 0.9, evidence: ['科幻'], minutes: 118 },
    display: { item_key: 'movie:wikidata:Q910001', title_zh_cn: '玻璃回声', title_en: 'Echoes of Glass', poster_url: null },
    year: 2021,
  },
  {
    item: { item_key: 'movie:wikidata:Q910002', title: 'Harbor in June', score: 0.88, evidence: ['剧情'], minutes: 96 },
    display: { item_key: 'movie:wikidata:Q910002', title_zh_cn: null, title_en: 'Harbor in June', poster_url: null },
    year: 1998,
  },
  {
    item: { item_key: 'movie:wikidata:Q910003', title: 'Night Train', score: 0.86, evidence: ['犯罪'], minutes: 105 },
    display: { item_key: 'movie:wikidata:Q910003', title_zh_cn: '夜班列车', title_en: null, poster_url: null },
    year: 2014,
  },
  {
    item: { item_key: 'movie:wikidata:Q910004', title: 'Untitled Entry', score: 0.84, evidence: [], minutes: 88 },
    display: { item_key: 'movie:wikidata:Q910004', title_zh_cn: null, title_en: null, poster_url: null },
    year: null,
  },
  {
    item: {
      item_key: 'movie:wikidata:Q910005',
      title: 'The Remarkably Long Unabridged Midnight Chronicle of the Forgotten Archipelago Observatory (Special Edition)',
      score: 0.82,
      evidence: ['纪录', '历史'],
      minutes: 142,
    },
    display: {
      item_key: 'movie:wikidata:Q910005',
      title_zh_cn: null,
      title_en: 'The Remarkably Long Unabridged Midnight Chronicle of the Forgotten Archipelago Observatory (Special Edition)',
      poster_url: null,
    },
    year: 1987,
  },
  {
    item: {
      item_key: 'movie:wikidata:Q910006',
      title: '关于那座在暴雨夜晚突然消失于海岸线尽头的旧灯塔与漫长返乡之路的完整记录',
      score: 0.81,
      evidence: ['冒险'],
      minutes: 126,
    },
    display: {
      item_key: 'movie:wikidata:Q910006',
      title_zh_cn: '关于那座在暴雨夜晚突然消失于海岸线尽头的旧灯塔与漫长返乡之路的完整记录',
      title_en: null,
      poster_url: null,
    },
    year: 2023,
  },
  {
    item: { item_key: 'movie:wikidata:Q910007', title: 'Silent Quarter', score: 0.79, evidence: ['惊悚'] },
    display: { item_key: 'movie:wikidata:Q910007', title_zh_cn: '寂静街区', title_en: 'Silent Quarter', poster_url: null },
    year: null,
  },
  {
    item: { item_key: 'movie:wikidata:Q910008', title: 'Red Lantern Run', score: 0.77, evidence: ['动作'], minutes: 110 },
    display: { item_key: 'movie:wikidata:Q910008', title_zh_cn: '红灯奔行', title_en: 'Red Lantern Run', poster_url: null },
    year: 2005,
  },
  {
    item: { item_key: 'movie:wikidata:Q910009', title: 'Paper Almanac', score: 0.75, evidence: [] },
    year: null,
  },
  {
    item: { item_key: 'movie:wikidata:Q910010', title: 'Winter Waltz', score: 0.74, evidence: ['恋爱', '喜剧'], minutes: 94 },
    display: { item_key: 'movie:wikidata:Q910010', title_zh_cn: '冬日圆舞曲', title_en: 'Winter Waltz', poster_url: null },
    year: 2019,
  },
  {
    item: { item_key: 'movie:wikidata:Q910011', title: 'Synthetic Poster', score: 0.72, evidence: ['奇幻'], minutes: 102 },
    display: { item_key: 'movie:wikidata:Q910011', title_zh_cn: '合成海报示例', title_en: 'Synthetic Poster', poster_url: '/synthetic-poster.svg' },
    year: 2024,
  },
  {
    item: { item_key: 'movie:wikidata:Q910012', title: 'Broken Poster Fallback', score: 0.7, evidence: ['恐怖'], minutes: 99 },
    display: { item_key: 'movie:wikidata:Q910012', title_zh_cn: '破图降级示例', title_en: 'Broken Poster Fallback', poster_url: '/missing-poster.svg' },
    year: 1979,
  },
];

describe('Phase 2.7A — Typographic Poster Card System', () => {
  it('generates at least 3 distinct layouts deterministically from item_key only', () => {
    const seenLayouts = new Set<PosterVariant>();
    for (let i = 1; i <= 20; i += 1) {
      const key = `movie:wikidata:Q9100${String(i).padStart(2, '0')}`;
      const specA = resolvePosterSpec({ itemKey: key, tags: ['科幻'], releaseYear: 2020 });
      const specB = resolvePosterSpec({ itemKey: key, tags: ['科幻'], releaseYear: 2020 });
      expect(specA).toEqual(specB);
      seenLayouts.add(specA.variant);
    }
    expect(seenLayouts.size).toBeGreaterThanOrEqual(4);

    // Changing locale or title never alters layout/palette/offsets when item_key & tags are stable
    expect(buildPosterMonogram('片名待补', true)).toBeNull();
    expect(buildPosterMonogram('Title unavailable', true)).toBeNull();
    expect(buildPosterMonogram('Echoes of Glass', false)).toBe('EO');
    expect(buildPosterMonogram('玻璃回声', false)).toBe('玻');
    expect(formatDecade(1998)).toBe('1990s');
    expect(formatDecade(null)).toBeNull();
    expect(formatDecade(undefined)).toBeNull();
  });

  it('renders all 12 synthetic fixture cards cleanly in both zh-CN and en without leaking item_key or fake metadata', () => {
    const { unmount: unmountZh } = render(
      <I18nProvider initialLocale="zh-CN">
        <div className="cards-layout--movie" data-testid="grid-12">
          {SYNTHETIC_TWELVE_MOVIES.map((entry, idx) => (
            <RecommendationCard
              key={entry.item.item_key}
              item={entry.item}
              rank={idx + 1}
              domain="movie"
              metadata={entry.year ? { release_year: entry.year } : null}
              displayEntry={entry.display}
              snapshotId="snap-27a"
              busy={false}
              isSaved={false}
              isLiked={false}
              onFeedback={vi.fn()}
              onOpenDetail={vi.fn()}
            />
          ))}
        </div>
      </I18nProvider>,
    );

    const grid = screen.getByTestId('grid-12');
    // Confirmed double-missing card renders localized placeholder and NO fake monogram text inside poster
    const untitledCard = within(grid).getByTestId('rec-card-movie:wikidata:Q910004');
    expect(within(untitledCard).getByRole('heading', { name: '片名待补' })).toBeInTheDocument();
    expect(within(untitledCard).getByTestId('poster-placeholder')).toHaveClass('tp-card--untitled');
    expect(within(untitledCard).getByTestId('poster-placeholder')).not.toHaveTextContent(/^[片TU]$/);

    // Phase 5 policy: raw Wikidata QID / item_key must NOT be visible in user-facing UI.
    expect(untitledCard).not.toHaveTextContent(/movie:wikidata:Q910004/);
    expect(untitledCard).toHaveAttribute('data-item-key', 'movie:wikidata:Q910004');

    // Record exact layouts before switching locale & changing rank
    const layoutBefore = within(grid)
      .getByTestId('rec-card-movie:wikidata:Q910001')
      .querySelector('[data-poster-layout]')
      ?.getAttribute('data-poster-layout');

    // Broken poster falls back cleanly without leaving broken <img>
    const brokenCard = within(grid).getByTestId('rec-card-movie:wikidata:Q910012');
    const brokenImg = within(brokenCard).getByTestId('poster-image');
    fireEvent.error(brokenImg);
    expect(within(brokenCard).queryByTestId('poster-image')).not.toBeInTheDocument();
    expect(within(brokenCard).getByTestId('poster-placeholder')).toHaveAttribute(
      'data-variant',
      'editorial-movie',
    );

    // Unmount and remount in English with reversed rank order — item_key layout MUST NOT change!
    unmountZh();
    const { unmount: unmountEn } = render(
      <I18nProvider initialLocale="en">
        <div className="cards-layout--movie" data-testid="grid-12-en">
          {[...SYNTHETIC_TWELVE_MOVIES].reverse().map((entry, idx) => (
            <RecommendationCard
              key={entry.item.item_key}
              item={entry.item}
              rank={idx + 1}
              domain="movie"
              metadata={entry.year ? { release_year: entry.year } : null}
              displayEntry={entry.display}
              snapshotId="snap-27a"
              busy={false}
              isSaved={false}
              isLiked={false}
              onFeedback={vi.fn()}
              onOpenDetail={vi.fn()}
            />
          ))}
        </div>
      </I18nProvider>,
    );

    const gridEn = screen.getByTestId('grid-12-en');
    const layoutAfter = within(gridEn)
      .getByTestId('rec-card-movie:wikidata:Q910001')
      .querySelector('[data-poster-layout]')
      ?.getAttribute('data-poster-layout');
    expect(layoutAfter).toBe(layoutBefore);
    expect(within(gridEn).getByRole('heading', { name: 'Title unavailable' })).toBeInTheDocument();
    unmountEn();
  });

  it('uses the same deterministic Typographic Poster layout inside ItemDetailDrawer', () => {
    const movie = SYNTHETIC_TWELVE_MOVIES[0];
    const cardSpec = resolvePosterSpec({
      itemKey: movie.item.item_key,
      tags: movie.item.evidence,
      releaseYear: movie.year,
    });

    render(
      <I18nProvider initialLocale="en">
        <ItemDetailDrawer
          item={movie.item}
          metadata={movie.year ? { release_year: movie.year } : null}
          displayEntry={movie.display}
          filters={{ domain: 'movie', themes: [] }}
          snapshotId="snap-detail"
          busy={false}
          isSaved={false}
          isLiked={false}
          onClose={vi.fn()}
          onFeedback={vi.fn()}
          onUndoEvent={vi.fn()}
        />
      </I18nProvider>,
    );

    const drawer = screen.getByTestId('item-detail-drawer');
    const poster = within(drawer).getByTestId('poster-placeholder');
    expect(poster).toHaveAttribute('data-poster-layout', cardSpec.variant);
    expect(poster).toHaveAttribute('data-palette', cardSpec.palette.key);
    expect(within(drawer).getByRole('heading', { name: 'Echoes of Glass' })).toBeInTheDocument();
  });
});
