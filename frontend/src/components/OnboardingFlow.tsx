import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  Clock,
  Film,
  Heart,
  Layers,
  Loader2,
  MessageSquareText,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Tag,
} from 'lucide-react';
import type { Domain, Item, PrismApiError } from '../types/contract';
import type { MetadataProvider } from '../types/presentation';
import { displayTitle, type DisplayItem } from '../presentation/bilingualTitles';
import { MOVIE_TARGET_GENRES } from '../constants/catalog';
import { uniqueTags } from '../presentation/mediaMetadata';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';
import { ItemArtwork } from './ItemArtwork';
import { describeError, type RequestErrorSource } from './DashboardView';

export type OnboardingStep = 'domain' | 'genres' | 'preferences';

const TARGET_LIKE_GOAL = 3;

interface OnboardingFlowProps {
  step: OnboardingStep;
  selectedDomain: Domain;
  selectedGenres?: readonly string[];
  activeSeedGenres?: readonly string[];
  items: Item[];
  snapshotId: string | null;
  likedKeys: string[];
  loading: boolean;
  submittingItemKeys: ReadonlySet<string>;
  error: PrismApiError | null;
  errorSource?: RequestErrorSource | null;
  canRetry?: boolean;
  metadataProvider: MetadataProvider | null;
  displayEntries?: Record<string, DisplayItem>;
  /** True in HTTP mode so brand-new sessions prioritize Movies while keeping Anime & Skip visible. */
  preferMovieFirst?: boolean;
  onChooseDomain: (domain: Domain) => void;
  onToggleGenre?: (genre: string) => void;
  onDiscoverWithGenres?: (genres: string[]) => void;
  onLikeItem: (item: Item) => void;
  onBackToDomain: () => void;
  onBackToGenres?: () => void;
  onRetryDiscover: () => void;
  onRetry?: () => void;
  onRefreshSession?: () => void;
  onDismissError?: () => void;
  onComplete: () => void;
  onSkip: () => void;
  onOpenAssistant: () => void;
}

