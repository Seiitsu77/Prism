import { useEffect, useId, useState } from 'react';
import type { Domain } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import { sanitizePosterUrl } from '../presentation/mediaMetadata';

interface ItemArtworkProps {
  posterUrl?: MediaPresentationMetadata['poster_url'];
  posterAlt?: MediaPresentationMetadata['poster_alt'];
  posterKind?: MediaPresentationMetadata['poster_kind'];
  domain: Domain;
  title: string;
}

/**
 * Reusable media artwork component supporting:
 * 1. Future approved poster URLs (https:// or same-origin relative only) with error fallback
 * 2. Original local synthetic SVG artwork (mock mode only)
 * 3. Graceful missing-poster local placeholder with unique SVG gradient IDs
 * No direct TMDB calls, scraping, or copyrighted assets.
 */
export function ItemArtwork({
  posterUrl,
  posterAlt,
  posterKind,
  domain,
  title,
}: ItemArtworkProps) {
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
        alt={posterAlt?.trim() || `${title} 海报`}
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
        aria-label={`${title} 概念海报`}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id="art-maze-bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#091322" />
            <stop offset="55%" stopColor="#121833" />
            <stop offset="100%" stopColor="#201433" />
          </linearGradient>
          <radialGradient id="art-maze-glow" cx="56%" cy="44%" r="54%">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.34" />
            <stop offset="55%" stopColor="#a78bfa" stopOpacity="0.18" />
            <stop offset="100%" stopColor="#f472b6" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="art-maze-edge" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#38bdf8" />
            <stop offset="55%" stopColor="#a78bfa" />
            <stop offset="100%" stopColor="#f472b6" />
          </linearGradient>
        </defs>
        <rect width="400" height="300" fill="url(#art-maze-bg)" />
        <rect width="400" height="300" fill="url(#art-maze-glow)" />
        <g stroke="url(#art-maze-edge)" strokeWidth="1.15" fill="none" opacity="0.58">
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
        aria-label={`${title} 概念海报`}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id="art-step-bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#140e07" />
            <stop offset="56%" stopColor="#161426" />
            <stop offset="100%" stopColor="#0e122b" />
          </linearGradient>
          <radialGradient id="art-step-beam" cx="76%" cy="28%" r="62%">
            <stop offset="0%" stopColor="#fde68a" stopOpacity="0.38" />
            <stop offset="40%" stopColor="#f59e0b" stopOpacity="0.2" />
            <stop offset="100%" stopColor="#818cf8" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="art-step-line" x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor="#818cf8" stopOpacity="0.3" />
            <stop offset="55%" stopColor="#f59e0b" stopOpacity="0.82" />
            <stop offset="100%" stopColor="#fde68a" />
          </linearGradient>
        </defs>
        <rect width="420" height="260" fill="url(#art-step-bg)" />
        <rect width="420" height="260" fill="url(#art-step-beam)" />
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
                stroke="url(#art-step-line)"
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
        aria-label={`${title} 概念海报`}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id="art-chess-bg" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#0e1026" />
            <stop offset="50%" stopColor="#1b1830" />
            <stop offset="100%" stopColor="#171007" />
          </linearGradient>
          <radialGradient id="art-chess-sun" cx="50%" cy="46%" r="48%">
            <stop offset="0%" stopColor="#fde68a" stopOpacity="0.42" />
            <stop offset="35%" stopColor="#f59e0b" stopOpacity="0.18" />
            <stop offset="100%" stopColor="#818cf8" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect width="420" height="260" fill="url(#art-chess-bg)" />
        <rect width="420" height="260" fill="url(#art-chess-sun)" />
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

  // Graceful missing-poster local placeholder (no fabricated scene artwork)
  const accent = domain === 'anime' ? '#38bdf8' : '#f59e0b';
  const secondary = domain === 'anime' ? '#a78bfa' : '#818cf8';
  const bgStart = domain === 'anime' ? '#0d1526' : '#161217';
  const bgEnd = domain === 'anime' ? '#13162a' : '#111426';
  const gradId = `poster-placeholder-${domain}-${uid}`;

  return (
    <div
      className="poster-placeholder"
      role="img"
      aria-label={`${title} 暂无海报`}
      data-testid="poster-placeholder"
      style={{
        background: `linear-gradient(145deg, ${bgStart} 0%, ${bgEnd} 100%)`,
      }}
    >
      <svg width="42" height="42" viewBox="0 0 32 32" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="4" y1="6" x2="28" y2="26" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor={accent} stopOpacity="0.65" />
            <stop offset="100%" stopColor={secondary} stopOpacity="0.55" />
          </linearGradient>
        </defs>
        <path
          d="M16 5 L26 25 H6 Z"
          fill="rgba(255,255,255,0.03)"
          stroke={`url(#${gradId})`}
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
      </svg>
      <span className="poster-placeholder-label">暂无海报</span>
    </div>
  );
}
