import {
  AlertTriangle,
  ArrowLeft,
  Clock,
  Heart,
  Layers,
  Loader2,
  RefreshCw,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Undo2,
} from 'lucide-react';
import type {
  ActiveFeedbackEvent,
  Domain,
  SearchResultItem,
} from '../types/contract';
import type { SearchLikeOutcome } from './CatalogSearchBar';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';
import { ItemArtwork } from './ItemArtwork';

export interface SearchViewFilters {
  genres: string[];
  year: number | null;
  maxMinutes: number | null;
}

export interface SearchHitEntry {
  item: SearchResultItem;
  searchId: string;
  expiresAt: number | null;
}

interface SearchResultsViewProps {
  query: string;
  domain: Domain;
  isMockMode: boolean;
  loading: boolean;
  loadingMore: boolean;
  entries: SearchHitEntry[];
  totalCount: number | null;
  availableGenres: string[];
  availableYears: number[];
  filters: SearchViewFilters;
  nextCursor: string | null;
  errorState: 'none' | 'unavailable' | 'stale' | 'error';
  errorMessage: string;
  likeNotice: {
    kind: 'expired' | 'unavailable' | 'stale' | 'retryable' | 'error';
    message: string;
    retryKey?: string;
  } | null;
  likedKeys: readonly string[];
  activeEvents: readonly ActiveFeedbackEvent[];
  submittingKey: string | null;
  busy: boolean;
  onUpdateFilters: (next: SearchViewFilters) => void;
  onLoadMore: () => void;
  onSearchLike: (entry: SearchHitEntry) => Promise<SearchLikeOutcome | void>;
  onRetryLike: (retryKey: string) => void;
  onUndoLike: (eventId: string) => void;
  onOpenDetail: (item: SearchResultItem) => void;
  onBack: () => void;
  onRefreshSession: () => void;
}

const RUNTIME_OPTIONS = [90, 120, 150] as const;

function isDisplayableTitle(title: string | undefined | null): boolean {
  if (!title) return false;
  const t = title.trim();
  if (!t) return false;
  return t !== 'Title unavailable' && t !== '片名待补';
}

/**
 * Full-page Phase 5 Search Results View.
 * - Replaces the discovery grid cleanly while preserving pre-search filters & scroll on back.
 * - Displays poster grid, keyword, result count, homonym year+runtime disambiguation.
 * - Never exposes raw Wikidata QID, item_key, or "Title unavailable" cards.
 * - Full-match-set filtering works directly in mock mode; HTTP mode honestly notes
 *   backend filter contract is pending instead of misleadingly filtering only page 1.
 * - Unlike ALWAYS calls server `undo` via real active `event_id` (never local toggle).
 */