export function OnboardingFlow({
  step,
  selectedDomain,
  selectedGenres = [],
  activeSeedGenres = [],
  items,
  snapshotId,
  likedKeys,
  loading,
  submittingItemKeys,
  error,
  errorSource = null,
  canRetry = false,
  metadataProvider,
  displayEntries = {},
  preferMovieFirst = false,
  onChooseDomain,
  onToggleGenre,
  onDiscoverWithGenres,
  onLikeItem,
  onBackToDomain,
  onBackToGenres,
  onRetryDiscover,
  onRetry,
  onRefreshSession,
  onDismissError,
  onComplete,
  onSkip,
  onOpenAssistant,
}: OnboardingFlowProps) {
  const { locale, t } = useI18n();
  const isAnime = selectedDomain === 'anime';
  const sep = locale === 'en' ? ', ' : '、';
  const likedCount = likedKeys.length;
  const hiddenLikedInDomain = likedKeys.filter(
    (key) => key.startsWith(`${selectedDomain}:`) && !items.some((it) => it.item_key === key),
  ).length;
  const queueBusy = submittingItemKeys.size > 0;
  const errorMeta = error ? describeError(error, errorSource, locale) : null;

  const progressState: 'empty' | 'partial' | 'ready' =
    likedCount === 0 ? 'empty' : likedCount >= TARGET_LIKE_GOAL ? 'ready' : 'partial';
  const progressPercent = Math.min(100, Math.round((likedCount / TARGET_LIKE_GOAL) * 100));

  if (step === 'domain') {
    return (
      <section
        className="onboarding-card"
        aria-label={t.onboarding.domainTitle}
        data-testid="onboarding-flow"
        data-step="domain"
      >
        <div className="onboarding-top">
          <span className="onboarding-step-pill mono-num">{t.onboarding.step1Pill}</span>
          <button
            type="button"
            className="onboarding-skip-link"
            onClick={onSkip}
            data-testid="onboarding-skip-btn"
          >
            {t.onboarding.skipAndExplore}
          </button>
        </div>

        <div className="onboarding-copy">
          <h2 className="onboarding-title">{t.onboarding.domainTitle}</h2>
          <p className="onboarding-desc">{t.onboarding.domainDesc}</p>
          {preferMovieFirst && (
            <p className="onboarding-http-note" data-testid="onboarding-http-movie-hint">
              {t.onboarding.httpMovieHint}
            </p>
          )}
        </div>

        <div className="onboarding-domain-grid" role="group" aria-label={t.domainSwitchAria}>
          {preferMovieFirst ? (
            <>
              <button
                type="button"
                className="onboarding-domain-choice onboarding-domain-choice--movie onboarding-domain-choice--primary"
                disabled={loading}
                data-testid="onboarding-choose-movie"
                onClick={() => onChooseDomain('movie')}
              >
                <div className="onboarding-domain-icon">
                  <Film size={20} />
                </div>
                <div className="onboarding-domain-text">
                  <span className="onboarding-domain-name">{t.onboarding.movieChoiceTitle}</span>
                  <span className="onboarding-domain-meta">{t.onboarding.movieChoiceMeta}</span>
                </div>
                <ArrowRight size={16} className="onboarding-domain-arrow" aria-hidden="true" />
              </button>

              <button
                type="button"
                className="onboarding-domain-choice onboarding-domain-choice--anime"
                disabled={loading}
                data-testid="onboarding-choose-anime"
                onClick={() => onChooseDomain('anime')}
              >
                <div className="onboarding-domain-icon">
                  <Sparkles size={20} />
                </div>
                <div className="onboarding-domain-text">
                  <span className="onboarding-domain-name">{t.onboarding.animeChoiceTitle}</span>
                  <span className="onboarding-domain-meta">{t.onboarding.animeChoiceMeta}</span>
                </div>
                <ArrowRight size={16} className="onboarding-domain-arrow" aria-hidden="true" />
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className="onboarding-domain-choice onboarding-domain-choice--anime"
                disabled={loading}
                data-testid="onboarding-choose-anime"
                onClick={() => onChooseDomain('anime')}
              >
                <div className="onboarding-domain-icon">
                  <Sparkles size={20} />
                </div>
                <div className="onboarding-domain-text">
                  <span className="onboarding-domain-name">{t.onboarding.animeChoiceTitle}</span>
                  <span className="onboarding-domain-meta">{t.onboarding.animeChoiceMeta}</span>
                </div>
                <ArrowRight size={16} className="onboarding-domain-arrow" aria-hidden="true" />
              </button>

              <button
                type="button"
                className="onboarding-domain-choice onboarding-domain-choice--movie"
                disabled={loading}
                data-testid="onboarding-choose-movie"
                onClick={() => onChooseDomain('movie')}
              >
                <div className="onboarding-domain-icon">
                  <Film size={20} />
                </div>
                <div className="onboarding-domain-text">
                  <span className="onboarding-domain-name">{t.onboarding.movieChoiceTitle}</span>
                  <span className="onboarding-domain-meta">{t.onboarding.movieChoiceMeta}</span>
                </div>
                <ArrowRight size={16} className="onboarding-domain-arrow" aria-hidden="true" />
              </button>
            </>
          )}
        </div>

        <div className="onboarding-footer">
          <button
            type="button"
            className="icon-btn"
            onClick={onOpenAssistant}
          >
            <MessageSquareText size={14} />
            <span>{t.onboarding.openAssistant}</span>
          </button>
          <span className="onboarding-hint">{t.onboarding.domainHint}</span>
        </div>
      </section>
    );
  }

  if (step === 'genres') {
    return (
      <section
        className="onboarding-card onboarding-card--wide"
        aria-label={t.onboarding.genresTitle}
        data-testid="onboarding-flow"
        data-step="genres"
      >
        <div className="onboarding-top">
          <div className="onboarding-top-left">
            <button
              type="button"
              className="onboarding-skip-link"
              disabled={loading}
              onClick={onBackToDomain}
              data-testid="onboarding-back-domain-btn"
            >
              <ArrowLeft size={13} />
              <span>{t.onboarding.backDomain}</span>
            </button>
            <span className="onboarding-step-pill mono-num">{t.onboarding.step2Pill}</span>
          </div>
          <button
            type="button"
            className="onboarding-skip-link"
            disabled={loading}
            onClick={onSkip}
            data-testid="onboarding-skip-btn"
          >
            {t.onboarding.skip}
          </button>
        </div>

        <div className="onboarding-copy">
          <h2 className="onboarding-title">{t.onboarding.genresTitle}</h2>
          <p className="onboarding-desc">
            {t.onboarding.genresDescPrefix}
            <strong>{t.onboarding.genresDescStrong}</strong>
            {t.onboarding.genresDescSuffix}
          </p>
        </div>

        <div
          className="onboarding-genre-grid"
          role="group"
          aria-label={t.filters.movieGenresAria}
          data-testid="onboarding-genre-grid"
        >
          {MOVIE_TARGET_GENRES.map((genre) => {
            const selected = selectedGenres.includes(genre);
            return (
              <button
                key={genre}
                type="button"
                className={`filter-chip onboarding-genre-chip ${selected ? 'is-selected' : ''}`}
                aria-pressed={selected}
                disabled={loading}
                data-testid={`onboarding-genre-${genre}`}
                onClick={() => onToggleGenre?.(genre)}
              >
                <Tag size={11} aria-hidden="true" />
                <span>{translateTheme(genre, locale)}</span>
              </button>
            );
          })}
        </div>

        <div className="onboarding-footer onboarding-footer--actions">
          <button
            type="button"
            className="icon-btn"
            disabled={loading}
            data-testid="onboarding-unsure-genres-btn"
            onClick={() => onDiscoverWithGenres?.([])}
          >
            <span>{t.onboarding.unsureBtn}</span>
          </button>

          <button
            type="button"
            className="accent-btn"
            disabled={loading}
            data-testid="onboarding-fetch-movies-btn"
            onClick={() => onDiscoverWithGenres?.([...selectedGenres])}
          >
            <span>
              {selectedGenres.length > 0
                ? t.onboarding.fetchWithCount(selectedGenres.length)
                : t.onboarding.fetchNoCount}
            </span>
            <ArrowRight size={14} />
          </button>
        </div>
      </section>
    );
  }

  return (
    <section
      className="onboarding-card onboarding-card--wide"
      aria-label={t.onboarding.prefsTitle(t.domain[selectedDomain].label)}
      data-testid="onboarding-flow"
      data-step="preferences"
    >
      <div className="onboarding-top">
        <div className="onboarding-top-left">
          {!isAnime && onBackToGenres ? (
            <button
              type="button"
              className="onboarding-skip-link"
              disabled={loading || queueBusy}
              onClick={onBackToGenres}
              data-testid="onboarding-back-genres-btn"
            >
              <ArrowLeft size={13} />
              <span>{t.onboarding.backGenres}</span>
            </button>
          ) : (
            <button
              type="button"
              className="onboarding-skip-link"
              disabled={loading || queueBusy}
              onClick={onBackToDomain}
              data-testid="onboarding-back-domain-btn"
            >
              <ArrowLeft size={13} />
              <span>{t.onboarding.backDomain}</span>
            </button>
          )}
          <span className="onboarding-step-pill mono-num">
            {isAnime ? t.onboarding.step2of2Pill : t.onboarding.step3Pill}
          </span>
        </div>
        <button
          type="button"
          className="onboarding-skip-link"
          disabled={queueBusy}
          onClick={onSkip}
          data-testid="onboarding-skip-btn"
        >
          {t.onboarding.skip}
        </button>
      </div>

      <div className="onboarding-copy">
        <h2 className="onboarding-title">
          {t.onboarding.prefsTitle(t.domain[selectedDomain].label)}
        </h2>
        <p className="onboarding-desc">{t.onboarding.prefsDesc}</p>
      </div>

      {!isAnime && activeSeedGenres.length > 0 && (
        <div className="onboarding-seed-filter-note" data-testid="onboarding-seed-filter-note">
          <Tag size={12} aria-hidden="true" />
          <span>
            {t.onboarding.seedFilterNote(
              activeSeedGenres.map((g) => translateTheme(g, locale)).join(sep),
            )}
          </span>
        </div>
      )}

      <div
        className={`onboarding-progress onboarding-progress--${progressState}`}
        data-testid="onboarding-progress-state"
        data-progress={progressState}
      >
        <div className="onboarding-progress-head">
          <span className="onboarding-progress-label">
            {progressState === 'empty'
              ? t.onboarding.progressEmpty
              : progressState === 'partial'
                ? t.onboarding.progressPartial(likedCount)
                : t.onboarding.progressReady(likedCount)}
          </span>
          <span className="onboarding-progress-count mono-num">
            {t.onboarding.progressCount(likedCount)}
          </span>
        </div>
        <div className="onboarding-progress-track" aria-hidden="true">
          <div
            className="onboarding-progress-fill"
            style={{ width: `${progressPercent}%` }}
          />
        </div>
      </div>

      {queueBusy && (
        <div className="onboarding-sync-note" role="status" aria-live="polite" data-testid="onboarding-sync-note">
          <Loader2 size={13} className="onboarding-spinner" />
          <span>{t.onboarding.syncing}</span>
        </div>
      )}

      {error && errorMeta && (
        <div
          className={`alert-banner ${errorMeta.tone === 'warn' ? 'alert-banner--warn' : ''}`}
          role="alert"
          data-testid="onboarding-error"
          data-error-code={error.code}
          data-error-source={errorSource ?? 'unknown'}
        >
          <div className="alert-banner-content">
            <AlertTriangle
              size={16}
              style={{
                flexShrink: 0,
                color: errorMeta.tone === 'warn' ? 'var(--status-warn)' : 'var(--status-err)',
              }}
            />
            <div>
              <div className="alert-banner-title">{errorMeta.title}</div>
              <div className="alert-banner-msg">{error.message}</div>
            </div>
          </div>
          <div className="alert-banner-actions">
            {errorMeta.needsRefresh && onRefreshSession && (
              <button
                type="button"
                className="accent-btn"
                onClick={onRefreshSession}
                disabled={loading || queueBusy}
              >
                <RefreshCw size={13} />
                <span>{t.dashboard.refreshList}</span>
              </button>
            )}
            {canRetry && onRetry && (
              <button
                type="button"
                className="accent-btn"
                onClick={onRetry}
                disabled={loading || queueBusy}
              >
                <RotateCcw size={13} />
                <span>{t.dashboard.retryOriginal}</span>
              </button>
            )}
            {onDismissError && (
              <button type="button" className="icon-btn" onClick={onDismissError}>
                {t.dashboard.dismiss}
              </button>
            )}
          </div>
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="onboarding-seed-grid" aria-busy="true" data-testid="onboarding-loading">
          {[0, 1, 2].map((idx) => (
            <div key={idx} className="onboarding-seed-card">
              <div className="skeleton-shimmer onboarding-seed-art" />
              <div className="onboarding-seed-body">
                <div className="skeleton-shimmer" style={{ height: 16, width: '70%', borderRadius: 6 }} />
                <div className="skeleton-shimmer" style={{ height: 12, width: '48%', borderRadius: 6 }} />
                <div className="skeleton-shimmer" style={{ height: 32, width: '100%', borderRadius: 8, marginTop: 8 }} />
              </div>
            </div>
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="onboarding-empty-seeds" data-testid="onboarding-empty-seeds">
          <p>
            {likedCount > 0
              ? t.onboarding.emptySeedsWithLikes(likedCount)
              : t.onboarding.emptySeeds}
          </p>
          <div className="onboarding-empty-actions">
            {!isAnime && onBackToGenres && (
              <button type="button" className="icon-btn" onClick={onBackToGenres} disabled={loading}>
                <ArrowLeft size={13} />
                <span>{t.onboarding.backGenres}</span>
              </button>
            )}
            {!isAnime && activeSeedGenres.length > 0 && onDiscoverWithGenres && (
              <button
                type="button"
                className="accent-btn"
                onClick={() => onDiscoverWithGenres([])}
                disabled={loading}
              >
                <span>{t.onboarding.relaxGenresBtn}</span>
              </button>
            )}
            <button type="button" className="icon-btn" onClick={onRetryDiscover} disabled={loading}>
              <RotateCcw size={13} />
              <span>{t.onboarding.retryDiscoverBtn}</span>
            </button>
            <button
              type="button"
              className="icon-btn"
              onClick={() => onChooseDomain(isAnime ? 'movie' : 'anime')}
              disabled={loading}
            >
              <span>{isAnime ? t.dashboard.switchToMovie : t.dashboard.switchToAnime}</span>
            </button>
          </div>
        </div>
      ) : (
        <div className="onboarding-seed-grid" data-testid="onboarding-seed-grid">
          {items.map((item) => {
            const metadata = metadataProvider ? metadataProvider(item) : null;
            const displayEntry = displayEntries[item.item_key];
            const shownTitle =
              displayEntry && displayEntry.item_key === item.item_key
                ? displayTitle(item, locale, displayEntry)
                : item.title;
            const isLiked = likedKeys.includes(item.item_key);
            const isSubmitting = submittingItemKeys.has(item.item_key);
            const canSubmit = Boolean(snapshotId) && !isLiked && !isSubmitting;
            const tags = uniqueTags(item.evidence, isAnime ? metadata?.themes : metadata?.genres).slice(0, 2);

            return (
              <article
                key={item.item_key}
                className={`onboarding-seed-card ${isLiked ? 'is-liked' : ''}`}
                data-testid={`onboarding-item-${item.item_key}`}
              >
                <div className="onboarding-seed-art">
                  <ItemArtwork
                    itemKey={item.item_key}
                    isMissingTitle={Boolean(
                      displayEntry &&
                        displayEntry.item_key === item.item_key &&
                        !displayEntry.title_zh_cn?.trim() &&
                        !displayEntry.title_en?.trim(),
                    )}
                    posterUrl={(displayEntry?.item_key === item.item_key ? displayEntry.poster_url : null) ?? metadata?.poster_url}
                    posterAlt={metadata?.poster_alt}
                    posterKind={metadata?.poster_kind}
                    domain={selectedDomain}
                    title={shownTitle}
                    tags={tags}
                    releaseYear={metadata?.release_year ?? null}
                    runtimeMinutes={!isAnime ? item.minutes ?? null : null}
                    compact
                  />
                  {isLiked && (
                    <span className="onboarding-liked-badge">
                      <Check size={11} />
                      {t.onboarding.likedBadge}
                    </span>
                  )}
                </div>

                <div className="onboarding-seed-body">
                  <h3 className="onboarding-seed-title">{shownTitle}</h3>
                  <div className="onboarding-seed-meta">
                    {isAnime && item.episodes != null && (
                      <span className="mono-num">
                        <Layers size={11} /> {formatEpisodes(item.episodes, locale)}
                      </span>
                    )}
                    {!isAnime && item.minutes != null && (
                      <span className="mono-num">
                        <Clock size={11} /> {formatMinutes(item.minutes, locale)}
                      </span>
                    )}
                    {tags.map((tag) => (
                      <span key={tag} className="onboarding-seed-tag">
                        {translateTheme(tag, locale)}
                      </span>
                    ))}
                  </div>

                  <button
                    type="button"
                    className={`onboarding-like-btn ${isLiked ? 'is-active' : ''}`}
                    disabled={!canSubmit}
                    aria-pressed={isLiked}
                    data-testid={`onboarding-like-${item.item_key}`}
                    onClick={() => onLikeItem(item)}
                  >
                    {isSubmitting ? (
                      <>
                        <Loader2 size={13} className="onboarding-spinner" />
                        <span>{t.onboarding.submittingBtn}</span>
                      </>
                    ) : isLiked ? (
                      <>
                        <Heart size={13} fill="currentColor" />
                        <span>{t.onboarding.likedBtn}</span>
                      </>
                    ) : (
                      <>
                        <Heart size={13} />
                        <span>{t.onboarding.likeBtn}</span>
                      </>
                    )}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {!snapshotId && items.length > 0 && (
        <p className="detail-unavailable">{t.detail.snapshotUnavailable}</p>
      )}

      <div className="onboarding-footer onboarding-footer--actions">
        <span className="onboarding-hint mono-num" data-testid="onboarding-liked-summary">
          {likedCount > 0
            ? t.onboarding.likedSummary(likedCount, hiddenLikedInDomain)
            : t.onboarding.skipHint}
        </span>
        <button
          type="button"
          className="accent-btn"
          disabled={queueBusy || loading}
          data-testid="onboarding-continue-btn"
          onClick={onComplete}
        >
          <span>
            {likedCount > 0 ? t.onboarding.continueBtn : t.onboarding.continueEmptyBtn}
          </span>
          <ArrowRight size={14} />
        </button>
      </div>
    </section>
  );
}
