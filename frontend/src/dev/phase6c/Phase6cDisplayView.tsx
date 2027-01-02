import { useEffect, useState } from 'react';
import {
  ChevronDown,
  ChevronUp,
  Clock,
  EyeOff,
  FileText,
  Film,
  Info,
  Sparkles,
} from 'lucide-react';
import { PHASE6C_FILMS, PHASE6C_SOURCE_INFO } from './fixtures';
import type {
  Phase6cBasisEntry,
  Phase6cFilmCode,
  Phase6cFilmMeta,
  Phase6cLocale,
  Phase6cPreferenceMode,
  Phase6cRenderTrialOutput,
  Phase6cSourceInfo,
} from './types';

export interface Phase6cDisplayViewProps {
  /** Direct output from `render_trial(state, ranked, locale, variant)` or local fixture lookup. */
  trial: Phase6cRenderTrialOutput;
  locale: Phase6cLocale;
  /** Optional display metadata lookup (never sorts or grants licenses). */
  films?: Partial<Record<Phase6cFilmCode, Phase6cFilmMeta>>;
  /** True ONLY when story & pacing annotations are currently permitted. */
  evidenceActive: boolean;
  /** Optional fictional editorial source metadata shown only when `evidenceActive` is true. */
  sourceInfo?: Phase6cSourceInfo;
  /** Controlled open state for the readable Basis disclosure panel. */
  basisOpen?: boolean;
  onToggleBasis?: (nextOpen: boolean) => void;
  /** Explicit action button in the empty state (never auto-triggered). */
  onRelaxTonight?: () => void;
  /** Calm inline transition message derived from the real user action. */
  transitionReason?: string | null;
  /** True while an injected async `resolveTrialAsync` request is still in flight. */
  isUpdating?: boolean;
  /** Explicit view status so loading/error NEVER render stale output or fake empty-state. */
  viewStatus?: 'ready' | 'loading' | 'error';
  /** Retry handler rendered when `viewStatus === 'error'`. */
  onRetry?: () => void;
  /** True when `tonight` pacing filter is active (used only for calm badge copy). */
  tonightActive?: boolean;
}

function getTitle(meta: Phase6cFilmMeta, locale: Phase6cLocale): string {
  return locale === 'en' ? meta.en : meta.zh;
}

function getQuietSubtitle(meta: Phase6cFilmMeta, locale: Phase6cLocale): string | null {
  // Phase 4 rule: English cards never show a Chinese subtitle.
  if (locale === 'en') return null;
  return meta.en;
}

function formatRuntime(minutes: number, locale: Phase6cLocale): string {
  return locale === 'en' ? `${minutes} min` : `${minutes} 分钟`;
}

function basisKindLabel(kind: Phase6cBasisEntry['kind'], locale: Phase6cLocale): string {
  if (locale === 'en') {
    if (kind === 'filter') return 'Filter';
    if (kind === 'ranking') return 'Order note';
    return 'Excerpt';
  }
  if (kind === 'filter') return '筛选';
  if (kind === 'ranking') return '顺序说明';
  return '资料摘录';
}

function preferenceModeLabel(
  mode: Phase6cPreferenceMode,
  tonightActive: boolean,
  evidenceActive: boolean,
  locale: Phase6cLocale,
): string {
  if (mode === 'direct') {
    return locale === 'en' ? 'From your note preference' : '按你的短评偏好';
  }
  if (mode === 'reference') {
    return locale === 'en' ? 'From your Like & preference' : '结合你的喜欢与偏好';
  }
  if (tonightActive && evidenceActive) {
    return locale === 'en' ? 'Matched tonight’s pacing' : '按今晚节奏筛选';
  }
  return locale === 'en' ? 'Baseline list' : '基础片单';
}

/**
 * Pure read-only Phase 6C display component.
 * - Accepts Claude's `render_trial(state, ranked, locale, variant)` JSON shape directly.
 * - NEVER sorts, scores, guesses licenses, or exposes `refs`, internal IDs, or numeric scores.
 * - When `evidenceActive` is false, completely unmounts plot excerpts, pacing/narrative tags,
 *   editorial source attribution/revision/license, spoiler disclosures, and `content` basis.
 */
