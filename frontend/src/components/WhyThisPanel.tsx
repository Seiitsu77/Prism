import {
  ChevronDown,
  GitCompareArrows,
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
  /** Optional streaming extension hook for future SSE explanations. */
  streamingText?: string | null;
  isStreaming?: boolean;
  onStopStream?: () => void;
  /** Marks synthetic demo fixture explanations clearly when previewing offline. */
  isSyntheticFixture?: boolean;
}

/**
 * Phase 5 Layered "Why This" Explanation Experience.
 * Structured hierarchy:
 * 1. One-line highlight (derived strictly from verifiable evidence)
 * 2. Why it fits you (only when category === 'preference' with substantive evidence)
 * 3. Commonalities with liked reference (creators NEVER labeled as director)
 * 4. Notable differences (only verifiable year/runtime contrast when substantive evidence exists)
 * 5. Style / viewing experience tags (only real provided tags/metadata, zero fabricated plot)
 * 6. Collapsible raw verifiable evidence chips (<details>)
 *
 * Strictly zero fabrication of plots, ratings, percentages, or preferences.
 */
export function WhyThisPanel({
  item,
  filters,
  metadata,
  explanationData,
  explanationLoading,
  explanationError,
  streamingText = null,
  isStreaming = false,
  onStopStream,
  isSyntheticFixture = false,
}: WhyThisPanelProps) {
  const { locale, t } = useI18n();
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
  const prefLine = formattedServer?.lines.find((l) => l.kind === 'preference');
  const filterLine = formattedServer?.lines.find((l) => l.kind === 'filters');
  const exploreLine = formattedServer?.lines.find((l) => l.kind === 'exploration');
  const diversityLine = formattedServer?.lines.find((l) => l.kind === 'diversity');

  // Extract verifiable difference note ONLY from real preference evidence pairs.
  let differenceNote: string | null = null;
  if (hasServer && isPersonalized) {
    const prefReason = explanationData.reasons.find((r) => r.kind === 'preference');
    const yearEv = prefReason?.evidence.find((e) => e.field === 'release_year');
    const minEv = prefReason?.evidence.find((e) => e.field === 'minutes');
    const diffParts: string[] = [];
    if (yearEv && yearEv.values.length === 2) {
      const a = Number(yearEv.values[0]);
      const b = Number(yearEv.values[1]);
      if (Number.isFinite(a) && Number.isFinite(b) && a !== b && Math.abs(a - b) <= 3) {
        diffParts.push(
          isEn ? `Released ${Math.abs(a - b)} yr apart (${a} vs ${b})` : `年份相差 ${Math.abs(a - b)} 年（${a} / ${b}）`,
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
      differenceNote = diffParts.join(isEn ? '; ' : '；');
    }
  }

  // Extract one-line highlight strictly from verified facts.
  const highlightText = isPersonalized && prefLine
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
              : '依据不足，暂不提供个人化理由。');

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

  return (
    <div className="why5-panel" data-testid="why5-panel">
      {isSyntheticFixture && (
        <p className="why5-fixture-note">
          {isEn ? 'Synthetic demo fixture — not a live model explanation.' : '合成演示样例，非真实在线模型解释。'}
        </p>
      )}

      {/* 1. One-line highlight */}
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

        {/* 4. Notable differences */}
        {differenceNote && (
          <div className="why5-layer" data-reason-kind="differences">
            <div className="why5-layer-label">
              <GitCompareArrows size={11} aria-hidden="true" />
              <span>{isEn ? 'Notable differences' : '值得注意的差异'}</span>
            </div>
            <p className="why5-copy">{differenceNote}</p>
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
              .filter((l) => l.kind === 'filters' || l.kind === 'diversity' || l.kind === 'exploration' || l.kind === 'none')
              .map((line) => (
                <div key={line.id} className="why5-layer" data-reason-kind={line.kind}>
                  <div className="why5-layer-label">{line.label}</div>
                  <p className="why5-copy">{line.text}</p>
                </div>
              ))
          : null}
      </div>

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
