import {
  AlertTriangle,
  Film,
  History,
  MessageSquareText,
  Play,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Undo2,
} from 'lucide-react';
import type {
  DirectFeedbackAction,
  Domain,
  FeedbackRecord,
  Filters,
  Item,
  PrismApiError,
  SessionState,
} from '../types/contract';
import type { MetadataProvider } from '../types/presentation';
import { DOMAIN_REGISTRY } from '../presentation/domainRegistry';
import { FilterBar } from './FilterBar';
import { RecommendationCard } from './RecommendationCard';
import { PrismLogo } from './PrismLogo';
import { OnboardingFlow, type OnboardingStep } from './OnboardingFlow';

export type RequestErrorSource = 'session' | 'recommend' | 'feedback' | 'chat';

interface DashboardViewProps {
  session: SessionState;
  loading: boolean;
  error: PrismApiError | null;
  errorSource?: RequestErrorSource | null;
  canRetry: boolean;
  savedKeys: string[];
  likedKeys: string[];
  feedbackHistory: FeedbackRecord[];
  activeEventIds: string[];
  isServerFeedback: boolean;
  metadataProvider: MetadataProvider | null;
  showOnboarding?: boolean;
  onboardingStep?: OnboardingStep;
  onboardingDomain?: Domain;
  onboardingSelectedGenres?: readonly string[];
  onboardingActiveSeedGenres?: readonly string[];
  onboardingSubmittingKeys?: ReadonlySet<string>;
  onOnboardingChooseDomain?: (domain: Domain) => void;
  onOnboardingToggleGenre?: (genre: string) => void;
  onOnboardingDiscoverWithGenres?: (genres: string[]) => void;
  onOnboardingLikeItem?: (item: Item) => void;
  onOnboardingBackToDomain?: () => void;
  onOnboardingBackToGenres?: () => void;
  onOnboardingRetryDiscover?: () => void;
  onOnboardingComplete?: () => void;
  onOnboardingSkip?: () => void;
  onOpenLikedLibrary?: () => void;
  chosenItem?: { item: Item; domain: Domain } | null;
  onChooseItem?: (item: Item) => void;
  onClearChosenItem?: () => void;
  onSwitchDomain?: (domain: Domain) => void;
  onUpdateFilters: (next: Filters) => void;
  onFeedback: (action: DirectFeedbackAction, item: Item) => void;
  onUndoEvent: (eventId: string) => void;
  onOpenDetail: (item: Item) => void;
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

export function describeError(
  error: PrismApiError,
  source?: RequestErrorSource | null,
): { title: string; tone: 'warn' | 'err'; needsRefresh: boolean } {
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
      title:
        source === 'feedback'
          ? '记录偏好失败：服务暂时不可用'
          : source === 'recommend'
            ? '加载初始推荐失败：服务暂时不可用'
            : '服务暂时不可用，请稍后重试',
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
    title:
      source === 'feedback'
        ? '记录偏好失败，请稍后重试'
        : source === 'recommend'
          ? '加载推荐失败，请稍后重试'
          : '操作未完成，请稍后重试',
    tone: 'err',
    needsRefresh: false,
  };
}

