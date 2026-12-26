import {
  Bookmark,
  Calendar,
  Check,
  Clock,
  FastForward,
  Heart,
  HelpCircle,
  Layers,
  Play,
} from 'lucide-react';
import type { DirectFeedbackAction, Domain, Item } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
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
import { ItemArtwork } from './ItemArtwork';

interface RecommendationCardProps {
  item: Item;
  rank: number;
  domain: Domain;
  metadata: MediaPresentationMetadata | null;
  displayEntry?: DisplayItem;
  displayLookupPending?: boolean;
  snapshotId: string | null;
  busy: boolean;
  isSaved: boolean;
  isLiked: boolean;
  isChosen?: boolean;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
  onOpenDetail: (item: Item) => void;
  onWhyThis?: (item: Item) => void;
  onChooseItem?: (item: Item) => void;
}

export function RecommendationCard({
  item,
  rank,
  domain,
  metadata,
  displayEntry,
  displayLookupPending = false,
  snapshotId,
  busy,
  isSaved,
  isLiked,
  isChosen = false,
  onFeedback,
  onOpenDetail,
  onWhyThis,
  onChooseItem,
}: RecommendationCardProps) {
  const { locale, t } = useI18n();
  const actionsDisabled = busy || !snapshotId;
  const isAnime = domain === 'anime';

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
  const evidenceTags = uniqueTags(item.evidence);

  const secondaryMetaParts: string[] = [];
  if (isAnime) {
    if (metadata?.series_info) secondaryMetaParts.push(metadata.series_info);
    if (metadata?.release_year) secondaryMetaParts.push(`${metadata.release_year}`);
  } else {
    if (metadata?.release_year) secondaryMetaParts.push(`${metadata.release_year}`);
    if (runtimeMinutes != null) secondaryMetaParts.push(formatMinutes(runtimeMinutes, locale));
  }

  return (
    <article
      className={`rec-card rec-card--${domain} ${isSaved ? 'is-saved' : ''} ${
        isLiked ? 'is-liked' : ''
      } ${isChosen ? 'is-chosen' : ''}`}
      data-testid={`rec-card-${item.item_key}`}
    >
      <button
        type="button"
        className="rec-artwork-btn"
        onClick={() => onOpenDetail(item)}
        aria-label={t.card.viewDetailAria(primaryTitle)}
      >
        <div className="rec-artwork">
          <span className="rec-rank-badge mono-num">#{rank}</span>

          <div className="rec-corner-badges">
            {isChosen && (
              <span className="rec-state-badge rec-state-badge--chosen" title={t.card.chosenBadge}>
                <Play size={10} fill="currentColor" />
                {t.card.chosenBadge}
              </span>
            )}
            {isSaved && (
              <span className="rec-state-badge" title={t.card.savedBadge}>
                <Bookmark size={10} fill="currentColor" />
                {t.card.savedBadge}
              </span>
            )}
            {isLiked && (
              <span className="rec-state-badge rec-state-badge--like" title={t.card.likedBadge}>
                <Heart size={10} fill="currentColor" />
                {t.card.likedBadge}
              </span>
            )}
          </div>

          <ItemArtwork
            itemKey={item.item_key}
            isMissingTitle={isMissingTitle || titlePending}
            posterUrl={effectivePosterUrl}
            posterAlt={metadata?.poster_alt}
            posterKind={effectivePosterUrl ? undefined : metadata?.poster_kind}
            domain={domain}
            title={primaryTitle}
            tags={uniqueTags(isAnime ? metadata?.themes : metadata?.genres, evidenceTags)}
            releaseYear={metadata?.release_year ?? null}
          />
        </div>
      </button>

      <div className="rec-body">
        <div className="rec-head">
          <div className="rec-head-copy">
            <button
              type="button"
              className="rec-title-btn"
              onClick={() => onOpenDetail(item)}
            >
              <h3 className={`rec-title ${titlePending ? 'rec-title--pending' : ''}`}>
                {primaryTitle}
              </h3>
            </button>

            <p className="rec-item-key mono-num" data-testid="card-item-key">
              {item.item_key}
            </p>

            {originalTitle && (
              <div className="rec-original-title" title={originalTitle}>
                {originalTitle}
              </div>
            )}

            <div className="rec-meta-line">
              {isAnime ? (
                <>
                  <span>{metadata?.series_info ?? t.card.animeSeriesFallback}</span>
                  {item.episodes != null && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="mono-num">
                        <Layers size={11} style={{ verticalAlign: '-1px', marginRight: 3 }} aria-hidden="true" />
                        {formatEpisodes(item.episodes, locale, true)}
                      </span>
                    </>
                  )}
                  {metadata?.release_year && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="mono-num">{metadata.release_year}</span>
                    </>
                  )}
                </>
              ) : (
                <>
                  {metadata?.release_year ? (
                    <span className="rec-meta-inline mono-num">
                      <Calendar size={11} aria-hidden="true" />
                      {metadata.release_year}
                    </span>
                  ) : (
                    <span>{t.card.movieFallback}</span>
                  )}
                  {runtimeMinutes != null && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="rec-meta-inline mono-num" data-testid="card-runtime">
                        <Clock size={11} aria-hidden="true" />
                        {formatMinutes(runtimeMinutes, locale)}
                      </span>
                    </>
                  )}
                </>
              )}
            </div>
          </div>
        </div>

        {isAnime && themes.length > 0 && (
          <div className="meta-tag-row" aria-label={t.filters.animeThemeLabel}>
            {themes.map((theme) => (
              <span key={theme} className="meta-tag">
                {translateTheme(theme, locale)}
              </span>
            ))}
          </div>
        )}

        {!isAnime && genres.length > 0 && (
          <div className="meta-tag-row" aria-label={t.filters.movieThemeLabel}>
            {genres.map((genre) => (
              <span key={genre} className="meta-tag">
                {translateTheme(genre, locale)}
              </span>
            ))}
          </div>
        )}

        {evidenceTags.length > 0 && (
          <div className="evidence-row">
            <span className="evidence-label">{t.card.evidenceLabel}</span>
            {evidenceTags.map((ev) => (
              <span key={ev} className="evidence-chip">
                {translateTheme(ev, locale)}
              </span>
            ))}
          </div>
        )}

        {secondaryMetaParts.length === 0 && evidenceTags.length === 0 && (
          <p className="rec-subtle-empty">{t.card.subtleEmpty}</p>
        )}

        <div className="rec-actions" role="group" aria-label={primaryTitle}>
          <button
            type="button"
            className="card-action-btn card-action-btn--watched"
            disabled={actionsDisabled}
            onClick={() => onFeedback('watched', item)}
            title={t.card.watched}
          >
            <Check size={13} />
            <span>{t.card.watched}</span>
          </button>
          <button
            type="button"
            className={`card-action-btn ${isSaved ? 'is-active' : ''}`}
            disabled={actionsDisabled}
            aria-pressed={isSaved}
            onClick={() => onFeedback('save', item)}
            title={t.card.save}
          >
            <Bookmark size={13} fill={isSaved ? 'currentColor' : 'none'} />
            <span>{isSaved ? t.card.saved : t.card.save}</span>
          </button>
          <button
            type="button"
            className={`card-action-btn card-action-btn--like ${isLiked ? 'is-active' : ''}`}
            disabled={actionsDisabled}
            aria-pressed={isLiked}
            onClick={() => onFeedback('like', item)}
            title={t.card.like}
          >
            <Heart size={13} fill={isLiked ? 'currentColor' : 'none'} />
            <span>{isLiked ? t.card.liked : t.card.like}</span>
          </button>
          <button
            type="button"
            className="card-action-btn"
            disabled={actionsDisabled}
            onClick={() => onFeedback('skip', item)}
            title={t.card.skip}
          >
            <FastForward size={13} />
            <span>{t.card.skip}</span>
          </button>
        </div>

        <div className="rec-secondary-row">
          <button
            type="button"
            className="why-btn"
            data-testid={`why-btn-${item.item_key}`}
            onClick={() => (onWhyThis ? onWhyThis(item) : onOpenDetail(item))}
          >
            <HelpCircle size={12} aria-hidden="true" />
            <span>{t.card.whyBtn}</span>
          </button>

          {onChooseItem && (
            <button
              type="button"
              className={`choose-cta-btn ${isChosen ? 'is-chosen' : ''}`}
              style={{ flex: 1 }}
              data-testid={`choose-btn-${item.item_key}`}
              aria-pressed={isChosen}
              onClick={() => onChooseItem(item)}
            >
              <Play size={13} fill="currentColor" aria-hidden="true" />
              <span>{isChosen ? t.card.chosen : t.card.choose}</span>
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
