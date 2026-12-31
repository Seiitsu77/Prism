import {
  AlertTriangle,
  Film,
  History,
  MessageSquareText,
  Play,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Undo2,
} from 'lucide-react';
import type {
  DirectFeedbackAction,
  Domain,
  FeedbackRecord,
  Filters,
  Item,
  PrismApiError,
  SessionState,
} from '../types/contract';
import type { MetadataProvider } from '../types/presentation';
import { displayTitle, type DisplayItem } from '../presentation/bilingualTitles';
import { useI18n } from '../i18n/I18nContext';
import { MESSAGES } from '../i18n/messages';
import type { Locale } from '../presentation/bilingualTitles';
import { FilterBar } from './FilterBar';
import { RecommendationCard } from './RecommendationCard';
import { PrismLogo } from './PrismLogo';
import { OnboardingFlow, type OnboardingStep } from './OnboardingFlow';

export type RequestErrorSource = 'session' | 'recommend' | 'feedback' | 'chat';

interface DashboardViewProps {
  session: SessionState;
  loading: boolean;
  /** True while a chat request is in flight: keeps current list visible while disabling duplicate mutations. */
  actionsBusy?: boolean;
  error: PrismApiError | null;
  errorSource?: RequestErrorSource | null;
  canRetry: boolean;
  savedKeys: string[];
  likedKeys: string[];
  feedbackHistory: FeedbackRecord[];
  activeEventIds: string[];
  isServerFeedback: boolean;
  metadataProvider: MetadataProvider | null;
  displayEntries?: Record<string, DisplayItem>;
  displayLookupPending?: boolean;
  displayLookupFailed?: boolean;
  unsupportedDisplayPolicy?: string | null;
  preferMovieFirst?: boolean;
  isHttpMode?: boolean;
  showOnboarding?: boolean;
  onboardingStep?: OnboardingStep;
  onboardingDomain?: Domain;
  onboardingSelectedGenres?: readonly string[];
  onboardingActiveSeedGenres?: readonly string[];
  onboardingSubmittingKeys?: ReadonlySet<string>;
  onOnboardingChooseDomain?: (domain: Domain) => void;
  onOnboardingToggleGenre?: (genre: string) => void;
  onOnboardingDiscoverWithGenres?: (genres: string[]) => void;
  onOnboardingLikeItem?: (item: Item) => void;
  onOnboardingBackToDomain?: () => void;
  onOnboardingBackToGenres?: () => void;
  onOnboardingRetryDiscover?: () => void;
  onOnboardingComplete?: () => void;
  onOnboardingSkip?: () => void;
  onOpenLikedLibrary?: () => void;
  chosenItem?: { item: Item; domain: Domain } | null;
  onChooseItem?: (item: Item) => void;
  onClearChosenItem?: () => void;
  onSwitchDomain?: (domain: Domain) => void;
  onUpdateFilters: (next: Filters) => void;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
  onUndoEvent: (eventId: string) => void;
  onOpenDetail: (item: Item) => void;
  onWhyThis?: (item: Item) => void;
  onRefreshSession: () => void;
  onRetry: () => void;
  onDismissError: () => void;
  onOpenAssistant: () => void;
}

export function describeError(
  error: PrismApiError,
  source?: RequestErrorSource | null,
  locale: Locale = 'zh-CN',
): { title: string; tone: 'warn' | 'err'; needsRefresh: boolean } {
  const e = MESSAGES[locale].errors;
  if (error.code === 'IDEMPOTENCY_CONFLICT') {
    return {
      title: e.idempotencyTitle,
      tone: 'err',
      needsRefresh: true,
    };
  }
  if (error.code === 'STALE_STATE') {
    return {
      title: e.staleTitle,
      tone: 'warn',
      needsRefresh: true,
    };
  }
  if (error.code === 'EVENT_NOT_FOUND') {
    return {
      title: e.eventNotFoundTitle,
      tone: 'warn',
      needsRefresh: true,
    };
  }
  if (error.status === 404 || error.code === 'SNAPSHOT_NOT_FOUND') {
    return {
      title: e.snapshotNotFoundTitle,
      tone: 'warn',
      needsRefresh: true,
    };
  }
  if (error.status === 503 || error.code === 'SERVICE_UNAVAILABLE') {
    return {
      title:
        source === 'feedback'
          ? e.unavailableFeedback
          : source === 'recommend'
            ? e.unavailableRecommend
            : e.unavailableGeneric,
      tone: 'err',
      needsRefresh: false,
    };
  }
  if (error.status === 422 || error.code === 'INVALID_PARAMS') {
    return {
      title: e.invalidParams,
      tone: 'warn',
      needsRefresh: false,
    };
  }
  return {
    title:
      source === 'feedback'
        ? e.failedFeedback
        : source === 'recommend'
          ? e.failedRecommend
          : e.failedGeneric,
    tone: 'err',
    needsRefresh: false,
  };
}

