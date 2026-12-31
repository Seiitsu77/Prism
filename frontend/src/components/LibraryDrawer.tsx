import { useEffect, useId, useRef, useState } from 'react';
import {
  Bookmark,
  Check,
  FastForward,
  Heart,
  History,
  Undo2,
  X,
} from 'lucide-react';
import type { FeedbackRecord, Item } from '../types/contract';
import type { LibraryEntryView, SupportedDomain } from '../types/presentation';
import { displayTitle, type DisplayItem } from '../presentation/bilingualTitles';
import { getDomainLabel, parseDomainFromItemKey } from '../presentation/domainRegistry';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes, translateAction } from '../i18n/messages';
import { useDialogA11y } from '../hooks/useDialogA11y';

export type LibraryTab = 'saved' | 'liked' | 'activity';

interface LibraryDrawerProps {
  isOpen: boolean;
  initialTab?: LibraryTab;
  entries: LibraryEntryView[];
  displayEntries?: Record<string, DisplayItem>;
  activityEvents?: FeedbackRecord[];
  activeEventIds?: string[];
  busy: boolean;
  onClose: () => void;
  onOpenDetail: (item: Item) => void;
  onUndoEvent: (eventId: string) => void;
}

type DomainFilter = 'all' | SupportedDomain;

const ACTION_BADGE_CLASS: Record<FeedbackRecord['action'], string> = {
  like: 'action-type-badge action-type-badge--like',
  save: 'action-type-badge action-type-badge--save',
  watched: 'action-type-badge action-type-badge--watched',
  skip: 'action-type-badge action-type-badge--skip',
  undo: 'action-type-badge',
  chat_event: 'action-type-badge',
};

