import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  Clock,
  Film,
  Heart,
  Layers,
  Loader2,
  MessageSquareText,
  RefreshCw,
  RotateCcw,
  Sparkles,
} from 'lucide-react';
import type { Domain, Item, PrismApiError } from '../types/contract';
import type { MetadataProvider } from '../types/presentation';
import { uniqueTags } from '../presentation/mediaMetadata';
import { ItemArtwork } from './ItemArtwork';
import { describeError, type RequestErrorSource } from './DashboardView';

export type OnboardingStep = 'domain' | 'preferences';

interface OnboardingFlowProps {
  step: OnboardingStep;
  selectedDomain: Domain;
  items: Item[];
  snapshotId: string | null;
  likedKeys: string[];
  loading: boolean;
  submittingItemKeys: ReadonlySet<string>;
  error: PrismApiError | null;
  errorSource?: RequestErrorSource | null;
  canRetry?: boolean;
  metadataProvider: MetadataProvider | null;
  onChooseDomain: (domain: Domain) => void;
  onLikeItem: (item: Item) => void;
  onBackToDomain: () => void;
  onRetryDiscover: () => void;
  onRetry?: () => void;
  onRefreshSession?: () => void;
  onDismissError?: () => void;
  onComplete: () => void;
  onSkip: () => void;
  onOpenAssistant: () => void;
}

