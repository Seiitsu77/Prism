/**
 * Deterministic Typographic Poster Card generator (Phase 2.7A).
 * - Derives composition, geometry offsets, and fallback tone strictly from stable `item_key`.
 * - Never changes on refresh, locale switch, or rank change.
 * - Uses ONLY real provided genre/year/runtime tags; never fabricates facts.
 * - Curated matte film-print pigments inspired by Letterboxd / Criterion / Apple TV / Spotify.
 */

export type PosterVariant = 'orbital' | 'cutblock' | 'bookplate' | 'stripe';

export interface PosterPalette {
  key: string;
  bg: string;
  surface: string;
  accent: string;
  ink: string;
  inkMuted: string;
  line: string;
}

export interface PosterSpec {
  variant: PosterVariant;
  palette: PosterPalette;
  seed: number;
  shiftX: number;
  shiftY: number;
  flip: boolean;
  decadeLabel: string | null;
}

const VARIANTS: readonly PosterVariant[] = ['orbital', 'cutblock', 'bookplate', 'stripe'];

/** Phase 5 calm matte cinema pigments aligned strictly with #0088af / #6dfaff & #31e5ff / #ffc2ee. */
const GENRE_PALETTES: Readonly<Record<string, PosterPalette>> = {
  剧情: {
    key: 'drama-slate',
    bg: '#0d151d',
    surface: '#162430',
    accent: '#7db9c9',
    ink: '#ebf2f5',
    inkMuted: 'rgba(235, 242, 245, 0.62)',
    line: 'rgba(125, 185, 201, 0.3)',
  },
  喜剧: {
    key: 'comedy-cyan',
    bg: '#0b171f',
    surface: '#132a37',
    accent: '#6dfaff',
    ink: '#ecf7f8',
    inkMuted: 'rgba(236, 247, 248, 0.64)',
    line: 'rgba(109, 250, 255, 0.3)',
  },
  纪录: {
    key: 'doc-petrol',
    bg: '#0b171c',
    surface: '#142932',
    accent: '#5fb4c4',
    ink: '#e8f1f3',
    inkMuted: 'rgba(232, 241, 243, 0.62)',
    line: 'rgba(95, 180, 196, 0.3)',
  },
  恐怖: {
    key: 'horror-abyss',
    bg: '#0b0e14',
    surface: '#151c26',
    accent: '#7e93a6',
    ink: '#e8edf2',
    inkMuted: 'rgba(232, 237, 242, 0.58)',
    line: 'rgba(126, 147, 166, 0.28)',
  },
  动作: {
    key: 'action-teal',
    bg: '#09151d',
    surface: '#112937',
    accent: '#0088af',
    ink: '#e8f3f7',
    inkMuted: 'rgba(232, 243, 247, 0.62)',
    line: 'rgba(0, 136, 175, 0.38)',
  },
  冒险: {
    key: 'adventure-lagoon',
    bg: '#0a171c',
    surface: '#132b34',
    accent: '#48b8c4',
    ink: '#e9f3f4',
    inkMuted: 'rgba(233, 243, 244, 0.62)',
    line: 'rgba(72, 184, 196, 0.3)',
  },
  奇幻: {
    key: 'fantasy-aurora',
    bg: '#0e141f',
    surface: '#192436',
    accent: '#ffc2ee',
    ink: '#f1eef5',
    inkMuted: 'rgba(241, 238, 245, 0.62)',
    line: 'rgba(255, 194, 238, 0.28)',
  },
  犯罪: {
    key: 'crime-slate',
    bg: '#0c1219',
    surface: '#16212c',
    accent: '#549fb5',
    ink: '#eaeff2',
    inkMuted: 'rgba(234, 239, 242, 0.6)',
    line: 'rgba(84, 159, 181, 0.3)',
  },
  恋爱: {
    key: 'romance-blush',
    bg: '#11121c',
    surface: '#1e2030',
    accent: '#ffc2ee',
    ink: '#f4eef3',
    inkMuted: 'rgba(244, 238, 243, 0.62)',
    line: 'rgba(255, 194, 238, 0.3)',
  },
  科幻: {
    key: 'scifi-cobalt',
    bg: '#08151f',
    surface: '#10293b',
    accent: '#6dfaff',
    ink: '#e7f5f7',
    inkMuted: 'rgba(231, 245, 247, 0.62)',
    line: 'rgba(109, 250, 255, 0.3)',
  },
  历史: {
    key: 'history-mist',
    bg: '#0c141b',
    surface: '#16232e',
    accent: '#78aebc',
    ink: '#ebf0f3',
    inkMuted: 'rgba(235, 240, 243, 0.62)',
    line: 'rgba(120, 174, 188, 0.3)',
  },
  战争: {
    key: 'war-steel',
    bg: '#0b1117',
    surface: '#152029',
    accent: '#6f99a9',
    ink: '#e8eef0',
    inkMuted: 'rgba(232, 238, 240, 0.6)',
    line: 'rgba(111, 153, 169, 0.28)',
  },
  惊悚: {
    key: 'thriller-graphite',
    bg: '#0c1118',
    surface: '#151e2a',
    accent: '#6da1b5',
    ink: '#e8eef2',
    inkMuted: 'rgba(232, 238, 242, 0.6)',
    line: 'rgba(109, 161, 181, 0.28)',
  },
  悬疑: {
    key: 'mystery-midnight',
    bg: '#0b121c',
    surface: '#142233',
    accent: '#31e5ff',
    ink: '#e8f1f5',
    inkMuted: 'rgba(232, 241, 245, 0.6)',
    line: 'rgba(49, 229, 255, 0.26)',
  },
  心理博弈: {
    key: 'mindgame-prism',
    bg: '#0a141d',
    surface: '#122534',
    accent: '#31e5ff',
    ink: '#eaf3f6',
    inkMuted: 'rgba(234, 243, 246, 0.62)',
    line: 'rgba(49, 229, 255, 0.3)',
  },
  推理: {
    key: 'detective-steel',
    bg: '#0a141f',
    surface: '#132638',
    accent: '#6dfaff',
    ink: '#e7f2f6',
    inkMuted: 'rgba(231, 242, 246, 0.62)',
    line: 'rgba(109, 250, 255, 0.28)',
  },
};

