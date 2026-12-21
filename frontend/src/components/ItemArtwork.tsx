import type { Domain } from '../types/contract';

interface ItemArtworkProps {
  itemKey: string;
  domain: Domain;
  title: string;
}

/**
 * Pure SVG optical-refraction visual motifs for synthetic catalog items.
 * Zero external image requests so demos render sharply offline.
 */
export function ItemArtwork({ itemKey, domain, title }: ItemArtworkProps) {
  if (itemKey === 'anime:demo:2') {
    // 纸上迷宫 — Crisp layered cyan/iris origami prism labyrinth
    return (
      <svg
        viewBox="0 0 400 300"
        preserveAspectRatio="xMidYMid slice"
        role="img"
        aria-label={`${title} 棱镜视觉海报`}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id="art-maze-bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#0a1628" />
            <stop offset="52%" stopColor="#121735" />
            <stop offset="100%" stopColor="#241338" />
          </linearGradient>
          <radialGradient id="art-maze-glow" cx="56%" cy="44%" r="54%">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.42" />
            <stop offset="52%" stopColor="#a78bfa" stopOpacity="0.22" />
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
        {/* Architectural paper folds */}
        <g stroke="url(#art-maze-edge)" strokeWidth="1.2" fill="none" opacity="0.65">
          <rect x="82" y="42" width="236" height="216" rx="14" transform="rotate(-7 200 150)" />
          <rect x="112" y="68" width="176" height="164" rx="10" transform="rotate(6 200 150)" />
          <rect x="142" y="94" width="116" height="112" rx="8" transform="rotate(-12 200 150)" />
          <rect x="168" y="118" width="64" height="64" rx="6" transform="rotate(18 200 150)" />
        </g>
        {/* Origami refraction facets */}
        <polygon points="200,32 292,150 200,192" fill="#38bdf8" fillOpacity="0.14" stroke="#7dd3fc" strokeOpacity="0.4" />
        <polygon points="200,32 108,150 200,192" fill="#a78bfa" fillOpacity="0.16" stroke="#c4b5fd" strokeOpacity="0.4" />
        <polygon points="108,150 200,268 200,192" fill="#f472b6" fillOpacity="0.11" stroke="#f9a8d4" strokeOpacity="0.32" />
        <polygon points="292,150 200,268 200,192" fill="#38bdf8" fillOpacity="0.09" />
        {/* Diagonal light ray */}
        <line x1="0" y1="224" x2="400" y2="76" stroke="#e0f2fe" strokeOpacity="0.36" strokeWidth="1.3" />
        <circle cx="200" cy="150" r="4" fill="#f0f9ff" />
        <circle cx="200" cy="150" r="14" fill="none" stroke="#38bdf8" strokeOpacity="0.55" />
      </svg>
    );
  }

  if (itemKey === 'movie:demo:1') {
    // 倒数第七步 — Widescreen amber-gold ascending seven-step projection corridor
    return (
      <svg
        viewBox="0 0 420 260"
        preserveAspectRatio="xMidYMid slice"
        role="img"
        aria-label={`${title} 影院光影海报`}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id="art-step-bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#140e07" />
            <stop offset="56%" stopColor="#161426" />
            <stop offset="100%" stopColor="#0e122b" />
          </linearGradient>
          <radialGradient id="art-step-beam" cx="76%" cy="28%" r="62%">
            <stop offset="0%" stopColor="#fde68a" stopOpacity="0.45" />
            <stop offset="40%" stopColor="#f59e0b" stopOpacity="0.24" />
            <stop offset="100%" stopColor="#818cf8" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="art-step-line" x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor="#818cf8" stopOpacity="0.35" />
            <stop offset="55%" stopColor="#f59e0b" stopOpacity="0.9" />
            <stop offset="100%" stopColor="#fde68a" />
          </linearGradient>
        </defs>
        <rect width="420" height="260" fill="url(#art-step-bg)" />
        <rect width="420" height="260" fill="url(#art-step-beam)" />
        {/* Anamorphic flare line */}
        <line x1="0" y1="78" x2="420" y2="78" stroke="#fde68a" strokeOpacity="0.32" strokeWidth="1.5" />
        <ellipse cx="305" cy="78" rx="92" ry="8" fill="#f59e0b" fillOpacity="0.2" />
        {/* Seven ascending steps */}
        {[0, 1, 2, 3, 4, 5, 6].map((idx) => {
          const x = 44 + idx * 44;
          const y = 216 - idx * 22;
          const alpha = 0.22 + idx * 0.1;
          return (
            <g key={idx}>
              <rect
                x={x}
                y={y}
                width="62"
                height={260 - y}
                fill={idx === 6 ? '#f59e0b' : '#fde68a'}
                fillOpacity={idx === 6 ? 0.28 : alpha * 0.24}
                stroke="url(#art-step-line)"
                strokeOpacity={0.3 + idx * 0.1}
                strokeWidth="1"
              />
              <line
                x1={x}
                y1={y}
                x2={x + 62}
                y2={y}
                stroke="#fde68a"
                strokeOpacity={0.35 + idx * 0.1}
                strokeWidth="1.6"
              />
            </g>
          );
        })}
        {/* Countdown prism ring */}
        <circle cx="306" cy="78" r="24" fill="none" stroke="#fde68a" strokeOpacity="0.5" strokeWidth="1.2" />
        <text
          x="306"
          y="85"
          textAnchor="middle"
          fill="#fef3c7"
          fontSize="18"
          fontWeight="700"
          fontFamily="JetBrains Mono, Consolas, monospace"
          opacity="0.92"
        >
          07
        </text>
      </svg>
    );
  }

  if (itemKey === 'movie:demo:2') {
    // 弈局尽头 — Deep indigo & champagne spectral chessboard horizon
    return (
      <svg
        viewBox="0 0 420 260"
        preserveAspectRatio="xMidYMid slice"
        role="img"
        aria-label={`${title} 影院光影海报`}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <defs>
          <linearGradient id="art-chess-bg" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#0e1026" />
            <stop offset="50%" stopColor="#1b1830" />
            <stop offset="100%" stopColor="#171007" />
          </linearGradient>
          <radialGradient id="art-chess-sun" cx="50%" cy="46%" r="48%">
            <stop offset="0%" stopColor="#fde68a" stopOpacity="0.5" />
            <stop offset="35%" stopColor="#f59e0b" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#818cf8" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect width="420" height="260" fill="url(#art-chess-bg)" />
        <rect width="420" height="260" fill="url(#art-chess-sun)" />
        {/* Horizon eclipse */}
        <circle cx="210" cy="116" r="46" fill="rgba(253,230,138,0.12)" stroke="#fde68a" strokeOpacity="0.45" strokeWidth="1.2" />
        <line x1="0" y1="120" x2="420" y2="120" stroke="#fde68a" strokeOpacity="0.42" strokeWidth="1.2" />
        {/* Perspective grid converging on horizon */}
        <g stroke="#f59e0b" strokeOpacity="0.34" strokeWidth="1">
          {[-260, -180, -110, -50, 0, 50, 110, 180, 260].map((offset) => (
            <line key={offset} x1="210" y1="120" x2={210 + offset * 1.35} y2="260" />
          ))}
          {[132, 148, 168, 194, 224, 256].map((y, idx) => (
            <line key={y} x1="0" y1={y} x2="420" y2={y} strokeOpacity={0.18 + idx * 0.08} />
          ))}
        </g>
        {/* Minimal prism piece silhouettes */}
        <polygon points="154,196 170,134 186,196" fill="#0d1022" stroke="#fde68a" strokeOpacity="0.7" strokeWidth="1.2" />
        <polygon points="236,204 256,112 276,204" fill="#1b1409" stroke="#f59e0b" strokeOpacity="0.85" strokeWidth="1.4" />
        <circle cx="256" cy="103" r="6" fill="#fde68a" fillOpacity="0.85" />
      </svg>
    );
  }

  // Generic domain fallback prism motif
  const c1 = domain === 'anime' ? '#38bdf8' : '#f59e0b';
  const c2 = domain === 'anime' ? '#a78bfa' : '#818cf8';
  return (
    <svg
      viewBox="0 0 400 260"
      preserveAspectRatio="xMidYMid slice"
      role="img"
      aria-label={title}
      style={{ width: '100%', height: '100%', display: 'block' }}
    >
      <rect width="400" height="260" fill="#0d1220" />
      <polygon points="200,36 310,218 90,218" fill={c1} fillOpacity="0.14" stroke={c2} strokeWidth="1.5" />
    </svg>
  );
}
