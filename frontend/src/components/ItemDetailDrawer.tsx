import { useId, useRef } from 'react';
import {
  Bookmark,
  Calendar,
  Check,
  Clock,
  FastForward,
  Heart,
  Layers,
  Play,
  Sparkles,
  Undo2,
  X,
} from 'lucide-react';
import type { DirectFeedbackAction, Filters, Item } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import { DOMAIN_REGISTRY, parseDomainFromItemKey } from '../presentation/domainRegistry';
import {
  buildGroundedExplanations,
  resolveDisplayTitles,
  resolveRuntimeMinutes,
  uniqueTags,
} from '../presentation/mediaMetadata';
import { useDialogA11y } from '../hooks/useDialogA11y';
import { ItemArtwork } from './ItemArtwork';
import { MetadataAttribution } from './MetadataAttribution';

interface ItemDetailDrawerProps {
  item: Item | null;
  metadata: MediaPresentationMetadata | null;
  metadataLoading?: boolean;
  filters: Filters;
  snapshotId: string | null;
  busy: boolean;
  isSaved: boolean;
  isLiked: boolean;
  isChosen?: boolean;
  activeSaveEventId?: string;
  activeLikeEventId?: string;
  onClose: () => void;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
  onUndoEvent: (eventId: string) => void;
  onChooseItem?: (item: Item) => void;
}

