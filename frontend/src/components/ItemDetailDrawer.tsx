import { useEffect, useId, useLayoutEffect, useRef } from 'react';
import {
  Bookmark,
  Calendar,
  Check,
  Clock,
  FastForward,
  Heart,
  Layers,
  Play,
  Sparkles,
  Undo2,
  X,
} from 'lucide-react';
import type { DirectFeedbackAction, ExplanationResponse, Filters, Item } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import { parseDomainFromItemKey } from '../presentation/domainRegistry';
import {
  displaySecondaryTitle,
  displayTitle,
  isPendingLocalizedTitle,
  type DisplayItem,
} from '../presentation/bilingualTitles';
import {
  resolveDisplayTitles,
  resolveRuntimeMinutes,
  uniqueTags,
} from '../presentation/mediaMetadata';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';
import { useDialogA11y } from '../hooks/useDialogA11y';
import { ItemArtwork } from './ItemArtwork';
import { MetadataAttribution } from './MetadataAttribution';
import { WhyThisPanel } from './WhyThisPanel';

export interface PosterOriginRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

interface ItemDetailDrawerProps {
  item: Item | null;
  originRect?: PosterOriginRect | null;
  metadata: MediaPresentationMetadata | null;
  displayEntry?: DisplayItem;
  displayLookupPending?: boolean;
  metadataLoading?: boolean;
  explanationData?: ExplanationResponse | null;
  explanationLoading?: boolean;
  explanationError?: 'stale' | 'unavailable' | null;
  proseLoading?: boolean;
  proseError?: string | null;
  onRequestProse?: () => void;
  focusSection?: 'why' | null;
  openedFromSearch?: boolean;
  filters: Filters;
  snapshotId: string | null;
  busy: boolean;
  isSaved: boolean;
  isLiked: boolean;
  isChosen?: boolean;
  activeSaveEventId?: string;
  activeLikeEventId?: string;
  onClose: () => void;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
  onUndoEvent: (eventId: string) => void;
  onChooseItem?: (item: Item) => void;
}

