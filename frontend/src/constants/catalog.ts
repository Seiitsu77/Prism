import type { Domain } from '../types/contract';

/**
 * Centralized Chinese genre/theme vocabulary supported by the backend assistant
 * (see docs/agent/wikidata-adapter-handoff.md).
 * Update this single module once Codex delivers the final normalized mapping.
 */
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

/** Movie-relevant genres displayed prominently in the Movie filter bar. */
export const MOVIE_PROMINENT_THEMES: readonly string[] = [
  '心理博弈',
  '悬疑',
  '推理',
  '科幻',
  '奇幻',
  '冒险',
  '犯罪',
  '喜剧',
  '恋爱',
  '恐怖',
  '历史',
  '战争',
  '音乐',
];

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

export function getProminentThemes(domain: Domain): readonly string[] {
  return domain === 'movie' ? MOVIE_PROMINENT_THEMES : ANIME_PROMINENT_THEMES;
}

export function getSecondaryThemes(domain: Domain): readonly string[] {
  const prominent = new Set(getProminentThemes(domain));
  return AVAILABLE_THEMES.filter((theme) => !prominent.has(theme));
}
