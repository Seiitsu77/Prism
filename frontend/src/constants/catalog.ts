import type { Domain } from '../types/contract';

/**
 * Centralized Chinese genre/theme vocabulary.
 * - Movie prioritizes the 13 target genres for the real 5,000-movie catalog (Phase 2.4D).
 * - Anime preserves its original 18-term vocabulary unchanged.
 * Update this single module after formal vocabulary review completes.
 */
export const MOVIE_TARGET_GENRES: readonly string[] = [
  '剧情',
  '喜剧',
  '纪录',
  '恐怖',
  '动作',
  '冒险',
  '奇幻',
  '犯罪',
  '恋爱',
  '科幻',
  '历史',
  '战争',
  '惊悚',
];

/** Preserved Anime vocabulary (Phase 2.4B). */
export const AVAILABLE_THEMES: readonly string[] = [
  '心理博弈',
  '悬疑',
  '推理',
  '科幻',
  '奇幻',
  '冒险',
  '热血',
  '治愈',
  '恋爱',
  '喜剧',
  '日常',
  '校园',
  '运动',
  '音乐',
  '历史',
  '战争',
  '犯罪',
  '恐怖',
];

/** Movie-relevant target genres displayed prominently in the Movie filter bar. */
export const MOVIE_PROMINENT_THEMES: readonly string[] = MOVIE_TARGET_GENRES;

/** Anime-relevant themes displayed prominently in the Anime filter bar. */
export const ANIME_PROMINENT_THEMES: readonly string[] = [
  '心理博弈',
  '悬疑',
  '推理',
  '科幻',
  '奇幻',
  '冒险',
  '热血',
  '治愈',
  '恋爱',
  '喜剧',
  '日常',
  '校园',
];

const MOVIE_ALL_THEMES: readonly string[] = Array.from(
  new Set([...MOVIE_TARGET_GENRES, ...AVAILABLE_THEMES]),
);

export function getProminentThemes(domain: Domain): readonly string[] {
  return domain === 'movie' ? MOVIE_PROMINENT_THEMES : ANIME_PROMINENT_THEMES;
}

export function getSecondaryThemes(domain: Domain): readonly string[] {
  const source = domain === 'movie' ? MOVIE_ALL_THEMES : AVAILABLE_THEMES;
  const prominent = new Set(getProminentThemes(domain));
  return source.filter((theme) => !prominent.has(theme));
}
