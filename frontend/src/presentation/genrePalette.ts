import type { Domain } from '../types/contract';

export type GeometricMotif = 'prism' | 'orbits' | 'grid' | 'aperture' | 'horizon' | 'diagonal';

export interface GenrePalette {
  key: string;
  bgStart: string;
  bgMid: string;
  bgEnd: string;
  accent: string;
  secondary: string;
  glow: string;
  motif: GeometricMotif;
  angleDeg: number;
}

/**
 * Phase 5 restrained dark cinema palette.
 * Eliminates legacy amber, orange, brown, and mismatched gold tones.
 * Anchored around Movie (#0088af / #6dfaff) and Anime (#31e5ff / #ffc2ee).
 */
const PALETTE_BY_TERM: Readonly<Record<string, Omit<GenrePalette, 'angleDeg'>>> = {
  心理博弈: {
    key: 'mindgame',
    bgStart: '#0b141c',
    bgMid: '#11222e',
    bgEnd: '#091017',
    accent: '#31e5ff',
    secondary: '#ffc2ee',
    glow: 'rgba(49, 229, 255, 0.2)',
    motif: 'prism',
  },
  剧情: {
    key: 'drama',
    bgStart: '#0d141b',
    bgMid: '#16222c',
    bgEnd: '#090f15',
    accent: '#7db9c9',
    secondary: '#a4b7c4',
    glow: 'rgba(125, 185, 201, 0.16)',
    motif: 'horizon',
  },
  纪录: {
    key: 'documentary',
    bgStart: '#0a151b',
    bgMid: '#11242d',
    bgEnd: '#081015',
    accent: '#6dfaff',
    secondary: '#93b9c4',
    glow: 'rgba(109, 250, 255, 0.18)',
    motif: 'grid',
  },
  动作: {
    key: 'action-movie',
    bgStart: '#0a161d',
    bgMid: '#102935',
    bgEnd: '#081016',
    accent: '#0088af',
    secondary: '#6dfaff',
    glow: 'rgba(0, 136, 175, 0.22)',
    motif: 'diagonal',
  },
  惊悚: {
    key: 'thriller',
    bgStart: '#0c1118',
    bgMid: '#161f2b',
    bgEnd: '#080c12',
    accent: '#6ba2b5',
    secondary: '#94a9b8',
    glow: 'rgba(107, 162, 181, 0.16)',
    motif: 'aperture',
  },
  悬疑: {
    key: 'mystery',
    bgStart: '#0b121b',
    bgMid: '#13202e',
    bgEnd: '#080d14',
    accent: '#59a6bd',
    secondary: '#31e5ff',
    glow: 'rgba(89, 166, 189, 0.18)',
    motif: 'aperture',
  },
  推理: {
    key: 'detective',
    bgStart: '#0a141d',
    bgMid: '#122434',
    bgEnd: '#080f16',
    accent: '#31e5ff',
    secondary: '#95c9d8',
    glow: 'rgba(49, 229, 255, 0.18)',
    motif: 'grid',
  },
  犯罪: {
    key: 'crime',
    bgStart: '#0c1319',
    bgMid: '#16212b',
    bgEnd: '#080d12',
    accent: '#4d9eb5',
    secondary: '#6dfaff',
    glow: 'rgba(77, 158, 181, 0.16)',
    motif: 'diagonal',
  },
  科幻: {
    key: 'scifi',
    bgStart: '#08151d',
    bgMid: '#0e2838',
    bgEnd: '#071018',
    accent: '#6dfaff',
    secondary: '#0088af',
    glow: 'rgba(109, 250, 255, 0.22)',
    motif: 'orbits',
  },
  奇幻: {
    key: 'fantasy',
    bgStart: '#0d131d',
    bgMid: '#162333',
    bgEnd: '#0a1019',
    accent: '#ffc2ee',
    secondary: '#31e5ff',
    glow: 'rgba(255, 194, 238, 0.16)',
    motif: 'horizon',
  },
  冒险: {
    key: 'adventure',
    bgStart: '#0a161b',
    bgMid: '#122930',
    bgEnd: '#081116',
    accent: '#4ab8c4',
    secondary: '#6dfaff',
    glow: 'rgba(74, 184, 196, 0.18)',
    motif: 'diagonal',
  },
  恐怖: {
    key: 'horror',
    bgStart: '#0c0f15',
    bgMid: '#171d26',
    bgEnd: '#07090e',
    accent: '#7d8fa0',
    secondary: '#0088af',
    glow: 'rgba(125, 143, 160, 0.15)',
    motif: 'aperture',
  },
  恋爱: {
    key: 'romance',
    bgStart: '#12121b',
    bgMid: '#1e1c29',
    bgEnd: '#0a0f16',
    accent: '#ffc2ee',
    secondary: '#8bd8e8',
    glow: 'rgba(255, 194, 238, 0.18)',
    motif: 'horizon',
  },
  治愈: {
    key: 'healing',
    bgStart: '#0a161c',
    bgMid: '#132730',
    bgEnd: '#091218',
    accent: '#6dfaff',
    secondary: '#ffc2ee',
    glow: 'rgba(109, 250, 255, 0.16)',
    motif: 'horizon',
  },
  喜剧: {
    key: 'comedy',
    bgStart: '#0b161e',
    bgMid: '#132a36',
    bgEnd: '#091219',
    accent: '#6dfaff',
    secondary: '#31e5ff',
    glow: 'rgba(109, 250, 255, 0.18)',
    motif: 'diagonal',
  },
  音乐: {
    key: 'music',
    bgStart: '#0f131c',
    bgMid: '#192231',
    bgEnd: '#090e16',
    accent: '#ffc2ee',
    secondary: '#31e5ff',
    glow: 'rgba(255, 194, 238, 0.18)',
    motif: 'orbits',
  },
  历史: {
    key: 'history',
    bgStart: '#0c1319',
    bgMid: '#16212a',
    bgEnd: '#080e13',
    accent: '#78aebc',
    secondary: '#adc5cc',
    glow: 'rgba(120, 174, 188, 0.16)',
    motif: 'grid',
  },
  战争: {
    key: 'war',
    bgStart: '#0b1116',
    bgMid: '#151f27',
    bgEnd: '#080c10',
    accent: '#7098a8',
    secondary: '#9bb3bd',
    glow: 'rgba(112, 152, 168, 0.15)',
    motif: 'diagonal',
  },
  热血: {
    key: 'action',
    bgStart: '#0b151e',
    bgMid: '#132635',
    bgEnd: '#081018',
    accent: '#31e5ff',
    secondary: '#ffc2ee',
    glow: 'rgba(49, 229, 255, 0.2)',
    motif: 'diagonal',
  },
  日常: {
    key: 'slice',
    bgStart: '#0a141c',
    bgMid: '#132431',
    bgEnd: '#091018',
    accent: '#7fdcf2',
    secondary: '#ffc2ee',
    glow: 'rgba(127, 220, 242, 0.16)',
    motif: 'grid',
  },
  校园: {
    key: 'school',
    bgStart: '#0a151f',
    bgMid: '#122637',
    bgEnd: '#081019',
    accent: '#31e5ff',
    secondary: '#ffc2ee',
    glow: 'rgba(49, 229, 255, 0.18)',
    motif: 'horizon',
  },
  运动: {
    key: 'sports',
    bgStart: '#09161b',
    bgMid: '#112a33',
    bgEnd: '#081116',
    accent: '#31e5ff',
    secondary: '#6dfaff',
    glow: 'rgba(49, 229, 255, 0.18)',
    motif: 'diagonal',
  },
};

