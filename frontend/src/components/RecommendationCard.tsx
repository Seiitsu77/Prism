import {
  Bookmark,
  Calendar,
  Check,
  Clock,
  FastForward,
  Heart,
  Layers,
  Sparkles,
} from 'lucide-react';
import type { DirectFeedbackAction, Domain, Item } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import { uniqueTags } from '../presentation/mediaMetadata';
import { ItemArtwork } from './ItemArtwork';

interface RecommendationCardProps {
  item: Item;
  rank: number;
  domain: Domain;
  metadata: MediaPresentationMetadata | null;
  snapshotId: string | null;
  busy: boolean;
  isSaved: boolean;
  isLiked: boolean;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
  onOpenDetail: (item: Item) => void;
}

export function RecommendationCard({
  item,
  rank,
  domain,
  metadata,
  snapshotId,
  busy,
  isSaved,
  isLiked,
  onFeedback,
  onOpenDetail,
}: RecommendationCardProps) {
  const actionsDisabled = busy || !snapshotId;
  const isAnime = domain === 'anime';

  const genres = uniqueTags(metadata?.genres);
  const themes = uniqueTags(metadata?.themes);
  const evidenceTags = uniqueTags(item.evidence);

  // Domain-differentiated metadata emphasis:
  // Anime emphasizes episode count, themes, and series info.
  // Movie emphasizes runtime, genres, and release year.
  const secondaryMetaParts: string[] = [];
  if (isAnime) {
    if (metadata?.series_info) secondaryMetaParts.push(metadata.series_info);
    if (metadata?.release_year) secondaryMetaParts.push(`${metadata.release_year}`);
  } else {
    if (metadata?.release_year) secondaryMetaParts.push(`${metadata.release_year}`);
    if (item.minutes != null) secondaryMetaParts.push(`${item.minutes} 分钟`);
  }

  return (
    <article
      className={`rec-card rec-card--${domain} ${isSaved ? 'is-saved' : ''} ${isLiked ? 'is-liked' : ''}`}
      data-testid={`rec-card-${item.item_key}`}
      style={{ animationDelay: `${Math.min(rank - 1, 5) * 45}ms` }}
    >
      <button
        type="button"
        className="rec-artwork-btn"
        onClick={() => onOpenDetail(item)}
        aria-label={`查看《${item.title}》详情`}
      >
        <div className="rec-artwork">
          <span className="rec-rank-badge mono-num">#{rank}</span>

          <div className="rec-corner-badges">
            {isSaved && (
              <span className="rec-state-badge" title="已收藏">
                <Bookmark size={10} fill="currentColor" />
                已收藏
              </span>
            )}
            {isLiked && (
              <span className="rec-state-badge rec-state-badge--like" title="已喜欢">
                <Heart size={10} fill="currentColor" />
                已喜欢
              </span>
            )}
            {isAnime && item.episodes != null && (
              <span className="rec-metric-badge mono-num">
                <Layers size={11} />
                {item.episodes} 集
              </span>
            )}
            {!isAnime && item.minutes != null && (
              <span className="rec-metric-badge mono-num">
                <Clock size={11} />
                {item.minutes} 分钟
              </span>
            )}
          </div>

          <ItemArtwork
            posterKind={metadata?.poster_kind}
            domain={domain}
            title={item.title}
          />
        </div>
      </button>

      <div className="rec-body">
        <div className="rec-head">
          <div className="rec-head-copy">
            <button
              type="button"
              className="rec-title-btn"
              onClick={() => onOpenDetail(item)}
            >
              <h3 className="rec-title">{item.title}</h3>
            </button>

            {metadata?.original_title && (
              <div className="rec-original-title" title={metadata.original_title}>
                {metadata.original_title}
              </div>
            )}

            <div className="rec-meta-line">
              {isAnime ? (
                <>
                  <span>{metadata?.series_info ?? '动漫'}</span>
                  {item.episodes != null && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="mono-num">全 {item.episodes} 集</span>
                    </>
                  )}
                  {metadata?.release_year && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="mono-num">{metadata.release_year}</span>
                    </>
                  )}
                </>
              ) : (
                <>
                  {metadata?.release_year ? (
                    <span className="rec-meta-inline mono-num">
                      <Calendar size={11} />
                      {metadata.release_year}
                    </span>
                  ) : (
                    <span>电影</span>
                  )}
                  {item.minutes != null && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="mono-num">{item.minutes} 分钟</span>
                    </>
                  )}
                </>
              )}
            </div>
          </div>
        </div>

        {/* Domain-specific tags (shown only when available) */}
        {isAnime && themes.length > 0 && (
          <div className="meta-tag-row" aria-label="主题">
            {themes.map((theme) => (
              <span key={theme} className="meta-tag">
                {theme}
              </span>
            ))}
          </div>
        )}

        {!isAnime && genres.length > 0 && (
          <div className="meta-tag-row" aria-label="类型">
            {genres.map((genre) => (
              <span key={genre} className="meta-tag">
                {genre}
              </span>
            ))}
          </div>
        )}

        {/* Grounded Recommendation Evidence (no ranking score or percentage) */}
        {evidenceTags.length > 0 && (
          <div className="evidence-row">
            <span className="evidence-label">推荐依据</span>
            {evidenceTags.map((ev) => (
              <span key={ev} className="evidence-chip">
                <Sparkles size={10} />
                {ev}
              </span>
            ))}
          </div>
        )}

        {secondaryMetaParts.length === 0 && evidenceTags.length === 0 && (
          <p className="rec-subtle-empty">点击卡片查看推荐说明与可用信息。</p>
        )}

        <div className="rec-actions" role="group" aria-label={`${item.title} 操作`}>
          <button
            type="button"
            className="card-action-btn card-action-btn--watched"
            disabled={actionsDisabled}
            onClick={() => onFeedback('watched', item)}
            title="标记已看并从当前列表移除"
          >
            <Check size={13} />
            <span>看过</span>
          </button>
          <button
            type="button"
            className={`card-action-btn ${isSaved ? 'is-active' : ''}`}
            disabled={actionsDisabled}
            aria-pressed={isSaved}
            onClick={() => onFeedback('save', item)}
            title="收藏此作品"
          >
            <Bookmark size={13} fill={isSaved ? 'currentColor' : 'none'} />
            <span>{isSaved ? '已收藏' : '收藏'}</span>
          </button>
          <button
            type="button"
            className={`card-action-btn ${isLiked ? 'is-active' : ''}`}
            disabled={actionsDisabled}
            aria-pressed={isLiked}
            onClick={() => onFeedback('like', item)}
            title="标记喜欢"
          >
            <Heart size={13} fill={isLiked ? 'currentColor' : 'none'} />
            <span>{isLiked ? '已喜欢' : '喜欢'}</span>
          </button>
          <button
            type="button"
            className="card-action-btn"
            disabled={actionsDisabled}
            onClick={() => onFeedback('skip', item)}
            title="暂时跳过"
          >
            <FastForward size={13} />
            <span>跳过</span>
          </button>
        </div>
      </div>
    </article>
  );
}
