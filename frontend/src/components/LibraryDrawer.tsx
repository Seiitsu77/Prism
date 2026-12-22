import { useId, useRef, useState } from 'react';
import { Bookmark, Heart, Undo2, X } from 'lucide-react';
import type { Item } from '../types/contract';
import type { LibraryEntryView } from '../types/presentation';
import { getDomainLabel } from '../presentation/domainRegistry';
import { useDialogA11y } from '../hooks/useDialogA11y';

interface LibraryDrawerProps {
  isOpen: boolean;
  entries: LibraryEntryView[];
  busy: boolean;
  onClose: () => void;
  onOpenDetail: (item: Item) => void;
  onUndoEvent: (eventId: string) => void;
}

type LibraryTab = 'saved' | 'liked';

export function LibraryDrawer({
  isOpen,
  entries,
  busy,
  onClose,
  onOpenDetail,
  onUndoEvent,
}: LibraryDrawerProps) {
  const [activeTab, setActiveTab] = useState<LibraryTab>('saved');
  const titleId = useId();
  const drawerRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  useDialogA11y(isOpen, onClose, drawerRef, closeBtnRef);

  if (!isOpen) return null;

  const savedEntries = entries.filter((entry) => entry.isSaved);
  const likedEntries = entries.filter((entry) => entry.isLiked);
  const visibleEntries = activeTab === 'saved' ? savedEntries : likedEntries;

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
              我的片库
            </h2>
            <p className="library-subtitle">跨频道汇总当前会话的收藏与喜欢</p>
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

        <div className="library-tabs" role="tablist" aria-label="片库分类">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'saved'}
            className={`library-tab ${activeTab === 'saved' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('saved')}
          >
            <Bookmark size={13} />
            <span>已收藏</span>
            <span className="mono-num header-count-pill">{savedEntries.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'liked'}
            className={`library-tab ${activeTab === 'liked' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('liked')}
          >
            <Heart size={13} />
            <span>已喜欢</span>
            <span className="mono-num header-count-pill">{likedEntries.length}</span>
          </button>
        </div>

        <div className="drawer-scroll library-list-wrap">
          {visibleEntries.length === 0 ? (
            <div className="library-empty" data-testid="library-empty">
              {activeTab === 'saved' ? <Bookmark size={22} /> : <Heart size={22} />}
              <p>
                {activeTab === 'saved'
                  ? '还没有收藏的作品。点击卡片上的「收藏」即可加入片库。'
                  : '还没有标记喜欢的作品。点击「喜欢」记录你的明确偏好。'}
              </p>
            </div>
          ) : (
            <ul className="library-list">
              {visibleEntries.map((entry) => {
                const undoEventIds =
                  activeTab === 'saved' ? entry.saveEventIds : entry.likeEventIds;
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
              })}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
