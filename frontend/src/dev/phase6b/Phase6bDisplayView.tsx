import { useEffect, useState } from 'react';
import { ChevronDown, ChevronUp, Clock, Film, Info, Sparkles } from 'lucide-react';
import { PHASE6B_FILM_DISPLAY_META } from './fixtures';
import type {
  Phase6bBasisEntry,
  Phase6bFilmCode,
  Phase6bFilmDisplayMeta,
  Phase6bLocale,
  Phase6bRenderTrialOutput,
} from './types';

export interface Phase6bDisplayViewProps {
  /** Direct output from `render_trial(state, ranked, locale)` or local scenario fixture. */
  trial: Phase6bRenderTrialOutput;
  locale: Phase6bLocale;
  /** Optional display metadata lookup (title/year/minutes only — never sorts or grants license). */
  films?: Partial<Record<Phase6bFilmCode, Phase6bFilmDisplayMeta>>;
  /** True ONLY when trusted evidence permission is currently valid. */
  evidenceActive: boolean;
  /** Controlled open state for the readable Basis disclosure panel. */
  basisOpen?: boolean;
  /** Optional handler when user toggles the readable Basis disclosure panel. */
  onToggleBasis?: (nextOpen: boolean) => void;
  /** Explicit action button in the S4 empty state (never auto-triggered). */
  onRelaxTonight?: () => void;
  /** Optional calm inline status message (e.g., S1 -> S3 lead shift explanation). */
  transitionReason?: string | null;
}

function getTitle(meta: Phase6bFilmDisplayMeta, locale: Phase6bLocale): string {
  return locale === 'en' ? meta.en : meta.zh;
}

function getQuietSubtitle(meta: Phase6bFilmDisplayMeta, locale: Phase6bLocale): string | null {
  // Phase 4 rule: English cards never display a Chinese subtitle.
  if (locale === 'en') return null;
  return meta.en;
}

function formatRuntime(minutes: number, locale: Phase6bLocale): string {
  return locale === 'en' ? `${minutes} min` : `${minutes} 分钟`;
}

function basisKindLabel(kind: Phase6bBasisEntry['kind'], locale: Phase6bLocale): string {
  if (locale === 'en') {
    if (kind === 'filter') return 'Filter';
    if (kind === 'ranking') return 'Ranking';
    return 'Content note';
  }
  if (kind === 'filter') return '筛选';
  if (kind === 'ranking') return '排序';
  return '内容对照';
}

/**
 * Pure read-only Phase 6B display component.
 * - Accepts Claude's `render_trial(state, ranked, locale)` JSON shape directly.
 * - NEVER sorts candidates, infers licenses, or rewrites explanations.
 * - Intentionally hides `refs`, `item_key`, session identifiers, and numeric scores.
 * - When `evidenceActive` is false, unmounts plot premises, pacing/narrative tags, and
 *   `content` basis entries completely from the DOM (never CSS-hidden).
 */