export function LibraryDrawer({
  isOpen,
  initialTab = 'saved',
  entries,
  displayEntries = {},
  activityEvents = [],
  activeEventIds = [],
  busy,
  onClose,
  onOpenDetail,
  onUndoEvent,
}: LibraryDrawerProps) {
  const { locale, t } = useI18n();
  const [activeTab, setActiveTab] = useState<LibraryTab>(initialTab);
  const [domainFilter, setDomainFilter] = useState<DomainFilter>('all');

  useEffect(() => {
    if (isOpen) {
      setActiveTab(initialTab);
      setDomainFilter('all');
    }
  }, [initialTab, isOpen]);
  const titleId = useId();
  const drawerRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  useDialogA11y(isOpen, onClose, drawerRef, closeBtnRef);

  if (!isOpen) return null;

  const savedEntries = entries.filter((entry) => entry.isSaved);
  const likedEntries = entries.filter((entry) => entry.isLiked);
  const observableEvents = activityEvents.filter((ev) => ev.action !== 'undo');

  const rawTabEntries = activeTab === 'saved' ? savedEntries : likedEntries;
  const filteredEntries =
    domainFilter === 'all'
      ? rawTabEntries
      : rawTabEntries.filter((entry) => entry.domain === domainFilter);

  const hasMultipleDomains =
    new Set(rawTabEntries.map((entry) => entry.domain).filter((d) => d !== 'unknown')).size > 1;

  const groupedDomains: Array<{ key: SupportedDomain | 'unknown'; items: LibraryEntryView[] }> = [];
  for (const key of ['anime', 'movie', 'unknown'] as const) {
    const groupItems = filteredEntries.filter((entry) => entry.domain === key);
    if (groupItems.length > 0) {
      groupedDomains.push({ key, items: groupItems });
    }
  }

  const resolveTitle = (itemKey: string, fallbackTitle?: string): string | null => {
    const disp = displayEntries[itemKey];
    if (disp && disp.item_key === itemKey) {
      return displayTitle({ item_key: itemKey, title: fallbackTitle ?? '' }, locale, disp);
    }
    if (fallbackTitle === '') return '';
    return fallbackTitle ?? null;
  };

  const renderEntryItem = (entry: LibraryEntryView) => {
    const undoEventIds = activeTab === 'saved' ? entry.saveEventIds : entry.likeEventIds;
    const latestUndoEventId =
      undoEventIds.length > 0 ? undoEventIds[undoEventIds.length - 1] : undefined;
    const shownTitle = resolveTitle(entry.item_key, entry.title);

    return (
      <li
        key={`${activeTab}-${entry.item_key}`}
        className="library-item"
        data-testid={`library-item-${entry.item_key}`}
      >
        <div className="library-item-main">
          <span className="status-pill" style={{ fontSize: 10, padding: '2px 7px' }}>
            {getDomainLabel(entry.domain, locale)}
          </span>
          {shownTitle ? (
            <span className="library-item-title">{shownTitle}</span>
          ) : (
            <span className="library-item-title library-item-title--muted">
              {entry.title === '' ? t.library.titleUnavailable : t.library.titlePending}
            </span>
          )}
          {entry.isLiked && entry.isSaved && (
            <span
              className={
                activeTab === 'saved'
                  ? 'action-type-badge action-type-badge--like'
                  : 'action-type-badge action-type-badge--save'
              }
            >
              {activeTab === 'saved' ? t.card.likedBadge : t.card.savedBadge}
            </span>
          )}
          {entry.item && (
            <span className="library-item-meta">
              {entry.domain === 'anime' && entry.item.episodes != null
                ? formatEpisodes(entry.item.episodes, locale, true)
                : entry.domain === 'movie' && entry.item.minutes != null
                  ? formatMinutes(entry.item.minutes, locale)
                  : null}
            </span>
          )}
        </div>

        <div className="library-item-actions">
          {entry.item && (
            <button
              type="button"
              className="msg-inline-action"
              onClick={() => {
                const fullItem = entry.item as Item;
                onClose();
                onOpenDetail(fullItem);
              }}
            >
              {t.library.viewDetail}
            </button>
          )}
          {latestUndoEventId && (
            <button
              type="button"
              className="msg-inline-action"
              disabled={busy}
              onClick={() => onUndoEvent(latestUndoEventId)}
            >
              <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
              {t.library.undo}
            </button>
          )}
        </div>
      </li>
    );
  };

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
        className="library-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        data-testid="library-drawer"
      >
        <div className="drawer-header">
          <div>
            <h2 id={titleId} className="library-title">
              {t.library.title}
            </h2>
            <p className="library-subtitle">{t.library.subtitle}</p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="icon-btn"
            aria-label={t.library.closeAria}
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>

        <div className="library-tabs" role="tablist" aria-label={t.library.tabsAria}>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'saved'}
            data-testid="library-tab-saved"
            className={`library-tab ${activeTab === 'saved' ? 'is-active' : ''}`}
            onClick={() => {
              setActiveTab('saved');
              setDomainFilter('all');
            }}
          >
            <Bookmark size={13} />
            <span>{t.library.tabSaved}</span>
            <span className="mono-num header-count-pill">{savedEntries.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'liked'}
            data-testid="library-tab-liked"
            className={`library-tab ${activeTab === 'liked' ? 'is-active' : ''}`}
            onClick={() => {
              setActiveTab('liked');
              setDomainFilter('all');
            }}
          >
            <Heart size={13} />
            <span>{t.library.tabLiked}</span>
            <span className="mono-num header-count-pill">{likedEntries.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'activity'}
            data-testid="library-tab-activity"
            className={`library-tab ${activeTab === 'activity' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('activity')}
          >
            <History size={13} />
            <span>{t.library.tabActivity}</span>
            <span className="mono-num header-count-pill">{observableEvents.length}</span>
          </button>
        </div>

        <p className="library-note" data-testid="library-transparency-note">
          {activeTab === 'saved'
            ? t.library.noteSaved
            : activeTab === 'liked'
              ? t.library.noteLiked
              : t.library.noteActivity}
        </p>

        {activeTab !== 'activity' && hasMultipleDomains && (
          <div className="library-domain-filters" role="group" aria-label={t.library.domainFilterAria}>
            {(['all', 'anime', 'movie'] as const).map((filterId) => (
              <button
                key={filterId}
                type="button"
                className={`filter-chip ${domainFilter === filterId ? 'is-selected' : ''}`}
                aria-pressed={domainFilter === filterId}
                data-testid={`library-domain-filter-${filterId}`}
                onClick={() => setDomainFilter(filterId)}
              >
                {filterId === 'all' ? t.library.allDomains : getDomainLabel(filterId, locale)}
              </button>
            ))}
          </div>
        )}

        <div className="drawer-scroll library-list-wrap">
          {activeTab === 'activity' ? (
            observableEvents.length === 0 ? (
              <div className="library-empty" data-testid="library-empty">
                <History size={22} />
                <p>{t.library.emptyActivity}</p>
              </div>
            ) : (
              <ul className="library-list" data-testid="library-activity-list">
                {[...observableEvents].reverse().map((ev) => {
                  const badgeClass = ACTION_BADGE_CLASS[ev.action];
                  const canUndo =
                    !ev.undone && activeEventIds.includes(ev.event_id);
                  const domain = ev.item_key ? parseDomainFromItemKey(ev.item_key) : 'unknown';
                  const shownTitle = ev.item_key
                    ? resolveTitle(ev.item_key, ev.item_title)
                    : ev.item_title ?? null;

                  return (
                    <li
                      key={ev.event_id}
                      className="library-item"
                      data-testid={`library-activity-row-${ev.event_id}`}
                    >
                      <div className="library-item-main">
                        <span className={badgeClass}>
                          {ev.action === 'like' && <Heart size={9} fill="currentColor" />}
                          {ev.action === 'save' && <Bookmark size={9} fill="currentColor" />}
                          {ev.action === 'watched' && <Check size={9} />}
                          {ev.action === 'skip' && <FastForward size={9} />}
                          {translateAction(ev.action, locale)}
                        </span>
                        {domain !== 'unknown' && (
                          <span className="status-pill" style={{ fontSize: 10, padding: '2px 7px' }}>
                            {getDomainLabel(domain, locale)}
                          </span>
                        )}
                        {shownTitle ? (
                          <span className="library-item-title">{shownTitle}</span>
                        ) : (
                          <span className="library-item-title library-item-title--muted">
                            {ev.item_title === ''
                              ? t.library.titleUnavailable
                              : t.library.titlePending}
                          </span>
                        )}
                      </div>

                      <div className="library-item-actions">
                        {canUndo ? (
                          <button
                            type="button"
                            className="msg-inline-action"
                            disabled={busy}
                            onClick={() => onUndoEvent(ev.event_id)}
                          >
                            <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                            {t.library.undo}
                          </button>
                        ) : ev.undone ? (
                          <span style={{ fontSize: 11, color: 'var(--ink-faint)' }}>
                            {t.library.undone}
                          </span>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )
          ) : filteredEntries.length === 0 ? (
            <div className="library-empty" data-testid="library-empty">
              {activeTab === 'saved' ? <Bookmark size={22} /> : <Heart size={22} />}
              <p>
                {activeTab === 'saved' ? t.library.emptySaved : t.library.emptyLiked}
              </p>
            </div>
          ) : hasMultipleDomains && domainFilter === 'all' ? (
            groupedDomains.map((group) => (
              <div
                key={group.key}
                className="library-group"
                data-testid={`library-group-${group.key}`}
              >
                <h3 className="library-group-heading">
                  <span>{getDomainLabel(group.key, locale)}</span>
                  <span className="mono-num">({group.items.length})</span>
                </h3>
                <ul className="library-list">{group.items.map(renderEntryItem)}</ul>
              </div>
            ))
          ) : (
            <ul className="library-list">{filteredEntries.map(renderEntryItem)}</ul>
          )}
        </div>
      </div>
    </div>
  );
}
