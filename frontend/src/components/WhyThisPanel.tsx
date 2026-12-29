import { useState } from 'react';
import {
  ChevronDown,
  GitCompareArrows,
  Loader2,
  Sparkles,
  Square,
  Tag,
} from 'lucide-react';
import type { ExplanationResponse, Filters, Item } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import { formatExplanationResponse } from '../presentation/explanationFormatter';
import { buildGroundedExplanations } from '../presentation/mediaMetadata';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';

interface WhyThisPanelProps {
  item: Item;
  filters: Filters;
  metadata: MediaPresentationMetadata | null;
  explanationData: ExplanationResponse | null;
  explanationLoading: boolean;
  explanationError: 'stale' | 'unavailable' | null;
  /** On-demand stage-2 prose request (?include=comparison&include=prose). */
  proseLoading?: boolean;
  proseError?: string | null;
  onRequestProse?: () => void;
  /** Optional streaming extension hook for future SSE explanations. */
  streamingText?: string | null;
  isStreaming?: boolean;
  onStopStream?: () => void;
  /** Marks synthetic demo fixture explanations clearly when previewing offline. */
  isSyntheticFixture?: boolean;
}

/**
 * Phase 5 Layered "Why This" Explanation Experience (aligned with d7d4eeb phase5-agent.md):
 * 1. Base ranking highlight (`prose.ranking` when loaded, else formatted `reasons`)
 * 2. Why it fits you (strictly when server confirms `preference`)
 * 3. Commonalities with liked work (creators NEVER labeled as director)
 * 4. Contrast-only `reason.comparison` (`pick_only`, `liked_only`, `minutes_delta` — marked NOT used for ranking)
 * 5. On-demand Viewing Highlights (`prose.viewing` — ONLY fetched when user expands 看点;
 *    hidden completely when null; displays source + "not used for ranking"; failure preserves base reasons)
 * 6. Viewing profile tags + collapsible raw verifiable evidence (<details>)
 */
