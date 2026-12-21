import {
  AlertTriangle,
  Film,
  History,
  MessageSquareText,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Undo2,
} from 'lucide-react';
import type {
  DirectFeedbackAction,
  FeedbackRecord,
  Filters,
  Item,
  PrismApiError,
  SessionState,
} from '../types/contract';
import { FilterBar } from './FilterBar';
import { RecommendationCard } from './RecommendationCard';
import { PrismLogo } from './PrismLogo';

interface DashboardViewProps {
  session: SessionState;
  loading: boolean;
  error: PrismApiError | null;
  canRetry: boolean;
  savedKeys: string[];
  likedKeys: string[];
  feedbackHistory: FeedbackRecord[];
  activeEventIds: string[];
  isServerFeedback: boolean;
  onUpdateFilters: (next: Filters) => void;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
  onUndoEvent: (eventId: string) => void;
  onRefreshSession: () => void;
  onRetry: () => void;
  onDismissError: () => void;
  onOpenAssistant: () => void;
}

const ACTION_LABELS: Record<FeedbackRecord['action'], string> = {
  watched: '已标记看过',
  save: '已收藏',
  like: '已喜欢',
  skip: '已跳过',
  undo: '已撤销操作',
  chat_event: '已应用对话操作',
};

function describeError(error: PrismApiError): { title: string; tone: 'warn' | 'err'; needsRefresh: boolean } {
  if (error.code === 'IDEMPOTENCY_CONFLICT') {
    return {
      title: '请求标识冲突，已阻止自动重试',
      tone: 'err',
      needsRefresh: true,
    };
  }
  if (error.code === 'STALE_STATE') {
    return {
      title: '列表已过期，请刷新当前内容',
      tone: 'warn',
      needsRefresh: true,
    };
  }
  if (error.code === 'EVENT_NOT_FOUND') {
    return {
      title: '该操作已撤销或已失效',
      tone: 'warn',
      needsRefresh: true,
    };
  }
  if (error.status === 404 || error.code === 'SNAPSHOT_NOT_FOUND') {
    return {
      title: '当前列表已失效，请重新同步',
      tone: 'warn',
      needsRefresh: true,
    };
  }
  if (error.status === 503 || error.code === 'SERVICE_UNAVAILABLE') {
    return {
      title: '服务暂时不可用，请稍后重试',
      tone: 'err',
      needsRefresh: false,
    };
  }
  if (error.status === 422 || error.code === 'INVALID_PARAMS') {
    return {
      title: '筛选或操作参数无效',
      tone: 'warn',
      needsRefresh: false,
    };
  }
  return {
    title: '操作未完成，请稍后重试',
    tone: 'err',
    needsRefresh: false,
  };
}

