import {
  buildPosterMonogram,
  resolvePosterSpec,
  type PosterSpec,
} from '../presentation/typographicPoster';
import { useI18n } from '../i18n/I18nContext';
import { formatMinutes, translateTheme } from '../i18n/messages';

interface TypographicPosterProps {
  /** Stable identifier used to deterministically pick layout & geometry. */
  itemKey: string;
  /** Localized display title (used only for Unicode-safe monogram & accessible label). */
  title: string;
  /** True when both title_zh_cn and title_en are confirmed missing (null/null). */
  isMissingTitle?: boolean;
  /** Actual genre/evidence tags ONLY (never fabricated). */
  tags?: readonly string[];
  /** Actual release year ONLY (never fabricated). */
  releaseYear?: number | null;
  /** Actual runtime in minutes ONLY (never fabricated). */
  runtimeMinutes?: number | null;
  /** Compact mode for onboarding seeds / small dialogs. */
  compact?: boolean;
}

function VariantGeometry({ spec }: { spec: PosterSpec }) {
  const { palette, shiftX, shiftY, flip } = spec;
  const cx = 140 + (flip ? -shiftX : shiftX) * 1.6;
  const cy = 190 + shiftY * 2;

  if (spec.variant === 'orbital') {
    return (
      <svg className="tp-svg" viewBox="0 0 280 420" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <line x1="0" y1={cy} x2="280" y2={cy} stroke={palette.line} strokeWidth="0.9" />
        <line x1={cx} y1="0" x2={cx} y2="420" stroke={palette.line} strokeWidth="0.9" strokeDasharray="3 5" />
        <circle cx={cx} cy={cy} r="96" fill="none" stroke={palette.accent} strokeOpacity="0.45" strokeWidth="1.2" />
        <ellipse
          cx={cx}
          cy={cy}
          rx="118"
          ry="44"
          transform={`rotate(${flip ? -28 : 28} ${cx} ${cy})`}
          fill="none"
          stroke={palette.accent}
          strokeOpacity="0.55"
          strokeWidth="1.1"
        />
        <circle cx={cx} cy={cy} r="46" fill={palette.surface} stroke={palette.line} strokeWidth="1" />
        <circle
          cx={cx + (flip ? -68 : 68)}
          cy={cy - 44}
          r="5"
          fill={palette.accent}
        />
      </svg>
    );
  }

  if (spec.variant === 'cutblock') {
    const splitY = 178 + shiftY * 3;
    const slope = flip ? -44 : 44;
    return (
      <svg className="tp-svg" viewBox="0 0 280 420" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <polygon
          points={`0,0 280,0 280,${splitY + slope} 0,${splitY - slope}`}
          fill={palette.surface}
        />
        <polygon
          points={`0,${splitY - slope} 280,${splitY + slope} 280,${splitY + slope + 12} 0,${splitY - slope + 12}`}
          fill={palette.accent}
          fillOpacity="0.72"
        />
        <rect
          x={flip ? 28 : 206}
          y="36"
          width="46"
          height="4"
          fill={palette.accent}
          fillOpacity="0.85"
        />
      </svg>
    );
  }

  if (spec.variant === 'stripe') {
    const barX = flip ? 186 + shiftX : 28 + shiftX;
    return (
      <svg className="tp-svg" viewBox="0 0 280 420" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <rect x={barX} y="0" width="20" height="420" fill={palette.surface} />
        <rect x={barX + 28} y="0" width="6" height="420" fill={palette.accent} fillOpacity="0.78" />
        <rect x={barX + 42} y="0" width="12" height="420" fill={palette.surface} fillOpacity="0.85" />
        <line x1="0" y1="312" x2="280" y2="312" stroke={palette.line} strokeWidth="1" />
        <circle cx={flip ? 74 : 210} cy="112" r="24" fill="none" stroke={palette.line} strokeWidth="1.2" />
      </svg>
    );
  }

  // bookplate (Letterboxd / A24 archival sleeve)
  return (
    <svg className="tp-svg" viewBox="0 0 280 420" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <rect
        x="20"
        y="22"
        width="240"
        height="376"
        fill="none"
        stroke={palette.line}
        strokeWidth="1"
      />
      <rect
        x="26"
        y="28"
        width="228"
        height="364"
        fill="none"
        stroke={palette.line}
        strokeOpacity="0.45"
        strokeWidth="0.6"
      />
      <line x1="88" y1="138" x2="192" y2="138" stroke={palette.accent} strokeOpacity="0.55" strokeWidth="1" />
      <line x1="112" y1="292" x2="168" y2="292" stroke={palette.line} strokeWidth="0.8" />
    </svg>
  );
}

