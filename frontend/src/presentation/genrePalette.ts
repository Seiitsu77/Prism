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

const PALETTE_BY_TERM: Readonly<Record<string, Omit<GenrePalette, 'angleDeg'>>> = {
  心理博弈: {
    key: 'mindgame',
    bgStart: '#14100a',
    bgMid: '#18182e',
    bgEnd: '#0d1424',
    accent: '#f59e0b',
    secondary: '#818cf8',
    glow: 'rgba(245, 158, 11, 0.28)',
    motif: 'prism',
  },
  剧情: {
    key: 'drama',
    bgStart: '#16131c',
    bgMid: '#211b2a',
    bgEnd: '#101420',
    accent: '#e2c799',
    secondary: '#94a3b8',
    glow: 'rgba(226, 199, 153, 0.22)',
    motif: 'horizon',
  },
  纪录: {
    key: 'documentary',
    bgStart: '#10171a',
    bgMid: '#192429',
    bgEnd: '#111521',
    accent: '#67e8f9',
    secondary: '#cbd5e1',
    glow: 'rgba(103, 232, 249, 0.2)',
    motif: 'grid',
  },
  动作: {
    key: 'action-movie',
    bgStart: '#1d100c',
    bgMid: '#291716',
    bgEnd: '#111424',
    accent: '#fb923c',
    secondary: '#f59e0b',
    glow: 'rgba(251, 146, 60, 0.28)',
    motif: 'diagonal',
  },
  惊悚: {
    key: 'thriller',
    bgStart: '#111018',
    bgMid: '#1b1626',
    bgEnd: '#0b0e18',
    accent: '#a78bfa',
    secondary: '#fb7185',
    glow: 'rgba(167, 139, 250, 0.24)',
    motif: 'aperture',
  },
  悬疑: {
    key: 'mystery',
    bgStart: '#0f1322',
    bgMid: '#1a1a2e',
    bgEnd: '#140f19',
    accent: '#94a3b8',
    secondary: '#f59e0b',
    glow: 'rgba(245, 158, 11, 0.22)',
    motif: 'aperture',
  },
  推理: {
    key: 'detective',
    bgStart: '#0e1626',
    bgMid: '#162038',
    bgEnd: '#131320',
    accent: '#38bdf8',
    secondary: '#fde68a',
    glow: 'rgba(56, 189, 248, 0.22)',
    motif: 'grid',
  },
  犯罪: {
    key: 'crime',
    bgStart: '#140e12',
    bgMid: '#1c1724',
    bgEnd: '#0d121d',
    accent: '#fb7185',
    secondary: '#f59e0b',
    glow: 'rgba(251, 113, 133, 0.22)',
    motif: 'diagonal',
  },
  科幻: {
    key: 'scifi',
    bgStart: '#091426',
    bgMid: '#11223d',
    bgEnd: '#191438',
    accent: '#38bdf8',
    secondary: '#a78bfa',
    glow: 'rgba(56, 189, 248, 0.28)',
    motif: 'orbits',
  },
  奇幻: {
    key: 'fantasy',
    bgStart: '#16112c',
    bgMid: '#24183b',
    bgEnd: '#11162a',
    accent: '#c084fc',
    secondary: '#fde68a',
    glow: 'rgba(192, 132, 252, 0.26)',
    motif: 'horizon',
  },
  冒险: {
    key: 'adventure',
    bgStart: '#14150e',
    bgMid: '#1c2426',
    bgEnd: '#0e1726',
    accent: '#34d399',
    secondary: '#fbbf24',
    glow: 'rgba(52, 211, 153, 0.22)',
    motif: 'diagonal',
  },
  恐怖: {
    key: 'horror',
    bgStart: '#160b0e',
    bgMid: '#21111a',
    bgEnd: '#0b0e18',
    accent: '#f43f5e',
    secondary: '#94a3b8',
    glow: 'rgba(244, 63, 94, 0.24)',
    motif: 'aperture',
  },
  恋爱: {
    key: 'romance',
    bgStart: '#1f1120',
    bgMid: '#271728',
    bgEnd: '#14162b',
    accent: '#f472b6',
    secondary: '#fde68a',
    glow: 'rgba(244, 114, 182, 0.25)',
    motif: 'horizon',
  },
  治愈: {
    key: 'healing',
    bgStart: '#0f1c1d',
    bgMid: '#16262a',
    bgEnd: '#13192c',
    accent: '#5eead4',
    secondary: '#fde68a',
    glow: 'rgba(94, 234, 212, 0.22)',
    motif: 'horizon',
  },
  喜剧: {
    key: 'comedy',
    bgStart: '#1d150a',
    bgMid: '#261b12',
    bgEnd: '#16162b',
    accent: '#fbbf24',
    secondary: '#fb923c',
    glow: 'rgba(251, 191, 36, 0.26)',
    motif: 'diagonal',
  },
  音乐: {
    key: 'music',
    bgStart: '#141028',
    bgMid: '#22173a',
    bgEnd: '#1a1122',
    accent: '#f472b6',
    secondary: '#38bdf8',
    glow: 'rgba(129, 140, 248, 0.26)',
    motif: 'orbits',
  },
  历史: {
    key: 'history',
    bgStart: '#1b140d',
    bgMid: '#241c18',
    bgEnd: '#141522',
    accent: '#d97706',
    secondary: '#e5e7eb',
    glow: 'rgba(217, 119, 6, 0.22)',
    motif: 'grid',
  },
  战争: {
    key: 'war',
    bgStart: '#141412',
    bgMid: '#1f1c1a',
    bgEnd: '#10141f',
    accent: '#b45309',
    secondary: '#94a3b8',
    glow: 'rgba(180, 83, 9, 0.22)',
    motif: 'diagonal',
  },
  热血: {
    key: 'action',
    bgStart: '#1f100b',
    bgMid: '#2b1615',
    bgEnd: '#141226',
    accent: '#fb923c',
    secondary: '#fb7185',
    glow: 'rgba(251, 146, 60, 0.26)',
    motif: 'diagonal',
  },
  日常: {
    key: 'slice',
    bgStart: '#101824',
    bgMid: '#1a2433',
    bgEnd: '#191b2b',
    accent: '#7dd3fc',
    secondary: '#fde68a',
    glow: 'rgba(125, 211, 252, 0.2)',
    motif: 'grid',
  },
  校园: {
    key: 'school',
    bgStart: '#0d1929',
    bgMid: '#17283d',
    bgEnd: '#171930',
    accent: '#38bdf8',
    secondary: '#f9a8d4',
    glow: 'rgba(56, 189, 248, 0.22)',
    motif: 'horizon',
  },
  运动: {
    key: 'sports',
    bgStart: '#0d191b',
    bgMid: '#14262b',
    bgEnd: '#12182b',
    accent: '#34d399',
    secondary: '#38bdf8',
    glow: 'rgba(52, 211, 153, 0.24)',
    motif: 'diagonal',
  },
};

const DEFAULT_MOVIE_PALETTE: Omit<GenrePalette, 'angleDeg'> = {
  key: 'cinema-neutral',
  bgStart: '#161217',
  bgMid: '#18182a',
  bgEnd: '#0f1320',
  accent: '#f59e0b',
  secondary: '#818cf8',
  glow: 'rgba(245, 158, 11, 0.18)',
  motif: 'prism',
};

const DEFAULT_ANIME_PALETTE: Omit<GenrePalette, 'angleDeg'> = {
  key: 'anime-neutral',
  bgStart: '#0d1526',
  bgMid: '#12182e',
  bgEnd: '#16142c',
  accent: '#38bdf8',
  secondary: '#a78bfa',
  glow: 'rgba(56, 189, 248, 0.2)',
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