export function DashboardView({
  session,
  loading,
  error,
  canRetry,
  savedKeys,
  likedKeys,
  feedbackHistory,
  activeEventIds,
  isServerFeedback,
  onUpdateFilters,
  onFeedback,
  onUndoEvent,
  onRefreshSession,
  onRetry,
  onDismissError,
  onOpenAssistant,
}: DashboardViewProps) {
  const { domain } = session.filters;
  const isAnime = domain === 'anime';

  const heroTitle = isAnime ? '动漫棱镜空间' : '电影放映空间';
  const heroEyebrow = isAnime ? 'ANIME SPECTRUM · CYAN × IRIS' : 'MOVIE SPECTRUM · AMBER × INDIGO';
  const heroSubtitle = isAnime
    ? '青蓝与虹紫折射的纵幅画廊布局。按集数筛选作品，切换至电影时自动保留共享主题。'
    : '琥珀与靛蓝交织的宽银幕片单布局。按片长挑选影片，跨频道探索无需重复描述偏好。';

  const hasFilters =
    session.filters.themes.length > 0 ||
    (isAnime && session.filters.max_episodes != null) ||
    (!isAnime && session.filters.max_minutes != null);

  const errorMeta = error ? describeError(error) : null;

  return (
    <div className="prism-main-inner">
      {/* Domain Hero */}
      <section className="domain-hero" aria-label={heroTitle}>
        <div className="domain-hero-top">
          <div>
            <div className="domain-eyebrow">
              {isAnime ? <Sparkles size={12} /> : <Film size={12} />}
              <span>{heroEyebrow}</span>
            </div>
            <h1 className="domain-title">{heroTitle}</h1>
            <p className="domain-subtitle">{heroSubtitle}</p>
          </div>

          <div className="telemetry-strip" aria-label="当前频道摘要">
            <div className="telemetry-cell">
              <span className="telemetry-label">当前推荐</span>
              <span className="telemetry-value mono-num" data-testid="candidate-count">
                {session.items.length}
              </span>
            </div>
            <div className="telemetry-cell">
              <span className="telemetry-label">已收藏</span>
              <span className="telemetry-value mono-num" data-testid="saved-count">
                {savedKeys.length}
              </span>
            </div>
            <div className="telemetry-cell">
              <span className="telemetry-label">已喜欢</span>
              <span className="telemetry-value mono-num" data-testid="liked-count">
                {likedKeys.length}
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Domain-specific Filter Bar */}
      <FilterBar filters={session.filters} busy={loading} onUpdateFilters={onUpdateFilters} />

      {/* Error / Conflict Banner */}
      {error && errorMeta && (
        <div
          className={`alert-banner ${errorMeta.tone === 'warn' ? 'alert-banner--warn' : ''}`}
          role="alert"
          data-testid="error-banner"
          data-error-code={error.code}
        >
          <div className="alert-banner-content">
            <AlertTriangle
              size={18}
              style={{
                flexShrink: 0,
                marginTop: 2,
                color: errorMeta.tone === 'warn' ? 'var(--status-warn)' : 'var(--status-err)',
              }}
            />
            <div>
              <div className="alert-banner-title">{errorMeta.title}</div>
              <div className="alert-banner-msg">{error.message}</div>
            </div>
          </div>
          <div className="alert-banner-actions">
            {errorMeta.needsRefresh && (
              <button type="button" className="accent-btn" onClick={onRefreshSession}>
                <RefreshCw size={13} />
                <span>刷新当前列表</span>
              </button>
            )}
            {canRetry && (
              <button type="button" className="accent-btn" onClick={onRetry}>
                <RotateCcw size={13} />
                <span>重试原请求</span>
              </button>
            )}
            <button type="button" className="icon-btn" onClick={onDismissError}>
              忽略
            </button>
          </div>
        </div>
      )}

      {/* Results Header */}
      <div className="section-header">
        <h2 className="section-title">
          <span>{isAnime ? '动漫推荐画廊' : '电影银幕片单'}</span>
          <span className="status-pill" style={{ fontSize: 10, padding: '2px 9px' }}>
            {isAnime ? '纵幅网格' : '宽银幕列表'}
          </span>
        </h2>
        <span className="section-meta">
          {loading
            ? '正在折射匹配结果…'
            : session.items.length > 0
              ? `共 ${session.items.length} 部符合当前偏好`
              : '等待筛选或对话指令'}
        </span>
      </div>

      {/* Main Content Area: Loading / Empty / Cards */}
      {loading ? (
        <div
          className={`cards-layout--${domain}`}
          data-testid="loading-skeleton"
          aria-busy="true"
          aria-label="加载推荐列表"
        >
          {[0, 1].map((idx) => (
            <div
              key={idx}
              className={`skeleton-card rec-card--${domain}`}
              style={{ pointerEvents: 'none' }}
            >
              <div
                className="skeleton-shimmer"
                style={{
                  width: '100%',
                  minHeight: isAnime ? 220 : 196,
                }}
              />
              <div className="rec-body">
                <div className="skeleton-shimmer" style={{ height: 22, width: '62%', borderRadius: 8 }} />
                <div className="skeleton-shimmer" style={{ height: 12, width: '40%', borderRadius: 6 }} />
                <div className="skeleton-shimmer" style={{ height: 6, width: '100%', borderRadius: 99 }} />
                <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                  <div className="skeleton-shimmer" style={{ height: 32, flex: 1, borderRadius: 8 }} />
                  <div className="skeleton-shimmer" style={{ height: 32, flex: 1, borderRadius: 8 }} />
                  <div className="skeleton-shimmer" style={{ height: 32, flex: 1, borderRadius: 8 }} />
                </div>
              </div>
            </div>
          ))}
        </div>
      ) : session.items.length === 0 ? (
        <section className="empty-panel" data-testid="empty-state">
          <div className="empty-prism-ring">
            <PrismLogo domain={domain} size={30} />
          </div>
          <h3 className="empty-title">
            {!hasFilters ? '光束已就绪，开启你的片单探索' : '当前条件下暂无匹配结果'}
          </h3>
          <p className="empty-desc">
            {!hasFilters
              ? '在右侧 Prism 助手描述你想看的主题与时长，或使用上方筛选快速开始。'
              : '你想放宽哪一条限制？调整主题或时长上限后将立即为你更新推荐。'}
          </p>
          <div className="empty-actions">
            {!hasFilters ? (
              <button type="button" className="accent-btn" onClick={onOpenAssistant}>
                <MessageSquareText size={14} />
                <span>打开 Prism 助手</span>
              </button>
            ) : (
              <>
                {isAnime && session.filters.max_episodes != null && (
                  <button
                    type="button"
                    className="accent-btn"
                    onClick={() =>
                      onUpdateFilters({ domain: 'anime', themes: [...session.filters.themes] })
                    }
                  >
                    放宽集数限制
                  </button>
                )}
                {!isAnime && session.filters.max_minutes != null && (
                  <button
                    type="button"
                    className="accent-btn"
                    onClick={() =>
                      onUpdateFilters({ domain: 'movie', themes: [...session.filters.themes] })
                    }
                  >
                    放宽片长限制
                  </button>
                )}
                {session.filters.themes.length > 0 && (
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => {
                      const next: Filters = { domain, themes: [] };
                      if (isAnime && session.filters.max_episodes != null) {
                        next.max_episodes = session.filters.max_episodes;
                      }
                      if (!isAnime && session.filters.max_minutes != null) {
                        next.max_minutes = session.filters.max_minutes;
                      }
                      onUpdateFilters(next);
                    }}
                  >
                    清除主题筛选
                  </button>
                )}
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => onUpdateFilters({ domain, themes: [] })}
                >
                  重置全部条件
                </button>
              </>
            )}
          </div>
        </section>
      ) : (
        <div className={`cards-layout--${domain}`} data-testid={`cards-grid-${domain}`}>
          {session.items.map((item, idx) => (
            <RecommendationCard
              key={item.item_key}
              item={item}
              rank={idx + 1}
              domain={domain}
              snapshotId={session.snapshot_id}
              busy={loading}
              isSaved={savedKeys.includes(item.item_key)}
              isLiked={likedKeys.includes(item.item_key)}
              onFeedback={onFeedback}
            />
          ))}
        </div>
      )}

      {/* User-friendly Recent Actions Panel (no raw IDs or JSON dumps) */}
      <section className="inspector-grid" aria-label="近期操作与频道说明">
        <div className="inspector-card">
          <h3 className="inspector-title">
            <History size={13} />
            <span>近期操作记录</span>
          </h3>
          {feedbackHistory.length === 0 ? (
            <p className="mock-popover-sub">
              你对作品的「看过」「收藏」「喜欢」「跳过」操作会出现在这里，支持随时撤销。
            </p>
          ) : (
            <div className="event-list">
              {feedbackHistory.map((ev) => {
                const canUndo =
                  ev.action !== 'undo' &&
                  !ev.undone &&
                  activeEventIds.includes(ev.event_id);

                return (
                  <div
                    key={ev.event_id}
                    className={`event-row ${ev.undone ? 'is-undone' : ''}`}
                    data-testid={`activity-row-${ev.event_id}`}
                  >
                    <span>
                      {ACTION_LABELS[ev.action]}
                      {ev.item_title ? `《${ev.item_title}》` : ''}
                    </span>
                    {ev.action !== 'undo' &&
                      (canUndo ? (
                        <button
                          type="button"
                          className="msg-inline-action"
                          disabled={loading}
                          onClick={() => onUndoEvent(ev.event_id)}
                        >
                          <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                          撤销
                        </button>
                      ) : (
                        !isServerFeedback && (
                          <span style={{ fontSize: 11, color: 'var(--ink-faint)' }}>已撤销</span>
                        )
                      ))}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="inspector-card">
          <h3 className="inspector-title">
            <Sparkles size={13} />
            <span>跨频道推荐原则</span>
          </h3>
          <p className="mock-popover-sub" style={{ lineHeight: 1.65 }}>
            切换动漫与电影频道时会自动保留当前主题偏好，并移除另一频道的集数或片长限制。
          </p>
          <p className="mock-popover-sub" style={{ lineHeight: 1.65 }}>
            已看与收藏不等同于喜欢；跳过仅用于当前会话过滤。不同频道中的作品记录相互独立，互不影响。
          </p>
        </div>
      </section>
    </div>
  );
}