const DEFAULT_MOVIE_PALETTE: Omit<GenrePalette, 'angleDeg'> = {
  key: 'cinema-neutral',
  bgStart: '#09131a',
  bgMid: '#0f212d',
  bgEnd: '#070e14',
  accent: '#0088af',
  secondary: '#6dfaff',
  glow: 'rgba(0, 136, 175, 0.16)',
  motif: 'prism',
};

const DEFAULT_ANIME_PALETTE: Omit<GenrePalette, 'angleDeg'> = {
  key: 'anime-neutral',
  bgStart: '#0a141d',
  bgMid: '#122332',
  bgEnd: '#091018',
  accent: '#31e5ff',
  secondary: '#ffc2ee',
  glow: 'rgba(49, 229, 255, 0.18)',
  motif: 'prism',
};

function hashText(input: string): number {
  let hash = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

/**
 * Resolve a deterministic editorial color palette for poster-free cards
 * strictly from actual server-provided genres/evidence tags (never fabricating tags).
 */
export function resolveGenrePalette(
  tags: readonly string[],
  domain: Domain,
  seedTitle: string,
): GenrePalette {
  let matched: Omit<GenrePalette, 'angleDeg'> | undefined;
  for (const raw of tags) {
    const trimmed = raw.trim();
    if (trimmed && PALETTE_BY_TERM[trimmed]) {
      matched = PALETTE_BY_TERM[trimmed];
      break;
    }
  }
  const base = matched ?? (domain === 'movie' ? DEFAULT_MOVIE_PALETTE : DEFAULT_ANIME_PALETTE);
  const angleDeg = 112 + (hashText(seedTitle) % 52);
  return { ...base, angleDeg };
}