export function ItemDetailDrawer({
  item,
  metadata,
  metadataLoading = false,
  filters,
  snapshotId,
  busy,
  isSaved,
  isLiked,
  isChosen = false,
  activeSaveEventId,
  activeLikeEventId,
  onClose,
  onFeedback,
  onUndoEvent,
  onChooseItem,
}: ItemDetailDrawerProps) {
  const titleId = useId();
  const drawerRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  useDialogA11y(
    item !== null,
    onClose,
    drawerRef,
    closeBtnRef,
    item ? `[data-testid="rec-card-${item.item_key}"] .rec-artwork-btn` : undefined,
  );

  if (!item) return null;

  const parsedDomain = parseDomainFromItemKey(item.item_key);
  const domain = parsedDomain === 'unknown' ? filters.domain : parsedDomain;
  const descriptor = DOMAIN_REGISTRY[domain];
  const isAnime = domain === 'anime';
  const actionsDisabled = busy || !snapshotId;

  const { primaryTitle, originalTitle } = resolveDisplayTitles(item, metadata);
  const runtimeMinutes = resolveRuntimeMinutes(item, metadata);
  const genres = uniqueTags(metadata?.genres);
  const themes = uniqueTags(metadata?.themes);
  const explanations = buildGroundedExplanations(item, { ...filters, domain }, metadata);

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
        className="detail-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        data-testid="item-detail-drawer"
        data-domain={domain}
      >
        <div className="drawer-header">
          <div className="drawer-header-meta">
            <span className="status-pill" style={{ fontSize: 11 }}>
              {descriptor.label}详情
            </span>
            {metadata?.release_label ? (
              <span className="drawer-release-meta">{metadata.release_label}</span>
            ) : metadata?.release_year ? (
              <span className="drawer-release-meta mono-num">{metadata.release_year}</span>
            ) : null}
          </div>

          <button
            ref={closeBtnRef}
            type="button"
            className="icon-btn"
            aria-label="关闭详情"
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>

        <div className="drawer-scroll">
          <div className="detail-artwork-frame">
            <ItemArtwork
              posterUrl={metadata?.poster_url}
              posterAlt={metadata?.poster_alt}
              posterKind={metadata?.poster_kind}
              domain={domain}
              title={primaryTitle}
              tags={uniqueTags(genres, themes, item.evidence)}
              releaseYear={metadata?.release_year ?? null}
              runtimeMinutes={!isAnime ? runtimeMinutes : null}
            />
            <div className="detail-artwork-scrim" aria-hidden="true" />
            <div className="detail-artwork-badges">
              {isChosen && (
                <span className="rec-state-badge rec-state-badge--chosen">
                  <Play size={11} fill="currentColor" />
                  本次已选
                </span>
              )}
              {isSaved && (
                <span className="rec-state-badge">
                  <Bookmark size={11} fill="currentColor" />
                  已收藏
                </span>
              )}
              {isLiked && (
                <span className="rec-state-badge rec-state-badge--like">
                  <Heart size={11} fill="currentColor" />
                  已喜欢
                </span>
              )}
            </div>
          </div>

          <div className="detail-content">
            <div>
              <h2 id={titleId} className="detail-title">
                {primaryTitle}
              </h2>
              {originalTitle && (
                <p className="detail-original-title">{originalTitle}</p>
              )}
            </div>

            <div className="detail-facts">
              {isAnime && item.episodes != null && (
                <span className="detail-fact mono-num">
                  <Layers size={13} />
                  全 {item.episodes} 集
                </span>
              )}
              {!isAnime && runtimeMinutes != null && (
                <span className="detail-fact mono-num">
                  <Clock size={13} />
                  {runtimeMinutes} 分钟
                </span>
              )}
              {metadata?.release_year && (
                <span className="detail-fact mono-num">
                  <Calendar size={13} />
                  {metadata.release_year}
                </span>
              )}
              {isAnime && metadata?.series_info && (
                <span className="detail-fact">{metadata.series_info}</span>
              )}
            </div>

            {/* Available feedback actions */}
            <div className="detail-actions" role="group" aria-label="作品反馈操作">
              <button
                type="button"
                className="card-action-btn card-action-btn--watched"
                disabled={actionsDisabled}
                onClick={() => {
                  onFeedback('watched', item);
                  onClose();
                }}
              >
                <Check size={14} />
                <span>看过</span>
              </button>
              <button
                type="button"
                className={`card-action-btn ${isSaved ? 'is-active' : ''}`}
                disabled={actionsDisabled}
                aria-pressed={isSaved}
                onClick={() => onFeedback('save', item)}
              >
                <Bookmark size={14} fill={isSaved ? 'currentColor' : 'none'} />
                <span>{isSaved ? '已收藏' : '收藏'}</span>
              </button>
              <button
                type="button"
                className={`card-action-btn ${isLiked ? 'is-active' : ''}`}
                disabled={actionsDisabled}
                aria-pressed={isLiked}
                onClick={() => onFeedback('like', item)}
              >
                <Heart size={14} fill={isLiked ? 'currentColor' : 'none'} />
                <span>{isLiked ? '已喜欢' : '喜欢'}</span>
              </button>
              <button
                type="button"
                className="card-action-btn"
                disabled={actionsDisabled}
                onClick={() => {
                  onFeedback('skip', item);
                  onClose();
                }}
              >
                <FastForward size={14} />
                <span>跳过</span>
              </button>
            </div>

            {onChooseItem && (
              <button
                type="button"
                className={`choose-cta-btn ${isChosen ? 'is-chosen' : ''}`}
                data-testid="detail-choose-btn"
                aria-pressed={isChosen}
                onClick={() => onChooseItem(item)}
              >
                <Play size={14} fill="currentColor" aria-hidden="true" />
                <span>{isChosen ? '已选定 · 查看决定' : '就看这个'}</span>
              </button>
            )}

            {!snapshotId && (
              <p className="detail-unavailable" data-testid="detail-snapshot-unavailable">
                当前作品缺少有效列表快照，暂不支持提交新反馈；已有记录仍可撤销。
              </p>
            )}

            {(activeSaveEventId || activeLikeEventId) && (
              <div className="detail-undo-row">
                {activeSaveEventId && (
                  <button
                    type="button"
                    className="msg-inline-action"
                    disabled={busy}
                    onClick={() => onUndoEvent(activeSaveEventId)}
                  >
                    <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                    撤销收藏
                  </button>
                )}
                {activeLikeEventId && (
                  <button
                    type="button"
                    className="msg-inline-action"
                    disabled={busy}
                    onClick={() => onUndoEvent(activeLikeEventId)}
                  >
                    <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                    撤销喜欢
                  </button>
                )}
              </div>
            )}

            {/* Grounded recommendation explanation section */}
            <section className="detail-section" aria-label="为什么 Prism 推荐这部">
              <h3 className="detail-section-title">
                <Sparkles size={13} style={{ color: 'var(--accent-primary)' }} />
                <span>Why Prism recommended this</span>
              </h3>
              <ul className="explanation-list">
                {explanations.map((line) => (
                  <li key={line.id} className="explanation-item">
                    <span className="explanation-label">{line.label}</span>
                    <span>{line.text}</span>
                  </li>
                ))}
              </ul>
            </section>

            {/* Description with loading & unavailable states */}
            <section className="detail-section" aria-label="作品简介">
              <h3 className="detail-section-title">作品简介</h3>
              {metadataLoading ? (
                <div className="detail-meta-loading" data-testid="detail-metadata-loading">
                  <div className="skeleton-shimmer" style={{ height: 14, width: '92%', borderRadius: 6 }} />
                  <div className="skeleton-shimmer" style={{ height: 14, width: '84%', borderRadius: 6 }} />
                  <div className="skeleton-shimmer" style={{ height: 14, width: '60%', borderRadius: 6 }} />
                </div>
              ) : metadata?.description ? (
                <p className="detail-description">{metadata.description}</p>
              ) : (
                <p className="detail-unavailable" data-testid="detail-metadata-unavailable">
                  完整简介与发行元数据暂未提供，当前仅展示服务端返回的推荐信息。
                </p>
              )}
              <MetadataAttribution metadata={metadata} />
            </section>

            {/* Genres & Themes (only shown when available) */}
            {(genres.length > 0 || themes.length > 0) && (
              <section className="detail-section" aria-label="类型与主题">
                <h3 className="detail-section-title">类型与主题</h3>
                <div className="detail-tags-group">
                  {genres.map((genre) => (
                    <span key={`g-${genre}`} className="meta-tag">
                      {genre}
                    </span>
                  ))}
                  {themes.map((theme) => (
                    <span key={`t-${theme}`} className="evidence-chip">
                      {theme}
                    </span>
                  ))}
                </div>
              </section>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
