import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { MessageSquareText, Undo2, X } from 'lucide-react';
import type {
  ChatRequest,
  ChatTranscriptEntry,
  DirectFeedbackAction,
  Domain,
  FeedbackRecord,
  FeedbackRequest,
  Filters,
  Item,
  MockFaultMode,
  RecommendRequest,
  SessionState,
} from './types/contract';
import { PrismApiError } from './types/contract';
import { defaultPrismClient, type PrismApiClient } from './api/client';
import { GUIDED_FLOW_PROMPTS } from './mocks/flowData';
import { HeaderBar } from './components/HeaderBar';
import { DashboardView } from './components/DashboardView';
import { AssistantPanel } from './components/AssistantPanel';

interface AppProps {
  client?: PrismApiClient;
}

type PendingRetryAction =
  | { kind: 'chat'; payload: ChatRequest }
  | { kind: 'recommend'; payload: RecommendRequest }
  | { kind: 'feedback'; payload: FeedbackRequest; itemTitle?: string };

const INITIAL_SESSION: SessionState = {
  state_version: 0,
  snapshot_id: null,
  filters: {
    domain: 'anime',
    themes: [],
  },
  items: [],
};

function formatTime(): string {
  const now = new Date();
  return now.toTimeString().slice(0, 5);
}

function createWelcomeMessage(mode: 'mock' | 'http'): ChatTranscriptEntry {
  return {
    id: 'sys-welcome',
    role: 'assistant',
    text:
      mode === 'mock'
        ? '欢迎来到 Prism。当前运行在模拟模式（以 contracts/flow.json 为唯一基准），所有自然语言消息仅转发给模拟后端，不会在前端本地解析。'
        : '欢迎来到 Prism。已连接同源 /api/v2 服务端会话。',
    timestamp: formatTime(),
    domain: 'anime',
  };
}

