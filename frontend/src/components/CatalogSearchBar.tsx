import { useCallback, useEffect, useId, useRef, useState } from 'react';
import {
  AlertTriangle,
  Clock,
  Heart,
  Layers,
  Loader2,
  RefreshCw,
  RotateCcw,
  Search,
  X,
} from 'lucide-react';
import type { Domain, SearchResultItem } from '../types/contract';
import { PrismApiError } from '../types/contract';
import type { PrismApiClient } from '../api/client';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes } from '../i18n/messages';
import { createId } from '../utils/id';

const SEARCH_DEBOUNCE_MS = 250;
const DEFAULT_SEARCH_LIMIT = 10;

export type SearchLikeStatus =
  | 'ok'
  | 'stale'
  | 'search_not_found'
  | 'item_unavailable'
  | 'retryable'
  | 'error';

export interface SearchLikeOutcome {
  status: SearchLikeStatus;
  message?: string;
}

interface SearchHitEntry {
  item: SearchResultItem;
  /** Each paginated page keeps its OWN server-issued search_id. */
  searchId: string;
  /** Epoch ms when this page's search_id expires (null if unknown). */
  expiresAt: number | null;
}

interface PendingSearchLikeRetry {
  itemKey: string;
  searchId: string;
  eventId: string;
  stateVersion: number;
  item: SearchResultItem;
}

interface CatalogSearchBarProps {
  client: PrismApiClient;
  domain: Domain;
  stateVersion: number;
  likedKeys: readonly string[];
  busy?: boolean;
  onSearchLike: (params: {
    item: SearchResultItem;
    searchId: string;
    eventId: string;
    stateVersion: number;
  }) => Promise<SearchLikeOutcome>;
  /** Opens read-only detail drawer for a search result (never writes feedback or alters session). */
  onOpenSearchDetail: (item: SearchResultItem) => void;
  onRefreshSession: () => void;
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (target.isContentEditable) return true;
  return Boolean(target.closest('[role="dialog"]'));
}

/**
 * Always-visible full-catalog bilingual title search bar (Phase 4).
 * - Keyboard: "/" focuses, "Esc" closes and clears dropdown.
 * - Debounced (250ms), cancels superseded requests (AbortController), drops stale responses.
 * - Uses `release_year` + `item_key` to distinguish homonymous films.
 * - Supports paginated `next_cursor` where EACH page keeps its own `search_id` & expiry.
 * - Handles empty results (`search_id: null, expires_in: null`) cleanly.
 * - Reuses exact `event_id` on double-click / retryable network failure.
 * - Handles 404 SEARCH_NOT_FOUND / ITEM_UNAVAILABLE and 409 STALE_STATE without auto-replay.
 */
