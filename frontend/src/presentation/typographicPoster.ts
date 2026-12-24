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

/** Calm matte archival pigment sets indexed by real Chinese genre/theme vocabulary. */
const GENRE_PALETTES: Readonly<Record<string, PosterPalette>> = {
  剧情: {
    key: 'drama-ochre',
    bg: '#1c1916',
    surface: '#2b2520',
    accent: '#c8a675',
    ink: '#f1ece2',
    inkMuted: 'rgba(241, 236, 226, 0.62)',
    line: 'rgba(200, 166, 117, 0.34)',
  },
  喜剧: {
    key: 'comedy-mustard',
    bg: '#211c12',
    surface: '#332917',
    accent: '#d6a449',
    ink: '#f5f0e6',
    inkMuted: 'rgba(245, 240, 230, 0.64)',
    line: 'rgba(214, 164, 73, 0.36)',
  },
  纪录: {
    key: 'doc-petrol',
    bg: '#141e22',
    surface: '#203239',
    accent: '#78aeb8',
    ink: '#e8eff0',
    inkMuted: 'rgba(232, 239, 240, 0.62)',
    line: 'rgba(120, 174, 184, 0.32)',
  },
  恐怖: {
    key: 'horror-oxblood',
    bg: '#1e1214',
    surface: '#341b1f',
    accent: '#b85c63',
    ink: '#efe8e7',
    inkMuted: 'rgba(239, 232, 231, 0.6)',
    line: 'rgba(184, 92, 99, 0.36)',
  },
  动作: {
    key: 'action-terracotta',
    bg: '#211511',
    surface: '#3a2219',
    accent: '#cf744c',
    ink: '#f3ece7',
    inkMuted: 'rgba(243, 236, 231, 0.62)',
    line: 'rgba(207, 116, 76, 0.36)',
  },
  冒险: {
    key: 'adventure-moss',
    bg: '#151d18',
    surface: '#233128',
    accent: '#7ea583',
    ink: '#eaece8',
    inkMuted: 'rgba(234, 236, 232, 0.62)',
    line: 'rgba(126, 165, 131, 0.34)',
  },
  奇幻: {
    key: 'fantasy-plum',
    bg: '#1c1622',
    surface: '#2f243b',
    accent: '#a991c7',
    ink: '#eeeaf2',
    inkMuted: 'rgba(238, 234, 242, 0.62)',
    line: 'rgba(169, 145, 199, 0.32)',
  },
  犯罪: {
    key: 'crime-slate',
    bg: '#16171d',
    surface: '#252732',
    accent: '#b8685c',
    ink: '#ecebe9',
    inkMuted: 'rgba(236, 235, 233, 0.6)',
    line: 'rgba(184, 104, 92, 0.34)',
  },
  恋爱: {
    key: 'romance-rose',
    bg: '#22171b',
    surface: '#37232a',
    accent: '#cc8a92',
    ink: '#f4ecef',
    inkMuted: 'rgba(244, 236, 239, 0.62)',
    line: 'rgba(204, 138, 146, 0.34)',
  },
  科幻: {
    key: 'scifi-cobalt',
    bg: '#121923',
    surface: '#1d2b3e',
    accent: '#6f9ec4',
    ink: '#e7edf4',
    inkMuted: 'rgba(231, 237, 244, 0.62)',
    line: 'rgba(111, 158, 196, 0.34)',
  },
  历史: {
    key: 'history-sepia',
    bg: '#1f1913',
    surface: '#33281d',
    accent: '#b9935c',
    ink: '#f2ece1',
    inkMuted: 'rgba(242, 236, 225, 0.62)',
    line: 'rgba(185, 147, 92, 0.35)',
  },
  战争: {
    key: 'war-olive',
    bg: '#1a1a16',
    surface: '#2c2c24',
    accent: '#a29568',
    ink: '#eceae2',
    inkMuted: 'rgba(236, 234, 226, 0.6)',
    line: 'rgba(162, 149, 104, 0.34)',
  },
  惊悚: {
    key: 'thriller-graphite',
    bg: '#14151a',
    surface: '#22242e',
    accent: '#8f96ad',
    ink: '#e9ebf0',
    inkMuted: 'rgba(233, 235, 240, 0.6)',
    line: 'rgba(143, 150, 173, 0.32)',
  },
  悬疑: {
    key: 'mystery-midnight',
    bg: '#141720',
    surface: '#212737',
    accent: '#9fa8ba',
    ink: '#eaecf1',
    inkMuted: 'rgba(234, 236, 241, 0.6)',
    line: 'rgba(159, 168, 186, 0.32)',
  },
  心理博弈: {
    key: 'mindgame-amber',
    bg: '#191612',
    surface: '#2a241c',
    accent: '#c99b56',
    ink: '#f1ece2',
    inkMuted: 'rgba(241, 236, 226, 0.62)',
    line: 'rgba(201, 155, 86, 0.34)',
  },
  推理: {
    key: 'detective-steel',
    bg: '#141b24',
    surface: '#212e3d',
    accent: '#7ea2bf',
    ink: '#e8eef3',
    inkMuted: 'rgba(232, 238, 243, 0.62)',
    line: 'rgba(126, 162, 191, 0.34)',
  },
};

/** Archival neutral palettes used when a film has no genre/evidence metadata yet. */
const NEUTRAL_PALETTES: readonly PosterPalette[] = [
  {
    key: 'neutral-charcoal',
    bg: '#18191c',
    surface: '#26282e',
    accent: '#b8b2a6',
    ink: '#eeece6',
    inkMuted: 'rgba(238, 236, 230, 0.58)',
    line: 'rgba(184, 178, 166, 0.28)',
  },
  {
    key: 'neutral-indigo',
    bg: '#151923',
    surface: '#222838',
    accent: '#9aa7c0',
    ink: '#e9ecf2',
    inkMuted: 'rgba(233, 236, 242, 0.58)',
    line: 'rgba(154, 167, 192, 0.28)',
  },
  {
    key: 'neutral-umber',
    bg: '#1e1916',
    surface: '#302823',
    accent: '#bfa691',
    ink: '#f1ece6',
    inkMuted: 'rgba(241, 236, 230, 0.58)',
    line: 'rgba(191, 166, 145, 0.28)',
  },
  {
    key: 'neutral-pine',
    bg: '#151c19',
    surface: '#222d28',
    accent: '#97ab9f',
    ink: '#eaeeeb',
    inkMuted: 'rgba(234, 238, 235, 0.58)',
    line: 'rgba(151, 171, 159, 0.28)',
  },
  {
    key: 'neutral-paper',
    bg: '#e8e2d5',
    surface: '#d9d0be',
    accent: '#8a3d30',
    ink: '#1f1c18',
    inkMuted: 'rgba(31, 28, 24, 0.62)',
    line: 'rgba(31, 28, 24, 0.22)',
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
