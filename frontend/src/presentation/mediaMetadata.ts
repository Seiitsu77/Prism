import type { Filters, Item } from '../types/contract';
import type {
  GroundedExplanationLine,
  MediaPresentationMetadata,
  MetadataProvider,
} from '../types/presentation';

/**
 * Synthetic frontend-only presentation metadata for local mock/demo exploration.
 * STRICTLY separate from the v2 backend API contract and never applied in HTTP mode.
 * All titles, descriptions, years, and genres are fictional synthetic copy.
 */
const SYNTHETIC_PRESENTATION_METADATA: Readonly<Record<string, MediaPresentationMetadata>> = {
  'anime:demo:2': {
    localized_title: '纸上迷宫',
    original_title: 'Paper Labyrinth',
    release_year: 2024,
    release_label: '2024 年秋季',
    description:
      '一份没有署名的折叠手稿把几位推理社成员引入封闭的纸上推演游戏。每一轮规则都会在午夜重写，必须在有限步数内识破他人的真实意图。（合成演示简介）',
    genres: ['悬疑', '剧情'],
    themes: ['心理博弈'],
    series_info: '原创季番 · 已完结',
    poster_kind: 'origami',
    metadata_source: '合成演示数据',
    metadata_attribution: '本地虚构演示元数据，非真实外部片库数据',
  },
  'movie:demo:1': {
    localized_title: '倒数第七步',
    original_title: 'The Seventh Step Back',
    release_year: 2025,
    release_label: '2025 年',
    runtime_minutes: 100,
    description:
      '一场看似普通的夜间审讯在倒计时第 70 分钟出现关键反转。双方在信息极不对称的密闭空间中重新推演七步之前的每一个选择。（合成演示简介）',
    genres: ['悬疑', '惊悚'],
    themes: ['心理博弈'],
    poster_kind: 'staircase',
    metadata_source: '合成演示数据',
    metadata_attribution: '本地虚构演示元数据，非真实外部片库数据',
  },
  'movie:demo:2': {
    localized_title: '弈局尽头',
    original_title: 'End of the Gambit',
    release_year: 2023,
    release_label: '2023 年',
    runtime_minutes: 112,
    description:
      '昔日对弈搭档在停摆的剧院重逢，用一盘未完成的残局复盘多年前的失约。棋盘之外的每一次试探都在改写结局。（合成演示简介）',
    genres: ['剧情', '悬疑'],
    themes: ['心理博弈'],
    poster_kind: 'chess',
    metadata_source: '合成演示数据',
    metadata_attribution: '本地虚构演示元数据，非真实外部片库数据',
  },
};

/**
 * Explicit allowlist of approved remote poster hosts.
 * Empty by default: unapproved remote images MUST NOT load, even over HTTPS.
 */
export const APPROVED_POSTER_HOSTS: readonly string[] = [];

/**
 * Only permit safe same-origin relative image paths ("/...") or explicitly
 * allowlisted approved HTTPS hosts. Rejects all unapproved remote URLs,
 * protocol-relative URLs, insecure HTTP, javascript:, and data: URLs.
 */
export function sanitizePosterUrl(rawUrl: string | null | undefined): string | null {
  if (!rawUrl) return null;
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;
  if (trimmed.startsWith('/') && !trimmed.startsWith('//') && !trimmed.startsWith('/\\')) {
    return trimmed;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== 'https:') return null;
    if (APPROVED_POSTER_HOSTS.length === 0) return null;
    return APPROVED_POSTER_HOSTS.includes(parsed.hostname.toLowerCase())
      ? parsed.toString()
      : null;
  } catch {
    return null;
  }
}

/**
 * Resolve display title pair without fabricating missing values.
 */
export function resolveDisplayTitles(
  item: Item,
  metadata: MediaPresentationMetadata | null,
): { primaryTitle: string; originalTitle: string | null } {
  const localized = metadata?.localized_title?.trim();
  const primaryTitle = localized || item.title;
  const rawOriginal = metadata?.original_title?.trim() ?? null;
  const originalTitle =
    rawOriginal && rawOriginal !== primaryTitle ? rawOriginal : null;
  return { primaryTitle, originalTitle };
}

/**
 * Resolve runtime in minutes, preferring the authoritative server item.minutes field.
 */
export function resolveRuntimeMinutes(
  item: Item,
  metadata: MediaPresentationMetadata | null,
): number | null {
  if (item.minutes != null && Number.isFinite(item.minutes)) {
    return item.minutes;
  }
  if (metadata?.runtime_minutes != null && Number.isFinite(metadata.runtime_minutes)) {
    return metadata.runtime_minutes;
  }
  return null;
}

export const syntheticMockMetadataProvider: MetadataProvider = (item: Item) => {
  return SYNTHETIC_PRESENTATION_METADATA[item.item_key] ?? null;
};

