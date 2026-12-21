import type { Domain } from '../types/contract';

interface PrismLogoProps {
  domain: Domain;
  size?: number;
}

export function PrismLogo({ domain, size = 24 }: PrismLogoProps) {
  const c1 = domain === 'anime' ? '#38bdf8' : '#fde68a';
  const c2 = domain === 'anime' ? '#a78bfa' : '#f59e0b';
  const c3 = domain === 'anime' ? '#f472b6' : '#818cf8';
  const gradId = `prism-logo-grad-${domain}`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="4" y1="6" x2="28" y2="26" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={c1} />
          <stop offset="52%" stopColor={c2} />
          <stop offset="100%" stopColor={c3} />
        </linearGradient>
      </defs>
      {/* Incoming beam */}
      <path d="M1 18 L11.2 15.6" stroke="rgba(255,255,255,0.72)" strokeWidth="1.4" strokeLinecap="round" />
      {/* Refracted spectral fan */}
      <path d="M21.2 14.4 L31 10" stroke={c1} strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.92" />
      <path d="M22.2 16.4 L31 16.4" stroke={c2} strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.9" />
      <path d="M23.2 18.6 L31 23" stroke={c3} strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.88" />
      {/* Glass prism body */}
      <path
        d="M16 4.5 L26.5 25.5 H5.5 Z"
        fill="rgba(255,255,255,0.06)"
        stroke={`url(#${gradId})`}
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      {/* Internal caustic facet */}
      <path d="M16 4.5 L19.4 25.5" stroke="rgba(255,255,255,0.22)" strokeWidth="1" />
      <path d="M11.2 15.6 L21.2 14.4 L23.2 18.6 Z" fill={`url(#${gradId})`} fillOpacity="0.18" />
    </svg>
  );
}
