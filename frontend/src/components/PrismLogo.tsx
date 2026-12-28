import { useId } from 'react';
import type { Domain } from '../types/contract';
import { useTheme, type ThemeMode } from '../theme/ThemeContext';

interface PrismLogoProps {
  domain: Domain;
  theme?: ThemeMode;
  size?: number;
}

/**
 * Phase 6 Isometric Folded-Glass Prism mark (Option A).
 * Adapts dynamically to both domain (movie / anime) and theme (dark / light).
 */
export function PrismLogo({ domain, theme: themeOverride, size = 24 }: PrismLogoProps) {
  const { theme: ctxTheme } = useTheme();
  const theme = themeOverride ?? ctxTheme;
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '');

  const palette =
    domain === 'anime'
      ? theme === 'light'
        ? {
            spec: '#ffffff',
            hi: '#f062bd',
            mid: '#00b4d8',
            lo: '#007ca3',
            deep: '#5b42a6',
            ridge: 'rgba(255,255,255,0.92)',
            rim: 'rgba(23,26,43,0.16)',
          }
        : {
            spec: '#fff4fc',
            hi: '#ffc2ee',
            mid: '#79cfff',
            lo: '#31e5ff',
            deep: '#246f99',
            ridge: 'rgba(255,255,255,0.82)',
            rim: 'rgba(255,255,255,0.32)',
          }
      : theme === 'light'
        ? {
            spec: '#fffaf0',
            hi: '#E9EEB9',
            mid: '#ED9874',
            lo: '#cf643c',
            deep: '#7c3219',
            ridge: 'rgba(255,255,255,0.9)',
            rim: 'rgba(56,28,14,0.18)',
          }
        : {
            spec: '#fff8ec',
            hi: '#E9EEB9',
            mid: '#f0ab86',
            lo: '#ED9874',
            deep: '#782f16',
            ridge: 'rgba(255,255,255,0.8)',
            rim: 'rgba(255,236,214,0.34)',
          };

  const idLeft = `prism-l-${uid}`;
  const idRight = `prism-r-${uid}`;
  const idBase = `prism-b-${uid}`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      className="prism-logo-svg"
      data-domain={domain}
      data-theme={theme}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={idLeft} x1="12" y1="8" x2="36" y2="54" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={palette.spec} stopOpacity="0.96" />
          <stop offset="46%" stopColor={palette.hi} />
          <stop offset="100%" stopColor={palette.lo} />
        </linearGradient>
        <linearGradient id={idRight} x1="32" y1="10" x2="54" y2="52" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={palette.hi} stopOpacity="0.92" />
          <stop offset="56%" stopColor={palette.mid} stopOpacity="0.78" />
          <stop offset="100%" stopColor={palette.deep} stopOpacity="0.94" />
        </linearGradient>
        <linearGradient id={idBase} x1="10" y1="42" x2="54" y2="52" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={palette.lo} stopOpacity="0.96" />
          <stop offset="55%" stopColor={palette.hi} stopOpacity="0.72" />
          <stop offset="100%" stopColor={palette.spec} stopOpacity="0.9" />
        </linearGradient>
      </defs>
      <path d="M32 6 L10 47 L32 39 Z" fill={`url(#${idLeft})`} />
      <path d="M32 6 L54 47 L32 39 Z" fill={`url(#${idRight})`} />
      <path d="M10 47 L32 39 L54 47 L32 57 Z" fill={`url(#${idBase})`} />
      <path d="M32 6 L32 39" stroke={palette.ridge} strokeWidth="1.35" strokeLinecap="round" />
      <path d="M10 47 L32 39 L54 47" stroke={palette.ridge} strokeOpacity="0.52" strokeWidth="0.95" strokeLinejoin="round" />
      <path d="M32 6 L54 47 L32 57 L10 47 Z" stroke={palette.rim} strokeWidth="1" strokeLinejoin="round" />
    </svg>
  );
}