export function WhyThisPanel({
  item,
  filters,
  metadata,
  explanationData,
  explanationLoading,
  explanationError,
  proseLoading = false,
  proseError = null,
  onRequestProse,
  streamingText = null,
  isStreaming = false,
  onStopStream,
  isSyntheticFixture = false,
}: WhyThisPanelProps) {
  const { locale, t } = useI18n();
  const [viewingExpanded, setViewingExpanded] = useState(false);
  const isEn = locale === 'en';
  const sep = isEn ? ', ' : '、';

  if (explanationLoading && !streamingText) {
    return (
      <div className="why5-loading" role="status" aria-live="polite" data-testid="why5-loading">
        <div className="skeleton-shimmer why5-skel-line" style={{ width: '78%' }} />
        <div className="skeleton-shimmer why5-skel-line" style={{ width: '92%' }} />
        <div className="skeleton-shimmer why5-skel-line" style={{ width: '64%' }} />
        <span className="why5-loading-label">{t.detail.explanationLoading}</span>
      </div>
    );
  }

  if (explanationError === 'stale') {
    return (
      <p className="detail-unavailable" role="alert" data-testid="detail-explanation-stale">
        {t.detail.explanationStale}
      </p>
    );
  }

  if (explanationError === 'unavailable') {
    return (
      <p className="detail-unavailable" role="alert" data-testid="detail-explanation-unavailable">
        {t.detail.explanationUnavailable}
      </p>
    );
  }

  const hasServer =
    explanationData !== null && explanationData.item_key === item.item_key;
  const formattedServer = hasServer
    ? formatExplanationResponse(explanationData, locale)
    : null;
  const fallbackLines = buildGroundedExplanations(item, filters, metadata, locale);

  const isPersonalized = formattedServer?.personalized ?? false;
  const prefReason = hasServer
    ? explanationData.reasons.find((r) => r.kind === 'preference')
    : undefined;
  const comparison = prefReason?.comparison ?? null;
  const prose = hasServer ? (explanationData.prose ?? null) : null;
  const viewing = prose?.viewing ?? null;

  const prefLine = formattedServer?.lines.find((l) => l.kind === 'preference');
  const filterLine = formattedServer?.lines.find((l) => l.kind === 'filters');
  const exploreLine = formattedServer?.lines.find((l) => l.kind === 'exploration');
  const diversityLine = formattedServer?.lines.find((l) => l.kind === 'diversity');

  // Contrast-only comparison lines (strictly marked NOT used for ranking).
  const comparisonItems: string[] = [];
  if (comparison) {
    if (comparison.pick_only.length > 0) {
      const names = comparison.pick_only.map((tag) => translateTheme(tag, locale)).join(sep);
      comparisonItems.push(isEn ? `Only this title: ${names}` : `仅这部包含：${names}`);
    }
    if (comparison.liked_only.length > 0) {
      const names = comparison.liked_only.map((tag) => translateTheme(tag, locale)).join(sep);
      comparisonItems.push(isEn ? `Only liked reference: ${names}` : `仅喜欢的那部包含：${names}`);
    }
    if (comparison.minutes_delta != null && comparison.minutes_delta !== 0) {
      const abs = Math.abs(comparison.minutes_delta);
      comparisonItems.push(
        comparison.minutes_delta > 0
          ? isEn
            ? `${abs} min longer than reference`
            : `比参照作品长 ${abs} 分钟`
          : isEn
            ? `${abs} min shorter than reference`
            : `比参照作品短 ${abs} 分钟`,
      );
    }
  }

  // Fallback difference note from raw evidence pairs when server did not send `comparison`.
  let evidenceDiffNote: string | null = null;
  if (comparisonItems.length === 0 && hasServer && isPersonalized && prefReason) {
    const yearEv = prefReason.evidence.find((e) => e.field === 'release_year');
    const minEv = prefReason.evidence.find((e) => e.field === 'minutes');
    const diffParts: string[] = [];
    if (yearEv && yearEv.values.length === 2) {
      const a = Number(yearEv.values[0]);
      const b = Number(yearEv.values[1]);
      if (Number.isFinite(a) && Number.isFinite(b) && a !== b && Math.abs(a - b) <= 3) {
        diffParts.push(
          isEn
            ? `Released ${Math.abs(a - b)} yr apart (${a} vs ${b})`
            : `年份相差 ${Math.abs(a - b)} 年（${a} / ${b}）`,
        );
      }
    }
    if (minEv && minEv.values.length === 2) {
      const a = Number(minEv.values[0]);
      const b = Number(minEv.values[1]);
      if (Number.isFinite(a) && Number.isFinite(b) && a !== b && Math.abs(a - b) <= 10) {
        diffParts.push(
          isEn
            ? `Runtime differs by ${Math.abs(a - b)} min (${a} vs ${b} min)`
            : `片长相差 ${Math.abs(a - b)} 分钟（${a} / ${b} 分钟）`,
        );
      }
    }
    if (diffParts.length > 0) {
      evidenceDiffNote = diffParts.join(isEn ? '; ' : '；');
    }
  }

  // Highlight prefers template-generated `prose.ranking` when loaded.
  const highlightText =
    prose?.ranking?.trim() ||
    (isPersonalized && prefLine
      ? prefLine.text
      : filterLine
        ? filterLine.text
        : exploreLine
          ? exploreLine.text
          : diversityLine
            ? diversityLine.text
            : fallbackLines[0]?.text ??
              (isEn
                ? 'Insufficient verifiable evidence for a personalized summary.'
                : '依据不足，暂不提供个人化理由。'));

  // Viewing experience / style summary using ONLY actual tags + duration/episodes.
  const styleTags = Array.from(
    new Set([...(item.evidence ?? []), ...(metadata?.genres ?? []), ...(metadata?.themes ?? [])]),
  ).slice(0, 5);
  const experienceParts: string[] = [];
  if (styleTags.length > 0) {
    experienceParts.push(
      isEn
        ? `Tags: ${styleTags.map((tag) => translateTheme(tag, locale)).join(sep)}`
        : `风格标签：${styleTags.map((tag) => translateTheme(tag, locale)).join(sep)}`,
    );
  }
  if (filters.domain === 'movie' && item.minutes != null) {
    experienceParts.push(
      isEn ? `Runtime ${formatMinutes(item.minutes, locale)}` : `片长 ${formatMinutes(item.minutes, locale)}`,
    );
  } else if (filters.domain === 'anime' && item.episodes != null) {
    experienceParts.push(formatEpisodes(item.episodes, locale, true));
  }

  const handleToggleViewing = () => {
    const next = !viewingExpanded;
    setViewingExpanded(next);
    if (next && hasServer && !prose && !proseLoading && onRequestProse) {
      onRequestProse();
    }
  };

  return (
    <div className="why5-panel" data-testid="why5-panel">
      {isSyntheticFixture && (
        <p className="why5-fixture-note">
          {isEn ? 'Synthetic demo fixture — not a live model explanation.' : '合成演示样例，非真实在线模型解释。'}
        </p>
      )}

      {/* 1. One-line highlight / template-written prose.ranking */}
      <div className="why5-highlight" data-testid="why5-highlight">
        <Sparkles size={14} className="why5-highlight-icon" aria-hidden="true" />
        <p className="why5-highlight-text">{highlightText}</p>
      </div>

      {/* Optional streaming output slot */}
      {streamingText && (
        <div className="why5-stream" role="status" aria-live="polite">
          <p className="why5-copy">{streamingText}</p>
          {isStreaming && onStopStream && (
            <button type="button" className="why5-stop-btn" onClick={onStopStream}>
              <Square size={10} fill="currentColor" aria-hidden="true" />
              <span>{isEn ? 'Stop' : '停止'}</span>
            </button>
          )}
        </div>
      )}

      <div className="why5-layers" data-testid="detail-explanation-list">
        {/* 2. Why it fits you (strictly when server confirms preference) */}
        {isPersonalized && prefLine && (
          <div className="why5-layer" data-reason-kind="preference">
            <div className="why5-layer-label">{isEn ? 'Why it fits you' : '为什么适合你'}</div>
            <p className="why5-copy">{t.detail.explanationPersonalized}</p>
          </div>
        )}

        {/* 3. Commonalities with liked work */}
        {prefLine && (
          <div className="why5-layer" data-reason-kind="commonalities">
            <div className="why5-layer-label">
              {isEn ? 'Commonalities' : '与喜欢作品的共同点'}
            </div>
            <p className="why5-copy">{prefLine.text}</p>
          </div>
        )}

        {/* 4. Contrast-only comparison (explicitly marked NOT used for ranking) */}
        {comparisonItems.length > 0 && (
          <div
            className="why5-layer why5-layer--comparison"
            data-reason-kind="comparison"
            data-testid="why5-comparison-section"
          >
            <div className="why5-layer-label">
              <GitCompareArrows size={11} aria-hidden="true" />
              <span>
                {isEn
                  ? 'Comparison only · not used for ranking'
                  : '仅作对照 · 未参与排序'}
              </span>
            </div>
            <p className="why5-copy">{comparisonItems.join(isEn ? '; ' : '；')}</p>
          </div>
        )}

        {/* Fallback verifiable differences from evidence pairs */}
        {comparisonItems.length === 0 && evidenceDiffNote && (
          <div className="why5-layer" data-reason-kind="differences">
            <div className="why5-layer-label">
              <GitCompareArrows size={11} aria-hidden="true" />
              <span>{isEn ? 'Notable differences' : '值得注意的差异'}</span>
            </div>
            <p className="why5-copy">{evidenceDiffNote}</p>
          </div>
        )}

        {/* Non-personalized honest note when no preference link exists */}
        {!isPersonalized && (
          <p className="detail-explanation-note" data-reason-kind="none">
            {t.detail.explanationNotPersonalized}
          </p>
        )}

        {/* 5. Style / viewing experience (verified tags + runtime only) */}
        {experienceParts.length > 0 && (
          <div className="why5-layer" data-reason-kind="experience">
            <div className="why5-layer-label">
              {isEn ? 'Viewing profile' : '风格与观影体验'}
            </div>
            <p className="why5-copy">{experienceParts.join(' · ')}</p>
          </div>
        )}

        {/* Extra structured lines (filters / diversity / exploration) */}
        {formattedServer
          ? formattedServer.lines
              .filter(
                (l) =>
                  l.kind === 'filters' ||
                  l.kind === 'diversity' ||
                  l.kind === 'exploration' ||
                  l.kind === 'none',
              )
              .map((line) => (
                <div key={line.id} className="why5-layer" data-reason-kind={line.kind}>
                  <div className="why5-layer-label">{line.label}</div>
                  <p className="why5-copy">{line.text}</p>
                </div>
              ))
          : null}
      </div>

      {/* 5b. On-demand Viewing Highlights (?include=comparison&include=prose) */}
      {hasServer && onRequestProse && (!prose || viewing !== null) && (
        <div className="why5-viewing-wrap">
          <button
            type="button"
            className="why5-summary why5-viewing-toggle"
            aria-expanded={viewingExpanded}
            data-testid="why5-viewing-toggle"
            onClick={handleToggleViewing}
          >
            <Sparkles size={12} aria-hidden="true" />
            <span>{isEn ? 'Viewing highlights' : '展开看点'}</span>
            <ChevronDown
              size={13}
              className={`why5-chevron ${viewingExpanded ? 'is-open' : ''}`}
              aria-hidden="true"
            />
          </button>

          {viewingExpanded && (
            <div className="why5-viewing-body">
              {proseLoading && (
                <div className="why5-prose-loading" role="status" data-testid="why5-prose-loading">
                  <Loader2 size={13} className="onboarding-spinner" aria-hidden="true" />
                  <span>{isEn ? 'Loading highlights…' : '正在加载看点…'}</span>
                </div>
              )}

              {!proseLoading && proseError && (
                <p className="detail-unavailable" role="status" data-testid="why5-prose-error">
                  {proseError}
                </p>
              )}

              {!proseLoading && viewing && (
                <div className="why5-layer why5-layer--viewing" data-testid="why5-viewing-section">
                  <div className="why5-layer-label">
                    <span>
                      {viewing.source === 'model'
                        ? isEn
                          ? 'Model wording (checked) · not used for ranking'
                          : '模型措辞（已核对）· 来自作品资料 · 未参与排序'
                        : isEn
                          ? 'Template from item facts · not used for ranking'
                          : '资料模板生成 · 来自作品资料 · 未参与排序'}
                    </span>
                  </div>
                  <p className="why5-copy">{viewing.text}</p>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* 6. Collapsible verifiable evidence details */}
      <details className="why5-details" data-testid="why5-evidence-details">
        <summary className="why5-summary">
          <Tag size={12} aria-hidden="true" />
          <span>{isEn ? 'View recommendation basis' : '查看推荐依据'}</span>
          <ChevronDown size={13} className="why5-chevron" aria-hidden="true" />
        </summary>
        <ul className="explanation-list why5-evidence-list">
          {(formattedServer ? formattedServer.lines : fallbackLines).map((line) => (
            <li key={line.id} className="explanation-item">
              <span className="explanation-label">{line.label}</span>
              <span>{line.text}</span>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