export function CatalogSearchBar({
  client,
  domain,
  stateVersion,
  likedKeys,
  busy = false,
  onSearchLike,
  onOpenSearchDetail,
  onRefreshSession,
}: CatalogSearchBarProps) {
  const { locale, t } = useI18n();
  const listId = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const pageAbortRef = useRef<AbortController | null>(null);
  const seqRef = useRef<number>(0);
  const likeInFlightRef = useRef<boolean>(false);
  const activeQueryRef = useRef<string>('');
  const pendingLikeMapRef = useRef<Map<string, PendingSearchLikeRetry>>(new Map());

  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [entries, setEntries] = useState<SearchHitEntry[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [errorState, setErrorState] = useState<'none' | 'unavailable' | 'stale' | 'error'>('none');
  const [errorMessage, setErrorMessage] = useState<string>('');
  const [likeNotice, setLikeNotice] = useState<{
    kind: 'expired' | 'unavailable' | 'stale' | 'retryable' | 'error';
    message: string;
    retryKey?: string;
  } | null>(null);
  const [submittingKey, setSubmittingKey] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);

  const cancelPending = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    pageAbortRef.current?.abort();
    pageAbortRef.current = null;
    seqRef.current += 1;
  }, []);

  const closeAndClear = useCallback(
    (blur = false) => {
      cancelPending();
      setOpen(false);
      setLoading(false);
      setLoadingMore(false);
      if (blur) {
        inputRef.current?.blur();
      }
    },
    [cancelPending],
  );

  // Global "/" shortcut to focus search
  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === '/' && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
        if (isEditableElement(ev.target)) return;
        ev.preventDefault();
        inputRef.current?.focus();
        if (query.trim().length > 0) {
          setOpen(true);
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [query]);

  // Close popover on outside click (never alters session state)
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(ev.target as Node)) {
        closeAndClear(false);
      }
    };
    window.addEventListener('mousedown', onPointerDown);
    return () => window.removeEventListener('mousedown', onPointerDown);
  }, [closeAndClear, open]);

  // Debounced first-page search with AbortController and monotonic sequence drop
  useEffect(() => {
    const trimmed = query.trim();
    activeQueryRef.current = trimmed;
    if (!trimmed) {
      cancelPending();
      setLoading(false);
      setLoadingMore(false);
      setEntries([]);
      setNextCursor(null);
      setErrorState('none');
      setErrorMessage('');
      setLikeNotice(null);
      setHasSearched(false);
      return;
    }

    const mySeq = (seqRef.current += 1);
    abortRef.current?.abort();
    pageAbortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setOpen(true);
    setLoading(true);
    setLoadingMore(false);
    setErrorState('none');
    setErrorMessage('');
    setLikeNotice(null);

    const timer = window.setTimeout(() => {
      void client
        .search(
          { query: trimmed, domain, locale, limit: DEFAULT_SEARCH_LIMIT, cursor: null },
          { signal: controller.signal },
        )
        .then((res) => {
          if (controller.signal.aborted || seqRef.current !== mySeq) return;
          const sid = res.search_id;
          const expiresAt =
            res.expires_in != null && Number.isFinite(res.expires_in)
              ? Date.now() + res.expires_in * 1000
              : null;
          const pageEntries: SearchHitEntry[] =
            sid && res.items.length > 0
              ? res.items.map((item) => ({ item, searchId: sid, expiresAt }))
              : [];
          setEntries(pageEntries);
          setNextCursor(res.next_cursor ?? null);
          setHasSearched(true);
          setLoading(false);
        })
        .catch((err) => {
          if (controller.signal.aborted || seqRef.current !== mySeq) return;
          if (err instanceof PrismApiError) {
            if (err.status === 404 || err.status === 405 || err.status === 501) {
              setErrorState('unavailable');
              setErrorMessage(t.search.unavailableBackend);
            } else if (err.status === 409 || err.code === 'STALE_STATE') {
              setErrorState('stale');
              setErrorMessage(t.search.staleNotice);
            } else {
              setErrorState('error');
              setErrorMessage(err.message || t.search.errorGeneric);
            }
          } else {
            setErrorState('error');
            setErrorMessage(t.search.errorGeneric);
          }
          setEntries([]);
          setNextCursor(null);
          setHasSearched(true);
          setLoading(false);
        });
    }, SEARCH_DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [cancelPending, client, domain, locale, query, t.search.errorGeneric, t.search.staleNotice, t.search.unavailableBackend]);

  // Cancel any in-flight request on unmount
  useEffect(() => () => cancelPending(), [cancelPending]);

  const handleLoadMore = useCallback(() => {
    const trimmed = activeQueryRef.current;
    if (!trimmed || !nextCursor || loadingMore || loading) return;

    const mySeq = seqRef.current;
    pageAbortRef.current?.abort();
    const controller = new AbortController();
    pageAbortRef.current = controller;
    setLoadingMore(true);

    void client
      .search(
        { query: trimmed, domain, locale, limit: DEFAULT_SEARCH_LIMIT, cursor: nextCursor },
        { signal: controller.signal },
      )
      .then((res) => {
        if (controller.signal.aborted || seqRef.current !== mySeq) return;
        const sid = res.search_id;
        const expiresAt =
          res.expires_in != null && Number.isFinite(res.expires_in)
            ? Date.now() + res.expires_in * 1000
            : null;
        if (sid && res.items.length > 0) {
          setEntries((prev) => {
            const seen = new Set(prev.map((e) => e.item.item_key));
            const next = [...prev];
            for (const item of res.items) {
              if (!seen.has(item.item_key)) {
                next.push({ item, searchId: sid, expiresAt });
                seen.add(item.item_key);
              }
            }
            return next;
          });
        }
        setNextCursor(res.next_cursor ?? null);
        setLoadingMore(false);
      })
      .catch((err) => {
        if (controller.signal.aborted || seqRef.current !== mySeq) return;
        setLoadingMore(false);
        setLikeNotice({
          kind: 'error',
          message: err instanceof PrismApiError ? err.message : t.search.errorGeneric,
        });
      });
  }, [client, domain, loading, loadingMore, locale, nextCursor, t.search.errorGeneric]);

  const executeLikeAttempt = useCallback(
    async (entry: SearchHitEntry, retryOverride?: PendingSearchLikeRetry) => {
      if (likeInFlightRef.current || busy) return;
      if (entry.expiresAt !== null && Date.now() >= entry.expiresAt) {
        setLikeNotice({ kind: 'expired', message: t.search.expiredNotice });
        return;
      }

      const attemptKey = `${entry.searchId}:${entry.item.item_key}`;
      const existing = retryOverride ?? pendingLikeMapRef.current.get(attemptKey);
      const attempt: PendingSearchLikeRetry = existing ?? {
        itemKey: entry.item.item_key,
        searchId: entry.searchId,
        eventId: createId(),
        stateVersion,
        item: entry.item,
      };
      pendingLikeMapRef.current.set(attemptKey, attempt);

      likeInFlightRef.current = true;
      setSubmittingKey(entry.item.item_key);
      setLikeNotice(null);

      try {
        const outcome = await onSearchLike({
          item: attempt.item,
          searchId: attempt.searchId,
          eventId: attempt.eventId,
          stateVersion: attempt.stateVersion,
        });

        if (outcome.status === 'ok') {
          pendingLikeMapRef.current.delete(attemptKey);
          setLikeNotice(null);
        } else if (outcome.status === 'retryable') {
          // Keep the EXACT same event_id & payload for retry!
          setLikeNotice({
            kind: 'retryable',
            message: outcome.message || t.errors.unavailableFeedback,
            retryKey: attemptKey,
          });
        } else if (outcome.status === 'stale') {
          pendingLikeMapRef.current.delete(attemptKey);
          setLikeNotice({
            kind: 'stale',
            message: outcome.message || t.search.staleNotice,
          });
        } else if (outcome.status === 'search_not_found') {
          pendingLikeMapRef.current.delete(attemptKey);
          setLikeNotice({
            kind: 'expired',
            message: outcome.message || t.search.expiredNotice,
          });
        } else if (outcome.status === 'item_unavailable') {
          pendingLikeMapRef.current.delete(attemptKey);
          setLikeNotice({
            kind: 'unavailable',
            message: outcome.message || t.search.itemUnavailableNotice,
          });
        } else {
          pendingLikeMapRef.current.delete(attemptKey);
          setLikeNotice({
            kind: 'error',
            message: outcome.message || t.errors.failedFeedback,
          });
        }
      } finally {
        likeInFlightRef.current = false;
        setSubmittingKey(null);
      }
    },
    [
      busy,
      onSearchLike,
      stateVersion,
      t.errors.failedFeedback,
      t.errors.unavailableFeedback,
      t.search.expiredNotice,
      t.search.itemUnavailableNotice,
      t.search.staleNotice,
    ],
  );

  const handleKeyDown = (ev: React.KeyboardEvent<HTMLInputElement>) => {
    if (ev.key === 'Escape') {
      ev.preventDefault();
      ev.stopPropagation();
      setQuery('');
      closeAndClear(true);
    }
  };

  return (
    <div
      ref={containerRef}
      className="catalog-search"
      data-testid="catalog-search"
    >
      <div className="catalog-search-field">
        <Search size={14} className="catalog-search-icon" aria-hidden="true" />
        <input
          ref={inputRef}
          type="search"
          className="catalog-search-input"
          value={query}
          onChange={(ev) => setQuery(ev.target.value)}
          onFocus={() => {
            if (query.trim().length > 0) setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder={t.search.placeholder(t.domain[domain].label)}
          aria-label={t.search.label}
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          autoComplete="off"
          data-testid="catalog-search-input"
        />
        <span className="catalog-search-scope" aria-hidden="true">
          {t.search.badge}
        </span>
        {query ? (
          <button
            type="button"
            className="catalog-search-clear"
            aria-label={t.search.clearAria}
            data-testid="catalog-search-clear"
            onClick={() => {
              setQuery('');
              closeAndClear(true);
            }}
          >
            <X size={13} />
          </button>
        ) : (
          <kbd className="catalog-search-kbd" aria-hidden="true">
            /
          </kbd>
        )}
      </div>

      {open && query.trim().length > 0 && (
        <div
          id={listId}
          className="catalog-search-popover"
          role="region"
          aria-label={t.search.resultsAria}
          data-testid="catalog-search-results"
        >
          <div className="catalog-search-head">
            <span className="catalog-search-head-label">{t.search.label}</span>
            <span className="catalog-search-head-hint">{t.search.shortcutHint}</span>
          </div>

          {likeNotice && (
            <div
              className={`catalog-search-state ${
                likeNotice.kind === 'error' ? 'catalog-search-state--err' : 'catalog-search-state--warn'
              }`}
              role="alert"
              data-testid={`catalog-search-like-${likeNotice.kind}`}
            >
              <AlertTriangle size={14} aria-hidden="true" />
              <span>{likeNotice.message}</span>
              {likeNotice.kind === 'stale' && (
                <button
                  type="button"
                  className="icon-btn"
                  data-testid="catalog-search-refresh-btn"
                  onClick={() => {
                    closeAndClear(false);
                    onRefreshSession();
                  }}
                >
                  <RefreshCw size={12} />
                  <span>{t.search.refreshBtn}</span>
                </button>
              )}
              {likeNotice.kind === 'retryable' && likeNotice.retryKey && (
                <button
                  type="button"
                  className="icon-btn"
                  data-testid="catalog-search-retry-like-btn"
                  disabled={submittingKey !== null || busy}
                  onClick={() => {
                    const retryAttempt = pendingLikeMapRef.current.get(likeNotice.retryKey as string);
                    if (!retryAttempt) return;
                    const hit = entries.find(
                      (e) =>
                        e.searchId === retryAttempt.searchId &&
                        e.item.item_key === retryAttempt.itemKey,
                    );
                    if (hit) {
                      void executeLikeAttempt(hit, retryAttempt);
                    }
                  }}
                >
                  <RotateCcw size={12} />
                  <span>{t.search.retryLikeBtn}</span>
                </button>
              )}
            </div>
          )}

          {loading ? (
            <div className="catalog-search-state" role="status" aria-live="polite" data-testid="catalog-search-loading">
              <Loader2 size={14} className="onboarding-spinner" aria-hidden="true" />
              <span>{t.search.searching}</span>
            </div>
          ) : errorState === 'unavailable' ? (
            <div className="catalog-search-state catalog-search-state--warn" role="status" data-testid="catalog-search-unavailable">
              <AlertTriangle size={14} aria-hidden="true" />
              <span>{errorMessage}</span>
            </div>
          ) : errorState === 'stale' ? (
            <div className="catalog-search-state catalog-search-state--warn" role="alert" data-testid="catalog-search-stale">
              <AlertTriangle size={14} aria-hidden="true" />
              <span>{errorMessage}</span>
              <button
                type="button"
                className="icon-btn"
                onClick={() => {
                  closeAndClear(false);
                  onRefreshSession();
                }}
              >
                <RefreshCw size={12} />
                <span>{t.search.refreshBtn}</span>
              </button>
            </div>
          ) : errorState === 'error' ? (
            <div className="catalog-search-state catalog-search-state--err" role="alert" data-testid="catalog-search-error">
              <AlertTriangle size={14} aria-hidden="true" />
              <span>{errorMessage}</span>
            </div>
          ) : hasSearched && entries.length === 0 ? (
            <div className="catalog-search-state" data-testid="catalog-search-empty">
              <span>{t.search.empty(query.trim())}</span>
            </div>
          ) : (
            <>
              <ul className="catalog-search-list">
                {entries.map((entry) => {
                  const { item, searchId, expiresAt } = entry;
                  const isLiked = likedKeys.includes(item.item_key);
                  const isExpired = expiresAt !== null && Date.now() >= expiresAt;
                  const isSubmitting = submittingKey === item.item_key;
                  const canSubmitLike =
                    client.canLikeFromSearch &&
                    Boolean(searchId) &&
                    !isExpired &&
                    !isLiked &&
                    !busy &&
                    !isSubmitting;

                  return (
                    <li
                      key={item.item_key}
                      className="catalog-search-item"
                      data-testid={`search-result-${item.item_key}`}
                      data-search-id={searchId}
                    >
                      <div className="catalog-search-item-main">
                        <div className="catalog-search-item-title-row">
                          <span className="catalog-search-item-title">{item.title}</span>
                          <span className="catalog-search-item-year mono-num" data-testid="search-item-year">
                            {item.release_year ?? t.search.yearUnknown}
                          </span>
                        </div>
                        <div className="catalog-search-item-meta">
                          <span className="catalog-search-item-key mono-num" data-testid="search-item-key">
                            {item.item_key}
                          </span>
                          {domain === 'movie' && item.minutes != null && (
                            <span className="mono-num catalog-search-item-dur">
                              <Clock size={11} aria-hidden="true" />
                              {formatMinutes(item.minutes, locale)}
                            </span>
                          )}
                          {domain === 'anime' && item.episodes != null && (
                            <span className="mono-num catalog-search-item-dur">
                              <Layers size={11} aria-hidden="true" />
                              {formatEpisodes(item.episodes, locale)}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="catalog-search-item-actions">
                        <button
                          type="button"
                          className="icon-btn catalog-search-mini-btn"
                          onClick={() => {
                            onOpenSearchDetail(item);
                            setOpen(false);
                          }}
                        >
                          {t.search.viewDetail}
                        </button>
                        {client.canLikeFromSearch && searchId && (
                          <button
                            type="button"
                            className={`catalog-search-like-btn ${isLiked ? 'is-liked' : ''}`}
                            disabled={!canSubmitLike}
                            aria-pressed={isLiked}
                            data-testid={`search-like-${item.item_key}`}
                            onClick={() => void executeLikeAttempt(entry)}
                          >
                            {isSubmitting ? (
                              <Loader2 size={12} className="onboarding-spinner" aria-hidden="true" />
                            ) : (
                              <Heart size={12} fill={isLiked ? 'currentColor' : 'none'} aria-hidden="true" />
                            )}
                            <span>{isLiked ? t.search.likedBtn : t.search.likeBtn}</span>
                          </button>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>

              {nextCursor && (
                <button
                  type="button"
                  className="icon-btn"
                  style={{ width: '100%', justifyContent: 'center' }}
                  disabled={loadingMore}
                  data-testid="catalog-search-load-more"
                  onClick={handleLoadMore}
                >
                  {loadingMore ? (
                    <>
                      <Loader2 size={12} className="onboarding-spinner" aria-hidden="true" />
                      <span>{t.search.loadingMore}</span>
                    </>
                  ) : (
                    <span>{t.search.loadMoreBtn}</span>
                  )}
                </button>
              )}
            </>
          )}

          <p className="catalog-search-foot">{t.search.noMutationNote}</p>
        </div>
      )}
    </div>
  );
}
