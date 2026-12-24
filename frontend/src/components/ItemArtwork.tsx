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
            <stop offset="0%" stopColor="#091322" />
            <stop offset="55%" stopColor="#121833" />
            <stop offset="100%" stopColor="#201433" />
          </linearGradient>
          <radialGradient id={`art-maze-glow-${uid}`} cx="56%" cy="44%" r="54%">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.34" />
            <stop offset="55%" stopColor="#a78bfa" stopOpacity="0.18" />
            <stop offset="100%" stopColor="#f472b6" stopOpacity="0" />
          </radialGradient>
          <linearGradient id={`art-maze-edge-${uid}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#38bdf8" />
            <stop offset="55%" stopColor="#a78bfa" />
            <stop offset="100%" stopColor="#f472b6" />
          </linearGradient>
        </defs>
        <rect width="400" height="300" fill={`url(#art-maze-bg-${uid})`} />
        <rect width="400" height="300" fill={`url(#art-maze-glow-${uid})`} />
        <g stroke={`url(#art-maze-edge-${uid})`} strokeWidth="1.15" fill="none" opacity="0.58">
          <rect x="82" y="42" width="236" height="216" rx="14" transform="rotate(-7 200 150)" />
          <rect x="112" y="68" width="176" height="164" rx="10" transform="rotate(6 200 150)" />
          <rect x="142" y="94" width="116" height="112" rx="8" transform="rotate(-12 200 150)" />
          <rect x="168" y="118" width="64" height="64" rx="6" transform="rotate(18 200 150)" />
        </g>
        <polygon points="200,32 292,150 200,192" fill="#38bdf8" fillOpacity="0.13" stroke="#7dd3fc" strokeOpacity="0.36" />
        <polygon points="200,32 108,150 200,192" fill="#a78bfa" fillOpacity="0.14" stroke="#c4b5fd" strokeOpacity="0.36" />
        <polygon points="108,150 200,268 200,192" fill="#f472b6" fillOpacity="0.09" stroke="#f9a8d4" strokeOpacity="0.28" />
        <polygon points="292,150 200,268 200,192" fill="#38bdf8" fillOpacity="0.08" />
        <line x1="0" y1="224" x2="400" y2="76" stroke="#e0f2fe" strokeOpacity="0.3" strokeWidth="1.2" />
        <circle cx="200" cy="150" r="3.5" fill="#f0f9ff" />
        <circle cx="200" cy="150" r="13" fill="none" stroke="#38bdf8" strokeOpacity="0.48" />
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
            <stop offset="0%" stopColor="#140e07" />
            <stop offset="56%" stopColor="#161426" />
            <stop offset="100%" stopColor="#0e122b" />
          </linearGradient>
          <radialGradient id={`art-step-beam-${uid}`} cx="76%" cy="28%" r="62%">
            <stop offset="0%" stopColor="#fde68a" stopOpacity="0.38" />
            <stop offset="40%" stopColor="#f59e0b" stopOpacity="0.2" />
            <stop offset="100%" stopColor="#818cf8" stopOpacity="0" />
          </radialGradient>
          <linearGradient id={`art-step-line-${uid}`} x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor="#818cf8" stopOpacity="0.3" />
            <stop offset="55%" stopColor="#f59e0b" stopOpacity="0.82" />
            <stop offset="100%" stopColor="#fde68a" />
          </linearGradient>
        </defs>
        <rect width="420" height="260" fill={`url(#art-step-bg-${uid})`} />
        <rect width="420" height="260" fill={`url(#art-step-beam-${uid})`} />
        <line x1="0" y1="78" x2="420" y2="78" stroke="#fde68a" strokeOpacity="0.28" strokeWidth="1.4" />
        <ellipse cx="305" cy="78" rx="92" ry="8" fill="#f59e0b" fillOpacity="0.16" />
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
                fill={idx === 6 ? '#f59e0b' : '#fde68a'}
                fillOpacity={idx === 6 ? 0.24 : alpha * 0.2}
                stroke={`url(#art-step-line-${uid})`}
                strokeOpacity={0.28 + idx * 0.09}
                strokeWidth="1"
              />
              <line
                x1={x}
                y1={y}
                x2={x + 62}
                y2={y}
                stroke="#fde68a"
                strokeOpacity={0.32 + idx * 0.09}
                strokeWidth="1.4"
              />
            </g>
          );
        })}
        <circle cx="306" cy="78" r="24" fill="none" stroke="#fde68a" strokeOpacity="0.45" strokeWidth="1.1" />
        <text
          x="306"
          y="85"
          textAnchor="middle"
          fill="#fef3c7"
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
            <stop offset="0%" stopColor="#0e1026" />
            <stop offset="50%" stopColor="#1b1830" />
            <stop offset="100%" stopColor="#171007" />
          </linearGradient>
          <radialGradient id={`art-chess-sun-${uid}`} cx="50%" cy="46%" r="48%">
            <stop offset="0%" stopColor="#fde68a" stopOpacity="0.42" />
            <stop offset="35%" stopColor="#f59e0b" stopOpacity="0.18" />
            <stop offset="100%" stopColor="#818cf8" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect width="420" height="260" fill={`url(#art-chess-bg-${uid})`} />
        <rect width="420" height="260" fill={`url(#art-chess-sun-${uid})`} />
        <circle cx="210" cy="116" r="46" fill="rgba(253,230,138,0.1)" stroke="#fde68a" strokeOpacity="0.4" strokeWidth="1.1" />
        <line x1="0" y1="120" x2="420" y2="120" stroke="#fde68a" strokeOpacity="0.38" strokeWidth="1.1" />
        <g stroke="#f59e0b" strokeOpacity="0.3" strokeWidth="1">
          {[-260, -180, -110, -50, 0, 50, 110, 180, 260].map((offset) => (
            <line key={offset} x1="210" y1="120" x2={210 + offset * 1.35} y2="260" />
          ))}
          {[132, 148, 168, 194, 224, 256].map((y, idx) => (
            <line key={y} x1="0" y1={y} x2="420" y2={y} strokeOpacity={0.16 + idx * 0.08} />
          ))}
        </g>
        <polygon points="154,196 170,134 186,196" fill="#0d1022" stroke="#fde68a" strokeOpacity="0.65" strokeWidth="1.15" />
        <polygon points="236,204 256,112 276,204" fill="#1b1409" stroke="#f59e0b" strokeOpacity="0.8" strokeWidth="1.3" />
        <circle cx="256" cy="103" r="5.5" fill="#fde68a" fillOpacity="0.82" />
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