export function DashboardView({
  session,
  loading,
  actionsBusy = false,
  error,
  errorSource = null,
  canRetry,
  savedKeys,
  likedKeys,
  feedbackHistory,
  activeEventIds,
  isServerFeedback,
  metadataProvider,
  displayEntries = {},
  displayLookupPending = false,
  displayLookupFailed = false,
  unsupportedDisplayPolicy = null,
  preferMovieFirst = false,
  isHttpMode = false,
  showOnboarding = false,
  onboardingStep = 'domain',
  onboardingDomain,
  onboardingSelectedGenres,
  onboardingActiveSeedGenres,
  onboardingSubmittingKeys,
  onOnboardingChooseDomain,
  onOnboardingToggleGenre,
  onOnboardingDiscoverWithGenres,
  onOnboardingLikeItem,
  onOnboardingBackToDomain,
  onOnboardingBackToGenres,
  onOnboardingRetryDiscover,
  onOnboardingComplete,
  onOnboardingSkip,
  onOpenLikedLibrary,
  chosenItem = null,
  onChooseItem,
  onClearChosenItem,
  onSwitchDomain,
  onUpdateFilters,
  onFeedback,
  onUndoEvent,
  onOpenDetail,
  onWhyThis,
  onRefreshSession,
  onRetry,
  onDismissError,
  onOpenAssistant,
}: DashboardViewProps) {
  const { locale, t } = useI18n();
  const { domain } = session.filters;
  const domainText = t.domain[domain];
  const isAnime = domain === 'anime';
  const otherDomain: Domain = isAnime ? 'movie' : 'anime';

  const controlsBusy = loading || actionsBusy;
  const hasFilters =
    session.filters.themes.length > 0 ||
    (isAnime && session.filters.max_episodes != null) ||
    (!isAnime && session.filters.max_minutes != null);

  const errorMeta = error ? describeError(error, errorSource, locale) : null;
  const personalizationText =
    likedKeys.length > 0
      ? t.dashboard.likedCountNote(likedKeys.length, hasFilters)
      : hasFilters
        ? t.dashboard.filteredNote
        : null;
  const isOnboardingStepActive =
    showOnboarding &&
    (onboardingStep === 'genres' ||
      onboardingStep === 'preferences' ||
      (onboardingStep === 'domain' && (session.items.length > 0 || hasFilters)));

  const resolveTitleForItem = (itemKey: string, fallbackTitle?: string): string => {
    const entry = displayEntries[itemKey];
    if (entry && entry.item_key === itemKey) {
      return displayTitle({ item_key: itemKey, title: fallbackTitle ?? '' }, locale, entry);
    }
    return fallbackTitle ?? '';
  };

  const formatActivityText = (ev: FeedbackRecord): string => {
    const shownTitle = ev.item_key
      ? resolveTitleForItem(ev.item_key, ev.item_title)
      : (ev.item_title ?? '');
    if (!shownTitle) {
      switch (ev.action) {
        case 'save':
          return t.dashboard.actionPhrasesNoTitle.saved;
        case 'like':
          return t.dashboard.actionPhrasesNoTitle.liked;
        case 'watched':
          return t.dashboard.actionPhrasesNoTitle.watched;
        case 'skip':
          return t.dashboard.actionPhrasesNoTitle.skipped;
        case 'undo':
          return t.dashboard.actionPhrases.undone;
        case 'chat_event':
          return t.dashboard.actionPhrases.chatEvent;
      }
    }
    switch (ev.action) {
      case 'save':
        return t.dashboard.actionPhrases.saved(shownTitle);
      case 'like':
        return t.dashboard.actionPhrases.liked(shownTitle);
      case 'watched':
        return t.dashboard.actionPhrases.watched(shownTitle);
      case 'skip':
        return t.dashboard.actionPhrases.skipped(shownTitle);
      case 'undo':
        return t.dashboard.actionPhrases.undone;
      case 'chat_event':
        return t.dashboard.actionPhrases.chatEvent;
    }
  };

  return (
    <div className="prism-main-inner">
      {/* Domain Hero — restrained editorial header */}
      <section className="domain-hero" aria-label={domainText.heroTitle}>
        <div className="domain-hero-top">
          <div>
            <div className="domain-eyebrow">
              {isAnime ? <Sparkles size={12} /> : <Film size={12} />}
              <span>{domainText.eyebrow}</span>
            </div>
            <h1 className="domain-title">{domainText.heroTitle}</h1>
            <p className="domain-subtitle">{domainText.heroSubtitle}</p>
          </div>

          <div className="summary-inline" aria-label={t.dashboard.summaryAria}>
            <div className="summary-pill">
              <span className="summary-pill-label">{t.dashboard.currentRecs}</span>
              <span className="summary-pill-value mono-num" data-testid="candidate-count">
                {session.items.length}
              </span>
            </div>
            <div className="summary-pill">
              <span className="summary-pill-label">{t.dashboard.saved}</span>
              <span className="summary-pill-value mono-num" data-testid="saved-count">
                {savedKeys.length}
              </span>
            </div>
            <div className="summary-pill">
              <span className="summary-pill-label">{t.dashboard.liked}</span>
              <span className="summary-pill-value mono-num" data-testid="liked-count">
                {likedKeys.length}
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Domain-specific Filter Bar */}
      <FilterBar filters={session.filters} busy={controlsBusy} onUpdateFilters={onUpdateFilters} />

      {/* Local-only final selection confirmation banner */}
      {chosenItem && (
        <section
          className="chosen-banner"
          aria-label={t.dashboard.chosenHeading(
            resolveTitleForItem(chosenItem.item.item_key, chosenItem.item.title),
          )}
          data-testid="chosen-banner"
        >
          <div className="chosen-banner-main">
            <div className="chosen-banner-icon" aria-hidden="true">
              <Play size={14} fill="currentColor" />
            </div>
            <div className="chosen-banner-copy">
              <div className="chosen-banner-title">
                {t.dashboard.chosenHeading(
                  resolveTitleForItem(chosenItem.item.item_key, chosenItem.item.title),
                )}
              </div>
              <div className="chosen-banner-sub">{t.dashboard.chosenSub}</div>
            </div>
          </div>
          <div className="chosen-banner-actions">
            <button
              type="button"
              className="icon-btn"
              onClick={() => onOpenDetail(chosenItem.item)}
            >
              {t.dashboard.viewDetail}
            </button>
            {onClearChosenItem && (
              <button
                type="button"
                className="icon-btn"
                data-testid="chosen-banner-clear"
                onClick={onClearChosenItem}
              >
                {t.dashboard.clearChoice}
              </button>
            )}
          </div>
        </section>
      )}

      {/* Unsupported server display policy notice (no infinite refresh, no client reorder) */}
      {unsupportedDisplayPolicy && !isOnboardingStepActive && (
        <p
          className="lookup-fallback-note"
          role="note"
          data-testid="unsupported-display-policy-note"
        >
          {t.dashboard.displayPolicyUnsupported(unsupportedDisplayPolicy)}
        </p>
      )}

      {/* Non-blocking bilingual lookup degraded notice (Movie only) */}
      {displayLookupFailed && !unsupportedDisplayPolicy && !isAnime && !isOnboardingStepActive && (
        <p className="lookup-fallback-note" role="note" data-testid="lookup-fallback-note">
          {t.dashboard.lookupErrorNote}
        </p>
      )}

      {/* Error / Conflict Banner (suppressed here during Onboarding Step 2+ to avoid duplicates) */}
      {!isOnboardingStepActive && error && errorMeta && (
        <div
          className={`alert-banner ${errorMeta.tone === 'warn' ? 'alert-banner--warn' : ''}`}
          role="alert"
          data-testid="error-banner"
          data-error-code={error.code}
        >
          <div className="alert-banner-content">
            <AlertTriangle
              size={18}
              style={{
                flexShrink: 0,
                marginTop: 2,
                color: errorMeta.tone === 'warn' ? 'var(--status-warn)' : 'var(--status-err)',
              }}
            />
            <div>
              <div className="alert-banner-title">{errorMeta.title}</div>
              <div className="alert-banner-msg">{error.message}</div>
            </div>
          </div>
          <div className="alert-banner-actions">
            {errorMeta.needsRefresh && (
              <button type="button" className="accent-btn" onClick={onRefreshSession}>
                <RefreshCw size={13} />
                <span>{t.dashboard.refreshList}</span>
              </button>
            )}
            {canRetry && (
              <button type="button" className="accent-btn" onClick={onRetry}>
                <RotateCcw size={13} />
                <span>{t.dashboard.retryOriginal}</span>
              </button>
            )}
            <button type="button" className="icon-btn" onClick={onDismissError}>
              {t.dashboard.dismiss}
            </button>
          </div>
        </div>
      )}

      {/* Results Header */}
      <div className="section-header">
        <h2 className="section-title">
          <span>{domainText.sectionTitle}</span>
          <span className="status-pill" style={{ fontSize: 10, padding: '2px 9px' }}>
            {domainText.layoutLabel}
          </span>
        </h2>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          {personalizationText && !isOnboardingStepActive && (
            likedKeys.length > 0 && onOpenLikedLibrary ? (
              <button
                type="button"
                className="personalization-note"
                data-testid="personalization-note"
                onClick={onOpenLikedLibrary}
              >
                {personalizationText} · {t.dashboard.likedNoteSuffix}
              </button>
            ) : (
              <span className="personalization-note" data-testid="personalization-note">
                {personalizationText}
              </span>
            )
          )}
          <span className="section-meta">
            {loading
              ? t.dashboard.updating
              : session.items.length > 0
                ? t.dashboard.countMeta(session.items.length)
                : t.dashboard.waitingMeta}
          </span>
        </div>
      </div>

      {/* Main Content Area: Onboarding Genres/Prefs / Loading / Empty (+ Onboarding Domain) / Cards */}
      {isOnboardingStepActive &&
      onOnboardingChooseDomain &&
      onOnboardingLikeItem &&
      onOnboardingBackToDomain &&
      onOnboardingRetryDiscover &&
      onOnboardingComplete &&
      onOnboardingSkip ? (
        <OnboardingFlow
          step={onboardingStep}
          selectedDomain={onboardingDomain ?? domain}
          selectedGenres={onboardingSelectedGenres}
          activeSeedGenres={onboardingActiveSeedGenres}
          items={session.items}
          snapshotId={session.snapshot_id}
          likedKeys={likedKeys}
          loading={loading}
          submittingItemKeys={onboardingSubmittingKeys ?? new Set()}
          error={error}
          errorSource={errorSource}
          canRetry={canRetry}
          metadataProvider={metadataProvider}
          displayEntries={displayEntries}
          preferMovieFirst={preferMovieFirst}
          onChooseDomain={onOnboardingChooseDomain}
          onToggleGenre={onOnboardingToggleGenre}
          onDiscoverWithGenres={onOnboardingDiscoverWithGenres}
          onLikeItem={onOnboardingLikeItem}
          onBackToDomain={onOnboardingBackToDomain}
          onBackToGenres={onOnboardingBackToGenres}
          onRetryDiscover={onOnboardingRetryDiscover}
          onRetry={onRetry}
          onRefreshSession={onRefreshSession}
          onDismissError={onDismissError}
          onComplete={onOnboardingComplete}
          onSkip={onOnboardingSkip}
          onOpenAssistant={onOpenAssistant}
        />
      ) : loading ? (
        <div
          className={`cards-layout--${domain}`}
          data-testid="loading-skeleton"
          aria-busy="true"
          aria-label={t.dashboard.updating}
        >
          {[0, 1].map((idx) => (
            <div
              key={idx}
              className={`skeleton-card rec-card--${domain}`}
              style={{ pointerEvents: 'none' }}
            >
              <div
                className="skeleton-shimmer"
                style={{
                  width: '100%',
                  minHeight: isAnime ? 210 : 196,
                }}
              />
              <div className="rec-body">
                <div className="skeleton-shimmer" style={{ height: 22, width: '62%', borderRadius: 8 }} />
                <div className="skeleton-shimmer" style={{ height: 12, width: '40%', borderRadius: 6 }} />
                <div className="skeleton-shimmer" style={{ height: 22, width: '32%', borderRadius: 99 }} />
                <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                  <div className="skeleton-shimmer" style={{ height: 32, flex: 1, borderRadius: 8 }} />
                  <div className="skeleton-shimmer" style={{ height: 32, flex: 1, borderRadius: 8 }} />
                  <div className="skeleton-shimmer" style={{ height: 32, flex: 1, borderRadius: 8 }} />
                </div>
              </div>
            </div>
          ))}
        </div>
      ) : session.items.length === 0 ? (
        showOnboarding &&
        !hasFilters &&
        onOnboardingChooseDomain &&
        onOnboardingLikeItem &&
        onOnboardingBackToDomain &&
        onOnboardingRetryDiscover &&
        onOnboardingComplete &&
        onOnboardingSkip ? (
          <div data-testid="empty-state">
            <OnboardingFlow
              step="domain"
              selectedDomain={onboardingDomain ?? domain}
              items={session.items}
              snapshotId={session.snapshot_id}
              likedKeys={likedKeys}
              loading={loading}
              submittingItemKeys={onboardingSubmittingKeys ?? new Set()}
              error={error}
              metadataProvider={metadataProvider}
              preferMovieFirst={preferMovieFirst}
              onChooseDomain={onOnboardingChooseDomain}
              onLikeItem={onOnboardingLikeItem}
              onBackToDomain={onOnboardingBackToDomain}
              onRetryDiscover={onOnboardingRetryDiscover}
              onComplete={onOnboardingComplete}
              onSkip={onOnboardingSkip}
              onOpenAssistant={onOpenAssistant}
            />
          </div>
        ) : (
        <section
          className="empty-panel"
          data-testid="empty-state"
          data-state={isHttpMode && isAnime && !hasFilters ? 'anime-preparing' : 'empty'}
        >
          <div className="empty-prism-ring">
            <PrismLogo domain={domain} size={30} />
          </div>
          <h3 className="empty-title">
            {!hasFilters
              ? isHttpMode && isAnime
                ? t.dashboard.animePreparingTitle
                : t.dashboard.emptyTitleNoFilter
              : t.dashboard.emptyTitleFiltered}
          </h3>
          <p className="empty-desc">
            {!hasFilters
              ? isHttpMode && isAnime
                ? t.dashboard.animePreparingDesc
                : domainText.emptyPrompt
              : t.dashboard.emptyDescFiltered}
          </p>
          <div className="empty-actions">
            {!hasFilters ? (
              isHttpMode && isAnime && onSwitchDomain ? (
                <>
                  <button
                    type="button"
                    className="accent-btn"
                    data-testid="back-to-movies-btn"
                    onClick={() => onSwitchDomain('movie')}
                  >
                    {t.dashboard.backToMoviesBtn}
                  </button>
                  <button type="button" className="icon-btn" onClick={onOpenAssistant}>
                    <MessageSquareText size={14} />
                    <span>{t.dashboard.openAssistantBtn}</span>
                  </button>
                </>
              ) : (
              <>
                <button
                  type="button"
                  className="accent-btn"
                  data-testid="re-recommend-btn"
                  onClick={() => onUpdateFilters({ ...session.filters })}
                >
                  <RefreshCw size={14} />
                  <span>{t.dashboard.reRecommendBtn}</span>
                </button>
                <button type="button" className="icon-btn" onClick={onOpenAssistant}>
                  <MessageSquareText size={14} />
                  <span>{t.dashboard.openAssistantBtn}</span>
                </button>
                {onSwitchDomain && (
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => onSwitchDomain(otherDomain)}
                  >
                    {isAnime ? t.dashboard.switchToMovie : t.dashboard.switchToAnime}
                  </button>
                )}
              </>
              )
            ) : (
              <>
                {isAnime && session.filters.max_episodes != null && (
                  <button
                    type="button"
                    className="accent-btn"
                    onClick={() =>
                      onUpdateFilters({ domain: 'anime', themes: [...session.filters.themes] })
                    }
                  >
                    {t.dashboard.relaxEpisodeBtn}
                  </button>
                )}
                {!isAnime && session.filters.max_minutes != null && (
                  <button
                    type="button"
                    className="accent-btn"
                    onClick={() =>
                      onUpdateFilters({ domain: 'movie', themes: [...session.filters.themes] })
                    }
                  >
                    {t.dashboard.relaxMinuteBtn}
                  </button>
                )}
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => onUpdateFilters({ domain, themes: [] })}
                >
                  {t.dashboard.clearFiltersBtn}
                </button>
                {onSwitchDomain && (
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => onSwitchDomain(otherDomain)}
                  >
                    {isAnime ? t.dashboard.switchToMovie : t.dashboard.switchToAnime}
                  </button>
                )}
              </>
            )}
          </div>
        </section>
        )
      ) : (
        <div className={`cards-layout--${domain}`} data-testid={`cards-grid-${domain}`}>
          {session.items
            .filter((item) => {
              const entry = displayEntries[item.item_key];
              if (entry && entry.item_key === item.item_key) {
                const zh = entry.title_zh_cn?.trim();
                const en = entry.title_en?.trim();
                // Phase 5 rule: never render confirmed-untitled placeholder cards in discovery grids.
                if (!zh && !en) return false;
              }
              const trimmed = item.title.trim();
              if (!trimmed || trimmed === 'Title unavailable' || trimmed === '片名待补') {
                return false;
              }
              return true;
            })
            .map((item, idx) => (
            <RecommendationCard
              key={item.item_key}
              item={item}
              rank={idx + 1}
              domain={domain}
              metadata={metadataProvider ? metadataProvider(item) : null}
              displayEntry={displayEntries[item.item_key]}
              displayLookupPending={displayLookupPending}
              snapshotId={session.snapshot_id}
              busy={controlsBusy}
              isSaved={savedKeys.includes(item.item_key)}
              isLiked={likedKeys.includes(item.item_key)}
              isChosen={chosenItem?.item.item_key === item.item_key}
              onFeedback={onFeedback}
              onOpenDetail={onOpenDetail}
              onWhyThis={onWhyThis}
              onChooseItem={onChooseItem}
            />
          ))}
        </div>
      )}

      {/* Compact Recent Actions Section (no raw IDs or JSON dumps) */}
      <section className="inspector-grid" aria-label={t.dashboard.recentTitle}>
        <div className="inspector-card">
          <h3 className="inspector-title">
            <History size={13} />
            <span>{t.dashboard.recentTitle}</span>
          </h3>
          {feedbackHistory.length === 0 ? (
            <p className="mock-popover-sub">{t.library.emptyActivity}</p>
          ) : (
            <div className="event-list">
              {feedbackHistory.map((ev) => {
                const canUndo =
                  ev.action !== 'undo' &&
                  !ev.undone &&
                  activeEventIds.includes(ev.event_id);

                return (
                  <div
                    key={ev.event_id}
                    className={`event-row ${ev.undone ? 'is-undone' : ''}`}
                    data-testid={`activity-row-${ev.event_id}`}
                  >
                    <span className="event-row-text">{formatActivityText(ev)}</span>
                    {ev.action !== 'undo' &&
                      (canUndo ? (
                        <button
                          type="button"
                          className="msg-inline-action"
                          disabled={controlsBusy}
                          onClick={() => onUndoEvent(ev.event_id)}
                        >
                          <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                          {t.dashboard.undo}
                        </button>
                      ) : (
                        !isServerFeedback && (
                          <span style={{ fontSize: 11, color: 'var(--ink-faint)' }}>
                            {t.dashboard.undone}
                          </span>
                        )
                      ))}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
