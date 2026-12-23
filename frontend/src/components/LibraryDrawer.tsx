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
import { getDomainLabel, parseDomainFromItemKey } from '../presentation/domainRegistry';
import { useDialogA11y } from '../hooks/useDialogA11y';

export type LibraryTab = 'saved' | 'liked' | 'activity';

interface LibraryDrawerProps {
  isOpen: boolean;
  initialTab?: LibraryTab;
  entries: LibraryEntryView[];
  activityEvents?: FeedbackRecord[];
  activeEventIds?: string[];
  busy: boolean;
  onClose: () => void;
  onOpenDetail: (item: Item) => void;
  onUndoEvent: (eventId: string) => void;
}

type DomainFilter = 'all' | SupportedDomain;

const ACTION_BADGE_MAP: Record<
  FeedbackRecord['action'],
  { label: string; className: string }
> = {
  like: { label: '喜欢', className: 'action-type-badge action-type-badge--like' },
  save: { label: '收藏', className: 'action-type-badge action-type-badge--save' },
  watched: { label: '已看', className: 'action-type-badge action-type-badge--watched' },
  skip: { label: '跳过', className: 'action-type-badge action-type-badge--skip' },
  undo: { label: '撤销', className: 'action-type-badge' },
  chat_event: { label: '对话操作', className: 'action-type-badge' },
};

export function LibraryDrawer({
  isOpen,
  initialTab = 'saved',
  entries,
  activityEvents = [],
  activeEventIds = [],
  busy,
  onClose,
  onOpenDetail,
  onUndoEvent,
}: LibraryDrawerProps) {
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

  const renderEntryItem = (entry: LibraryEntryView) => {
    const undoEventIds = activeTab === 'saved' ? entry.saveEventIds : entry.likeEventIds;
    const latestUndoEventId =
      undoEventIds.length > 0 ? undoEventIds[undoEventIds.length - 1] : undefined;

    return (
      <li
        key={`${activeTab}-${entry.item_key}`}
        className="library-item"
        data-testid={`library-item-${entry.item_key}`}
      >
        <div className="library-item-main">
          <span className="status-pill" style={{ fontSize: 10, padding: '2px 7px' }}>
            {getDomainLabel(entry.domain)}
          </span>
          {entry.title ? (
            <span className="library-item-title">{entry.title}</span>
          ) : (
            <span className="library-item-title library-item-title--muted">
              作品详情暂未同步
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
              {activeTab === 'saved' ? '已喜欢' : '已收藏'}
            </span>
          )}
          {entry.item && (
            <span className="library-item-meta">
              {entry.domain === 'anime' && entry.item.episodes != null
                ? `全 ${entry.item.episodes} 集`
                : entry.domain === 'movie' && entry.item.minutes != null
                  ? `${entry.item.minutes} 分钟`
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
              查看详情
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
              撤销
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
              我的片库与偏好
            </h2>
            <p className="library-subtitle">管理当前会话的收藏、明确喜欢与近期操作</p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="icon-btn"
            aria-label="关闭我的片库"
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>

        <div className="library-tabs" role="tablist" aria-label="片库与偏好分类">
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
            <span>已收藏</span>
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
            <span>已喜欢</span>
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
            <span>近期偏好</span>
            <span className="mono-num header-count-pill">{observableEvents.length}</span>
          </button>
        </div>

        <p className="library-note" data-testid="library-transparency-note">
          {activeTab === 'saved'
            ? '收藏仅表示加入待看清单，不会自动视为「喜欢」。仅展示当前会话中可观测的明确操作。'
            : activeTab === 'liked'
              ? '「喜欢」代表你的明确偏好记录，与「收藏」「已看」相互独立，支持撤销。'
              : '按时间展示当前会话的可观测反馈（喜欢 / 收藏 / 已看 / 跳过），不会推断未经确认的偏好画像。'}
        </p>

        {activeTab !== 'activity' && hasMultipleDomains && (
          <div className="library-domain-filters" role="group" aria-label="按频道筛选">
            {(['all', 'anime', 'movie'] as const).map((filterId) => (
              <button
                key={filterId}
                type="button"
                className={`filter-chip ${domainFilter === filterId ? 'is-selected' : ''}`}
                aria-pressed={domainFilter === filterId}
                data-testid={`library-domain-filter-${filterId}`}
                onClick={() => setDomainFilter(filterId)}
              >
                {filterId === 'all' ? '全部频道' : getDomainLabel(filterId)}
              </button>
            ))}
          </div>
        )}

        <div className="drawer-scroll library-list-wrap">
          {activeTab === 'activity' ? (
            observableEvents.length === 0 ? (
              <div className="library-empty" data-testid="library-empty">
                <History size={22} />
                <p>当前会话暂无明确反馈记录。你在卡片或对话中的操作会显示在这里。</p>
              </div>
            ) : (
              <ul className="library-list" data-testid="library-activity-list">
                {[...observableEvents].reverse().map((ev) => {
                  const badge = ACTION_BADGE_MAP[ev.action];
                  const canUndo =
                    !ev.undone && activeEventIds.includes(ev.event_id);
                  const domain = ev.item_key ? parseDomainFromItemKey(ev.item_key) : 'unknown';

                  return (
                    <li
                      key={ev.event_id}
                      className="library-item"
                      data-testid={`library-activity-row-${ev.event_id}`}
                    >
                      <div className="library-item-main">
                        <span className={badge.className}>
                          {ev.action === 'like' && <Heart size={9} fill="currentColor" />}
                          {ev.action === 'save' && <Bookmark size={9} fill="currentColor" />}
                          {ev.action === 'watched' && <Check size={9} />}
                          {ev.action === 'skip' && <FastForward size={9} />}
                          {badge.label}
                        </span>
                        {domain !== 'unknown' && (
                          <span className="status-pill" style={{ fontSize: 10, padding: '2px 7px' }}>
                            {getDomainLabel(domain)}
                          </span>
                        )}
                        {ev.item_title ? (
                          <span className="library-item-title">{ev.item_title}</span>
                        ) : (
                          <span className="library-item-title library-item-title--muted">
                            作品详情暂未同步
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
                            撤销
                          </button>
                        ) : ev.undone ? (
                          <span style={{ fontSize: 11, color: 'var(--ink-faint)' }}>已撤销</span>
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
                {activeTab === 'saved'
                  ? '还没有收藏的作品。点击卡片上的「收藏」即可加入片库。'
                  : '还没有标记喜欢的作品。点击「喜欢」记录你的明确偏好。'}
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
                  <span>{getDomainLabel(group.key)}</span>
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