export function Phase6cDisplayView({
  trial,
  locale,
  films = PHASE6C_FILMS,
  evidenceActive,
  sourceInfo = PHASE6C_SOURCE_INFO,
  basisOpen: controlledBasisOpen,
  onToggleBasis,
  onRelaxTonight,
  transitionReason = null,
  isUpdating = false,
  viewStatus,
  onRetry,
  tonightActive = false,
}: Phase6cDisplayViewProps) {
  const [internalBasisOpen, setInternalBasisOpen] = useState(false);
  const [spoilerOpen, setSpoilerOpen] = useState(false);
  const isEn = locale === 'en';
  const basisOpen = controlledBasisOpen ?? internalBasisOpen;

  const leadCode = trial.lead ?? trial.order[0] ?? null;

  // Collapse basis and spoiler immediately when evidence is revoked or lead changes.
  useEffect(() => {
    setSpoilerOpen(false);
    if (!evidenceActive && controlledBasisOpen === undefined) {
      setInternalBasisOpen(false);
    }
  }, [controlledBasisOpen, evidenceActive, leadCode]);

  const setBasisOpen = (next: boolean) => {
    if (onToggleBasis) onToggleBasis(next);
    if (controlledBasisOpen === undefined) setInternalBasisOpen(next);
  };

  const leadMeta = leadCode ? films[leadCode] ?? PHASE6C_FILMS[leadCode] : null;
  const altCode = trial.order.find((code) => code !== leadCode) ?? null;
  const altMeta = altCode ? films[altCode] ?? PHASE6C_FILMS[altCode] : null;
  const extraCodes = trial.order.filter((code) => code !== leadCode && code !== altCode);

  const safeBasis = evidenceActive
    ? trial.basis
    : trial.basis.filter((entry) => entry.kind !== 'content');

  const leadPremise =
    evidenceActive && leadMeta ? (isEn ? leadMeta.premise_en : leadMeta.premise_zh) : null;
  const leadSpoiler =
    evidenceActive && leadMeta ? (isEn ? leadMeta.spoiler_en : leadMeta.spoiler_zh) : null;
  const altPremise =
    evidenceActive && altMeta ? (isEn ? altMeta.premise_en : altMeta.premise_zh) : null;

  const renderPacingBadge = (meta: Phase6cFilmMeta) => {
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
      <span className="p6c-pill" data-testid={`p6c-pacing-${meta.code}`}>
        {label}
      </span>
    );
  };

  const renderNarrativeBadge = (meta: Phase6cFilmMeta) => {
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
      <span className="p6c-pill" data-testid={`p6c-narrative-${meta.code}`}>
        {label}
      </span>
    );
  };

  const effectiveStatus: 'ready' | 'loading' | 'error' =
    viewStatus ?? (isUpdating ? 'loading' : 'ready');

  // Loading state: NEVER show stale cards, mode, basis, spoilers, attribution, or fake empty-state.
  if (effectiveStatus === 'loading') {
    return (
      <div className="p6c-stack" data-testid="p6c-display-view" data-preference-mode="none">
        {transitionReason && (
          <div className="p6c-transition-note" role="status" data-testid="p6c-transition-reason">
            {transitionReason}
          </div>
        )}
        <section className="p6c-card p6c-status-card" aria-live="polite" data-testid="p6c-loading-state">
          <div className="p6c-row">
            <span className="p6c-pill p6c-pill--accent" data-testid="p6c-updating-status">
              <Info size={13} aria-hidden="true" />
              <span>{isEn ? 'Updating picks…' : '正在更新推荐…'}</span>
            </span>
          </div>
          <p className="p6c-muted">
            {isEn
              ? 'Waiting for the latest result before showing titles or reasons. Your selections are kept.'
              : '正在等待最新结果返回，期间不显示上一轮片单或依据；你的选择均已保留。'}
          </p>
        </section>
      </div>
    );
  }

  // Error state: clear retry action, NEVER disguised as "no matching films", NEVER rolls back user state.
  if (effectiveStatus === 'error') {
    return (
      <div className="p6c-stack" data-testid="p6c-display-view" data-preference-mode="none">
        {transitionReason && (
          <div className="p6c-transition-note" role="status" data-testid="p6c-transition-reason">
            {transitionReason}
          </div>
        )}
        <section className="p6c-error-card" role="alert" data-testid="p6c-error-state">
          <div className="p6c-row">
            <span className="p6c-pill p6c-pill--accent">
              <Info size={13} aria-hidden="true" />
              <span>{isEn ? 'Refresh failed' : '刷新失败'}</span>
            </span>
          </div>
          <h2 className="p6c-lead-title">
            {isEn ? 'Couldn’t refresh picks right now' : '暂时没能更新推荐结果'}
          </h2>
          <p className="p6c-body">
            {isEn
              ? 'Your confirmations, Like status, and 110-minute limit were kept. Nothing was relaxed or rolled back.'
              : '你的偏好确认、喜欢状态和 110 分钟上限都已保留，没有自动放宽或回滚。'}
          </p>
          {onRetry && (
            <button
              type="button"
              className="p6c-btn p6c-btn--primary"
              data-testid="p6c-retry-btn"
              onClick={onRetry}
            >
              <span>{isEn ? 'Retry' : '重试'}</span>
            </button>
          )}
        </section>
      </div>
    );
  }

  // Empty state (only when ready and order is genuinely empty, e.g., tonight on while story notes are paused).
  if (trial.order.length === 0 || !leadMeta) {
    return (
      <div className="p6c-stack" data-testid="p6c-display-view" data-preference-mode={trial.preference_mode}>
        {transitionReason && (
          <div className="p6c-transition-note" role="status" data-testid="p6c-transition-reason">
            {transitionReason}
          </div>
        )}
        <section className="p6c-empty" aria-live="polite" data-testid="p6c-empty-state">
          <div className="p6c-row">
            <span className="p6c-pill p6c-pill--accent">
              <Info size={13} aria-hidden="true" />
              <span>{isEn ? 'Pacing cannot be verified' : '节奏暂无法确认'}</span>
            </span>
          </div>
          <h2 className="p6c-lead-title">
            {isEn ? 'No picks can be verified right now' : '当前没有可核验的候选影片'}
          </h2>
          <p className="p6c-body" data-testid="p6c-empty-copy">
            {isEn
              ? 'Story and pacing notes were paused, so I cannot confirm which films open briskly. Nothing was silently relaxed.'
              : '剧情与节奏资料已撤下，暂时无法确认哪些影片开场利落。页面没有悄悄放宽你的限制。'}
          </p>
          {onRelaxTonight && (
            <button
              type="button"
              className="p6c-btn p6c-btn--primary"
              data-testid="p6c-empty-relax-btn"
              onClick={onRelaxTonight}
            >
              <span>{isEn ? 'Relax tonight’s pacing' : '放宽今晚节奏限制'}</span>
            </button>
          )}
        </section>
      </div>
    );
  }

  return (
    <div
      className="p6c-stack"
      data-testid="p6c-display-view"
      data-preference-mode={trial.preference_mode}
    >
      {transitionReason && (
        <div className="p6c-transition-note" role="status" data-testid="p6c-transition-reason">
          {transitionReason}
        </div>
      )}

      {/* Lead Pick Spotlight */}
      <article
        className="p6c-card p6c-lead-card"
        data-testid="p6c-lead-card"
        data-film-code={leadMeta.code}
        data-preference-mode={trial.preference_mode}
      >
        <div className="p6c-card-head">
          <div className="p6c-row">
            <span className="p6c-pill p6c-pill--accent" data-testid="p6c-preference-mode">
              <Sparkles size={12} aria-hidden="true" />
              <span>
                {preferenceModeLabel(trial.preference_mode, tonightActive, evidenceActive, locale)}
              </span>
            </span>
            <span className="p6c-pill">
              <Film size={12} aria-hidden="true" />
              <span>{leadMeta.year}</span>
            </span>
            <span className="p6c-pill">
              <Clock size={12} aria-hidden="true" />
              <span data-testid="p6c-lead-runtime">{formatRuntime(leadMeta.minutes, locale)}</span>
            </span>
            {renderPacingBadge(leadMeta)}
            {renderNarrativeBadge(leadMeta)}
          </div>
        </div>

        <div>
          <h2 className="p6c-lead-title" data-testid="p6c-lead-title">
            {getTitle(leadMeta, locale)}
          </h2>
          {getQuietSubtitle(leadMeta, locale) && (
            <p className="p6c-lead-sub">{getQuietSubtitle(leadMeta, locale)}</p>
          )}
        </div>

        {leadPremise ? (
          <p className="p6c-body" data-testid="p6c-lead-premise">
            {leadPremise}
          </p>
        ) : (
          <p className="p6c-muted" data-testid="p6c-lead-no-premise">
            {evidenceActive
              ? isEn
                ? 'No story or pacing record is available yet for this film.'
                : '这部影片暂无剧情与节奏记录，先不作猜测。'
              : isEn
                ? 'Showing basic title and runtime only.'
                : '当前仅展示基础片名与时长信息。'}
          </p>
        )}

        <div className="p6c-row">
          {safeBasis.length > 0 && !isUpdating && (
            <button
              type="button"
              className="p6c-btn"
              aria-expanded={basisOpen}
              data-testid="p6c-basis-toggle"
              onClick={() => setBasisOpen(!basisOpen)}
            >
              <span>{isEn ? 'Why this order' : '查看依据'}</span>
              {basisOpen ? (
                <ChevronUp size={14} aria-hidden="true" />
              ) : (
                <ChevronDown size={14} aria-hidden="true" />
              )}
            </button>
          )}

          {leadSpoiler && (
            <button
              type="button"
              className="p6c-btn p6c-btn--ghost"
              aria-expanded={spoilerOpen}
              data-testid="p6c-spoiler-toggle"
              onClick={() => setSpoilerOpen((prev) => !prev)}
            >
              <EyeOff size={13} aria-hidden="true" />
              <span>{spoilerOpen ? (isEn ? 'Hide spoiler' : '收起剧透') : isEn ? 'Spoiler note' : '展开剧透'}</span>
            </button>
          )}
        </div>

        {spoilerOpen && leadSpoiler && (
          <div className="p6c-spoiler-box" role="note" data-testid="p6c-spoiler-panel">
            <p className="p6c-body">{leadSpoiler}</p>
          </div>
        )}

        {basisOpen && safeBasis.length > 0 && !isUpdating && (
          <div
            className="p6c-basis-panel"
            role="region"
            aria-label={isEn ? 'Why this order' : '推荐依据'}
            data-testid="p6c-basis-panel"
          >
            {safeBasis.map((entry, idx) => (
              <div
                key={`${entry.kind}-${idx}`}
                className="p6c-basis-item"
                data-testid={`p6c-basis-${entry.kind}`}
              >
                <span className="p6c-basis-label">{basisKindLabel(entry.kind, locale)}</span>
                <p className="p6c-body">{entry.text}</p>
              </div>
            ))}
          </div>
        )}

        {/* Fictional source attribution (completely unmounted when evidence is false) */}
        {evidenceActive && (
          <details className="p6c-source-details" data-testid="p6c-lead-source-details">
            <summary className="p6c-source-summary">
              <FileText size={13} aria-hidden="true" />
              <span>{isEn ? 'Source & edit notes' : '资料署名与修订'}</span>
            </summary>
            <div className="p6c-source-body">
              <p data-testid="p6c-source-attribution">
                {isEn ? sourceInfo.attribution_en : sourceInfo.attribution_zh}
              </p>
              <p data-testid="p6c-source-revision">
                {isEn ? sourceInfo.revision_en : sourceInfo.revision_zh}
              </p>
              <p data-testid="p6c-source-license">
                {isEn ? sourceInfo.license_en : sourceInfo.license_zh}
              </p>
              <p data-testid="p6c-source-edit-note">
                {isEn ? sourceInfo.edit_note_en : sourceInfo.edit_note_zh}
              </p>
            </div>
          </details>
        )}
      </article>

      {/* Alternative Option */}
      {altMeta && (
        <article
          className="p6c-alt-card"
          data-testid="p6c-alt-card"
          data-film-code={altMeta.code}
        >
          <div className="p6c-card-head">
            <span className="p6c-pill">{isEn ? 'Another option' : '另一部'}</span>
            <div className="p6c-row">
              <span className="p6c-muted" data-testid="p6c-alt-runtime">
                {altMeta.year} · {formatRuntime(altMeta.minutes, locale)}
              </span>
              {renderPacingBadge(altMeta)}
            </div>
          </div>
          <h3 className="p6c-alt-title" data-testid="p6c-alt-title">
            {getTitle(altMeta, locale)}
          </h3>
          {altPremise && (
            <p className="p6c-muted" data-testid="p6c-alt-premise">
              {altPremise}
            </p>
          )}
        </article>
      )}

      {/* Remaining candidates in exact server/fixture order */}
      {extraCodes.length > 0 && (
        <section
          className="p6c-card"
          aria-label={isEn ? 'More in this list' : '其余片单'}
          data-testid="p6c-more-list"
        >
          <h3 className="p6c-section-title">{isEn ? 'Also in this list' : '其余片单'}</h3>
          <ul className="p6c-more-list">
            {extraCodes.map((code, idx) => {
              const meta = films[code] ?? PHASE6C_FILMS[code];
              return (
                <li key={code} className="p6c-more-item" data-testid={`p6c-more-${code}`}>
                  <span>
                    {idx + 3}. {getTitle(meta, locale)}
                  </span>
                  <span className="p6c-muted">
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