export function OnboardingFlow({
  step,
  selectedDomain,
  items,
  snapshotId,
  likedKeys,
  loading,
  submittingItemKeys,
  error,
  errorSource = null,
  canRetry = false,
  metadataProvider,
  onChooseDomain,
  onLikeItem,
  onBackToDomain,
  onRetryDiscover,
  onRetry,
  onRefreshSession,
  onDismissError,
  onComplete,
  onSkip,
  onOpenAssistant,
}: OnboardingFlowProps) {
  const isAnime = selectedDomain === 'anime';
  // Authoritative liked count from server feedback (never derived from visible items,
  // because personalized backends may immediately remove liked items from recommendations).
  const likedCount = likedKeys.length;
  const hiddenLikedInDomain = likedKeys.filter(
    (key) => key.startsWith(`${selectedDomain}:`) && !items.some((it) => it.item_key === key),
  ).length;
  const queueBusy = submittingItemKeys.size > 0;
  const errorMeta = error ? describeError(error, errorSource) : null;

  if (step === 'domain') {
    return (
      <section
        className="onboarding-card"
        aria-label="首次使用引导"
        data-testid="onboarding-flow"
        data-step="domain"
      >
        <div className="onboarding-top">
          <span className="onboarding-step-pill mono-num">STEP 1 / 2</span>
          <button
            type="button"
            className="onboarding-skip-link"
            onClick={onSkip}
            data-testid="onboarding-skip-btn"
          >
            跳过引导，直接探索
          </button>
        </div>

        <div className="onboarding-copy">
          <h2 className="onboarding-title">欢迎来到 Prism，你想先探索哪个频道？</h2>
          <p className="onboarding-desc">
            选一个起步频道发现首批推荐。你可以随时通过顶部标签或助手切换频道，并保留共享主题偏好。
          </p>
        </div>

        <div className="onboarding-domain-grid" role="group" aria-label="选择起步频道">
          <button
            type="button"
            className="onboarding-domain-choice onboarding-domain-choice--anime"
            disabled={loading}
            data-testid="onboarding-choose-anime"
            onClick={() => onChooseDomain('anime')}
          >
            <div className="onboarding-domain-icon">
              <Sparkles size={20} />
            </div>
            <div className="onboarding-domain-text">
              <span className="onboarding-domain-name">动漫 · Anime</span>
              <span className="onboarding-domain-meta">按主题与集数上限探索画廊片单</span>
            </div>
            <ArrowRight size={16} className="onboarding-domain-arrow" aria-hidden="true" />
          </button>

          <button
            type="button"
            className="onboarding-domain-choice onboarding-domain-choice--movie"
            disabled={loading}
            data-testid="onboarding-choose-movie"
            onClick={() => onChooseDomain('movie')}
          >
            <div className="onboarding-domain-icon">
              <Film size={20} />
            </div>
            <div className="onboarding-domain-text">
              <span className="onboarding-domain-name">电影 · Movie</span>
              <span className="onboarding-domain-meta">按类型、上映年份与片长筛选影院片单</span>
            </div>
            <ArrowRight size={16} className="onboarding-domain-arrow" aria-hidden="true" />
          </button>
        </div>

        <div className="onboarding-footer">
          <button
            type="button"
            className="icon-btn"
            onClick={onOpenAssistant}
          >
            <MessageSquareText size={14} />
            <span>打开 Prism 助手</span>
          </button>
          <span className="onboarding-hint">
            也可直接点击上方「动漫 / 电影」标签开始浏览
          </span>
        </div>
      </section>
    );
  }

  return (
    <section
      className="onboarding-card onboarding-card--wide"
      aria-label="标记初始偏好"
      data-testid="onboarding-flow"
      data-step="preferences"
    >
      <div className="onboarding-top">
        <div className="onboarding-top-left">
          <button
            type="button"
            className="onboarding-skip-link"
            disabled={loading || queueBusy}
            onClick={onBackToDomain}
          >
            <ArrowLeft size={13} />
            <span>重选频道</span>
          </button>
          <span className="onboarding-step-pill mono-num">STEP 2 / 2</span>
        </div>
        <button
          type="button"
          className="onboarding-skip-link"
          disabled={queueBusy}
          onClick={onSkip}
          data-testid="onboarding-skip-btn"
        >
          跳过引导
        </button>
      </div>

      <div className="onboarding-copy">
        <h2 className="onboarding-title">
          挑几部感兴趣的{isAnime ? '动漫' : '电影'}（可选）
        </h2>
        <p className="onboarding-desc">
          点击「喜欢」会按顺序同步到当前会话记录，也可不选择任何作品直接进入发现空间。
        </p>
      </div>

      {queueBusy && (
        <div className="onboarding-sync-note" role="status" aria-live="polite">
          <Loader2 size={13} className="onboarding-spinner" />
          <span>正在按顺序保存你的偏好记录…</span>
        </div>
      )}

      {error && errorMeta && (
        <div
          className={`alert-banner ${errorMeta.tone === 'warn' ? 'alert-banner--warn' : ''}`}
          role="alert"
          data-testid="onboarding-error"
          data-error-code={error.code}
          data-error-source={errorSource ?? 'unknown'}
        >
          <div className="alert-banner-content">
            <AlertTriangle
              size={16}
              style={{
                flexShrink: 0,
                color: errorMeta.tone === 'warn' ? 'var(--status-warn)' : 'var(--status-err)',
              }}
            />
            <div>
              <div className="alert-banner-title">{errorMeta.title}</div>
              <div className="alert-banner-msg">{error.message}</div>
            </div>
          </div>
          <div className="alert-banner-actions">
            {errorMeta.needsRefresh && onRefreshSession && (
              <button
                type="button"
                className="accent-btn"
                onClick={onRefreshSession}
                disabled={loading || queueBusy}
              >
                <RefreshCw size={13} />
                <span>刷新当前列表</span>
              </button>
            )}
            {canRetry && onRetry && (
              <button
                type="button"
                className="accent-btn"
                onClick={onRetry}
                disabled={loading || queueBusy}
              >
                <RotateCcw size={13} />
                <span>重试原请求</span>
              </button>
            )}
            {onDismissError && (
              <button type="button" className="icon-btn" onClick={onDismissError}>
                忽略
              </button>
            )}
          </div>
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="onboarding-seed-grid" aria-busy="true" data-testid="onboarding-loading">
          {[0, 1, 2].map((idx) => (
            <div key={idx} className="onboarding-seed-card">
              <div className="skeleton-shimmer onboarding-seed-art" />
              <div className="onboarding-seed-body">
                <div className="skeleton-shimmer" style={{ height: 16, width: '70%', borderRadius: 6 }} />
                <div className="skeleton-shimmer" style={{ height: 12, width: '48%', borderRadius: 6 }} />
                <div className="skeleton-shimmer" style={{ height: 32, width: '100%', borderRadius: 8, marginTop: 8 }} />
              </div>
            </div>
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="onboarding-empty-seeds" data-testid="onboarding-empty-seeds">
          <p>
            {likedCount > 0
              ? `当前${isAnime ? '动漫' : '电影'}频道的初始推荐已全部处理（已记录 ${likedCount} 项喜欢），你可以进入发现空间继续探索。`
              : `当前${isAnime ? '动漫' : '电影'}频道暂时没有返回可选择的初始作品。`}
          </p>
          <div className="onboarding-empty-actions">
            <button type="button" className="icon-btn" onClick={onRetryDiscover} disabled={loading}>
              <RotateCcw size={13} />
              <span>重新获取</span>
            </button>
            <button
              type="button"
              className="icon-btn"
              onClick={() => onChooseDomain(isAnime ? 'movie' : 'anime')}
              disabled={loading}
            >
              <span>试试{isAnime ? '电影' : '动漫'}频道</span>
            </button>
          </div>
        </div>
      ) : (
        <div className="onboarding-seed-grid" data-testid="onboarding-seed-grid">
          {items.map((item) => {
            const metadata = metadataProvider ? metadataProvider(item) : null;
            const isLiked = likedKeys.includes(item.item_key);
            const isSubmitting = submittingItemKeys.has(item.item_key);
            const canSubmit = Boolean(snapshotId) && !isLiked && !isSubmitting;
            const tags = uniqueTags(item.evidence, isAnime ? metadata?.themes : metadata?.genres).slice(0, 2);

            return (
              <article
                key={item.item_key}
                className={`onboarding-seed-card ${isLiked ? 'is-liked' : ''}`}
                data-testid={`onboarding-item-${item.item_key}`}
              >
                <div className="onboarding-seed-art">
                  <ItemArtwork
                    posterUrl={metadata?.poster_url}
                    posterAlt={metadata?.poster_alt}
                    posterKind={metadata?.poster_kind}
                    domain={selectedDomain}
                    title={item.title}
                    tags={tags}
                    releaseYear={metadata?.release_year ?? null}
                    runtimeMinutes={!isAnime ? item.minutes ?? null : null}
                    compact
                  />
                  {isLiked && (
                    <span className="onboarding-liked-badge">
                      <Check size={11} />
                      已喜欢
                    </span>
                  )}
                </div>

                <div className="onboarding-seed-body">
                  <h3 className="onboarding-seed-title">{item.title}</h3>
                  <div className="onboarding-seed-meta">
                    {isAnime && item.episodes != null && (
                      <span className="mono-num">
                        <Layers size={11} /> {item.episodes} 集
                      </span>
                    )}
                    {!isAnime && item.minutes != null && (
                      <span className="mono-num">
                        <Clock size={11} /> {item.minutes} 分钟
                      </span>
                    )}
                    {tags.map((tag) => (
                      <span key={tag} className="onboarding-seed-tag">
                        {tag}
                      </span>
                    ))}
                  </div>

                  <button
                    type="button"
                    className={`onboarding-like-btn ${isLiked ? 'is-active' : ''}`}
                    disabled={!canSubmit}
                    aria-pressed={isLiked}
                    data-testid={`onboarding-like-${item.item_key}`}
                    onClick={() => onLikeItem(item)}
                  >
                    {isSubmitting ? (
                      <>
                        <Loader2 size={13} className="onboarding-spinner" />
                        <span>同步中…</span>
                      </>
                    ) : isLiked ? (
                      <>
                        <Heart size={13} fill="currentColor" />
                        <span>已喜欢</span>
                      </>
                    ) : (
                      <>
                        <Heart size={13} />
                        <span>喜欢</span>
                      </>
                    )}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {!snapshotId && items.length > 0 && (
        <p className="detail-unavailable">
          当前列表缺少有效快照标识，暂不支持提交喜欢；你仍可直接进入发现空间。
        </p>
      )}

      <div className="onboarding-footer onboarding-footer--actions">
        <span className="onboarding-hint mono-num" data-testid="onboarding-liked-summary">
          {likedCount > 0
            ? `已记录 ${likedCount} 项明确喜欢${
                hiddenLikedInDomain > 0 && items.length > 0
                  ? '（已喜欢作品已从推荐中移除，可在片库查看或撤销）'
                  : ''
              }`
            : '未选择也可以继续'}
        </span>
        <button
          type="button"
          className="accent-btn"
          disabled={queueBusy}
          data-testid="onboarding-continue-btn"
          onClick={onComplete}
        >
          <span>{likedCount > 0 ? '完成并进入发现空间' : '继续进入发现空间'}</span>
          <ArrowRight size={14} />
        </button>
      </div>
    </section>
  );
}
