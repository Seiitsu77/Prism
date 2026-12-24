import { useEffect, useId, useState } from 'react';
import type { Domain } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import { sanitizePosterUrl } from '../presentation/mediaMetadata';
import {
  resolveGenrePalette,
  type GeometricMotif,
} from '../presentation/genrePalette';
import { useI18n } from '../i18n/I18nContext';
import { formatMinutes, translateTheme } from '../i18n/messages';

interface ItemArtworkProps {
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

function EditorialMotif({
  motif,
  accent,
  secondary,
  gradId,
}: {
  motif: GeometricMotif;
  accent: string;
  secondary: string;
  gradId: string;
}) {
  if (motif === 'orbits') {
    return (
      <svg className="cinema-plate-svg" viewBox="0 0 420 260" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={accent} stopOpacity="0.48" />
            <stop offset="100%" stopColor={secondary} stopOpacity="0.16" />
          </linearGradient>
        </defs>
        <ellipse cx="304" cy="112" rx="140" ry="64" transform="rotate(-14 304 112)" fill="none" stroke={`url(#${gradId})`} strokeWidth="1.2" />
        <ellipse cx="304" cy="112" rx="92" ry="42" transform="rotate(18 304 112)" fill="none" stroke={secondary} strokeOpacity="0.28" strokeWidth="1" />
        <circle cx="304" cy="112" r="24" fill={accent} fillOpacity="0.12" stroke={accent} strokeOpacity="0.45" strokeWidth="1" />
        <circle cx="234" cy="70" r="3" fill={secondary} fillOpacity="0.7" />
      </svg>
    );
  }

  if (motif === 'grid') {
    return (
      <svg className="cinema-plate-svg" viewBox="0 0 420 260" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={accent} stopOpacity="0.34" />
            <stop offset="100%" stopColor={secondary} stopOpacity="0.06" />
          </linearGradient>
        </defs>
        {[80, 140, 200, 260, 320, 380].map((x) => (
          <line key={x} x1={x} y1="0" x2={x - 36} y2="260" stroke={`url(#${gradId})`} strokeWidth="0.9" />
        ))}
        {[48, 96, 144, 192, 240].map((y) => (
          <line key={y} x1="0" y1={y} x2="420" y2={y} stroke={accent} strokeOpacity="0.14" strokeWidth="0.9" />
        ))}
        <rect x="268" y="48" width="96" height="96" fill={accent} fillOpacity="0.08" stroke={secondary} strokeOpacity="0.32" strokeWidth="1" />
      </svg>
    );
  }

  if (motif === 'aperture') {
    return (
      <svg className="cinema-plate-svg" viewBox="0 0 420 260" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={accent} stopOpacity="0.45" />
            <stop offset="100%" stopColor={secondary} stopOpacity="0.1" />
          </linearGradient>
        </defs>
        <circle cx="316" cy="118" r="118" fill="none" stroke={`url(#${gradId})`} strokeWidth="1.2" />
        <circle cx="316" cy="118" r="82" fill="none" stroke={secondary} strokeOpacity="0.22" strokeWidth="1" strokeDasharray="6 6" />
        <circle cx="316" cy="118" r="46" fill={accent} fillOpacity="0.08" stroke={accent} strokeOpacity="0.4" strokeWidth="1.1" />
        <line x1="0" y1="118" x2="420" y2="118" stroke={secondary} strokeOpacity="0.18" strokeWidth="1" />
      </svg>
    );
  }

  if (motif === 'horizon') {
    return (
      <svg className="cinema-plate-svg" viewBox="0 0 420 260" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor={accent} stopOpacity="0" />
            <stop offset="55%" stopColor={accent} stopOpacity="0.52" />
            <stop offset="100%" stopColor={secondary} stopOpacity="0.28" />
          </linearGradient>
        </defs>
        <path d="M0 162 Q 160 112 420 154" fill="none" stroke={`url(#${gradId})`} strokeWidth="1.4" />
        <path d="M0 184 Q 180 144 420 180" fill="none" stroke={secondary} strokeOpacity="0.22" strokeWidth="1" />
        <circle cx="310" cy="116" r="52" fill={secondary} fillOpacity="0.08" stroke={accent} strokeOpacity="0.28" strokeWidth="1" />
      </svg>
    );
  }

  if (motif === 'diagonal') {
    return (
      <svg className="cinema-plate-svg" viewBox="0 0 420 260" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor={accent} stopOpacity="0.05" />
            <stop offset="60%" stopColor={accent} stopOpacity="0.46" />
            <stop offset="100%" stopColor={secondary} stopOpacity="0.22" />
          </linearGradient>
        </defs>
        <line x1="120" y1="260" x2="360" y2="0" stroke={`url(#${gradId})`} strokeWidth="1.6" />
        <line x1="168" y1="260" x2="408" y2="0" stroke={secondary} strokeOpacity="0.22" strokeWidth="1" />
        <line x1="216" y1="260" x2="440" y2="18" stroke={accent} strokeOpacity="0.16" strokeWidth="0.9" />
        <polygon points="270,260 420,90 420,260" fill={accent} fillOpacity="0.07" />
      </svg>
    );
  }

  return (
    <svg className="cinema-plate-svg" viewBox="0 0 420 260" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor={accent} stopOpacity="0.52" />
          <stop offset="100%" stopColor={secondary} stopOpacity="0.24" />
        </linearGradient>
      </defs>
      <polygon points="292,28 386,210 198,210" fill={accent} fillOpacity="0.06" stroke={`url(#${gradId})`} strokeWidth="1.3" />
      <line x1="0" y1="148" x2="292" y2="118" stroke={secondary} strokeOpacity="0.26" strokeWidth="1" />
      <line x1="292" y1="118" x2="420" y2="72" stroke={accent} strokeOpacity="0.34" strokeWidth="1.2" />
      <line x1="292" y1="118" x2="420" y2="178" stroke={secondary} strokeOpacity="0.24" strokeWidth="1" />
    </svg>
  );
}

function buildEditorialMonogram(title: string): string {
  const trimmed = title.trim();
  if (!trimmed) return '';
  // Strip leading quotation marks, brackets, or punctuation before taking glyphs.
  const cleaned = trimmed.replace(/^[^\p{L}\p{N}]+/u, '') || trimmed;
  if (/^\p{Script=Latin}/u.test(cleaned)) {
    const words = cleaned.split(/\s+/).filter(Boolean);
    return words
      .slice(0, 2)
      .map((w) => Array.from(w)[0]?.toLocaleUpperCase() ?? '')
      .join('');
  }
  return Array.from(cleaned)[0] ?? '';
}

/**
 * Reusable media artwork component supporting:
 * 1. Future approved poster URLs (https:// or same-origin relative only) with error fallback
 * 2. Original local synthetic SVG artwork (mock mode only)
 * 3. Intentional poster-free typographic cinema plates for Movies (deterministic genre palette)
 * 4. Minimal prism placeholder for Anime when no artwork is provided
 * No direct TMDB calls, scraping, fabricated metadata, or copyrighted assets.
 */
export function ItemArtwork({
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
  const { locale, t } = useI18n();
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

  // Intentional poster-free typographic 2:3 cinema plate for Movies
  if (domain === 'movie') {
    const palette = resolveGenrePalette(tags, domain, title);
    const rawPrimaryLabel = tags.find((tag) => tag.trim().length > 0)?.trim() ?? null;
    const primaryLabel = rawPrimaryLabel ? translateTheme(rawPrimaryLabel, locale) : null;
    const monogram = buildEditorialMonogram(title);

    return (
      <div
        className={`cinema-plate ${compact ? 'cinema-plate--compact' : ''}`}
        role="img"
        aria-label={t.card.editorialAlt(title)}
        data-testid="poster-placeholder"
        data-variant="editorial-movie"
        data-palette={palette.key}
        style={{
          background: `linear-gradient(${palette.angleDeg}deg, ${palette.bgStart} 0%, ${palette.bgEnd} 100%)`,
          ['--plate-accent' as string]: palette.accent,
        }}
      >
        <EditorialMotif
          motif={palette.motif}
          accent={palette.accent}
          secondary={palette.secondary}
          gradId={`cinema-motif-${uid}`}
        />

        {releaseYear != null && !compact && (
          <span className="cinema-plate-year mono-num" aria-hidden="true">
            {releaseYear}
          </span>
        )}

        <div className="cinema-plate-content" aria-hidden="true">
          {primaryLabel && !compact && (
            <span className="cinema-plate-kicker">{primaryLabel}</span>
          )}
          {monogram && <div className="cinema-plate-monogram">{monogram}</div>}
          {!compact && (releaseYear != null || runtimeMinutes != null) && (
            <div className="cinema-plate-meta mono-num">
              {releaseYear != null && <span>{releaseYear}</span>}
              {releaseYear != null && runtimeMinutes != null && <span>·</span>}
              {runtimeMinutes != null && <span>{formatMinutes(runtimeMinutes, locale)}</span>}
            </div>
          )}
        </div>
      </div>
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