/**
 * Grounded explanation builder for "Why Prism recommended this".
 * Uses ONLY actual recommendation evidence, item length, and active filters.
 * Never fabricates AI claims, ratings, or percentages.
 */
import type { Locale } from './bilingualTitles';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';

export function buildGroundedExplanations(
  item: Item,
  filters: Filters,
  metadata: MediaPresentationMetadata | null,
  locale: Locale = 'zh-CN',
): GroundedExplanationLine[] {
  const lines: GroundedExplanationLine[] = [];
  const isEn = locale === 'en';
  const sep = isEn ? ', ' : '、';

  if (item.evidence.length > 0) {
    const renderedEvidence = item.evidence.map((e) => translateTheme(e, locale)).join(sep);
    lines.push({
      id: 'evidence-match',
      label: isEn ? 'Related tags' : '相关标签',
      text: isEn
        ? `Returned tags for this item: ${renderedEvidence} (may reflect active filters rather than personalized ranking).`
        : `服务端返回的相关标签：${renderedEvidence}（可能仅来自当前筛选条件，不单独代表个性化因果）。`,
    });
  }

  if (filters.themes.length > 0) {
    const matchedThemes = filters.themes.filter(
      (t) => item.evidence.includes(t) || (metadata?.themes?.includes(t) ?? false),
    );
    if (matchedThemes.length > 0) {
      const rendered = matchedThemes.map((t) => translateTheme(t, locale)).join(sep);
      lines.push({
        id: 'theme-filter',
        label: isEn ? 'Theme filter' : '主题筛选',
        text: isEn
          ? `Matches your active shared theme filter: ${rendered}.`
          : `符合你当前保留的共享主题「${rendered}」。`,
      });
    }
  }

  if (metadata?.genres && metadata.genres.length > 0) {
    const matchedGenres = metadata.genres.filter(
      (g) => item.evidence.includes(g) || filters.themes.includes(g),
    );
    if (matchedGenres.length > 0) {
      const rendered = matchedGenres.map((g) => translateTheme(g, locale)).join(sep);
      lines.push({
        id: 'genre-match',
        label: isEn ? 'Genre match' : '类型匹配',
        text: isEn
          ? `Includes genre ${rendered}, matching current related tags or active filters.`
          : `作品类型包含「${rendered}」，与当前相关标签或筛选主题一致。`,
      });
    }
  }

  if (filters.domain === 'anime' && item.episodes != null) {
    if (filters.max_episodes != null && item.episodes <= filters.max_episodes) {
      lines.push({
        id: 'episode-limit',
        label: isEn ? 'Episodes' : '集数范围',
        text: isEn
          ? `${formatEpisodes(item.episodes, locale)}, within your limit (≤ ${filters.max_episodes}).`
          : `全 ${item.episodes} 集，位于当前集数上限（不超过 ${filters.max_episodes} 集）内。`,
      });
    } else {
      lines.push({
        id: 'episode-info',
        label: isEn ? 'Episodes' : '集数信息',
        text: isEn
          ? `Server returned ${formatEpisodes(item.episodes, locale)}.`
          : `服务端返回该动漫为 ${item.episodes} 集。`,
      });
    }
  }

  if (filters.domain === 'movie' && item.minutes != null) {
    if (filters.max_minutes != null && item.minutes <= filters.max_minutes) {
      lines.push({
        id: 'minute-limit',
        label: isEn ? 'Runtime' : '片长范围',
        text: isEn
          ? `${formatMinutes(item.minutes, locale)}, within your limit (≤ ${filters.max_minutes} min).`
          : `片长 ${item.minutes} 分钟，位于当前片长上限（不超过 ${filters.max_minutes} 分钟）内。`,
      });
    } else {
      lines.push({
        id: 'minute-info',
        label: isEn ? 'Runtime' : '片长信息',
        text: isEn
          ? `Server returned a runtime of ${formatMinutes(item.minutes, locale)}.`
          : `服务端返回该电影片长为 ${item.minutes} 分钟。`,
      });
    }
  }

  if (lines.length === 0) {
    lines.push({
      id: 'fallback',
      label: isEn ? 'Note' : '说明',
      text: isEn
        ? 'No extra evidence fields were returned. Showing server order as provided, not personal preference.'
        : '当前响应未包含额外的证据字段，仅按服务端返回顺序展示，不代表个人偏好。',
    });
  }

  return lines;
}

/**
 * Safely merge unique tag lists without inventing values.
 */
export function uniqueTags(...lists: Array<readonly string[] | undefined>): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const list of lists) {
    if (!list) continue;
    for (const raw of list) {
      const value = raw.trim();
      if (!value || seen.has(value)) continue;
      seen.add(value);
      out.push(value);
    }
  }
  return out;
}
