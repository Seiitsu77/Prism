import { useEffect, useId, useState } from 'react';
import type { Domain } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import { sanitizePosterUrl } from '../presentation/mediaMetadata';
import {
  resolveGenrePalette,
} from '../presentation/genrePalette';
import { useI18n } from '../i18n/I18nContext';
import { TypographicPoster } from './TypographicPoster';

interface ItemArtworkProps {
  /** Stable identifier for deterministic Typographic Poster generation (Phase 2.7A). */
  itemKey?: string;
  /** True when both localized title fields are confirmed missing (null/null). */
  isMissingTitle?: boolean;
  posterUrl?: MediaPresentationMetadata['poster_url'];
  posterAlt?: MediaPresentationMetadata['poster_alt'];
  posterKind?: MediaPresentationMetadata['poster_kind'];
  domain: Domain;
  title: string;
  /** Optional actual genre/evidence tags for deterministic poster-free palette (never fabricated). */
  tags?: readonly string[];
  /** Optional actual release year displayed as editorial watermark ONLY when available. */
  releaseYear?: number | null;
  /** Optional actual runtime in minutes displayed ONLY when available. */
  runtimeMinutes?: number | null;
  /** Optional compact mode for small thumbnails (e.g. dialogs or onboarding seeds). */
  compact?: boolean;
}

/**
 * Reusable media artwork component supporting:
 * 1. Future approved poster URLs (https:// or same-origin relative only) with error fallback
 * 2. Original local synthetic SVG artwork (mock mode only)
 * 3. Deterministic 2:3 Typographic Poster Cards for Movies without poster URLs
 * 4. Minimal placeholder for Anime when no artwork is provided
 * No direct TMDB calls, scraping, fabricated metadata, or copyrighted assets.
 */