export function App({ client = defaultPrismClient }: AppProps) {
  const [session, setSession] = useState<SessionState>(INITIAL_SESSION);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<PrismApiError | null>(null);
  const [faultMode, setFaultMode] = useState<MockFaultMode>('none');
  const [assistantOpen, setAssistantOpen] = useState<boolean>(true);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState<boolean>(false);

  const [messages, setMessages] = useState<ChatTranscriptEntry[]>(() => [
    createWelcomeMessage(client.mode),
  ]);
  const [completedFlowIds, setCompletedFlowIds] = useState<string[]>([]);
  const [feedbackHistory, setFeedbackHistory] = useState<FeedbackRecord[]>([]);
  const [savedKeys, setSavedKeys] = useState<string[]>([]);
  const [likedKeys, setLikedKeys] = useState<string[]>([]);
  const [toast, setToast] = useState<{ text: string; eventId?: string } | null>(null);
  const [pendingRetry, setPendingRetry] = useState<PendingRetryAction | null>(null);
  const [hasLastFeedback, setHasLastFeedback] = useState<boolean>(false);

  const mainScrollRef = useRef<HTMLElement>(null);
  const scrollPositionsRef = useRef<Record<Domain, number>>({ anime: 0, movie: 0 });
  const prevDomainRef = useRef<Domain>(session.filters.domain);
  const reqCounterRef = useRef<number>(10);
  const evtCounterRef = useRef<number>(10);
  const lastFeedbackRef = useRef<{ payload: FeedbackRequest; itemTitle?: string } | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const showToast = useCallback((text: string, eventId?: string) => {
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
    }
    setToast({ text, eventId });
    toastTimerRef.current = window.setTimeout(() => {
      setToast(null);
      toastTimerRef.current = null;
    }, 6000);
  }, []);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
    };
  }, []);

  const markFlowStep = useCallback((stepId: string) => {
    setCompletedFlowIds((prev) => (prev.includes(stepId) ? prev : [...prev, stepId]));
  }, []);

  const syncMockMetadata = useCallback(() => {
    if (client.mode !== 'mock') return;
    const mock = client.getMockServer();
    setSavedKeys(mock.getSavedKeys());
    setLikedKeys(mock.getLikedKeys());
    setFaultMode(client.getMockFault());
    const storedEvents = mock.getActiveEvents();
    setFeedbackHistory(
      storedEvents.map((ev) => ({
        event_id: ev.event_id,
        action: ev.action,
        item_key: ev.item_key,
        target_event_id: ev.target_event_id,
        state_version: ev.state_version,
        undone: ev.undone,
      })),
    );
  }, [client]);

  const applySessionState = useCallback(
    (next: SessionState) => {
      setSession((prev) => {
        if (next.filters.domain !== prev.filters.domain && mainScrollRef.current) {
          scrollPositionsRef.current[prev.filters.domain] = mainScrollRef.current.scrollTop;
        }
        return next;
      });
    },
    [],
  );

  // Restore scroll position cleanly when switching domains
  useLayoutEffect(() => {
    const activeDomain = session.filters.domain;
    if (prevDomainRef.current !== activeDomain) {
      prevDomainRef.current = activeDomain;
      const targetTop = scrollPositionsRef.current[activeDomain] ?? 0;
      const el = mainScrollRef.current;
      if (el) {
        el.scrollTop = targetTop;
      }
    }
  }, [session.filters.domain]);

  const handleMainScroll = useCallback(() => {
    if (mainScrollRef.current) {
      scrollPositionsRef.current[session.filters.domain] = mainScrollRef.current.scrollTop;
    }
  }, [session.filters.domain]);

  const refreshSession = useCallback(
    async (options?: { markFlow?: boolean }) => {
      setLoading(true);
      setError(null);
      try {
        const res = await client.getSession();
        applySessionState(res.data);
        setPendingRetry(null);
        syncMockMetadata();
        if (options?.markFlow && res.data.state_version === 3) {
          markFlowStep('session');
        }
      } catch (err) {
        const apiErr =
          err instanceof PrismApiError
            ? err
            : new PrismApiError(0, 'UNKNOWN', '读取会话失败，请稍后重试');
        setError(apiErr);
      } finally {
        setLoading(false);
        if (client.mode === 'mock') {
          setFaultMode(client.getMockFault());
        }
      }
    },
    [applySessionState, client, markFlowStep, syncMockMetadata],
  );

  // Initial session hydration from server/mock session on mount
  useEffect(() => {
    void refreshSession({ markFlow: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const allocateRequestId = (preset?: string): string => {
    if (preset) return preset;
    reqCounterRef.current += 1;
    return `r${reqCounterRef.current}`;
  };

  const allocateEventId = (preset?: string): string => {
    if (preset) return preset;
    evtCounterRef.current += 1;
    return `e${evtCounterRef.current}`;
  };

  const executeChat = useCallback(
    async (payload: ChatRequest, options?: { skipUserBubble?: boolean }) => {
      setLoading(true);
      setError(null);

      if (!options?.skipUserBubble) {
        setMessages((prev) => [
          ...prev,
          {
            id: `u-${payload.request_id}-${Date.now()}`,
            role: 'user',
            text: payload.message,
            timestamp: formatTime(),
            domain: payload.domain,
            status: 'sent',
          },
        ]);
      }

      try {
        const result = await client.chat(payload);
        setPendingRetry(null);

        if (result.staleIgnored) {
          showToast('已忽略较旧的响应快照，保持当前最新状态');
          return;
        }

        const data = result.data;
        applySessionState(data);
        syncMockMetadata();

        if (payload.request_id === 'q1') markFlowStep('q1');
        if (payload.request_id === 'q2') markFlowStep('q2');
        if (payload.request_id === 'q3' || data.event_id === 'e1') markFlowStep('q3');

        setMessages((prev) => [
          ...prev,
          {
            id: `a-${payload.request_id}-${Date.now()}`,
            role: 'assistant',
            text: data.reply,
            timestamp: formatTime(),
            domain: data.filters.domain,
            snapshot_id: data.snapshot_id,
            state_version: data.state_version,
            event_id: data.event_id,
          },
        ]);

        if (data.event_id) {
          showToast(`${data.reply}（${data.event_id}）`, data.event_id);
        }
      } catch (err) {
        const apiErr =
          err instanceof PrismApiError
            ? err
            : new PrismApiError(0, 'UNKNOWN', '发送消息失败');
        setError(apiErr);
        setPendingRetry({ kind: 'chat', payload });
        setMessages((prev) => [
          ...prev,
          {
            id: `err-${payload.request_id}-${Date.now()}`,
            role: 'system',
            text: `请求失败 (${apiErr.status} ${apiErr.code})：${apiErr.message}`,
            timestamp: formatTime(),
            domain: payload.domain,
            status: 'error',
            retryRequest: payload,
            errorCode: apiErr.code,
          },
        ]);
      } finally {
        setLoading(false);
        if (client.mode === 'mock') {
          setFaultMode(client.getMockFault());
        }
      }
    },
    [applySessionState, client, markFlowStep, showToast, syncMockMetadata],
  );

  const handleSendMessage = useCallback(
    (message: string, presetRequestId?: string) => {
      const matched =
        presetRequestId ??
        GUIDED_FLOW_PROMPTS.find((p) => p.message === message.trim())?.request_id;
      const reqId =
        matched &&
        !completedFlowIds.includes(matched) &&
        !(matched === 'q1' && session.state_version !== 0)
          ? matched
          : allocateRequestId();

      const payload: ChatRequest = {
        request_id: reqId,
        state_version: session.state_version,
        domain: session.filters.domain,
        message: message.trim(),
        snapshot_id: session.snapshot_id,
      };
      void executeChat(payload);
    },
    [completedFlowIds, executeChat, session.filters.domain, session.snapshot_id, session.state_version],
  );

  const executeRecommend = useCallback(
    async (payload: RecommendRequest, reasonText?: string) => {
      setLoading(true);
      setError(null);
      try {
        const result = await client.recommend(payload);
        setPendingRetry(null);

        if (result.staleIgnored) {
          showToast('已忽略较旧的推荐响应');
          return;
        }

        applySessionState(result.data);
        syncMockMetadata();

        if (payload.request_id === 'q4' || (payload.filters.domain === 'anime' && completedFlowIds.includes('e2'))) {
          markFlowStep('q4');
        }

        if (reasonText) {
          showToast(reasonText);
        }
      } catch (err) {
        const apiErr =
          err instanceof PrismApiError
            ? err
            : new PrismApiError(0, 'UNKNOWN', '更新推荐失败');
        setError(apiErr);
        setPendingRetry({ kind: 'recommend', payload });
      } finally {
        setLoading(false);
        if (client.mode === 'mock') {
          setFaultMode(client.getMockFault());
        }
      }
    },
    [applySessionState, client, completedFlowIds, markFlowStep, showToast, syncMockMetadata],
  );

  const handleDomainSwitch = useCallback(
    (nextDomain: Domain) => {
      if (mainScrollRef.current) {
        scrollPositionsRef.current[session.filters.domain] = mainScrollRef.current.scrollTop;
      }

      // Preserve shared themes, drop domain-specific episode/minute limits cleanly.
      const nextFilters: Filters = {
        domain: nextDomain,
        themes: [...session.filters.themes],
      };

      const isCanonicalQ4 =
        nextDomain === 'anime' &&
        session.state_version === 4 &&
        session.filters.themes.includes('心理博弈');

      if (isCanonicalQ4) {
        nextFilters.max_episodes = 12;
      }

      const payload: RecommendRequest = {
        request_id: isCanonicalQ4 ? 'q4' : allocateRequestId(),
        state_version: session.state_version,
        filters: nextFilters,
        limit: 10,
      };

      // Manual domain switch calls POST /recommend ONLY (never /chat or model).
      void executeRecommend(
        payload,
        `已切换至${nextDomain === 'anime' ? '动漫' : '电影'}频道（保留共享主题，未触发对话模型）`,
      );
    },
    [executeRecommend, session.filters.domain, session.filters.themes, session.state_version],
  );

  const handleUpdateFilters = useCallback(
    (nextFilters: Filters) => {
      const sanitized: Filters = {
        domain: nextFilters.domain,
        themes: [...nextFilters.themes],
      };
      if (nextFilters.domain === 'anime' && nextFilters.max_episodes != null) {
        sanitized.max_episodes = nextFilters.max_episodes;
      }
      if (nextFilters.domain === 'movie' && nextFilters.max_minutes != null) {
        sanitized.max_minutes = nextFilters.max_minutes;
      }
      const payload: RecommendRequest = {
        request_id: allocateRequestId(),
        state_version: session.state_version,
        filters: sanitized,
        limit: 10,
      };
      void executeRecommend(payload);
    },
    [executeRecommend, session.state_version],
  );

  const executeFeedback = useCallback(
    async (payload: FeedbackRequest, itemTitle?: string) => {
      setLoading(true);
      setError(null);
      try {
        const result = await client.feedback(payload);
        setPendingRetry(null);

        if (result.staleIgnored) {
          showToast('已忽略较旧的反馈响应');
          return;
        }

        const data = result.data;
        lastFeedbackRef.current = { payload, itemTitle };
        setHasLastFeedback(true);

        applySessionState(data);
        syncMockMetadata();

        if (payload.action === 'undo') {
          if (payload.event_id === 'e2') {
            markFlowStep('e2');
          }
          setMessages((prev) => [
            ...prev,
            {
              id: `sys-undo-${payload.event_id}-${Date.now()}`,
              role: 'system',
              text: `已撤销事件 ${payload.target_event_id}（新事件 ${data.event_id}，当前 v${data.state_version}）。`,
              timestamp: formatTime(),
              domain: data.filters.domain,
              state_version: data.state_version,
            },
          ]);
          showToast(`已撤销 ${payload.target_event_id}`);
        } else {
          const actionLabels: Record<DirectFeedbackAction, string> = {
            watched: '已标记看过',
            save: '已收藏',
            like: '已喜欢',
            skip: '已跳过',
          };
          showToast(
            `${actionLabels[payload.action]}${itemTitle ? `《${itemTitle}》` : ''}`,
            data.event_id,
          );
        }
      } catch (err) {
        const apiErr =
          err instanceof PrismApiError
            ? err
            : new PrismApiError(0, 'UNKNOWN', '提交反馈失败');
        setError(apiErr);
        setPendingRetry({ kind: 'feedback', payload, itemTitle });
      } finally {
        setLoading(false);
        if (client.mode === 'mock') {
          setFaultMode(client.getMockFault());
        }
      }
    },
    [applySessionState, client, markFlowStep, showToast, syncMockMetadata],
  );

  const handleCardFeedback = useCallback(
    (action: DirectFeedbackAction, item: Item) => {
      if (!session.snapshot_id) return;
      const payload: FeedbackRequest = {
        event_id: allocateEventId(),
        state_version: session.state_version,
        action,
        item_key: item.item_key,
        snapshot_id: session.snapshot_id,
      };
      void executeFeedback(payload, item.title);
    },
    [executeFeedback, session.snapshot_id, session.state_version],
  );

  const handleUndoEvent = useCallback(
    (targetEventId: string) => {
      const eventId = targetEventId === 'e1' && !feedbackHistory.some((e) => e.event_id === 'e2')
        ? 'e2'
        : allocateEventId();
      const payload: FeedbackRequest = {
        event_id: eventId,
        state_version: session.state_version,
        action: 'undo',
        target_event_id: targetEventId,
      };
      void executeFeedback(payload);
    },
    [executeFeedback, feedbackHistory, session.state_version],
  );

  const handleRetry = useCallback(() => {
    if (!pendingRetry) return;
    if (pendingRetry.kind === 'chat') {
      void executeChat(pendingRetry.payload, { skipUserBubble: true });
    } else if (pendingRetry.kind === 'recommend') {
      void executeRecommend(pendingRetry.payload);
    } else {
      void executeFeedback(pendingRetry.payload, pendingRetry.itemTitle);
    }
  }, [executeChat, executeFeedback, executeRecommend, pendingRetry]);

  const handleRunDuplicateFeedbackTest = useCallback(() => {
    const last = lastFeedbackRef.current;
    if (!last) {
      showToast('请先执行一次卡片反馈或撤销，再测试幂等重发');
      return;
    }
    void executeFeedback(last.payload, last.itemTitle).then(() => {
      showToast(`已重发 ${last.payload.event_id}（幂等命中，未影响后续卡片）`);
    });
  }, [executeFeedback, showToast]);

  const handleSetFaultMode = useCallback(
    (nextMode: MockFaultMode) => {
      client.setMockFault(nextMode);
      setFaultMode(nextMode);
      showToast(
        nextMode === 'none'
          ? '已恢复正常模拟响应'
          : `下次请求已注入：${nextMode}`,
      );
    },
    [client, showToast],
  );

  const handleResetSession = useCallback(() => {
    const fresh = client.resetMockSession();
    scrollPositionsRef.current = { anime: 0, movie: 0 };
    reqCounterRef.current = 10;
    evtCounterRef.current = 10;
    lastFeedbackRef.current = null;
    setHasLastFeedback(false);
    setSession(fresh);
    setError(null);
    setPendingRetry(null);
    setCompletedFlowIds([]);
    setFeedbackHistory([]);
    setSavedKeys([]);
    setLikedKeys([]);
    setFaultMode('none');
    setMessages([createWelcomeMessage(client.mode)]);
    showToast('已重置至初始空会话 (v0)');
  }, [client, showToast]);

  const undoneEventIds = feedbackHistory
    .filter((ev) => ev.undone)
    .map((ev) => ev.event_id);

  const activeDomain = session.filters.domain;

  return (
    <div className="prism-shell" data-domain={activeDomain}>
      {/* Optical Refraction Background Layer */}
      <div className="prism-backdrop" aria-hidden="true">
        <div className="prism-caustic-orb prism-caustic-orb--a" />
        <div className="prism-caustic-orb prism-caustic-orb--b" />
        <div className="prism-caustic-orb prism-caustic-orb--c" />
        <div className="prism-refraction-beam" />
        <div className="prism-grain" />
      </div>

      <HeaderBar
        domain={activeDomain}
        mode={client.mode}
        busy={loading}
        faultMode={faultMode}
        assistantOpen={assistantOpen}
        canDuplicateTest={hasLastFeedback}
        onDomainSwitch={handleDomainSwitch}
        onToggleAssistant={() => setAssistantOpen((prev) => !prev)}
        onSetFaultMode={handleSetFaultMode}
        onRefreshSession={() => void refreshSession({ markFlow: true })}
        onResetSession={handleResetSession}
        onRunDuplicateFeedbackTest={handleRunDuplicateFeedbackTest}
      />

      <div className={`prism-body ${assistantOpen ? '' : 'is-assistant-collapsed'}`}>
        <main
          ref={mainScrollRef}
          className="prism-main"
          data-testid="dashboard-scroll-container"
          onScroll={handleMainScroll}
        >
          <DashboardView
            session={session}
            loading={loading}
            error={error}
            canRetry={pendingRetry !== null}
            completedFlowIds={completedFlowIds}
            savedKeys={savedKeys}
            likedKeys={likedKeys}
            feedbackHistory={feedbackHistory}
            onUpdateFilters={handleUpdateFilters}
            onFeedback={handleCardFeedback}
            onUndoEvent={handleUndoEvent}
            onRefreshSession={() => void refreshSession({ markFlow: true })}
            onRetry={handleRetry}
            onDismissError={() => setError(null)}
            onStartDemoFlow={() =>
              handleSendMessage(GUIDED_FLOW_PROMPTS[0].message, GUIDED_FLOW_PROMPTS[0].request_id)
            }
          />
        </main>

        <div
          className={`assistant-mobile-backdrop ${mobileDrawerOpen ? 'is-open' : ''}`}
          onClick={() => setMobileDrawerOpen(false)}
          aria-hidden="true"
        />

        <div className={`prism-assistant-rail ${mobileDrawerOpen ? 'is-mobile-open' : ''}`}>
          <AssistantPanel
            session={session}
            messages={messages}
            busy={loading}
            undoneEventIds={undoneEventIds}
            mode={client.mode}
            onSendMessage={handleSendMessage}
            onRetryChat={(req) => void executeChat(req, { skipUserBubble: true })}
            onUndoEvent={handleUndoEvent}
            onCloseMobile={() => {
              setMobileDrawerOpen(false);
              setAssistantOpen(false);
            }}
          />
        </div>
      </div>

      {/* Mobile Floating Assistant Trigger */}
      <button
        type="button"
        className="mobile-assistant-fab"
        onClick={() => {
          setAssistantOpen(true);
          setMobileDrawerOpen(true);
        }}
        aria-label="打开 Prism 助手"
      >
        <MessageSquareText size={16} style={{ color: 'var(--accent-primary)' }} />
        <span>Prism 助手</span>
      </button>

      {/* Floating Feedback / Undo Toast */}
      {toast && (
        <div className="prism-toast" role="status" aria-live="polite">
          <span>{toast.text}</span>
          {toast.eventId && !undoneEventIds.includes(toast.eventId) && (
            <button
              type="button"
              className="toast-undo-btn"
              onClick={() => {
                const target = toast.eventId as string;
                setToast(null);
                handleUndoEvent(target);
              }}
            >
              <Undo2 size={11} style={{ verticalAlign: '-1px', marginRight: 4 }} />
              撤销
            </button>
          )}
          <button
            type="button"
            aria-label="关闭提示"
            onClick={() => setToast(null)}
            style={{
              background: 'transparent',
              border: 0,
              color: 'var(--ink-muted)',
              display: 'grid',
              placeItems: 'center',
              padding: 2,
            }}
          >
            <X size={14} />
          </button>
        </div>
      )}
    </div>
  );
}

export default App;