export function ItemDetailDrawer({
  item,
  originRect = null,
  metadata,
  displayEntry,
  displayLookupPending = false,
  metadataLoading = false,
  explanationData = null,
  explanationLoading = false,
  explanationError = null,
  proseLoading = false,
  proseError = null,
  onRequestProse,
  focusSection = null,
  openedFromSearch = false,
  filters,
  snapshotId,
  busy,
  isSaved,
  isLiked,
  isChosen = false,
  activeSaveEventId,
  activeLikeEventId,
  onClose,
  onFeedback,
  onUndoEvent,
  onChooseItem,
}: ItemDetailDrawerProps) {
  const { locale, t } = useI18n();
  const titleId = useId();
  const drawerRef = useRef<HTMLDivElement>(null);
  const posterStageRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const whySectionRef = useRef<HTMLElement>(null);

  useDialogA11y(
    item !== null,
    onClose,
    drawerRef,
    closeBtnRef,
    item ? `[data-testid="rec-card-${item.item_key}"] .rec-artwork-btn` : undefined,
  );

  // Shared-element FLIP animation: smoothly fly the clicked poster to the left theatre stage.
  useLayoutEffect(() => {
    if (!item || !originRect) return;
    const posterEl = posterStageRef.current;
    if (!posterEl || typeof posterEl.getBoundingClientRect !== 'function') return;
    const reduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) return;

    const target = posterEl.getBoundingClientRect();
    if (target.width <= 0 || target.height <= 0 || originRect.width <= 0 || originRect.height <= 0) {
      return;
    }

    const dx = originRect.left - target.left;
    const dy = originRect.top - target.top;
    const sx = originRect.width / target.width;
    const sy = originRect.height / target.height;

    posterEl.style.transition = 'none';
    posterEl.style.transformOrigin = 'top left';
    posterEl.style.transform = `translate3d(${dx}px, ${dy}px, 0) scale(${sx}, ${sy})`;
    posterEl.style.opacity = '0.92';

    const raf = window.requestAnimationFrame(() => {
      posterEl.style.transition =
        'transform 420ms cubic-bezier(0.22, 1, 0.36, 1), opacity 220ms ease';
      posterEl.style.transform = 'translate3d(0, 0, 0) scale(1, 1)';
      posterEl.style.opacity = '1';
    });

    const cleanupTimer = window.setTimeout(() => {
      posterEl.style.transition = '';
      posterEl.style.transformOrigin = '';
      posterEl.style.transform = '';
      posterEl.style.opacity = '';
    }, 480);

    return () => {
      window.cancelAnimationFrame(raf);
      window.clearTimeout(cleanupTimer);
    };
  }, [item?.item_key, originRect]);

  useEffect(() => {
    if (!item || focusSection !== 'why') return;
    const target = whySectionRef.current;
    if (target && typeof target.scrollIntoView === 'function') {
      const reduced =
        typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      target.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
    }
  }, [focusSection, item]);

  if (!item) return null;

  const parsedDomain = parseDomainFromItemKey(item.item_key);
  const domain = parsedDomain === 'unknown' ? filters.domain : parsedDomain;
  const isAnime = domain === 'anime';
  const actionsDisabled = busy || !snapshotId;

  const fallbackTitles = resolveDisplayTitles(item, metadata);
  const hasMatchingDisplayEntry = displayEntry && displayEntry.item_key === item.item_key;
  const isMissingTitle = Boolean(
    hasMatchingDisplayEntry &&
      !displayEntry.title_zh_cn?.trim() &&
      !displayEntry.title_en?.trim(),
  );
  const titlePending = isPendingLocalizedTitle(
    item,
    locale,
    displayEntry,
    displayLookupPending,
  );
  const primaryTitle = titlePending
    ? t.card.loadingTitle
    : hasMatchingDisplayEntry
      ? displayTitle(item, locale, displayEntry)
      : fallbackTitles.primaryTitle;
  const originalTitle = titlePending
    ? null
    : hasMatchingDisplayEntry
      ? displaySecondaryTitle(item, locale, displayEntry)
      : locale === 'en'
        ? null
        : fallbackTitles.originalTitle;
  const effectivePosterUrl =
    (hasMatchingDisplayEntry ? displayEntry.poster_url : null) ?? metadata?.poster_url ?? null;

  const runtimeMinutes = resolveRuntimeMinutes(item, metadata);
  const genres = uniqueTags(metadata?.genres);
  const themes = uniqueTags(metadata?.themes);
  const validExplanation =
    explanationData &&
    explanationData.item_key === item.item_key &&
    explanationData.snapshot_id === snapshotId
      ? explanationData
      : null;

  return (
    <div
      className="drawer-overlay theatre-overlay"
      role="presentation"
      onClick={(ev) => {
        if (ev.target === ev.currentTarget) onClose();
      }}
    >
      <div
        ref={drawerRef}
        className="detail-drawer theatre-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        data-testid="item-detail-drawer"
        data-domain={domain}
        data-item-key={item.item_key}
      >
        <div
          ref={posterStageRef}
          className={`theatre-poster-stage ${!isAnime ? 'is-movie' : 'is-anime'}`}
          data-testid="theatre-poster-stage"
        >
          <div className={`detail-artwork-frame theatre-artwork-frame ${!isAnime ? 'detail-artwork-frame--movie' : ''}`}>
            <ItemArtwork
              itemKey={item.item_key}
              isMissingTitle={isMissingTitle}
              posterUrl={effectivePosterUrl}
              posterAlt={metadata?.poster_alt}
              posterKind={effectivePosterUrl ? undefined : metadata?.poster_kind}
              domain={domain}
              title={primaryTitle}
              tags={uniqueTags(genres, themes, item.evidence)}
              releaseYear={metadata?.release_year ?? null}
              runtimeMinutes={!isAnime ? runtimeMinutes : null}
            />
            <div className="detail-artwork-scrim" aria-hidden="true" />
            <div className="detail-artwork-badges">
              {isChosen && (
                <span className="rec-state-badge rec-state-badge--chosen">
                  <Play size={11} fill="currentColor" />
                  {t.card.chosenBadge}
                </span>
              )}
              {isSaved && (
                <span className="rec-state-badge">
                  <Bookmark size={11} fill="currentColor" />
                  {t.card.savedBadge}
                </span>
              )}
              {isLiked && (
                <span className="rec-state-badge rec-state-badge--like">
                  <Heart size={11} fill="currentColor" />
                  {t.card.likedBadge}
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="theatre-card-panel">
          <div className="drawer-header">
            <div className="drawer-header-meta">
              <span className="status-pill" style={{ fontSize: 11 }}>
                {t.domain[domain].detailLabel}
              </span>
              {metadata?.release_label ? (
                <span className="drawer-release-meta">{metadata.release_label}</span>
              ) : metadata?.release_year ? (
                <span className="drawer-release-meta mono-num">{metadata.release_year}</span>
              ) : null}
            </div>

            <button
              ref={closeBtnRef}
              type="button"
              className="icon-btn"
              aria-label={t.detail.closeAria}
              onClick={onClose}
            >
              <X size={16} />
            </button>
          </div>

          <div className="drawer-scroll">

          <div className="detail-content">
            <div>
              <h2 id={titleId} className={`detail-title ${titlePending ? 'rec-title--pending' : ''}`}>
                {primaryTitle}
              </h2>
              {originalTitle && (
                <p className="detail-original-title">{originalTitle}</p>
              )}
            </div>

            <div className="detail-facts">
              {isAnime && item.episodes != null && (
                <span className="detail-fact mono-num">
                  <Layers size={13} />
                  {formatEpisodes(item.episodes, locale, true)}
                </span>
              )}
              {!isAnime && runtimeMinutes != null && (
                <span className="detail-fact mono-num">
                  <Clock size={13} />
                  {formatMinutes(runtimeMinutes, locale)}
                </span>
              )}
              {metadata?.release_year && (
                <span className="detail-fact mono-num">
                  <Calendar size={13} />
                  {metadata.release_year}
                </span>
              )}
              {isAnime && metadata?.series_info && (
                <span className="detail-fact">{metadata.series_info}</span>
              )}
            </div>

            <div className="detail-actions" role="group" aria-label={t.detail.actionsAria}>
              <button
                type="button"
                className="card-action-btn card-action-btn--watched"
                disabled={actionsDisabled}
                onClick={() => {
                  onFeedback('watched', item);
                  onClose();
                }}
              >
                <Check size={14} />
                <span>{t.card.watched}</span>
              </button>
              <button
                type="button"
                className={`card-action-btn ${isSaved ? 'is-active' : ''}`}
                disabled={actionsDisabled}
                aria-pressed={isSaved}
                onClick={() => onFeedback('save', item)}
              >
                <Bookmark size={14} fill={isSaved ? 'currentColor' : 'none'} />
                <span>{isSaved ? t.card.saved : t.card.save}</span>
              </button>
              <button
                type="button"
                className={`card-action-btn ${isLiked ? 'is-active' : ''}`}
                disabled={actionsDisabled}
                aria-pressed={isLiked}
                onClick={() => onFeedback('like', item)}
              >
                <Heart size={14} fill={isLiked ? 'currentColor' : 'none'} />
                <span>{isLiked ? t.card.liked : t.card.like}</span>
              </button>
              <button
                type="button"
                className="card-action-btn"
                disabled={actionsDisabled}
                onClick={() => {
                  onFeedback('skip', item);
                  onClose();
                }}
              >
                <FastForward size={14} />
                <span>{t.card.skip}</span>
              </button>
            </div>

            {onChooseItem && (
              <button
                type="button"
                className={`choose-cta-btn ${isChosen ? 'is-chosen' : ''}`}
                data-testid="detail-choose-btn"
                aria-pressed={isChosen}
                onClick={() => onChooseItem(item)}
              >
                <Play size={14} fill="currentColor" aria-hidden="true" />
                <span>{isChosen ? t.card.chosen : t.card.choose}</span>
              </button>
            )}

            {!snapshotId && (
              <p className="detail-unavailable" data-testid="detail-snapshot-unavailable">
                {openedFromSearch ? t.detail.explanationViewOnlyNotice : t.detail.snapshotUnavailable}
              </p>
            )}

            {(activeSaveEventId || activeLikeEventId) && (
              <div className="detail-undo-row">
                {activeSaveEventId && (
                  <button
                    type="button"
                    className="msg-inline-action"
                    disabled={busy}
                    onClick={() => onUndoEvent(activeSaveEventId)}
                  >
                    <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                    {t.detail.undoSave}
                  </button>
                )}
                {activeLikeEventId && (
                  <button
                    type="button"
                    className="msg-inline-action"
                    disabled={busy}
                    onClick={() => onUndoEvent(activeLikeEventId)}
                  >
                    <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                    {t.detail.undoLike}
                  </button>
                )}
              </div>
            )}

            <section
              ref={whySectionRef}
              className="detail-section"
              aria-label={t.detail.whyHeading}
              data-testid="detail-why-section"
            >
              <h3 className="detail-section-title">
                <Sparkles size={13} style={{ color: 'var(--accent-highlight)' }} />
                <span>{t.detail.whyHeading}</span>
              </h3>
              <WhyThisPanel
                key={`${item.item_key}-${locale}-${snapshotId ?? 'none'}`}
                item={item}
                filters={{ ...filters, domain }}
                metadata={metadata}
                explanationData={validExplanation}
                explanationLoading={explanationLoading}
                explanationError={explanationError}
                proseLoading={proseLoading}
                proseError={proseError}
                onRequestProse={onRequestProse}
              />
            </section>

            <section className="detail-section" aria-label={t.detail.synopsisHeading}>
              <h3 className="detail-section-title">{t.detail.synopsisHeading}</h3>
              {metadataLoading ? (
                <div className="detail-meta-loading" data-testid="detail-metadata-loading">
                  <div className="skeleton-shimmer" style={{ height: 14, width: '92%', borderRadius: 6 }} />
                  <div className="skeleton-shimmer" style={{ height: 14, width: '84%', borderRadius: 6 }} />
                  <div className="skeleton-shimmer" style={{ height: 14, width: '60%', borderRadius: 6 }} />
                </div>
              ) : metadata?.description ? (
                <p className="detail-description">{metadata.description}</p>
              ) : (
                <p className="detail-unavailable" data-testid="detail-metadata-unavailable">
                  {t.detail.synopsisUnavailable}
                </p>
              )}
              <MetadataAttribution metadata={metadata} />
            </section>

            {(genres.length > 0 || themes.length > 0) && (
              <section className="detail-section" aria-label={t.detail.tagsHeading}>
                <h3 className="detail-section-title">{t.detail.tagsHeading}</h3>
                <div className="detail-tags-group">
                  {genres.map((genre) => (
                    <span key={`g-${genre}`} className="meta-tag">
                      {translateTheme(genre, locale)}
                    </span>
                  ))}
                  {themes.map((theme) => (
                    <span key={`t-${theme}`} className="evidence-chip">
                      {translateTheme(theme, locale)}
                    </span>
                  ))}
                </div>
              </section>
            )}
          </div>
          </div>
        </div>
      </div>
    </div>
  );
}
