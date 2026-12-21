import {
  Bookmark,
  Check,
  Clock,
  FastForward,
  Heart,
  Layers,
  Sparkles,
} from 'lucide-react';
import type { DirectFeedbackAction, Domain, Item } from '../types/contract';
import { ItemArtwork } from './ItemArtwork';

interface RecommendationCardProps {
  item: Item;
  rank: number;
  domain: Domain;
  snapshotId: string | null;
  busy: boolean;
  isSaved: boolean;
  isLiked: boolean;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
}

export function RecommendationCard({
  item,
  rank,
  domain,
  snapshotId,
  busy,
  isSaved,
  isLiked,
  onFeedback,
}: RecommendationCardProps) {
  const safeScore = Number.isFinite(item.score) ? Math.max(0, Math.min(1, item.score)) : 0;
  const scorePct = Math.round(safeScore * 100);
  const actionsDisabled = busy || !snapshotId;

  return (
    <article
      className={`rec-card rec-card--${domain}`}
      data-testid={`rec-card-${item.item_key}`}
      style={{ animationDelay: `${Math.min(rank - 1, 5) * 60}ms` }}
    >
      <div className="rec-artwork">
        <span className="rec-rank-badge mono-num">#{rank}</span>

        {domain === 'anime' && item.episodes != null && (
          <span className="rec-metric-badge mono-num">
            <Layers size={11} />
            {item.episodes} 集
          </span>
        )}
        {domain === 'movie' && item.minutes != null && (
          <span className="rec-metric-badge mono-num">
            <Clock size={11} />
            {item.minutes} 分钟
          </span>
        )}

        <ItemArtwork itemKey={item.item_key} domain={domain} title={item.title} />
      </div>

      <div className="rec-body">
        <div className="rec-head">
          <div>
            <h3 className="rec-title">{item.title}</h3>
            <div className="rec-key">
              {domain === 'anime' ? '动漫精选' : '电影精选'}
              {item.episodes != null && domain === 'anime' ? ` · 全 ${item.episodes} 集` : ''}
              {item.minutes != null && domain === 'movie' ? ` · 片长 ${item.minutes} 分钟` : ''}
            </div>
          </div>
          <div style={{ textAlign: 'right', flexShrink: 0 }}>
            <div className="score-val mono-num">{safeScore.toFixed(2)}</div>
            <div style={{ fontSize: 10, color: 'var(--ink-faint)' }}>频道内评分</div>
          </div>
        </div>

        <div className="score-block" aria-label={`频道内匹配评分 ${scorePct}%`}>
          <div className="score-row">
            <span>匹配度光谱</span>
            <span className="mono-num">{scorePct}%</span>
          </div>
          <div className="score-track">
            <div className="score-fill" style={{ width: `${scorePct}%` }} />
          </div>
        </div>

        <div className="evidence-row">
          <span className="evidence-label">匹配依据</span>
          {item.evidence.length > 0 ? (
            item.evidence.map((ev) => (
              <span key={ev} className="evidence-chip">
                <Sparkles size={10} />
                {ev}
              </span>
            ))
          ) : (
            <span className="evidence-label">暂无补充依据</span>
          )}
        </div>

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
