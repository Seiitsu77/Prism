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
  theme: string | null;
  year: number | null;
  /** Movie: max minutes; Anime: max episodes. */
  maxLength: number | null;
}

export interface SearchHitEntry {
  item: SearchResultItem;
  searchId: string;
  expiresAt: number | null;
}

interface SearchResultsViewProps {
  query: string;
  domain: Domain;
  refineSupported: boolean;
  refineNotice: string | null;
  loading: boolean;
  loadingMore: boolean;
  entries: SearchHitEntry[];
  totalCount: number | null;
  availableThemes: string[];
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

const MOVIE_RUNTIME_OPTIONS = [90, 100, 120, 150] as const;
const ANIME_EPISODE_OPTIONS = [12, 24, 50] as const;

function isDisplayableTitle(title: string | undefined | null): boolean {
  if (!title) return false;
  const t = title.trim();
  if (!t) return false;
  return t !== 'Title unavailable' && t !== '片名待补';
}

/**
 * Full-page Phase 5 Search Results View.
 * - Uses identical `refine` / `facets` semantics in BOTH mock and HTTP modes.
 * - Switching any refine condition clears cursor and queries the full match set server-side.
 * - Pagination preserves the exact `refine` and tags every card with its own page's `search_id`.
 * - If a legacy backend rejects `refine` or omits `facets`, degrades honestly with an explicit
 *   notice instead of silently ignoring filters or filtering only page 1.
 * - Never exposes raw Wikidata QID, item_key, or "Title unavailable" cards.
 * - Unlike ALWAYS calls server `undo` via real active `event_id`.
 */
export function SearchResultsView({
  query,
  domain,
  refineSupported,
  refineNotice,
  loading,
  loadingMore,
  entries,
  totalCount,
  availableThemes,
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
    filters.theme !== null || filters.year !== null || filters.maxLength !== null;
  const shownCount = totalCount ?? visibleEntries.length;
  const lengthOptions = isMovie ? MOVIE_RUNTIME_OPTIONS : ANIME_EPISODE_OPTIONS;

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
      data-search-domain={domain}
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
            <span>
              {isEn
                ? `Full catalog search · ${t.domain[domain].label}`
                : `全片库搜索 · ${t.domain[domain].label}`}
            </span>
          </div>
          <h1
            className="search-view-title"
            tabIndex={-1}
            data-testid="search-results-heading"
          >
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

      {/* Full-match-set Filter Bar (shared mock & HTTP refine/facets semantics) */}
      <div className="search-filter-bar" data-testid="search-filter-bar">
        <div className="search-filter-head">
          <SlidersHorizontal size={13} aria-hidden="true" />
          <span>{isEn ? 'Filter full results' : '筛选完整匹配结果'}</span>
          {hasFilters && refineSupported && (
            <button
              type="button"
              className="search-filter-clear"
              data-testid="search-filter-clear"
              onClick={() => onUpdateFilters({ theme: null, year: null, maxLength: null })}
            >
              {isEn ? 'Clear' : '重置筛选'}
            </button>
          )}
        </div>

        {!refineSupported ? (
          <p className="search-filter-honest-note" role="status" data-testid="search-refine-unsupported-note">
            {refineNotice ||
              (isEn
                ? 'This backend does not yet support full-match-set refinement (refine/facets). Showing unfiltered server pages without filtering only page 1.'
                : '当前后端不支持全匹配集筛选（refine/facets）；已明确降级为服务端未筛选分页，不对单页做误导性局部过滤。')}
          </p>
        ) : (
          <div className="search-filter-controls">
            {availableThemes.length > 0 && (
              <div className="search-filter-group" role="group" aria-label={isEn ? 'Filter by theme' : '按主题/类型筛选'}>
                {availableThemes.map((theme) => {
                  const active = filters.theme === theme;
                  return (
                    <button
                      key={theme}
                      type="button"
                      className={`filter-chip ${active ? 'is-selected' : ''}`}
                      aria-pressed={active}
                      data-testid={`search-filter-theme-${theme}`}
                      onClick={() =>
                        onUpdateFilters({
                          ...filters,
                          theme: active ? null : theme,
                        })
                      }
                    >
                      {translateTheme(theme, locale)}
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

              <label className="search-select-wrap">
                <span>
                  {isMovie
                    ? isEn ? 'Max runtime' : '时长上限'
                    : isEn ? 'Max episodes' : '集数上限'}
                </span>
                <select
                  aria-label={isMovie ? (isEn ? 'Filter by max runtime' : '按时长筛选') : (isEn ? 'Filter by max episodes' : '按集数筛选')}
                  data-testid="search-filter-length"
                  value={filters.maxLength ?? ''}
                  onChange={(ev) =>
                    onUpdateFilters({
                      ...filters,
                      maxLength: ev.target.value ? Number(ev.target.value) : null,
                    })
                  }
                >
                  <option value="">
                    {isMovie
                      ? isEn ? 'Any runtime' : '不限时长'
                      : isEn ? 'Any episodes' : '不限集数'}
                  </option>
                  {lengthOptions.map((val) => (
                    <option key={val} value={val}>
                      {isMovie
                        ? isEn ? `≤ ${val} min` : `≤ ${val} 分钟`
                        : isEn ? `≤ ${val} eps` : `≤ ${val} 集`}
                    </option>
                  ))}
                </select>
              </label>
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
                ? 'Try clearing theme, year, or length filters.'
                : '试试放宽主题、年份或时长/集数筛选条件。'
              : isEn
                ? 'Try another Chinese or English title keyword.'
                : '试试换一个中文或英文片名关键词。'}
          </p>
          {hasFilters && refineSupported && (
            <button
              type="button"
              className="accent-btn"
              onClick={() => onUpdateFilters({ theme: null, year: null, maxLength: null })}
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