export function DashboardView({
  session,
  loading,
  error,
  errorSource = null,
  canRetry,
  savedKeys,
  likedKeys,
  feedbackHistory,
  activeEventIds,
  isServerFeedback,
  metadataProvider,
  showOnboarding = false,
  onboardingStep = 'domain',
  onboardingDomain,
  onboardingSelectedGenres,
  onboardingActiveSeedGenres,
  onboardingSubmittingKeys,
  onOnboardingChooseDomain,
  onOnboardingToggleGenre,
  onOnboardingDiscoverWithGenres,
  onOnboardingLikeItem,
  onOnboardingBackToDomain,
  onOnboardingBackToGenres,
  onOnboardingRetryDiscover,
  onOnboardingComplete,
  onOnboardingSkip,
  onOpenLikedLibrary,
  chosenItem = null,
  onChooseItem,
  onClearChosenItem,
  onSwitchDomain,
  onUpdateFilters,
  onFeedback,
  onUndoEvent,
  onOpenDetail,
  onRefreshSession,
  onRetry,
  onDismissError,
  onOpenAssistant,
}: DashboardViewProps) {
  const { domain } = session.filters;
  const descriptor = DOMAIN_REGISTRY[domain];
  const isAnime = domain === 'anime';
  const otherDomain: Domain = isAnime ? 'movie' : 'anime';

  const hasFilters =
    session.filters.themes.length > 0 ||
    (isAnime && session.filters.max_episodes != null) ||
    (!isAnime && session.filters.max_minutes != null);

  const errorMeta = error ? describeError(error, errorSource) : null;
  const personalizationText =
    likedKeys.length > 0
      ? `已记录 ${likedKeys.length} 项明确喜欢${hasFilters ? ' · 已应用当前筛选' : ''}`
      : hasFilters
        ? '已按当前筛选条件展示'
        : null;
  const isOnboardingStepActive =
    showOnboarding &&
    (onboardingStep === 'genres' ||
      onboardingStep === 'preferences' ||
      (onboardingStep === 'domain' && (session.items.length > 0 || hasFilters)));

  return (
    <div className="prism-main-inner">
      {/* Domain Hero — restrained editorial header */}
      <section className="domain-hero" aria-label={descriptor.heroTitle}>
        <div className="domain-hero-top">
          <div>
            <div className="domain-eyebrow">
              {isAnime ? <Sparkles size={12} /> : <Film size={12} />}
              <span>{descriptor.eyebrow}</span>
            </div>
            <h1 className="domain-title">{descriptor.heroTitle}</h1>
            <p className="domain-subtitle">{descriptor.heroSubtitle}</p>
          </div>

          <div className="summary-inline" aria-label="当前频道摘要">
            <div className="summary-pill">
              <span className="summary-pill-label">当前推荐</span>
              <span className="summary-pill-value mono-num" data-testid="candidate-count">
                {session.items.length}
              </span>
            </div>
            <div className="summary-pill">
              <span className="summary-pill-label">已收藏</span>
              <span className="summary-pill-value mono-num" data-testid="saved-count">
                {savedKeys.length}
              </span>
            </div>
            <div className="summary-pill">
              <span className="summary-pill-label">已喜欢</span>
              <span className="summary-pill-value mono-num" data-testid="liked-count">
                {likedKeys.length}
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Domain-specific Filter Bar */}
      <FilterBar filters={session.filters} busy={loading} onUpdateFilters={onUpdateFilters} />

      {/* Local-only final selection confirmation banner */}
      {chosenItem && (
        <section
          className="chosen-banner"
          aria-label="本次已选定观看作品"
          data-testid="chosen-banner"
        >
          <div className="chosen-banner-main">
            <div className="chosen-banner-icon" aria-hidden="true">
              <Play size={14} fill="currentColor" />
            </div>
            <div className="chosen-banner-copy">
              <div className="chosen-banner-title">
                本次已选定：《{chosenItem.item.title}》
              </div>
              <div className="chosen-banner-sub">
                仅保存在当前页面内存，未写入服务端记录，可随时更改或返回继续浏览。
              </div>
            </div>
          </div>
          <div className="chosen-banner-actions">
            <button
              type="button"
              className="icon-btn"
              onClick={() => onOpenDetail(chosenItem.item)}
            >
              查看详情
            </button>
            {onClearChosenItem && (
              <button
                type="button"
                className="icon-btn"
                data-testid="chosen-banner-clear"
                onClick={onClearChosenItem}
              >
                取消选择
              </button>
            )}
          </div>
        </section>
      )}

      {/* Error / Conflict Banner (suppressed here during Onboarding Step 2+ to avoid duplicates) */}
      {!isOnboardingStepActive && error && errorMeta && (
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
            {descriptor.layoutLabel}
          </span>
        </h2>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          {personalizationText && !isOnboardingStepActive && (
            likedKeys.length > 0 && onOpenLikedLibrary ? (
              <button
                type="button"
                className="personalization-note"
                data-testid="personalization-note"
                onClick={onOpenLikedLibrary}
              >
                {personalizationText} · 查看已喜欢
              </button>
            ) : (
              <span className="personalization-note" data-testid="personalization-note">
                {personalizationText}
              </span>
            )
          )}
          <span className="section-meta">
            {loading
              ? '正在更新推荐…'
              : session.items.length > 0
                ? `共 ${session.items.length} 部符合当前偏好 · 点击卡片查看详情`
                : '等待筛选或对话指令'}
          </span>
        </div>
      </div>

      {/* Main Content Area: Onboarding Genres/Prefs / Loading / Empty (+ Onboarding Domain) / Cards */}
      {isOnboardingStepActive &&
      onOnboardingChooseDomain &&
      onOnboardingLikeItem &&
      onOnboardingBackToDomain &&
      onOnboardingRetryDiscover &&
      onOnboardingComplete &&
      onOnboardingSkip ? (
        <OnboardingFlow
          step={onboardingStep}
          selectedDomain={onboardingDomain ?? domain}
          selectedGenres={onboardingSelectedGenres}
          activeSeedGenres={onboardingActiveSeedGenres}
          items={session.items}
          snapshotId={session.snapshot_id}
          likedKeys={likedKeys}
          loading={loading}
          submittingItemKeys={onboardingSubmittingKeys ?? new Set()}
          error={error}
          errorSource={errorSource}
          canRetry={canRetry}
          metadataProvider={metadataProvider}
          onChooseDomain={onOnboardingChooseDomain}
          onToggleGenre={onOnboardingToggleGenre}
          onDiscoverWithGenres={onOnboardingDiscoverWithGenres}
          onLikeItem={onOnboardingLikeItem}
          onBackToDomain={onOnboardingBackToDomain}
          onBackToGenres={onOnboardingBackToGenres}
          onRetryDiscover={onOnboardingRetryDiscover}
          onRetry={onRetry}
          onRefreshSession={onRefreshSession}
          onDismissError={onDismissError}
          onComplete={onOnboardingComplete}
          onSkip={onOnboardingSkip}
          onOpenAssistant={onOpenAssistant}
        />
      ) : loading ? (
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
                  minHeight: isAnime ? 210 : 196,
                }}
              />
              <div className="rec-body">
                <div className="skeleton-shimmer" style={{ height: 22, width: '62%', borderRadius: 8 }} />
                <div className="skeleton-shimmer" style={{ height: 12, width: '40%', borderRadius: 6 }} />
                <div className="skeleton-shimmer" style={{ height: 22, width: '32%', borderRadius: 99 }} />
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
        showOnboarding &&
        !hasFilters &&
        onOnboardingChooseDomain &&
        onOnboardingLikeItem &&
        onOnboardingBackToDomain &&
        onOnboardingRetryDiscover &&
        onOnboardingComplete &&
        onOnboardingSkip ? (
          <div data-testid="empty-state">
            <OnboardingFlow
              step="domain"
              selectedDomain={onboardingDomain ?? domain}
              items={session.items}
              snapshotId={session.snapshot_id}
              likedKeys={likedKeys}
              loading={loading}
              submittingItemKeys={onboardingSubmittingKeys ?? new Set()}
              error={error}
              metadataProvider={metadataProvider}
              onChooseDomain={onOnboardingChooseDomain}
              onLikeItem={onOnboardingLikeItem}
              onBackToDomain={onOnboardingBackToDomain}
              onRetryDiscover={onOnboardingRetryDiscover}
              onComplete={onOnboardingComplete}
              onSkip={onOnboardingSkip}
              onOpenAssistant={onOpenAssistant}
            />
          </div>
        ) : (
        <section className="empty-panel" data-testid="empty-state">
          <div className="empty-prism-ring">
            <PrismLogo domain={domain} size={30} />
          </div>
          <h3 className="empty-title">
            {!hasFilters ? '光束已就绪，开启你的片单探索' : '当前条件下暂无匹配结果'}
          </h3>
          <p className="empty-desc">
            {!hasFilters
              ? descriptor.emptyPrompt
              : '你想放宽哪一条限制？调整主题或时长上限后将立即为你更新推荐。'}
          </p>
          <div className="empty-actions">
            {!hasFilters ? (
              <>
                <button type="button" className="accent-btn" onClick={onOpenAssistant}>
                  <MessageSquareText size={14} />
                  <span>打开 Prism 助手</span>
                </button>
                {onSwitchDomain && (
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => onSwitchDomain(otherDomain)}
                  >
                    去看看{DOMAIN_REGISTRY[otherDomain].label}
                  </button>
                )}
              </>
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
                {onSwitchDomain && (
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => onSwitchDomain(otherDomain)}
                  >
                    去看看{DOMAIN_REGISTRY[otherDomain].label}
                  </button>
                )}
              </>
            )}
          </div>
        </section>
        )
      ) : (
        <div className={`cards-layout--${domain}`} data-testid={`cards-grid-${domain}`}>
          {session.items.map((item, idx) => (
            <RecommendationCard
              key={item.item_key}
              item={item}
              rank={idx + 1}
              domain={domain}
              metadata={metadataProvider ? metadataProvider(item) : null}
              snapshotId={session.snapshot_id}
              busy={loading}
              isSaved={savedKeys.includes(item.item_key)}
              isLiked={likedKeys.includes(item.item_key)}
              isChosen={chosenItem?.item.item_key === item.item_key}
              onFeedback={onFeedback}
              onOpenDetail={onOpenDetail}
              onChooseItem={onChooseItem}
            />
          ))}
        </div>
      )}

      {/* Compact Recent Actions Section (no raw IDs or JSON dumps) */}
      <section className="inspector-grid" aria-label="近期操作">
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
                    <span className="event-row-text">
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
      </section>
    </div>
  );
}