/** Archival cool-dark neutral palettes used when a film has no genre/evidence metadata yet. */
const NEUTRAL_PALETTES: readonly PosterPalette[] = [
  {
    key: 'neutral-obsidian',
    bg: '#0c1218',
    surface: '#15202b',
    accent: '#6dfaff',
    ink: '#ebf1f4',
    inkMuted: 'rgba(235, 241, 244, 0.58)',
    line: 'rgba(109, 250, 255, 0.2)',
  },
  {
    key: 'neutral-slate',
    bg: '#0b141c',
    surface: '#142330',
    accent: '#0088af',
    ink: '#e8f0f4',
    inkMuted: 'rgba(232, 240, 244, 0.58)',
    line: 'rgba(0, 136, 175, 0.28)',
  },
  {
    key: 'neutral-petrol',
    bg: '#0a151a',
    surface: '#13252d',
    accent: '#7db5c4',
    ink: '#eaf1f3',
    inkMuted: 'rgba(234, 241, 243, 0.58)',
    line: 'rgba(125, 181, 196, 0.24)',
  },
  {
    key: 'neutral-deep',
    bg: '#0d131a',
    surface: '#18232f',
    accent: '#8cb3c2',
    ink: '#edf2f5',
    inkMuted: 'rgba(237, 242, 245, 0.58)',
    line: 'rgba(140, 179, 194, 0.22)',
  },
  {
    key: 'neutral-mist',
    bg: '#101820',
    surface: '#1b2835',
    accent: '#6dfaff',
    ink: '#eef4f7',
    inkMuted: 'rgba(238, 244, 247, 0.6)',
    line: 'rgba(109, 250, 255, 0.22)',
  },
];

/** Stable 32-bit FNV-1a hash — identical across reloads, locales, and browsers. */
export function hashItemKey(key: string): number {
  let h = 2166136261;
  for (let i = 0; i < key.length; i += 1) {
    h ^= key.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

/** Slightly warm or cool archival paper accent by real release decade (never fabricated). */
export function formatDecade(releaseYear?: number | null): string | null {
  if (releaseYear == null || !Number.isInteger(releaseYear) || releaseYear < 1880 || releaseYear > 2100) {
    return null;
  }
  const decade = Math.floor(releaseYear / 10) * 10;
  return `${decade}s`;
}

/**
 * Derive a deterministic Unicode-safe monogram from the display title.
 * Returns null when titles are confirmed missing so placeholders never display "片" or "TU".
 */
export function buildPosterMonogram(title: string, isMissingTitle?: boolean): string | null {
  if (isMissingTitle) return null;
  const trimmed = title.trim();
  if (!trimmed) return null;
  const cleaned = trimmed.replace(/^[^\p{L}\p{N}]+/u, '') || trimmed;
  if (/^\p{Script=Latin}/u.test(cleaned)) {
    const words = cleaned.split(/\s+/).filter(Boolean);
    const letters = words
      .slice(0, 2)
      .map((w) => Array.from(w)[0]?.toLocaleUpperCase() ?? '')
      .join('');
    return letters || null;
  }
  return Array.from(cleaned)[0] ?? null;
}

/**
 * Compute deterministic editorial poster spec strictly from `item_key` and real available fields.
 */
export function resolvePosterSpec(input: {
  itemKey: string;
  tags?: readonly string[];
  releaseYear?: number | null;
}): PosterSpec {
  const seed = hashItemKey(input.itemKey);
  const variant = VARIANTS[seed % VARIANTS.length];

  let palette: PosterPalette | undefined;
  if (input.tags) {
    for (const raw of input.tags) {
      const term = raw.trim();
      if (term && GENRE_PALETTES[term]) {
        palette = GENRE_PALETTES[term];
        break;
      }
    }
  }
  if (!palette) {
    palette = NEUTRAL_PALETTES[(seed >>> 4) % NEUTRAL_PALETTES.length];
  }

  return {
    variant,
    palette,
    seed,
    shiftX: ((seed >>> 8) % 21) - 10, // -10 .. +10
    shiftY: ((seed >>> 13) % 17) - 8, // -8 .. +8
    flip: ((seed >>> 18) & 1) === 1,
    decadeLabel: formatDecade(input.releaseYear),
  };
}
