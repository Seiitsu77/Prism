import { useEffect, useRef } from 'react';
import { Search, X } from 'lucide-react';
import type { Domain } from '../types/contract';
import { useI18n } from '../i18n/I18nContext';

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

interface CatalogSearchBarProps {
  domain: Domain;
  query: string;
  onQueryChange: (next: string) => void;
  onClearSearch: () => void;
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (target.isContentEditable) return true;
  return Boolean(target.closest('[role="dialog"]'));
}

/**
 * Always-visible full-catalog search trigger in HeaderBar (Phase 5).
 * Drives the dedicated full-page SearchResultsView inside <main>.
 * - Keyboard: "/" focuses input, "Esc" clears and returns to discovery.
 * - Never alters recommendation filters, state_version, snapshot_id, or preferences.
 */
export function CatalogSearchBar({
  domain,
  query,
  onQueryChange,
  onClearSearch,
}: CatalogSearchBarProps) {
  const { t } = useI18n();
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === '/' && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
        if (isEditableElement(ev.target)) return;
        ev.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleKeyDown = (ev: React.KeyboardEvent<HTMLInputElement>) => {
    if (ev.key === 'Escape') {
      ev.preventDefault();
      ev.stopPropagation();
      onClearSearch();
      inputRef.current?.blur();
    }
  };

  return (
    <div className="catalog-search" data-testid="catalog-search">
      <div className="catalog-search-field">
        <Search size={14} className="catalog-search-icon" aria-hidden="true" />
        <input
          ref={inputRef}
          type="search"
          className="catalog-search-input"
          value={query}
          onChange={(ev) => onQueryChange(ev.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={t.search.placeholder(t.domain[domain].label)}
          aria-label={t.search.label}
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
              onClearSearch();
              inputRef.current?.blur();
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
    </div>
  );
}