/**
 * Editorial 2:3 Typographic Poster Card (no external images, no glow, no fake metadata).
 * Four visually distinct deterministic compositions driven by stable `item_key`:
 * - orbital: Swiss geometric orbits & hairline crosshairs
 * - cutblock: Sharp angled matte color-block (Criterion / Bauhaus)
 * - bookplate: Generous negative-space archival sleeve with hairline frame
 * - stripe: Asymmetric vertical matte rhythm bars (editorial vinyl / film poster)
 */
export function TypographicPoster({
  itemKey,
  title,
  isMissingTitle = false,
  tags = [],
  releaseYear = null,
  runtimeMinutes = null,
  compact = false,
}: TypographicPosterProps) {
  const { locale, t } = useI18n();
  const spec = resolvePosterSpec({ itemKey, tags, releaseYear });
  const monogram = buildPosterMonogram(title, isMissingTitle);
  const rawGenre = tags.find((tag) => tag.trim().length > 0)?.trim() ?? null;
  const genreLabel = rawGenre ? translateTheme(rawGenre, locale) : null;

  return (
    <div
      className={`tp-card tp-card--${spec.variant} ${compact ? 'tp-card--compact' : ''} ${
        isMissingTitle ? 'tp-card--untitled' : ''
      }`}
      role="img"
      aria-label={t.card.editorialAlt(title)}
      data-testid="poster-placeholder"
      data-variant="editorial-movie"
      data-poster-layout={spec.variant}
      data-palette={spec.palette.key}
      style={{
        backgroundColor: spec.palette.bg,
        color: spec.palette.ink,
        ['--tp-accent' as string]: spec.palette.accent,
        ['--tp-muted' as string]: spec.palette.inkMuted,
        ['--tp-line' as string]: spec.palette.line,
        ['--tp-surface' as string]: spec.palette.surface,
      }}
    >
      <VariantGeometry spec={spec} />

      <div className="tp-content" aria-hidden="true">
        {!compact && (genreLabel || spec.decadeLabel) && (
          <div className="tp-top-row">
            {genreLabel ? <span className="tp-kicker">{genreLabel}</span> : <span />}
            {spec.decadeLabel && <span className="tp-decade mono-num">{spec.decadeLabel}</span>}
          </div>
        )}

        <div className="tp-center">
          {monogram ? (
            <span className="tp-monogram">{monogram}</span>
          ) : (
            <span className="tp-untitled-mark">
              <span className="tp-untitled-rule" />
              <span className="tp-untitled-rule tp-untitled-rule--short" />
            </span>
          )}
        </div>

        {!compact && (releaseYear != null || runtimeMinutes != null || isMissingTitle) && (
          <div className="tp-bottom-row mono-num">
            {releaseYear != null && <span>{releaseYear}</span>}
            {releaseYear != null && runtimeMinutes != null && <span className="tp-dot">·</span>}
            {runtimeMinutes != null && <span>{formatMinutes(runtimeMinutes, locale)}</span>}
            {releaseYear == null && runtimeMinutes == null && isMissingTitle && (
              <span className="tp-missing-hint">{t.card.noPoster}</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