export function SearchResultsView({
  query,
  domain,
  isMockMode,
  loading,
  loadingMore,
  entries,
  totalCount,
  availableGenres,
  availableYears,
  filters,
  nextCursor,
  errorState,
  errorMessage,
  likeNotice,
  likedKeys,
  activeEvents,
  submittingKey,
  busy,
  onUpdateFilters,
  onLoadMore,
  onSearchLike,
  onRetryLike,
  onUndoLike,
  onOpenDetail,
  onBack,
  onRefreshSession,
}: SearchResultsViewProps) {
  const { locale, t } = useI18n();
  const isEn = locale === 'en';
  const isMovie = domain === 'movie';

  const visibleEntries = entries.filter((e) => isDisplayableTitle(e.item.title));
  const hasFilters =
    filters.genres.length > 0 || filters.year !== null || filters.maxMinutes !== null;
  const shownCount = totalCount ?? visibleEntries.length;

  const findActiveLikeEventId = (itemKey: string): string | undefined => {
    const matches = activeEvents.filter(
      (ev) => ev.action === 'like' && ev.item_key === itemKey,
    );
    return matches.length > 0 ? matches[matches.length - 1].event_id : undefined;
  };

  return (
    <section
      className="search-view"
      aria-label={isEn ? `Search results for ${query}` : `“${query}”的全片库搜索结果`}
      data-testid="search-results-view"
    >
      <div className="search-view-header">
        <button
          type="button"
          className="search-back-btn"
          data-testid="search-back-btn"
          onClick={onBack}
        >
          <ArrowLeft size={15} aria-hidden="true" />
          <span>{isEn ? 'Back to discovery' : '返回推荐列表'}</span>
        </button>

        <div className="search-view-copy">
          <div className="search-view-eyebrow">
            <Search size={12} aria-hidden="true" />
            <span>{isEn ? 'Full catalog search' : '全片库搜索'}</span>
          </div>
          <h1 className="search-view-title">
            {isEn ? `Results for “${query}”` : `“${query}”`}
          </h1>
          <p className="search-view-meta" data-testid="search-result-count">
            {loading
              ? t.search.searching
              : isEn
                ? `${shownCount} ${shownCount === 1 ? 'title' : 'titles'} matched · searching never changes your preferences`
                : `共找到 ${shownCount} 部 · 搜索行为不会写入你的偏好`}
          </p>
        </div>
      </div>

      {/* Full-match-set Filter Bar */}
      <div className="search-filter-bar" data-testid="search-filter-bar">
        <div className="search-filter-head">
          <SlidersHorizontal size={13} aria-hidden="true" />
          <span>{isEn ? 'Filter full results' : '筛选完整匹配结果'}</span>
          {hasFilters && isMockMode && (
            <button
              type="button"
              className="search-filter-clear"
              onClick={() => onUpdateFilters({ genres: [], year: null, maxMinutes: null })}
            >
              {isEn ? 'Clear' : '重置筛选'}
            </button>
          )}
        </div>

        {!isMockMode ? (
          <p className="search-filter-honest-note" data-testid="search-filter-pending-note">
            {isEn
              ? 'Server-side filtering across the full match set (genre, year, runtime) awaits backend contract extension. Showing server-ranked pages without filtering only page 1.'
              : '全匹配集的服务端类型、年份、时长筛选待后端接口扩展；当前按服务端完整分页返回，不对单页做误导性局部过滤。'}
          </p>
        ) : (
          <div className="search-filter-controls">
            {availableGenres.length > 0 && (
              <div className="search-filter-group" role="group" aria-label={isEn ? 'Filter by genre' : '按类型筛选'}>
                {availableGenres.map((genre) => {
                  const active = filters.genres.includes(genre);
                  return (
                    <button
                      key={genre}
                      type="button"
                      className={`filter-chip ${active ? 'is-selected' : ''}`}
                      aria-pressed={active}
                      data-testid={`search-filter-genre-${genre}`}
                      onClick={() =>
                        onUpdateFilters({
                          ...filters,
                          genres: active
                            ? filters.genres.filter((g) => g !== genre)
                            : [...filters.genres, genre],
                        })
                      }
                    >
                      {translateTheme(genre, locale)}
                    </button>
                  );
                })}
              </div>
            )}

            <div className="search-filter-selects">
              {availableYears.length > 0 && (
                <label className="search-select-wrap">
                  <span>{isEn ? 'Year' : '年份'}</span>
                  <select
                    aria-label={isEn ? 'Filter by year' : '按年份筛选'}
                    data-testid="search-filter-year"
                    value={filters.year ?? ''}
                    onChange={(ev) =>
                      onUpdateFilters({
                        ...filters,
                        year: ev.target.value ? Number(ev.target.value) : null,
                      })
                    }
                  >
                    <option value="">{isEn ? 'All years' : '全部年份'}</option>
                    {availableYears.map((yr) => (
                      <option key={yr} value={yr}>
                        {yr}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {isMovie && (
                <label className="search-select-wrap">
                  <span>{isEn ? 'Max runtime' : '时长上限'}</span>
                  <select
                    aria-label={isEn ? 'Filter by max runtime' : '按时长筛选'}
                    data-testid="search-filter-runtime"
                    value={filters.maxMinutes ?? ''}
                    onChange={(ev) =>
                      onUpdateFilters({
                        ...filters,
                        maxMinutes: ev.target.value ? Number(ev.target.value) : null,
                      })
                    }
                  >
                    <option value="">{isEn ? 'Any runtime' : '不限时长'}</option>
                    {RUNTIME_OPTIONS.map((mins) => (
                      <option key={mins} value={mins}>
                        {isEn ? `≤ ${mins} min` : `≤ ${mins} 分钟`}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Action / Retry Notice */}
      {likeNotice && (
        <div
          className={`alert-banner ${likeNotice.kind === 'error' ? '' : 'alert-banner--warn'}`}
          role="alert"
          data-testid={`search-view-like-${likeNotice.kind}`}
        >
          <div className="alert-banner-content">
            <AlertTriangle size={16} aria-hidden="true" />
            <span>{likeNotice.message}</span>
          </div>
          <div className="alert-banner-actions">
            {likeNotice.kind === 'stale' && (
              <button
                type="button"
                className="accent-btn"
                data-testid="search-view-refresh-btn"
                onClick={() => {
                  onBack();
                  onRefreshSession();
                }}
              >
                <RefreshCw size={13} />
                <span>{t.search.refreshBtn}</span>
              </button>
            )}
            {likeNotice.kind === 'retryable' && likeNotice.retryKey && (
              <button
                type="button"
                className="accent-btn"
                data-testid="search-view-retry-like-btn"
                onClick={() => onRetryLike(likeNotice.retryKey as string)}
              >
                <RotateCcw size={13} />
                <span>{t.search.retryLikeBtn}</span>
              </button>
            )}
          </div>
        </div>
      )}

      {/* Main Content */}
      {loading ? (
        <div className={`cards-layout--${domain}`} aria-busy="true" data-testid="search-view-loading">
          {[0, 1, 2, 3].map((idx) => (
            <div key={idx} className={`skeleton-card rec-card--${domain}`}>
              <div className="skeleton-shimmer" style={{ aspectRatio: '2 / 3', width: '100%' }} />
              <div className="rec-body">
                <div className="skeleton-shimmer" style={{ height: 18, width: '72%', borderRadius: 6 }} />
                <div className="skeleton-shimmer" style={{ height: 12, width: '44%', borderRadius: 6 }} />
              </div>
            </div>
          ))}
        </div>
      ) : errorState !== 'none' ? (
        <div
          className="empty-panel"
          role={errorState === 'stale' || errorState === 'error' ? 'alert' : 'status'}
          data-testid={`search-view-${errorState}`}
        >
          <AlertTriangle size={24} aria-hidden="true" />
          <h2 className="empty-title">{errorMessage}</h2>
          {errorState === 'stale' && (
            <button
              type="button"
              className="accent-btn"
              onClick={() => {
                onBack();
                onRefreshSession();
              }}
            >
              <RefreshCw size={14} />
              <span>{t.search.refreshBtn}</span>
            </button>
          )}
        </div>
      ) : visibleEntries.length === 0 ? (
        <div className="empty-panel" data-testid="search-view-empty">
          <Search size={24} aria-hidden="true" />
          <h2 className="empty-title">{t.search.empty(query)}</h2>
          <p className="empty-desc">
            {hasFilters
              ? isEn
                ? 'Try clearing genre, year, or runtime filters.'
                : '试试放宽类型、年份或时长筛选条件。'
              : isEn
                ? 'Try another Chinese or English title keyword.'
                : '试试换一个中文或英文片名关键词。'}
          </p>
          {hasFilters && isMockMode && (
            <button
              type="button"
              className="accent-btn"
              onClick={() => onUpdateFilters({ genres: [], year: null, maxMinutes: null })}
            >
              {isEn ? 'Clear search filters' : '清空搜索筛选'}
            </button>
          )}
        </div>
      ) : (
        <>
          <div className={`cards-layout--${domain} search-poster-grid`} data-testid="search-poster-grid">
            {visibleEntries.map((entry) => {
              const { item, searchId, expiresAt } = entry;
              const isLiked = likedKeys.includes(item.item_key);
              const activeLikeEventId = findActiveLikeEventId(item.item_key);
              const isExpired = expiresAt !== null && Date.now() >= expiresAt;
              const isSubmitting = submittingKey === item.item_key;
              const canLike = !isLiked && !isExpired && Boolean(searchId) && !busy && !isSubmitting;
              const canUndo = isLiked && Boolean(activeLikeEventId) && !busy && !isSubmitting;

              return (
                <article
                  key={item.item_key}
                  className={`rec-card rec-card--${domain} search-result-card ${isLiked ? 'is-liked' : ''}`}
                  data-testid={`search-card-${item.item_key}`}
                  data-search-id={searchId}
                >
                  <button
                    type="button"
                    className="rec-artwork-btn"
                    onClick={() => onOpenDetail(item)}
                    aria-label={t.card.viewDetailAria(item.title)}
                  >
                    <div className="rec-artwork">
                      <ItemArtwork
                        itemKey={item.item_key}
                        posterUrl={item.poster_url ?? null}
                        domain={domain}
                        title={item.title}
                        tags={item.genres ?? item.evidence ?? []}
                        releaseYear={item.release_year ?? null}
                      />
                    </div>
                  </button>

                  <div className="rec-body">
                    <button
                      type="button"
                      className="rec-title-btn"
                      onClick={() => onOpenDetail(item)}
                    >
                      <h2 className="rec-title">{item.title}</h2>
                    </button>

                    <div className="rec-meta-line">
                      <span className="mono-num" data-testid="search-card-year">
                        {item.release_year ?? t.search.yearUnknown}
                      </span>
                      {isMovie && item.minutes != null && (
                        <>
                          <span aria-hidden="true">·</span>
                          <span className="rec-meta-inline mono-num">
                            <Clock size={11} aria-hidden="true" />
                            {formatMinutes(item.minutes, locale)}
                          </span>
                        </>
                      )}
                      {!isMovie && item.episodes != null && (
                        <>
                          <span aria-hidden="true">·</span>
                          <span className="rec-meta-inline mono-num">
                            <Layers size={11} aria-hidden="true" />
                            {formatEpisodes(item.episodes, locale)}
                          </span>
                        </>
                      )}
                    </div>

                    {item.genres && item.genres.length > 0 && (
                      <div className="meta-tag-row">
                        {item.genres.slice(0, 2).map((g) => (
                          <span key={g} className="meta-tag">
                            {translateTheme(g, locale)}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="search-card-actions">
                      {isLiked ? (
                        <button
                          type="button"
                          className="card-action-btn card-action-btn--like is-active"
                          disabled={!canUndo}
                          data-testid={`search-unlike-${item.item_key}`}
                          onClick={() => {
                            if (activeLikeEventId) onUndoLike(activeLikeEventId);
                          }}
                        >
                          <Undo2 size={12} aria-hidden="true" />
                          <span>{isEn ? 'Undo like' : '取消喜欢'}</span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="card-action-btn card-action-btn--like"
                          disabled={!canLike}
                          data-testid={`search-like-${item.item_key}`}
                          onClick={() => void onSearchLike(entry)}
                        >
                          {isSubmitting ? (
                            <Loader2 size={12} className="onboarding-spinner" aria-hidden="true" />
                          ) : (
                            <Heart size={12} aria-hidden="true" />
                          )}
                          <span>{t.search.likeBtn}</span>
                        </button>
                      )}

                      <button
                        type="button"
                        className="why-btn"
                        onClick={() => onOpenDetail(item)}
                      >
                        {t.search.viewDetail}
                      </button>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>

          {nextCursor && (
            <div className="search-load-more-wrap">
              <button
                type="button"
                className="accent-btn"
                disabled={loadingMore}
                data-testid="search-view-load-more"
                onClick={onLoadMore}
              >
                {loadingMore ? (
                  <>
                    <Loader2 size={14} className="onboarding-spinner" aria-hidden="true" />
                    <span>{t.search.loadingMore}</span>
                  </>
                ) : (
                  <span>{t.search.loadMoreBtn}</span>
                )}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
