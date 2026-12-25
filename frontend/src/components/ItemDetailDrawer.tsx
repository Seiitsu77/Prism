import { useEffect, useId, useRef } from 'react';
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
  buildGroundedExplanations,
  resolveDisplayTitles,
  resolveRuntimeMinutes,
  uniqueTags,
} from '../presentation/mediaMetadata';
import { formatExplanationResponse } from '../presentation/explanationFormatter';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';
import { useDialogA11y } from '../hooks/useDialogA11y';
import { ItemArtwork } from './ItemArtwork';
import { MetadataAttribution } from './MetadataAttribution';

interface ItemDetailDrawerProps {
  item: Item | null;
  metadata: MediaPresentationMetadata | null;
  displayEntry?: DisplayItem;
  displayLookupPending?: boolean;
  metadataLoading?: boolean;
  explanationData?: ExplanationResponse | null;
  explanationLoading?: boolean;
  explanationError?: 'stale' | 'unavailable' | null;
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
  metadata,
  displayEntry,
  displayLookupPending = false,
  metadataLoading = false,
  explanationData = null,
  explanationLoading = false,
  explanationError = null,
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
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const whySectionRef = useRef<HTMLElement>(null);

  useDialogA11y(
    item !== null,
    onClose,
    drawerRef,
    closeBtnRef,
    item ? `[data-testid="rec-card-${item.item_key}"] .rec-artwork-btn` : undefined,
  );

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
  const explanations = buildGroundedExplanations(item, { ...filters, domain }, metadata, locale);
  const formattedServerExplanation =
    explanationData &&
    explanationData.item_key === item.item_key &&
    explanationData.snapshot_id === snapshotId
      ? formatExplanationResponse(explanationData, locale)
      : null;

  return (
    <div
      className="drawer-overlay"
      role="presentation"
      onClick={(ev) => {
        if (ev.target === ev.currentTarget) onClose();
      }}
    >
      <div
        ref={drawerRef}
        className="detail-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        data-testid="item-detail-drawer"
        data-domain={domain}
      >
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
          <div className={`detail-artwork-frame ${!isAnime ? 'detail-artwork-frame--movie' : ''}`}>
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

          <div className="detail-content">
            <div>
              <h2 id={titleId} className={`detail-title ${titlePending ? 'rec-title--pending' : ''}`}>
                {primaryTitle}
              </h2>
              {originalTitle && (
                <p className="detail-original-title">{originalTitle}</p>
              )}
              <p className="detail-item-key mono-num" data-testid="detail-item-key">
                {t.card.itemKeyLabel}: {item.item_key}
              </p>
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
              {explanationLoading ? (
                <p className="detail-explanation-note" role="status">
                  {t.detail.explanationLoading}
                </p>
              ) : explanationError === 'stale' ? (
                <p className="detail-unavailable" role="alert" data-testid="detail-explanation-stale">
                  {t.detail.explanationStale}
                </p>
              ) : explanationError === 'unavailable' ? (
                <p className="detail-unavailable" role="alert" data-testid="detail-explanation-unavailable">
                  {t.detail.explanationUnavailable}
                </p>
              ) : formattedServerExplanation ? (
                <>
                  <p className="detail-explanation-note">
                    {formattedServerExplanation.personalized
                      ? t.detail.explanationPersonalized
                      : t.detail.explanationNotPersonalized}
                  </p>
                  <ul className="explanation-list" data-testid="detail-explanation-list">
                    {formattedServerExplanation.lines.map((line) => (
                      <li key={line.id} className="explanation-item" data-reason-kind={line.kind}>
                        <span className="explanation-label">{line.label}</span>
                        <span>{line.text}</span>
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <>
                  <p className="detail-explanation-note">
                    {t.detail.explanationNotPersonalized}
                  </p>
                  <ul className="explanation-list" data-testid="detail-explanation-list">
                    {explanations.map((line) => (
                      <li key={line.id} className="explanation-item">
                        <span className="explanation-label">{line.label}</span>
                        <span>{line.text}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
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
  );
}
