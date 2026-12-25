import { useCallback, useEffect, useId, useRef, useState } from 'react';
import {
  AlertTriangle,
  Clock,
  Heart,
  Layers,
  Loader2,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';
import type { Domain, SearchResultItem } from '../types/contract';
import { PrismApiError } from '../types/contract';
import type { PrismApiClient } from '../api/client';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes } from '../i18n/messages';

const SEARCH_DEBOUNCE_MS = 250;

interface CatalogSearchBarProps {
  client: PrismApiClient;
  domain: Domain;
  likedKeys: readonly string[];
  busy?: boolean;
  /** Called only when client.canLikeFromSearch is true (mock mode until backend supports search_id feedback). */
  onSearchLike: (item: SearchResultItem, searchId: string) => void;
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
 * - Explicitly marks full-catalog scope and shows year + item_key to distinguish homonyms.
 * - Never alters session state_version, snapshot_id, filters, or likes when searching/closing.
 * - Never enables Like from search until backend `search_id` feedback support is negotiated.
 */
export function CatalogSearchBar({
  client,
  domain,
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
  const seqRef = useRef<number>(0);

  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [searchId, setSearchId] = useState<string | null>(null);
  const [results, setResults] = useState<SearchResultItem[]>([]);
  const [errorState, setErrorState] = useState<'none' | 'unavailable' | 'stale' | 'error'>('none');
  const [errorMessage, setErrorMessage] = useState<string>('');
  const [hasSearched, setHasSearched] = useState(false);

  const cancelPending = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    seqRef.current += 1;
  }, []);

  const closeAndClear = useCallback(
    (blur = false) => {
      cancelPending();
      setOpen(false);
      setLoading(false);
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

  // Debounced search with AbortController and monotonic sequence drop
  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      cancelPending();
      setLoading(false);
      setResults([]);
      setSearchId(null);
      setErrorState('none');
      setErrorMessage('');
      setHasSearched(false);
      return;
    }

    const mySeq = (seqRef.current += 1);
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setOpen(true);
    setLoading(true);
    setErrorState('none');
    setErrorMessage('');

    const timer = window.setTimeout(() => {
      void client
        .search(
          { query: trimmed, domain, locale, limit: 12 },
          { signal: controller.signal },
        )
        .then((res) => {
          if (controller.signal.aborted || seqRef.current !== mySeq) return;
          setSearchId(res.search_id || null);
          setResults(res.items ?? []);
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
          setResults([]);
          setSearchId(null);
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

  const handleKeyDown = (ev: React.KeyboardEvent<HTMLInputElement>) => {
    if (ev.key === 'Escape') {
      ev.preventDefault();
      ev.stopPropagation();
      setQuery('');
      closeAndClear(true);
    }
  };

  const resolveResultTitle = (item: SearchResultItem): string => {
    const zh = item.title_zh_cn?.trim();
    const en = item.title_en?.trim();
    if (locale === 'en') {
      return en || item.title;
    }
    return zh || en || item.title;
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
          ) : hasSearched && results.length === 0 ? (
            <div className="catalog-search-state" data-testid="catalog-search-empty">
              <span>{t.search.empty(query.trim())}</span>
            </div>
          ) : (
            <>
              {!client.canLikeFromSearch && results.length > 0 && (
                <p className="catalog-search-gate-note" data-testid="catalog-search-like-pending">
                  {t.search.likePendingNotice}
                </p>
              )}

              <ul className="catalog-search-list">
                {results.map((item) => {
                  const shownTitle = resolveResultTitle(item);
                  const isLiked = likedKeys.includes(item.item_key);
                  const canSubmitLike =
                    client.canLikeFromSearch && Boolean(searchId) && !isLiked && !busy;

                  return (
                    <li
                      key={item.item_key}
                      className="catalog-search-item"
                      data-testid={`search-result-${item.item_key}`}
                    >
                      <div className="catalog-search-item-main">
                        <div className="catalog-search-item-title-row">
                          <span className="catalog-search-item-title">{shownTitle}</span>
                          <span className="catalog-search-item-year mono-num">
                            {item.year ?? t.search.yearUnknown}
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
                        {client.canLikeFromSearch && (
                          <button
                            type="button"
                            className={`catalog-search-like-btn ${isLiked ? 'is-liked' : ''}`}
                            disabled={!canSubmitLike}
                            aria-pressed={isLiked}
                            data-testid={`search-like-${item.item_key}`}
                            onClick={() => {
                              if (!searchId) return;
                              onSearchLike(item, searchId);
                            }}
                          >
                            <Heart size={12} fill={isLiked ? 'currentColor' : 'none'} aria-hidden="true" />
                            <span>{isLiked ? t.search.likedBtn : t.search.likeBtn}</span>
                          </button>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </>
          )}

          <p className="catalog-search-foot">{t.search.noMutationNote}</p>
        </div>
      )}
    </div>
  );
}