export function Phase6bDisplayView({
  trial,
  locale,
  films = PHASE6B_FILM_DISPLAY_META,
  evidenceActive,
  basisOpen: controlledBasisOpen,
  onToggleBasis,
  onRelaxTonight,
  transitionReason = null,
}: Phase6bDisplayViewProps) {
  const [internalBasisOpen, setInternalBasisOpen] = useState(false);
  const isEn = locale === 'en';
  const basisOpen = controlledBasisOpen ?? internalBasisOpen;

  // Collapse basis cleanly whenever evidence is revoked so no stale content lingers.
  useEffect(() => {
    if (!evidenceActive && controlledBasisOpen === undefined) {
      setInternalBasisOpen(false);
    }
  }, [controlledBasisOpen, evidenceActive]);

  const setBasisOpen = (next: boolean) => {
    if (onToggleBasis) onToggleBasis(next);
    if (controlledBasisOpen === undefined) setInternalBasisOpen(next);
  };

  const leadCode = trial.lead ?? trial.order[0] ?? null;
  const leadMeta = leadCode ? films[leadCode] ?? PHASE6B_FILM_DISPLAY_META[leadCode] : null;
  const altCode = trial.order.find((code) => code !== leadCode) ?? null;
  const altMeta = altCode ? films[altCode] ?? PHASE6B_FILM_DISPLAY_META[altCode] : null;
  const extraCodes = trial.order.filter((code) => code !== leadCode && code !== altCode);

  // Strictly drop `content` entries from the DOM whenever evidence permission is inactive.
  const safeBasis = evidenceActive
    ? trial.basis
    : trial.basis.filter((entry) => entry.kind !== 'content');

  const leadPremise =
    evidenceActive && leadMeta
      ? isEn
        ? leadMeta.premise_en
        : leadMeta.premise_zh
      : null;

  const altPremise =
    evidenceActive && altMeta
      ? isEn
        ? altMeta.premise_en
        : altMeta.premise_zh
      : null;

  const renderPacingBadge = (meta: Phase6bFilmDisplayMeta) => {
    if (!evidenceActive || !meta.pacing) return null;
    const label =
      meta.pacing === 'fast'
        ? isEn
          ? 'Brisk opening'
          : '开场利落'
        : isEn
          ? 'Slow opening'
          : '开场偏慢';
    return (
      <span className="p6b-pill" data-testid={`p6b-pacing-${meta.code}`}>
        {label}
      </span>
    );
  };

  const renderNarrativeBadge = (meta: Phase6bFilmDisplayMeta) => {
    if (!evidenceActive || !meta.narrative) return null;
    const label =
      meta.narrative === 'payoff'
        ? isEn
          ? 'Setups pay off'
          : '伏笔回收'
        : isEn
          ? 'Immediate chase'
          : '即时追逐';
    return (
      <span className="p6b-pill" data-testid={`p6b-narrative-${meta.code}`}>
        {label}
      </span>
    );
  };

  // Empty state (S4): pacing cannot be confirmed — invite user to relax explicitly.
  if (trial.order.length === 0 || !leadMeta) {
    return (
      <div className="p6b-main-col" data-testid="p6b-display-view">
        {transitionReason && (
          <div
            className="p6b-transition-note"
            role="status"
            data-testid="p6b-transition-reason"
          >
            {transitionReason}
          </div>
        )}
        <section
          className="p6b-empty"
          aria-live="polite"
          data-testid="p6b-empty-state"
        >
          <div className="p6b-row">
            <span className="p6b-pill p6b-pill--accent">
              <Info size={13} aria-hidden="true" />
              <span>{isEn ? 'Pacing unverified' : '节奏暂无法确认'}</span>
            </span>
          </div>
          <h2 className="p6b-lead-title">
            {isEn
              ? 'No picks can be verified right now'
              : '当前没有可核验的候选影片'}
          </h2>
          <p className="p6b-body" data-testid="p6b-empty-copy">
            {isEn
              ? 'Plot and pacing annotations were revoked, so I can’t confirm which films open briskly. Nothing was silently relaxed.'
              : '相关剧情与节奏标注已撤权，暂时无法确认哪些影片开场利落。页面没有悄悄放宽你的限制。'}
          </p>
          {onRelaxTonight && (
            <button
              type="button"
              className="p6b-btn p6b-btn--primary"
              data-testid="p6b-empty-relax-btn"
              onClick={onRelaxTonight}
            >
              <span>
                {isEn ? 'Relax tonight’s pacing' : '放宽今晚节奏限制'}
              </span>
            </button>
          )}
        </section>
      </div>
    );
  }

  return (
    <div className="p6b-main-col" data-testid="p6b-display-view">
      {transitionReason && (
        <div
          className="p6b-transition-note"
          role="status"
          data-testid="p6b-transition-reason"
        >
          {transitionReason}
        </div>
      )}

      {/* Lead Pick Spotlight */}
      <article
        className="p6b-card p6b-lead-card"
        data-testid="p6b-lead-card"
        data-film-code={leadMeta.code}
      >
        <div className="p6b-card-head">
          <div className="p6b-row">
            <span className="p6b-pill p6b-pill--accent">
              <Sparkles size={12} aria-hidden="true" />
              <span>{isEn ? 'Tonight’s pick' : '今晚首选'}</span>
            </span>
            <span className="p6b-pill">
              <Film size={12} aria-hidden="true" />
              <span>{leadMeta.year}</span>
            </span>
            <span className="p6b-pill">
              <Clock size={12} aria-hidden="true" />
              <span>{formatRuntime(leadMeta.minutes, locale)}</span>
            </span>
            {renderPacingBadge(leadMeta)}
            {renderNarrativeBadge(leadMeta)}
          </div>
        </div>

        <div>
          <h2 className="p6b-lead-title" data-testid="p6b-lead-title">
            {getTitle(leadMeta, locale)}
          </h2>
          {getQuietSubtitle(leadMeta, locale) && (
            <p className="p6b-lead-sub">{getQuietSubtitle(leadMeta, locale)}</p>
          )}
        </div>

        {leadPremise ? (
          <p className="p6b-body" data-testid="p6b-lead-premise">
            {leadPremise}
          </p>
        ) : (
          <p className="p6b-muted" data-testid="p6b-lead-no-premise">
            {isEn
              ? 'Showing basic title and runtime only.'
              : '当前仅展示基础片名与时长信息。'}
          </p>
        )}

        {safeBasis.length > 0 && (
          <div className="p6b-row">
            <button
              type="button"
              className="p6b-btn"
              aria-expanded={basisOpen}
              data-testid="p6b-basis-toggle"
              onClick={() => setBasisOpen(!basisOpen)}
            >
              <span>{isEn ? 'Basis' : '依据'}</span>
              {basisOpen ? (
                <ChevronUp size={14} aria-hidden="true" />
              ) : (
                <ChevronDown size={14} aria-hidden="true" />
              )}
            </button>
          </div>
        )}

        {basisOpen && safeBasis.length > 0 && (
          <div
            className="p6b-basis-panel"
            role="region"
            aria-label={isEn ? 'Why this order' : '排序与筛选依据'}
            data-testid="p6b-basis-panel"
          >
            {safeBasis.map((entry, idx) => (
              <div
                key={`${entry.kind}-${idx}`}
                className="p6b-basis-item"
                data-testid={`p6b-basis-${entry.kind}`}
              >
                <span className="p6b-basis-label">
                  {basisKindLabel(entry.kind, locale)}
                </span>
                <p className="p6b-body">{entry.text}</p>
              </div>
            ))}
          </div>
        )}
      </article>

      {/* Alternative Option */}
      {altMeta && (
        <article
          className="p6b-alt-card"
          data-testid="p6b-alt-card"
          data-film-code={altMeta.code}
        >
          <div className="p6b-card-head">
            <span className="p6b-pill">
              {isEn ? 'Another option' : '替代片'}
            </span>
            <div className="p6b-row">
              <span className="p6b-muted">
                {altMeta.year} · {formatRuntime(altMeta.minutes, locale)}
              </span>
              {renderPacingBadge(altMeta)}
            </div>
          </div>
          <h3 className="p6b-alt-title" data-testid="p6b-alt-title">
            {getTitle(altMeta, locale)}
          </h3>
          {altPremise && (
            <p className="p6b-muted" data-testid="p6b-alt-premise">
              {altPremise}
            </p>
          )}
        </article>
      )}

      {/* Remaining candidates in exact server/fixture order */}
      {extraCodes.length > 0 && (
        <section
          className="p6b-card"
          aria-label={isEn ? 'More in order' : '其余候选顺序'}
          data-testid="p6b-more-list"
        >
          <h3 className="p6b-section-title">
            {isEn ? 'More in order' : '其余候选'}
          </h3>
          <ul className="p6b-more-list">
            {extraCodes.map((code, idx) => {
              const meta = films[code] ?? PHASE6B_FILM_DISPLAY_META[code];
              return (
                <li
                  key={code}
                  className="p6b-more-item"
                  data-testid={`p6b-more-${code}`}
                >
                  <span>
                    {idx + 3}. {getTitle(meta, locale)}
                  </span>
                  <span className="p6b-muted">
                    {meta.year} · {formatRuntime(meta.minutes, locale)}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