export function ItemArtwork({
  itemKey,
  isMissingTitle = false,
  posterUrl,
  posterAlt,
  posterKind,
  domain,
  title,
  tags = [],
  releaseYear = null,
  runtimeMinutes = null,
  compact = false,
}: ItemArtworkProps) {
  const { t } = useI18n();
  const safeUrl = sanitizePosterUrl(posterUrl);
  const [imgFailed, setImgFailed] = useState(false);
  const uid = useId().replace(/:/g, '');

  useEffect(() => {
    setImgFailed(false);
  }, [safeUrl]);

  if (safeUrl && !imgFailed) {
    return (
      <img
        src={safeUrl}
        alt={posterAlt?.trim() || t.card.posterAlt(title)}
        className="poster-image"
        loading="lazy"
        decoding="async"
        data-testid="poster-image"
        onError={() => setImgFailed(true)}
      />
    );
  }

  if (posterKind === 'origami') {
    return (
      <svg
        viewBox="0 0 400 300"
        preserveAspectRatio="xMidYMid slice"
        role="img"
        aria-label={t.card.posterAlt(title)}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id={`art-maze-bg-${uid}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#07121a" />
            <stop offset="55%" stopColor="#0c1d28" />
            <stop offset="100%" stopColor="#121722" />
          </linearGradient>
          <radialGradient id={`art-maze-glow-${uid}`} cx="56%" cy="44%" r="54%">
            <stop offset="0%" stopColor="#31e5ff" stopOpacity="0.3" />
            <stop offset="58%" stopColor="#ffc2ee" stopOpacity="0.14" />
            <stop offset="100%" stopColor="#ffc2ee" stopOpacity="0" />
          </radialGradient>
          <linearGradient id={`art-maze-edge-${uid}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#31e5ff" />
            <stop offset="100%" stopColor="#ffc2ee" />
          </linearGradient>
        </defs>
        <rect width="400" height="300" fill={`url(#art-maze-bg-${uid})`} />
        <rect width="400" height="300" fill={`url(#art-maze-glow-${uid})`} />
        <g stroke={`url(#art-maze-edge-${uid})`} strokeWidth="1.15" fill="none" opacity="0.56">
          <rect x="82" y="42" width="236" height="216" rx="14" transform="rotate(-7 200 150)" />
          <rect x="112" y="68" width="176" height="164" rx="10" transform="rotate(6 200 150)" />
          <rect x="142" y="94" width="116" height="112" rx="8" transform="rotate(-12 200 150)" />
          <rect x="168" y="118" width="64" height="64" rx="6" transform="rotate(18 200 150)" />
        </g>
        <polygon points="200,32 292,150 200,192" fill="#31e5ff" fillOpacity="0.12" stroke="#31e5ff" strokeOpacity="0.38" />
        <polygon points="200,32 108,150 200,192" fill="#ffc2ee" fillOpacity="0.1" stroke="#ffc2ee" strokeOpacity="0.32" />
        <polygon points="108,150 200,268 200,192" fill="#ffc2ee" fillOpacity="0.08" stroke="#ffc2ee" strokeOpacity="0.24" />
        <polygon points="292,150 200,268 200,192" fill="#31e5ff" fillOpacity="0.08" />
        <line x1="0" y1="224" x2="400" y2="76" stroke="#eaf8fb" strokeOpacity="0.28" strokeWidth="1.2" />
        <circle cx="200" cy="150" r="3.5" fill="#eaf8fb" />
        <circle cx="200" cy="150" r="13" fill="none" stroke="#31e5ff" strokeOpacity="0.48" />
      </svg>
    );
  }

  if (posterKind === 'staircase') {
    return (
      <svg
        viewBox="0 0 420 260"
        preserveAspectRatio="xMidYMid slice"
        role="img"
        aria-label={t.card.posterAlt(title)}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id={`art-step-bg-${uid}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#071117" />
            <stop offset="56%" stopColor="#0c1f2b" />
            <stop offset="100%" stopColor="#09131c" />
          </linearGradient>
          <radialGradient id={`art-step-beam-${uid}`} cx="76%" cy="28%" r="62%">
            <stop offset="0%" stopColor="#6dfaff" stopOpacity="0.28" />
            <stop offset="44%" stopColor="#0088af" stopOpacity="0.18" />
            <stop offset="100%" stopColor="#0088af" stopOpacity="0" />
          </radialGradient>
          <linearGradient id={`art-step-line-${uid}`} x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor="#0088af" stopOpacity="0.35" />
            <stop offset="58%" stopColor="#0088af" stopOpacity="0.82" />
            <stop offset="100%" stopColor="#6dfaff" />
          </linearGradient>
        </defs>
        <rect width="420" height="260" fill={`url(#art-step-bg-${uid})`} />
        <rect width="420" height="260" fill={`url(#art-step-beam-${uid})`} />
        <line x1="0" y1="78" x2="420" y2="78" stroke="#6dfaff" strokeOpacity="0.24" strokeWidth="1.4" />
        <ellipse cx="305" cy="78" rx="92" ry="8" fill="#0088af" fillOpacity="0.22" />
        {[0, 1, 2, 3, 4, 5, 6].map((idx) => {
          const x = 44 + idx * 44;
          const y = 216 - idx * 22;
          const alpha = 0.2 + idx * 0.09;
          return (
            <g key={idx}>
              <rect
                x={x}
                y={y}
                width="62"
                height={260 - y}
                fill={idx === 6 ? '#0088af' : '#6dfaff'}
                fillOpacity={idx === 6 ? 0.28 : alpha * 0.16}
                stroke={`url(#art-step-line-${uid})`}
                strokeOpacity={0.28 + idx * 0.09}
                strokeWidth="1"
              />
              <line
                x1={x}
                y1={y}
                x2={x + 62}
                y2={y}
                stroke="#6dfaff"
                strokeOpacity={0.28 + idx * 0.09}
                strokeWidth="1.4"
              />
            </g>
          );
        })}
        <circle cx="306" cy="78" r="24" fill="none" stroke="#6dfaff" strokeOpacity="0.45" strokeWidth="1.1" />
        <text
          x="306"
          y="85"
          textAnchor="middle"
          fill="#e7fafc"
          fontSize="17"
          fontWeight="700"
          fontFamily="JetBrains Mono, Consolas, monospace"
          opacity="0.9"
        >
          07
        </text>
      </svg>
    );
  }

  if (posterKind === 'chess') {
    return (
      <svg
        viewBox="0 0 420 260"
        preserveAspectRatio="xMidYMid slice"
        role="img"
        aria-label={t.card.posterAlt(title)}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id={`art-chess-bg-${uid}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#071219" />
            <stop offset="52%" stopColor="#0d222e" />
            <stop offset="100%" stopColor="#081018" />
          </linearGradient>
          <radialGradient id={`art-chess-sun-${uid}`} cx="50%" cy="46%" r="48%">
            <stop offset="0%" stopColor="#6dfaff" stopOpacity="0.32" />
            <stop offset="40%" stopColor="#0088af" stopOpacity="0.18" />
            <stop offset="100%" stopColor="#0088af" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect width="420" height="260" fill={`url(#art-chess-bg-${uid})`} />
        <rect width="420" height="260" fill={`url(#art-chess-sun-${uid})`} />
        <circle cx="210" cy="116" r="46" fill="rgba(109,250,255,0.08)" stroke="#6dfaff" strokeOpacity="0.38" strokeWidth="1.1" />
        <line x1="0" y1="120" x2="420" y2="120" stroke="#6dfaff" strokeOpacity="0.34" strokeWidth="1.1" />
        <g stroke="#0088af" strokeOpacity="0.38" strokeWidth="1">
          {[-260, -180, -110, -50, 0, 50, 110, 180, 260].map((offset) => (
            <line key={offset} x1="210" y1="120" x2={210 + offset * 1.35} y2="260" />
          ))}
          {[132, 148, 168, 194, 224, 256].map((y, idx) => (
            <line key={y} x1="0" y1={y} x2="420" y2={y} strokeOpacity={0.16 + idx * 0.08} />
          ))}
        </g>
        <polygon points="154,196 170,134 186,196" fill="#08141b" stroke="#6dfaff" strokeOpacity="0.6" strokeWidth="1.15" />
        <polygon points="236,204 256,112 276,204" fill="#0b1e29" stroke="#0088af" strokeOpacity="0.88" strokeWidth="1.3" />
        <circle cx="256" cy="103" r="5.5" fill="#6dfaff" fillOpacity="0.85" />
      </svg>
    );
  }

  // Deterministic 2:3 Typographic Poster Card for Movies without real poster URL
  if (domain === 'movie') {
    return (
      <TypographicPoster
        itemKey={itemKey || title}
        title={title}
        isMissingTitle={isMissingTitle}
        tags={tags}
        releaseYear={releaseYear}
        runtimeMinutes={runtimeMinutes}
        compact={compact}
      />
    );
  }

  // Minimal placeholder for Anime when no artwork is provided
  const palette = resolveGenrePalette(tags, 'anime', title);
  const gradId = `poster-placeholder-anime-${uid}`;

  return (
    <div
      className="poster-placeholder"
      role="img"
      aria-label={`${title} ${t.card.noPoster}`}
      data-testid="poster-placeholder"
      style={{
        background: `linear-gradient(155deg, ${palette.bgStart} 0%, ${palette.bgEnd} 100%)`,
      }}
    >
      <svg width="36" height="36" viewBox="0 0 32 32" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="4" y1="6" x2="28" y2="26" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor={palette.accent} stopOpacity="0.55" />
            <stop offset="100%" stopColor={palette.secondary} stopOpacity="0.45" />
          </linearGradient>
        </defs>
        <path
          d="M16 5 L26 25 H6 Z"
          fill="none"
          stroke={`url(#${gradId})`}
          strokeWidth="1.4"
          strokeLinejoin="round"
        />
      </svg>
      <span className="poster-placeholder-label">{t.card.noPoster}</span>
    </div>
  );
}
