import {
  AlertTriangle,
  CheckCircle2,
  Code2,
  Compass,
  Film,
  History,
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
  completedFlowIds: string[];
  savedKeys: string[];
  likedKeys: string[];
  feedbackHistory: FeedbackRecord[];
  onUpdateFilters: (next: Filters) => void;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
  onUndoEvent: (eventId: string) => void;
  onRefreshSession: () => void;
  onRetry: () => void;
  onDismissError: () => void;
  onStartDemoFlow: () => void;
}

const FLOW_TRACK = [
  { id: 'q1', label: 'q1 动漫检索' },
  { id: 'q2', label: 'q2 切换电影' },
  { id: 'q3', label: 'q3 第2部看过' },
  { id: 'session', label: 'session 恢复' },
  { id: 'e2', label: 'e2 撤销' },
  { id: 'q4', label: 'q4 切回动漫' },
];

export function DashboardView({
  session,
  loading,
  error,
  canRetry,
  completedFlowIds,
  savedKeys,
  likedKeys,
  feedbackHistory,
  onUpdateFilters,
  onFeedback,
  onUndoEvent,
  onRefreshSession,
  onRetry,
  onDismissError,
  onStartDemoFlow,
}: DashboardViewProps) {
  const { domain } = session.filters;
  const isAnime = domain === 'anime';

  const heroTitle = isAnime ? '动漫棱镜空间' : '电影放映空间';
  const heroEyebrow = isAnime ? 'ANIME SPECTRUM · CYAN × IRIS' : 'MOVIE SPECTRUM · AMBER × INDIGO';
  const heroSubtitle = isAnime
    ? '青蓝与虹紫折射的纵幅画廊布局。按集数筛选作品，跨频道切换时保留共享主题并隔离集数限制。'
    : '琥珀与靛蓝交织的宽银幕片单布局。按片长筛选作品，不出现集数筛选项，序号严格绑定不可变快照。';

  const hasFilters =
    session.filters.themes.length > 0 ||
    (isAnime && session.filters.max_episodes != null) ||
    (!isAnime && session.filters.max_minutes != null);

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

          <div className="telemetry-strip" aria-label="会话状态快照">
            <div className="telemetry-cell">
              <span className="telemetry-label">状态版本</span>
              <span className="telemetry-value mono-num" data-testid="state-version-badge">
                v{session.state_version}
              </span>
            </div>
            <div className="telemetry-cell">
              <span className="telemetry-label">当前快照</span>
              <span className="telemetry-value mono-num" data-testid="snapshot-id-badge">
                {session.snapshot_id ?? 'null'}
              </span>
            </div>
            <div className="telemetry-cell">
              <span className="telemetry-label">候选数量</span>
              <span className="telemetry-value mono-num">{session.items.length}</span>
            </div>
          </div>
        </div>

        <div className="flow-rail" aria-label="contracts/flow.json 演示进度">
          <span className="flow-rail-label">flow.json 路径：</span>
          {FLOW_TRACK.map((step) => {
            const done = completedFlowIds.includes(step.id);
            return (
              <span
                key={step.id}
                className={`flow-step-chip mono-num ${done ? 'is-done' : ''}`}
              >
                {done && <CheckCircle2 size={11} />}
                {step.label}
              </span>
            );
          })}
        </div>
      </section>

      {/* Domain-specific Filter Bar */}
      <FilterBar filters={session.filters} busy={loading} onUpdateFilters={onUpdateFilters} />

      {/* Error / Conflict Banner */}
      {error && (
        <div
          className={`alert-banner ${error.status === 409 ? 'alert-banner--warn' : ''}`}
          role="alert"
          data-testid="error-banner"
        >
          <div className="alert-banner-content">
            <AlertTriangle
              size={18}
              style={{
                flexShrink: 0,
                marginTop: 2,
                color: error.status === 409 ? 'var(--status-warn)' : 'var(--status-err)',
              }}
            />
            <div>
              <div className="alert-banner-title">
                <span>
                  {error.status === 409
                    ? '列表状态冲突'
                    : error.status === 503
                      ? '服务暂时不可用'
                      : error.status === 404
                        ? '快照不存在或已失效'
                        : '请求失败'}
                </span>
                <span className="status-pill mono-num" style={{ padding: '2px 8px', fontSize: 10 }}>
                  {error.status ? `${error.status} · ` : ''}
                  {error.code}
                </span>
              </div>
              <div className="alert-banner-msg">{error.message}</div>
            </div>
          </div>
          <div className="alert-banner-actions">
            {(error.status === 409 || error.status === 404) && (
              <button type="button" className="accent-btn" onClick={onRefreshSession}>
                <RefreshCw size={13} />
                <span>重新读取会话</span>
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
          <span className="status-pill mono-num" style={{ fontSize: 10, padding: '2px 9px' }}>
            {isAnime ? '纵幅网格' : '宽银幕列表'}
          </span>
        </h2>
        <span className="section-meta">
          {loading
            ? '正在折射匹配结果…'
            : session.snapshot_id
              ? `快照 ${session.snapshot_id} · 序号按返回顺序固定`
              : '尚未生成快照'}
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
            {session.state_version === 0 && !hasFilters
              ? '光束已就绪，等待你的第一条指令'
              : '当前条件下暂无匹配结果'}
          </h3>
          <p className="empty-desc">
            {session.state_version === 0 && !hasFilters
              ? '在右侧 Prism 助手发送“想看心理博弈类动漫，最多12集”，或直接使用上方筛选项开启探索。'
              : '你想放宽哪一条限制？不会编造匹配理由，放宽条件后会重新调用 /recommend。'}
          </p>
          <div className="empty-actions">
            {session.state_version === 0 && !hasFilters ? (
              <button type="button" className="accent-btn" onClick={onStartDemoFlow}>
                <Compass size={14} />
                <span>运行示例第一步 (q1)</span>
              </button>
            ) : (
              <>
                {isAnime && session.filters.max_episodes != null && (
                  <button
                    type="button"
                    className="accent-btn"
                    onClick={() => onUpdateFilters({ domain: 'anime', themes: [...session.filters.themes] })}
                  >
                    放宽集数限制
                  </button>
                )}
                {!isAnime && session.filters.max_minutes != null && (
                  <button
                    type="button"
                    className="accent-btn"
                    onClick={() => onUpdateFilters({ domain: 'movie', themes: [...session.filters.themes] })}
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

      {/* Session Event History & Contract Payload Inspector */}
      <section className="inspector-grid" aria-label="会话事件与契约快照">
        <div className="inspector-card">
          <h3 className="inspector-title">
            <History size={13} />
            <span>反馈事件轨迹（可撤销）</span>
          </h3>
          {feedbackHistory.length === 0 ? (
            <p className="mock-popover-sub">
              暂无写入事件。标记“看过 / 收藏 / 喜欢 / 跳过”后会记录 event_id，仅有效事件支持 undo。
            </p>
          ) : (
            <div className="event-list">
              {feedbackHistory.map((ev) => (
                <div key={ev.event_id} className={`event-row ${ev.undone ? 'is-undone' : ''}`}>
                  <div>
                    <span className="mono-num" style={{ color: 'var(--accent-primary)', fontWeight: 700 }}>
                      {ev.event_id}
                    </span>{' '}
                    <span>{ev.action}</span>{' '}
                    <span style={{ color: 'var(--ink-muted)' }}>
                      {ev.item_title ?? ev.item_key ?? (ev.target_event_id ? `→ ${ev.target_event_id}` : '')}
                    </span>
                  </div>
                  {!ev.undone && ev.action !== 'undo' && (
                    <button
                      type="button"
                      className="msg-inline-action"
                      disabled={loading}
                      onClick={() => onUndoEvent(ev.event_id)}
                    >
                      <Undo2 size={10} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                      撤销
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="inspector-card">
          <h3 className="inspector-title">
            <Code2 size={13} />
            <span>当前状态契约预览 (SessionState)</span>
          </h3>
          <pre className="code-preview">
            {JSON.stringify(
              {
                state_version: session.state_version,
                snapshot_id: session.snapshot_id,
                filters: session.filters,
                item_keys: session.items.map((it) => it.item_key),
              },
              null,
              2,
            )}
          </pre>
          <p className="mock-popover-sub">
            说明：已看与收藏不代表喜欢；跳过仅作为当前会话短期意图。跨频道同 ID 条目（如{' '}
            <code className="mono-num">movie:demo:2</code> 与 <code className="mono-num">anime:demo:2</code>）相互隔离。
          </p>
        </div>
      </section>
    </div>
  );
}
