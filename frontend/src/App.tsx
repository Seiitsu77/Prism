import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { MessageSquareText, Undo2, X } from 'lucide-react';
import type {
  ActiveFeedbackEvent,
  ChatRequest,
  ChatTranscriptEntry,
  DirectFeedbackAction,
  Domain,
  ExplanationResponse,
  FeedbackRecord,
  FeedbackRequest,
  Filters,
  Item,
  MockFaultMode,
  RecommendRequest,
  SearchResultItem,
  ServerFeedbackState,
  SessionState,
} from './types/contract';
import type {
  LibraryEntryView,
  MetadataProvider,
  ObservedItemEntry,
} from './types/presentation';
import {
  SUPPORTED_DISPLAY_POLICY,
  PrismApiError,
} from './types/contract';
import { defaultPrismClient, type PrismApiClient } from './api/client';
import { lookupPresentations } from './api/presentations';
import { displayTitle, type DisplayItem } from './presentation/bilingualTitles';
import { useI18n } from './i18n/I18nContext';
import { parseDomainFromItemKey } from './presentation/domainRegistry';
import { filterThemesForDomain } from './constants/catalog';
import { syntheticMockMetadataProvider } from './presentation/mediaMetadata';
import { createId } from './utils/id';
import { HeaderBar } from './components/HeaderBar';
import {
  SearchResultsView,
  type SearchHitEntry,
  type SearchViewFilters,
} from './components/SearchResultsView';
import type { SearchLikeOutcome } from './components/CatalogSearchBar';
import { DashboardView, type RequestErrorSource } from './components/DashboardView';
import { AssistantPanel, type ContextChangeHighlight, type RestoreDraftRequest } from './components/AssistantPanel';
import { ItemDetailDrawer, type PosterOriginRect } from './components/ItemDetailDrawer';
import { useTheme } from './theme/ThemeContext';
import { LibraryDrawer, type LibraryTab } from './components/LibraryDrawer';
import { ChooseThisDialog } from './components/ChooseThisDialog';
import { AiSettingsPreviewModal } from './components/AiSettingsPreviewModal';
import type { OnboardingStep } from './components/OnboardingFlow';

const ONBOARDING_STORAGE_KEY = 'prism.onboarding.completed.v1';

function readOnboardingCompleted(): boolean {
  try {
    return window.localStorage.getItem(ONBOARDING_STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

function writeOnboardingCompleted(): void {
  try {
    window.localStorage.setItem(ONBOARDING_STORAGE_KEY, 'true');
  } catch {
    // Ignore storage quota/privacy mode failures.
  }
}

const RecommendationLab = lazy(() =>
  import('./components/lab/RecommendationLab').then((mod) => ({
    default: mod.RecommendationLab,
  })),
);

interface AppProps {
  client?: PrismApiClient;
  /** Override dev simulation popover visibility (defaults to true only in mock mode). */
  showDevTools?: boolean;
  /** Override Recommendation Lab visibility (defaults to VITE_ENABLE_RECOMMENDATION_LAB === 'true'). */
  enableRecommendationLab?: boolean;
  /** Draft opt-in local experimental flag for POST /api/v2/chat/visibility (defaults to false). */
  enableChatVisibilityCheck?: boolean;
  /** Optional frontend presentation metadata provider. Defaults to synthetic fixtures in mock mode ONLY. */
  metadataProvider?: MetadataProvider | null;
  /** Optional loading indicator for future asynchronous metadata integration. */
  metadataLoading?: boolean;
}

type NoticeText =
  | string
  | { kind: 'feedback'; action: DirectFeedbackAction; item_key: string; title: string; removed: boolean }
  | { kind: 'chosen'; item_key: string; title: string }
  | { kind: 'switched'; domain: Domain; droppedCount: number }
  | {
      kind:
        | 'undo'
        | 'duplicate'
        | 'staleFeedback'
        | 'staleChat'
        | 'staleRecommend'
        | 'missingSnapshot'
        | 'itemUnavailable'
        | 'onboardingClearedSkip'
        | 'onboardingClearedComplete'
        | 'devNeedFeedback'
        | 'devFaultCleared'
        | 'devFaultArmed'
        | 'devSessionReset';
    };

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
  return new Date().toTimeString().slice(0, 5);
}

function createWelcomeMessage(): ChatTranscriptEntry {
  return {
    id: 'welcome',
    role: 'assistant',
    text: '你好，我是 Prism 助手。告诉我你想看的主题、集数或片长偏好，也可以在动漫和电影频道间随时切换。',
    timestamp: formatTime(),
    domain: 'anime',
  };
}

function isRetryableError(err: PrismApiError): boolean {
  if (err.code === 'IDEMPOTENCY_CONFLICT' || err.code === 'STALE_STATE') {
    return false;
  }
  return (
    err.status === 503 ||
    err.status === 0 ||
    err.code === 'SERVICE_UNAVAILABLE' ||
    err.code === 'NETWORK_ERROR'
  );
}

function cloneFilters(filters: Filters): Filters {
  const copy: Filters = {
    domain: filters.domain,
    themes: [...filters.themes],
  };
  if (filters.domain === 'anime' && filters.max_episodes != null) {
    copy.max_episodes = filters.max_episodes;
  }
  if (filters.domain === 'movie' && filters.max_minutes != null) {
    copy.max_minutes = filters.max_minutes;
  }
  return copy;
}

function isUndoableAction(action: string): action is DirectFeedbackAction {
  return action === 'save' || action === 'like' || action === 'watched' || action === 'skip';
}

function sanitizeServerFeedback(raw: ServerFeedbackState): ServerFeedbackState {
  return {
    saved_item_keys: Array.from(new Set(raw.saved_item_keys ?? [])),
    liked_item_keys: Array.from(new Set(raw.liked_item_keys ?? [])),
    active_events: (raw.active_events ?? []).filter((ev) => isUndoableAction(ev.action)),
  };
}

function deriveFallbackState(history: FeedbackRecord[]): {
  savedKeys: string[];
  likedKeys: string[];
  activeEventIds: string[];
} {
  const saved = new Set<string>();
  const liked = new Set<string>();
  const activeIds: string[] = [];

  for (const record of history) {
    if (record.undone || record.action === 'undo') {
      continue;
    }
    activeIds.push(record.event_id);
    if (!record.item_key) continue;
    if (record.action === 'save') {
      saved.add(record.item_key);
    } else if (record.action === 'like') {
      liked.add(record.item_key);
    }
  }

  return {
    savedKeys: Array.from(saved),
    likedKeys: Array.from(liked),
    activeEventIds: activeIds,
  };
}

export function App({
  client = defaultPrismClient,
  showDevTools,
  enableRecommendationLab,
  enableChatVisibilityCheck,
  metadataProvider,
  metadataLoading = false,
}: AppProps) {
  const { locale, t } = useI18n();
  const { theme } = useTheme();
  const devToolsEnabled = showDevTools ?? client.mode === 'mock';
  const labEnabled =
    enableRecommendationLab ?? import.meta.env.VITE_ENABLE_RECOMMENDATION_LAB === 'true';
  const chatVisibilityEnabled =
    enableChatVisibilityCheck ??
    import.meta.env.VITE_ENABLE_CHAT_VISIBILITY_CHECK === 'true';
  // Never fabricate metadata on real HTTP mode unless caller explicitly supplies a provider.
  const effectiveMetadataProvider: MetadataProvider | null =
    metadataProvider !== undefined
      ? metadataProvider
      : client.mode === 'mock'
        ? syntheticMockMetadataProvider
        : null;

  const [session, setSession] = useState<SessionState>(INITIAL_SESSION);
  const [loading, setLoading] = useState<boolean>(true);
  const [chatPending, setChatPending] = useState<boolean>(false);
  const [contextHighlight, setContextHighlight] = useState<ContextChangeHighlight | null>(null);
  const [restoreDraft, setRestoreDraft] = useState<RestoreDraftRequest | null>(null);
  const [error, setError] = useState<PrismApiError | null>(null);
  const [errorSource, setErrorSource] = useState<RequestErrorSource | null>(null);
  const [faultMode, setFaultMode] = useState<MockFaultMode>('none');
  const [assistantOpen, setAssistantOpen] = useState<boolean>(true);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState<boolean>(false);
  const [detailItem, setDetailItem] = useState<Item | null>(null);
  const [detailOriginRect, setDetailOriginRect] = useState<PosterOriginRect | null>(null);
  const [detailFocusSection, setDetailFocusSection] = useState<'why' | null>(null);
  const [detailOpenedFromSearch, setDetailOpenedFromSearch] = useState<boolean>(false);
  const [explanationData, setExplanationData] = useState<ExplanationResponse | null>(null);
  const [explanationLoading, setExplanationLoading] = useState<boolean>(false);
  const [explanationError, setExplanationError] = useState<'stale' | 'unavailable' | null>(null);
  const [proseLoading, setProseLoading] = useState<boolean>(false);
  const [proseError, setProseError] = useState<string | null>(null);
  const [libraryOpen, setLibraryOpen] = useState<boolean>(false);
  const [libraryInitialTab, setLibraryInitialTab] = useState<LibraryTab>('saved');
  const [labOpen, setLabOpen] = useState<boolean>(false);
  const [aiPreviewOpen, setAiPreviewOpen] = useState<boolean>(false);
  // Strictly in-memory local-only final selection ("就看这个") — never persisted or sent to backend.
  const [chooseDraft, setChooseDraft] = useState<{ item: Item; domain: Domain } | null>(null);
  const [chosenSelection, setChosenSelection] = useState<{ item: Item; domain: Domain } | null>(null);
  const [onboardingCompleted, setOnboardingCompleted] = useState<boolean>(readOnboardingCompleted);
  const [onboardingStep, setOnboardingStep] = useState<OnboardingStep>('domain');
  const [onboardingInProgress, setOnboardingInProgress] = useState<boolean>(false);
  const [onboardingDomain, setOnboardingDomain] = useState<Domain>('anime');
  const [onboardingSelectedGenres, setOnboardingSelectedGenres] = useState<string[]>([]);
  const [onboardingActiveSeedGenres, setOnboardingActiveSeedGenres] = useState<string[]>([]);
  const [onboardingSubmittingKeys, setOnboardingSubmittingKeys] = useState<Set<string>>(
    () => new Set(),
  );

  const [messages, setMessages] = useState<ChatTranscriptEntry[]>(() => [
    createWelcomeMessage(),
  ]);
  const messagesRef = useRef<ChatTranscriptEntry[]>(messages);
  messagesRef.current = messages;
  const [serverFeedback, setServerFeedback] = useState<ServerFeedbackState | null>(null);
  const [feedbackHistory, setFeedbackHistory] = useState<FeedbackRecord[]>([]);
  const [toast, setToast] = useState<{ text: NoticeText; eventId?: string } | null>(null);
  const [pendingRetry, setPendingRetry] = useState<PendingRetryAction | null>(null);
  const [hasLastFeedback, setHasLastFeedback] = useState<boolean>(false);
  const [observedItemsMap, setObservedItemsMap] = useState<Record<string, ObservedItemEntry>>({});
  const [displayEntries, setDisplayEntries] = useState<Record<string, DisplayItem>>({});
  const [withdrawnKeys, setWithdrawnKeys] = useState<string[]>([]);
  const [lookupEpoch, setLookupEpoch] = useState<number>(0);
  const [displayLookupPending, setDisplayLookupPending] = useState<boolean>(false);
  const [displayLookupFailed, setDisplayLookupFailed] = useState<boolean>(false);

  // Phase 5 dedicated full-page search view state (keeps discovery filters, domain & scroll intact)
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [searchDomainOverride, setSearchDomainOverride] = useState<Domain | null>(null);
  const [searchFilters, setSearchFilters] = useState<SearchViewFilters>({
    theme: null,
    year: null,
    maxLength: null,
  });
  const [searchEntries, setSearchEntries] = useState<SearchHitEntry[]>([]);
  const [searchTotalCount, setSearchTotalCount] = useState<number | null>(null);
  const [searchFacets, setSearchFacets] = useState<{ themes: string[]; years: number[] }>({
    themes: [],
    years: [],
  });
  const [searchRefineSupported, setSearchRefineSupported] = useState<boolean>(true);
  const [searchRefineNotice, setSearchRefineNotice] = useState<string | null>(null);
  const [searchNextCursor, setSearchNextCursor] = useState<string | null>(null);
  const [searchLoading, setSearchLoading] = useState<boolean>(false);
  const [searchLoadingMore, setSearchLoadingMore] = useState<boolean>(false);
  const [searchErrorState, setSearchErrorState] = useState<'none' | 'unavailable' | 'stale' | 'error'>('none');
  const [searchErrorMessage, setSearchErrorMessage] = useState<string>('');
  const [searchLikeNotice, setSearchLikeNotice] = useState<{
    kind: 'expired' | 'unavailable' | 'stale' | 'retryable' | 'error';
    message: string;
    retryKey?: string;
  } | null>(null);
  const [searchSubmittingKey, setSearchSubmittingKey] = useState<string | null>(null);

  const lookupSeqRef = useRef<number>(0);
  const explanationSeqRef = useRef<number>(0);
  const explanationAbortRef = useRef<AbortController | null>(null);
  const proseAbortRef = useRef<AbortController | null>(null);
  const chatAbortRef = useRef<AbortController | null>(null);
  const chatSeqRef = useRef<number>(0);
  const searchAbortRef = useRef<AbortController | null>(null);
  const searchPageAbortRef = useRef<AbortController | null>(null);
  const searchSeqRef = useRef<number>(0);
  const searchRefineSupportedRef = useRef<boolean>(true);
  const searchLikeInFlightRef = useRef<boolean>(false);
  const pendingSearchLikesRef = useRef<
    Map<string, { item: SearchResultItem; searchId: string; eventId: string; stateVersion: number }>
  >(new Map());
  const preSearchScrollRef = useRef<number>(0);
  const wasSearchingRef = useRef<boolean>(false);
  const mobileSearchFocusPendingRef = useRef<boolean>(false);
  const detailItemRef = useRef<Item | null>(null);
  detailItemRef.current = detailItem;
  const detailOpenedFromSearchRef = useRef<boolean>(false);
  detailOpenedFromSearchRef.current = detailOpenedFromSearch;
  const withdrawnKeysRef = useRef<Set<string>>(new Set());
  const emptiedSnapshotsRef = useRef<Set<string>>(new Set());
  const visibilityAbortRef = useRef<AbortController | null>(null);
  const visibilitySeqRef = useRef<number>(0);
  const visibilityEpochRef = useRef<number>(0);
  const visibilityUnsupportedRef = useRef<boolean>(false);
  const lastRecommendLimitRef = useRef<number | null>(null);
  const legacyDisplayRefreshRef = useRef<string | null>(null);
  const prevLocaleRef = useRef<'zh-CN' | 'en'>(locale);
  const localeSwitchSeqRef = useRef<number>(0);
  const chatInFlightRef = useRef<boolean>(false);
  const highlightTimerRef = useRef<number | null>(null);
  const restoreSeqRef = useRef<number>(0);
  const mainScrollRef = useRef<HTMLElement>(null);
  const scrollPositionsRef = useRef<Record<Domain, number>>({ anime: 0, movie: 0 });
  const prevDomainRef = useRef<Domain>(session.filters.domain);
  const sessionRef = useRef<SessionState>(session);
  sessionRef.current = session;
  const observedItemsRef = useRef<Record<string, ObservedItemEntry>>({});
  const sequentialQueueRef = useRef<Promise<void>>(Promise.resolve());
  const onboardingQueueEpochRef = useRef<number>(0);
  const onboardingQueueAbortedEpochRef = useRef<number>(-1);
  const onboardingInFlightCountRef = useRef<number>(0);
  const onboardingSeedGenresRef = useRef<string[]>([]);
  const hasServerSeedFilterRef = useRef<boolean>(false);
  const onboardingHadFeedbackFailureRef = useRef<boolean>(false);
  const lastFeedbackRef = useRef<{ payload: FeedbackRequest; itemTitle?: string } | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const fallbackDerived = useMemo(
    () => deriveFallbackState(feedbackHistory),
    [feedbackHistory],
  );

  const savedKeys = serverFeedback ? serverFeedback.saved_item_keys : fallbackDerived.savedKeys;
  const likedKeys = serverFeedback ? serverFeedback.liked_item_keys : fallbackDerived.likedKeys;
  const activeEventIds = useMemo(
    () =>
      serverFeedback
        ? serverFeedback.active_events.map((ev) => ev.event_id)
        : fallbackDerived.activeEventIds,
    [serverFeedback, fallbackDerived.activeEventIds],
  );

  const withdrawnKeySet = useMemo(() => new Set(withdrawnKeys), [withdrawnKeys]);

  const displayedHistory: FeedbackRecord[] = useMemo(() => {
    if (!serverFeedback) {
      return feedbackHistory;
    }
    return serverFeedback.active_events.map((ev: ActiveFeedbackEvent) => ({
      event_id: ev.event_id,
      action: ev.action,
      item_key: ev.item_key,
      // Keep Activity tab strictly consistent with Saved/Liked tabs when a key is withdrawn.
      item_title: withdrawnKeySet.has(ev.item_key) ? '' : ev.title,
      state_version: ev.state_version,
      undone: false,
    }));
  }, [serverFeedback, feedbackHistory, withdrawnKeySet]);

  const resolveSnapshotForItem = useCallback(
    (itemKey: string): string | null => {
      if (session.snapshot_id && session.items.some((it) => it.item_key === itemKey)) {
        return session.snapshot_id;
      }
      return observedItemsMap[itemKey]?.snapshotId ?? null;
    },
    [observedItemsMap, session.items, session.snapshot_id],
  );

  const resolveFiltersForItem = useCallback(
    (item: Item): Filters => {
      if (session.items.some((it) => it.item_key === item.item_key)) {
        return session.filters;
      }
      const observed = observedItemsMap[item.item_key];
      if (observed) {
        return observed.filters;
      }
      const parsed = parseDomainFromItemKey(item.item_key);
      return {
        domain: parsed === 'unknown' ? session.filters.domain : parsed,
        themes: [],
      };
    },
    [observedItemsMap, session.filters, session.items],
  );

  const libraryEntries: LibraryEntryView[] = useMemo(() => {
    const keys = Array.from(new Set([...savedKeys, ...likedKeys]));
    const activeList = displayedHistory.filter(
      (ev) => !ev.undone && ev.action !== 'undo' && activeEventIds.includes(ev.event_id),
    );

    return keys.map((itemKey) => {
      const isWithdrawn = withdrawnKeySet.has(itemKey);
      const currentMatch = isWithdrawn
        ? undefined
        : session.items.find((it) => it.item_key === itemKey);
      const observed = isWithdrawn ? undefined : observedItemsMap[itemKey];
      const item = currentMatch ?? observed?.item;
      const snapshotId = currentMatch
        ? session.snapshot_id
        : (observed?.snapshotId ?? null);
      const saveEvents = activeList.filter(
        (ev) => ev.item_key === itemKey && ev.action === 'save',
      );
      const likeEvents = activeList.filter(
        (ev) => ev.item_key === itemKey && ev.action === 'like',
      );
      const fallbackTitle =
        saveEvents[saveEvents.length - 1]?.item_title ??
        likeEvents[likeEvents.length - 1]?.item_title;

      return {
        item_key: itemKey,
        domain: parseDomainFromItemKey(itemKey),
        // Never fabricate a title or leak cached metadata when the server withdrew this item.
        title: isWithdrawn ? '' : (item?.title ?? fallbackTitle),
        item,
        snapshotId,
        isSaved: savedKeys.includes(itemKey),
        isLiked: likedKeys.includes(itemKey),
        saveEventIds: saveEvents.map((ev) => ev.event_id),
        likeEventIds: likeEvents.map((ev) => ev.event_id),
      };
    });
  }, [
    activeEventIds,
    displayedHistory,
    likedKeys,
    observedItemsMap,
    savedKeys,
    session.items,
    session.snapshot_id,
    withdrawnKeySet,
  ]);

  const libraryCount = libraryEntries.length;

  const detailSaveEventId = useMemo(() => {
    if (!detailItem) return undefined;
    const matches = displayedHistory.filter(
      (ev) =>
        !ev.undone &&
        ev.action === 'save' &&
        ev.item_key === detailItem.item_key &&
        activeEventIds.includes(ev.event_id),
    );
    return matches.length > 0 ? matches[matches.length - 1].event_id : undefined;
  }, [activeEventIds, detailItem, displayedHistory]);

  const detailLikeEventId = useMemo(() => {
    if (!detailItem) return undefined;
    const matches = displayedHistory.filter(
      (ev) =>
        !ev.undone &&
        ev.action === 'like' &&
        ev.item_key === detailItem.item_key &&
        activeEventIds.includes(ev.event_id),
    );
    return matches.length > 0 ? matches[matches.length - 1].event_id : undefined;
  }, [activeEventIds, detailItem, displayedHistory]);

  const showToast = useCallback((text: NoticeText, eventId?: string) => {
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
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
      explanationAbortRef.current?.abort();
      proseAbortRef.current?.abort();
      visibilityAbortRef.current?.abort();
    };
  }, []);

  const syncDevFaultState = useCallback(() => {
    if (client.mode === 'mock') {
      setFaultMode(client.getMockFault());
    }
  }, [client]);

  const scheduleChatVisibilityCheck = useCallback(() => {
    if (!chatVisibilityEnabled || visibilityUnsupportedRef.current) return;

    const uniqueIds = Array.from(
      new Set(
        messagesRef.current
          .filter(
            (msg) =>
              msg.role === 'assistant' &&
              msg.id !== 'welcome' &&
              !msg.redacted &&
              typeof msg.request_id === 'string' &&
              msg.request_id.trim().length > 0,
          )
          .map((msg) => (msg.request_id as string).trim()),
      ),
    );
    if (uniqueIds.length === 0) return;

    // Abort any older in-flight check so out-of-order responses never override newer state.
    visibilityAbortRef.current?.abort();
    const controller = new AbortController();
    visibilityAbortRef.current = controller;
    const mySeq = (visibilitySeqRef.current += 1);
    const myEpoch = visibilityEpochRef.current;

    const chunks: string[][] = [];
    for (let i = 0; i < uniqueIds.length; i += 50) {
      chunks.push(uniqueIds.slice(i, i + 50));
    }

    const isStale = () =>
      controller.signal.aborted ||
      visibilitySeqRef.current !== mySeq ||
      visibilityEpochRef.current !== myEpoch;

    void (async () => {
      for (const batchIds of chunks) {
        if (isStale()) return;
        const batchSet = new Set(batchIds);
        try {
          const res = await client.checkChatVisibility(batchIds, {
            signal: controller.signal,
          });
          if (isStale()) return;
          const visibleSet = new Set(res.visible_request_ids);

          setMessages((prevMsgs) => {
            let changed = false;
            const nextMsgs = prevMsgs.map((msg) => {
              if (
                msg.role !== 'assistant' ||
                msg.id === 'welcome' ||
                msg.redacted ||
                !msg.request_id ||
                !batchSet.has(msg.request_id)
              ) {
                return msg;
              }
              if (!visibleSet.has(msg.request_id)) {
                changed = true;
                return {
                  ...msg,
                  text: '',
                  items: undefined,
                  referenced_item_keys: undefined,
                  catalog_search: null,
                  listChanged: false,
                  redacted: true,
                  visibilityHeld: false,
                  riskHeld: false,
                };
              }
              if (msg.visibilityHeld || msg.riskHeld) {
                changed = true;
                return { ...msg, visibilityHeld: false, riskHeld: false };
              }
              return msg;
            });
            if (changed) messagesRef.current = nextMsgs;
            return changed ? nextMsgs : prevMsgs;
          });
        } catch (err) {
          if (isStale() || (err instanceof Error && err.name === 'AbortError')) return;
          if (
            err instanceof PrismApiError &&
            (err.status === 404 || err.status === 405 || err.status === 501)
          ) {
            // Legacy backend without the draft endpoint: disable gracefully, and downgrade
            // any risk-held turns to permanent R3 redaction (never default-allow risky text).
            visibilityUnsupportedRef.current = true;
            setMessages((prevMsgs) => {
              let changed = false;
              const nextMsgs = prevMsgs.map((msg) => {
                if (msg.role === 'assistant' && !msg.redacted && msg.riskHeld) {
                  changed = true;
                  return {
                    ...msg,
                    text: '',
                    items: undefined,
                    referenced_item_keys: undefined,
                    catalog_search: null,
                    listChanged: false,
                    redacted: true,
                    visibilityHeld: false,
                    riskHeld: false,
                  };
                }
                return msg;
              });
              if (changed) messagesRef.current = nextMsgs;
              return changed ? nextMsgs : prevMsgs;
            });
            return;
          }
          // Transient 503 / network error: hold ONLY this batch hidden until a later retry succeeds.
          setMessages((prevMsgs) => {
            let changed = false;
            const nextMsgs = prevMsgs.map((msg) => {
              if (
                msg.role !== 'assistant' ||
                msg.id === 'welcome' ||
                msg.redacted ||
                !msg.request_id ||
                !batchSet.has(msg.request_id) ||
                msg.visibilityHeld
              ) {
                return msg;
              }
              changed = true;
              return { ...msg, visibilityHeld: true };
            });
            if (changed) messagesRef.current = nextMsgs;
            return changed ? nextMsgs : prevMsgs;
          });
        }
      }
    })();
  }, [chatVisibilityEnabled, client]);

  const applySessionState = useCallback((next: SessionState) => {
    const prev = sessionRef.current;
    const snapshotChanged = next.snapshot_id !== prev.snapshot_id;
    const sameSnapshotEmptied =
      next.snapshot_id === prev.snapshot_id &&
      prev.items.length > 0 &&
      next.items.length === 0;

    // Separate list/snapshot visibility from per-item display permission:
    // - `emptiedSnapshotKeys` always lose stale cached item/runtime/detail/display data.
    // - `eventEmptyKeys` (`title === ''`) ALWAYS win over `eventNonEmptyKeys` for the same key (order-independent).
    // - On same-snapshot empty, an item with an explicit non-empty active event title (and no empty conflict)
    //   remains displayable by title ONLY (no stale runtime/detail/explanation from the emptied snapshot).
    // - An item from the emptied snapshot with NO active non-empty event stays withdrawn until explicitly restored.
    const nextWithdrawn = new Set(withdrawnKeysRef.current);
    let withdrawnChanged = false;
    const prevObserved = observedItemsRef.current;

    const nextItemKeys = new Set(next.items.map((item) => item.item_key));
    const eventEmptyKeys = new Set<string>();
    const eventNonEmptyKeys = new Set<string>();
    if (next.feedback) {
      for (const ev of next.feedback.active_events ?? []) {
        if (!ev.item_key) continue;
        if (ev.title === '') {
          eventEmptyKeys.add(ev.item_key);
        } else if (ev.title.trim() !== '') {
          eventNonEmptyKeys.add(ev.item_key);
        }
      }
    }

    const emptiedSnapshotKeys = new Set<string>();
    if (sameSnapshotEmptied) {
      for (const item of prev.items) {
        emptiedSnapshotKeys.add(item.item_key);
      }
      for (const [key, entry] of Object.entries(prevObserved)) {
        if (entry.snapshotId === next.snapshot_id) {
          emptiedSnapshotKeys.add(key);
        }
      }
    }

    // Restore explicitly re-allowed keys (present in next.items or non-empty event without empty conflict).
    for (const key of nextItemKeys) {
      if (!eventEmptyKeys.has(key) && nextWithdrawn.delete(key)) {
        withdrawnChanged = true;
      }
    }
    for (const key of eventNonEmptyKeys) {
      if (!eventEmptyKeys.has(key) && nextWithdrawn.delete(key)) {
        withdrawnChanged = true;
      }
    }

    // Explicit empty titles always win regardless of array order.
    for (const key of eventEmptyKeys) {
      if (!nextWithdrawn.has(key)) {
        nextWithdrawn.add(key);
        withdrawnChanged = true;
      }
    }

    // Items from an emptied snapshot with no explicit non-empty event cannot reuse old data.
    for (const key of emptiedSnapshotKeys) {
      if (!eventNonEmptyKeys.has(key) && !nextItemKeys.has(key) && !nextWithdrawn.has(key)) {
        nextWithdrawn.add(key);
        withdrawnChanged = true;
      }
    }

    if (withdrawnChanged) {
      withdrawnKeysRef.current = nextWithdrawn;
      setWithdrawnKeys(Array.from(nextWithdrawn).sort());
    }

    sessionRef.current = next;
    setSession((prevState) => {
      if (next.filters.domain !== prevState.filters.domain && mainScrollRef.current) {
        scrollPositionsRef.current[prevState.filters.domain] = mainScrollRef.current.scrollTop;
      }
      return next;
    });

    // Evict BOTH withdrawn keys AND all emptied-snapshot keys from observedItemsRef so no
    // item (not even a title-allowed sibling) retains stale runtime/tags/snapshotId/details.
    const cacheEvictKeys = new Set<string>([...nextWithdrawn, ...emptiedSnapshotKeys]);
    let observedChanged = false;
    const updatedObserved: Record<string, ObservedItemEntry> = {};
    for (const [key, entry] of Object.entries(prevObserved)) {
      if (cacheEvictKeys.has(key)) {
        observedChanged = true;
        continue;
      }
      updatedObserved[key] = entry;
    }
    if (next.items.length > 0) {
      const snapshotCopy = cloneFilters(next.filters);
      for (const item of next.items) {
        if (eventEmptyKeys.has(item.item_key)) continue;
        updatedObserved[item.item_key] = {
          item,
          snapshotId: next.snapshot_id,
          filters: snapshotCopy,
        };
        observedChanged = true;
      }
    }
    if (observedChanged) {
      observedItemsRef.current = updatedObserved;
      setObservedItemsMap(updatedObserved);
    }

    // Immediately scrub withdrawn and emptied-snapshot entries from presentation lookup cache,
    // and bump lookupEpoch on sameSnapshotEmptied so pre-refresh in-flight lookups are cancelled.
    if (cacheEvictKeys.size > 0) {
      setDisplayEntries((prevEntries) => {
        let pruned = false;
        const cleaned: Record<string, DisplayItem> = {};
        for (const [k, v] of Object.entries(prevEntries)) {
          if (cacheEvictKeys.has(k)) {
            pruned = true;
            continue;
          }
          cleaned[k] = v;
        }
        return pruned ? cleaned : prevEntries;
      });
    }
    if (sameSnapshotEmptied) {
      setLookupEpoch((prevEpoch) => prevEpoch + 1);
    }

    if (next.feedback) {
      // Server feedback is authoritative: replace wholesale instead of merging.
      setServerFeedback(sanitizeServerFeedback(next.feedback));
    }

    const activeDetail = detailItemRef.current;
    const activeDetailWithdrawn =
      activeDetail !== null && nextWithdrawn.has(activeDetail.item_key);
    const activeDetailFromPrevSnap =
      activeDetail !== null &&
      !detailOpenedFromSearchRef.current &&
      ((sameSnapshotEmptied &&
        prev.items.some((it) => it.item_key === activeDetail.item_key)) ||
        (snapshotChanged &&
          !next.items.some((it) => it.item_key === activeDetail.item_key) &&
          (prev.items.some((it) => it.item_key === activeDetail.item_key) ||
            prevObserved[activeDetail.item_key]?.snapshotId === prev.snapshot_id)));

    // Track emptied snapshots so delayed pre-revocation responses cannot resurrect items.
    if (sameSnapshotEmptied && next.snapshot_id) {
      emptiedSnapshotsRef.current.add(next.snapshot_id);
    } else if (next.items.length > 0 && next.snapshot_id) {
      emptiedSnapshotsRef.current.delete(next.snapshot_id);
    }

    // Redact affected assistant messages strictly via structured snapshot_id or item_key
    // attribution — NEVER by parsing natural language or matching title strings.
    // Normal snapshot switches, empty searches, domain switches, user messages, and
    // unrelated assistant replies are never redacted.
    if (sameSnapshotEmptied || eventEmptyKeys.size > 0) {
      const emptiedSnap = sameSnapshotEmptied ? next.snapshot_id : null;
      const redactKeys = new Set<string>(eventEmptyKeys);
      if (sameSnapshotEmptied) {
        for (const key of emptiedSnapshotKeys) {
          if (!eventNonEmptyKeys.has(key) && !nextItemKeys.has(key)) {
            redactKeys.add(key);
          }
        }
      }
      const canDeferToVisibility =
        chatVisibilityEnabled && !visibilityUnsupportedRef.current;
      setMessages((prevMsgs) => {
        let changed = false;
        const updated = prevMsgs.map((msg) => {
          if (msg.role !== 'assistant' || msg.id === 'welcome' || msg.redacted) {
            return msg;
          }
          const matchesEmptiedSnap =
            emptiedSnap !== null && msg.snapshot_id === emptiedSnap;
          const matchesWithdrawnItem =
            (msg.items?.some((it) => redactKeys.has(it.item_key)) ?? false) ||
            (msg.referenced_item_keys?.some((k) => redactKeys.has(k)) ?? false);
          if (!matchesEmptiedSnap && !matchesWithdrawnItem) {
            return msg;
          }
          changed = true;
          const hasVerifiableId =
            typeof msg.request_id === 'string' && msg.request_id.trim().length > 0;
          // Stage 1: ALWAYS clear old cards, referenced keys, search directives, and sync cues.
          // Stage 2: If opt-in visibility check is active and message has a request_id, hold text
          //          temporarily (hidden while waiting) instead of permanently erasing it.
          if (canDeferToVisibility && hasVerifiableId) {
            return {
              ...msg,
              items: undefined,
              referenced_item_keys: undefined,
              catalog_search: null,
              listChanged: false,
              visibilityHeld: true,
              riskHeld: true,
            };
          }
          return {
            ...msg,
            text: '',
            items: undefined,
            referenced_item_keys: undefined,
            catalog_search: null,
            listChanged: false,
            redacted: true,
            visibilityHeld: false,
            riskHeld: false,
          };
        });
        if (changed) messagesRef.current = updated;
        return changed ? updated : prevMsgs;
      });
    }

    // Whenever the snapshot changes, the same snapshot empties, or the active item is withdrawn,
    // immediately abort in-flight requests and clear cached explanations.
    if (snapshotChanged || sameSnapshotEmptied || activeDetailWithdrawn) {
      explanationAbortRef.current?.abort();
      proseAbortRef.current?.abort();
      explanationSeqRef.current += 1;
      setExplanationData(null);
      setExplanationLoading(false);
      setExplanationError(null);
      setProseLoading(false);
      setProseError(null);
    }

    // Close stale recommendation detail (never close a healthy search-opened detail).
    if (activeDetailWithdrawn || activeDetailFromPrevSnap) {
      setDetailItem(null);
      setDetailFocusSection(null);
      setDetailOpenedFromSearch(false);
    }

    // Opt-in draft read-only batch check for visible historical assistant replies.
    // Runs non-blocking after every new session state (same snapshot, same version, no feedback).
    scheduleChatVisibilityCheck();
  }, [chatVisibilityEnabled, scheduleChatVisibilityCheck]);

  const recordFeedbackEvent = useCallback((record: FeedbackRecord) => {
    setFeedbackHistory((prev) => {
      // Idempotent replay: never duplicate an already-recorded event.
      if (prev.some((entry) => entry.event_id === record.event_id)) {
        return prev;
      }
      const updated =
        record.action === 'undo' && record.target_event_id
          ? prev.map((entry) =>
              entry.event_id === record.target_event_id
                ? { ...entry, undone: true }
                : entry,
            )
          : prev;
      return [...updated, record];
    });
  }, []);

  const invalidateSnapshot = useCallback((expiredSnapshotId: string) => {
    // Drop expired snapshot associations without corrupting session items, saved/liked state, or active events.
    let changed = false;
    const next: Record<string, ObservedItemEntry> = {};
    for (const [key, entry] of Object.entries(observedItemsRef.current)) {
      if (entry.snapshotId === expiredSnapshotId) {
        next[key] = { ...entry, snapshotId: null };
        changed = true;
      } else {
        next[key] = entry;
      }
    }
    if (changed) {
      observedItemsRef.current = next;
      setObservedItemsMap(next);
    }
  }, []);

  const markEventUnavailable = useCallback((eventId: string) => {
    setServerFeedback((prev) =>
      prev
        ? {
            ...prev,
            active_events: prev.active_events.filter((ev) => ev.event_id !== eventId),
          }
        : prev,
    );
    setFeedbackHistory((prev) =>
      prev.map((entry) =>
        entry.event_id === eventId ? { ...entry, undone: true } : entry,
      ),
    );
  }, []);

  // Restore independent scroll position when switching domains
  useLayoutEffect(() => {
    const activeDomain = session.filters.domain;
    if (prevDomainRef.current !== activeDomain) {
      prevDomainRef.current = activeDomain;
      const targetTop = scrollPositionsRef.current[activeDomain] ?? 0;
      if (mainScrollRef.current) {
        mainScrollRef.current.scrollTop = targetTop;
      }
    }
  }, [session.filters.domain]);

  const handleMainScroll = useCallback(() => {
    if (mainScrollRef.current) {
      scrollPositionsRef.current[session.filters.domain] = mainScrollRef.current.scrollTop;
    }
  }, [session.filters.domain]);

  const refreshSession = useCallback(async () => {
    setLoading(true);
    setError(null);
    setErrorSource(null);
    try {
      const res = await client.getSession();
      applySessionState(res.data);
      setPendingRetry(null);
      syncDevFaultState();

      // Upgrade path: if an existing non-empty movie session lacks server display policy,
      // refresh explicitly ONCE (never loop if backend does not support display).
      // Only adopt the refreshed response if it actually carries `display`, avoiding
      // unwanted churn against pre-Phase-4 servers that omit `display`.
      const data = res.data;
      if (data.items.length > 0 && lastRecommendLimitRef.current === null) {
        lastRecommendLimitRef.current = Math.min(Math.max(data.items.length, 1), 50);
      }
      const refreshKey = data.snapshot_id ?? `v${data.state_version}`;
      if (
        data.filters.domain === 'movie' &&
        data.items.length > 0 &&
        !data.display &&
        legacyDisplayRefreshRef.current !== refreshKey
      ) {
        legacyDisplayRefreshRef.current = refreshKey;
        const limit = Math.min(Math.max(data.items.length, 1), 50);
        try {
          const refreshed = await client.recommend({
            request_id: createId(),
            state_version: data.state_version,
            filters: cloneFilters(data.filters),
            limit,
            locale,
          });
          if (!refreshed.staleIgnored && refreshed.data.display) {
            applySessionState(refreshed.data);
          }
        } catch {
          // Non-fatal: keep already-loaded session without looping.
        }
      }
    } catch (err) {
      const apiErr =
        err instanceof PrismApiError
          ? err
          : new PrismApiError(0, 'UNKNOWN', t.errors.failedGeneric);
      setError(apiErr);
      setErrorSource('session');
      setPendingRetry(null);
    } finally {
      setLoading(false);
      syncDevFaultState();
    }
  }, [applySessionState, client, locale, syncDevFaultState, t.errors.failedGeneric]);

  // Independent, non-blocking bilingual movie presentation lookup for legacy sessions
  // or off-page library items. When server provides supported `display.policy`, current
  // `session.items` already carry authoritative localized titles and must NOT be overwritten.
  const hasSupportedServerDisplay = session.display?.policy === SUPPORTED_DISPLAY_POLICY;
  const unsupportedDisplayPolicy =
    session.display && session.display.policy !== SUPPORTED_DISPLAY_POLICY
      ? session.display.policy
      : null;

  const movieLookupKeySignature = useMemo(() => {
    const keys = new Set<string>();
    const currentItemKeys = new Set(session.items.map((it) => it.item_key));
    if (!hasSupportedServerDisplay) {
      for (const it of session.items) {
        if (it.item_key.startsWith('movie:wikidata:Q')) keys.add(it.item_key);
      }
    }
    for (const k of Object.keys(observedItemsMap)) {
      if (k.startsWith('movie:wikidata:Q') && !(hasSupportedServerDisplay && currentItemKeys.has(k))) {
        keys.add(k);
      }
    }
    for (const k of savedKeys) {
      if (k.startsWith('movie:wikidata:Q') && !(hasSupportedServerDisplay && currentItemKeys.has(k))) {
        keys.add(k);
      }
    }
    for (const k of likedKeys) {
      if (k.startsWith('movie:wikidata:Q') && !(hasSupportedServerDisplay && currentItemKeys.has(k))) {
        keys.add(k);
      }
    }
    for (const wk of withdrawnKeySet) {
      keys.delete(wk);
    }
    return Array.from(keys).sort().join('|');
  }, [hasSupportedServerDisplay, likedKeys, observedItemsMap, savedKeys, session.items, withdrawnKeySet]);

  useEffect(() => {
    if (!movieLookupKeySignature) {
      setDisplayEntries({});
      setDisplayLookupPending(false);
      setDisplayLookupFailed(false);
      return;
    }
    const keys = movieLookupKeySignature.split('|').filter(Boolean);
    const seq = (lookupSeqRef.current += 1);
    const controller = new AbortController();
    setDisplayLookupPending(true);

    void lookupPresentations(keys, {
      mode: client.mode,
      signal: controller.signal,
    }).then((result) => {
      // Ignore aborted or stale responses so older batches never overwrite newer lists.
      if (controller.signal.aborted || lookupSeqRef.current !== seq) {
        return;
      }
      // Lookup covers the full requested set. Omitted entries may have been withdrawn.
      // Never let a late lookup resurrect keys explicitly marked withdrawn in the meantime.
      const filteredEntries: Record<string, DisplayItem> = {};
      for (const [k, v] of Object.entries(result.entries)) {
        if (!withdrawnKeysRef.current.has(k)) {
          filteredEntries[k] = v;
        }
      }
      setDisplayEntries(filteredEntries);
      setDisplayLookupPending(false);
      setDisplayLookupFailed(result.failed);
    });

    return () => {
      controller.abort();
    };
  }, [client.mode, lookupEpoch, movieLookupKeySignature]);

  // Hydrate authoritative session on initial mount / page reload
  useEffect(() => {
    void refreshSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Phase 4: when user switches display language on a movie session (or a session using
  // server display policy), re-request POST /recommend with current filters, limit, version,
  // and new locale. Slow older-language responses must never overwrite the newer language.
  useEffect(() => {
    if (prevLocaleRef.current === locale) return;
    prevLocaleRef.current = locale;

    // Immediately drop any cached or in-flight explanation tied to the previous language.
    explanationAbortRef.current?.abort();
    proseAbortRef.current?.abort();
    explanationSeqRef.current += 1;
    setExplanationData(null);
    setExplanationLoading(false);
    setExplanationError(null);
    setProseLoading(false);
    setProseError(null);

    const latest = sessionRef.current;
    const shouldRefreshForLocale =
      latest.filters.domain === 'movie' &&
      (latest.items.length > 0 || latest.display != null);
    if (!shouldRefreshForLocale) return;

    const myLocaleSeq = (localeSwitchSeqRef.current += 1);
    const limit = Math.min(
      Math.max(lastRecommendLimitRef.current ?? (latest.items.length > 0 ? latest.items.length : 10), 1),
      50,
    );
    const payload: RecommendRequest = {
      request_id: createId(),
      state_version: latest.state_version,
      filters: cloneFilters(latest.filters),
      limit,
      locale,
    };

    void client
      .recommend(payload)
      .then((result) => {
        if (localeSwitchSeqRef.current !== myLocaleSeq) return;
        if (result.staleIgnored) return;
        applySessionState(result.data);
      })
      .catch((err) => {
        if (localeSwitchSeqRef.current !== myLocaleSeq) return;
        if (err instanceof PrismApiError && (err.code === 'STALE_STATE' || err.status === 409)) {
          setError(err);
          setErrorSource('recommend');
          setPendingRetry(null);
        }
      });
  }, [applySessionState, client, locale]);

  const executeChat = useCallback(
    async (payload: ChatRequest, options?: { skipUserBubble?: boolean }) => {
      // Synchronous guard prevents duplicate submits from rapid double-clicks.
      if (chatInFlightRef.current) return;
      chatInFlightRef.current = true;
      setChatPending(true);
      setError(null);
      setErrorSource(null);

      const prevSession = sessionRef.current;
      const myChatSeq = (chatSeqRef.current += 1);
      chatAbortRef.current?.abort();
      const chatController = new AbortController();
      chatAbortRef.current = chatController;

      if (!options?.skipUserBubble) {
        setMessages((prev) => [
          ...prev,
          {
            id: createId(),
            role: 'user',
            text: payload.message,
            timestamp: formatTime(),
            domain: payload.domain,
            status: 'sent',
          },
        ]);
      }

      try {
        const result = await client.chat(payload, { signal: chatController.signal });
        if (chatController.signal.aborted || chatSeqRef.current !== myChatSeq) return;
        setPendingRetry(null);

        if (result.staleIgnored) {
          showToast({ kind: 'staleChat' });
          return;
        }

        const data = result.data;
        if (data.state_version < sessionRef.current.state_version) {
          showToast({ kind: 'staleChat' });
          return;
        }
        // Reject delayed pre-revocation responses targeting an emptied snapshot or withdrawn item
        // at or below the current authoritative state_version.
        if (
          data.state_version <= sessionRef.current.state_version &&
          ((data.snapshot_id !== null &&
            emptiedSnapshotsRef.current.has(data.snapshot_id) &&
            data.items.length > 0) ||
            data.items.some((it) => withdrawnKeysRef.current.has(it.item_key)))
        ) {
          showToast({ kind: 'staleChat' });
          return;
        }
        const prevFilters = prevSession.filters;
        const nextFilters = data.filters;

        // Compute ONLY server-confirmed condition diffs (never guess from user prompt text).
        const domainChanged = nextFilters.domain !== prevFilters.domain;
        const prevThemeSet = new Set(prevFilters.themes);
        const addedThemes = nextFilters.themes.filter((th) => !prevThemeSet.has(th));
        const themeListChanged =
          addedThemes.length > 0 || prevFilters.themes.length !== nextFilters.themes.length;
        const episodesChanged =
          nextFilters.domain === 'anime' &&
          nextFilters.max_episodes !== prevFilters.max_episodes;
        const minutesChanged =
          nextFilters.domain === 'movie' &&
          nextFilters.max_minutes !== prevFilters.max_minutes;
        const resultCountChanged = data.items.length !== prevSession.items.length;
        const snapshotChanged = data.snapshot_id !== prevSession.snapshot_id;
        const listChanged = Boolean(
          data.event_id ||
            domainChanged ||
            themeListChanged ||
            episodesChanged ||
            minutesChanged ||
            snapshotChanged,
        );

        applySessionState(data);
        syncDevFaultState();

        // Briefly highlight only the confirmed changed condition pills.
        if (
          domainChanged ||
          addedThemes.length > 0 ||
          (episodesChanged && nextFilters.max_episodes != null) ||
          (minutesChanged && nextFilters.max_minutes != null) ||
          resultCountChanged
        ) {
          if (highlightTimerRef.current !== null) {
            window.clearTimeout(highlightTimerRef.current);
          }
          setContextHighlight({
            domain: domainChanged,
            resultCount: resultCountChanged,
            maxEpisodes: episodesChanged && nextFilters.max_episodes != null,
            maxMinutes: minutesChanged && nextFilters.max_minutes != null,
            themes: addedThemes,
          });
          highlightTimerRef.current = window.setTimeout(() => {
            setContextHighlight(null);
            highlightTimerRef.current = null;
          }, 2200);
        }

        // Only maintain local fallback history when server did not provide authoritative feedback.
        if (!data.feedback && data.event_id) {
          recordFeedbackEvent({
            event_id: data.event_id,
            action: 'chat_event',
            state_version: data.state_version,
            undone: false,
          });
        }

        const isUndoableChatEvent =
          Boolean(data.event_id) &&
          (data.feedback
            ? data.feedback.active_events.some(
                (ev) => ev.event_id === data.event_id && isUndoableAction(ev.action),
              )
            : true);

        setMessages((prev) => {
          const nextMsgs: ChatTranscriptEntry[] = [
            ...prev.map((m) => (m.retryRequest ? { ...m, retryRequest: undefined } : m)),
            {
              id: createId(),
              role: 'assistant',
              text: data.reply,
              timestamp: formatTime(),
              domain: data.filters.domain,
              request_id: payload.request_id,
              snapshot_id: data.snapshot_id,
              state_version: data.state_version,
              event_id: data.event_id,
              wasUndoable: isUndoableChatEvent,
              listChanged,
              items: listChanged && data.items.length > 0 ? data.items : undefined,
              referenced_item_keys:
                data.items.length > 0 ? data.items.map((it) => it.item_key) : undefined,
              catalog_search: data.catalog_search ?? null,
            },
          ];
          messagesRef.current = nextMsgs;
          return nextMsgs;
        });

        // Only toast on actual server-confirmed feedback events (never on clarifications/no-ops).
        if (data.event_id) {
          showToast(data.reply, isUndoableChatEvent ? data.event_id : undefined);
        }

        // Phase 5: backend-directed catalog search opens the full-page search view
        // while leaving the session's domain, list, snapshot, likes, and state_version intact.
        const catalogSearch = data.catalog_search;
        if (
          catalogSearch &&
          typeof catalogSearch.query === 'string' &&
          catalogSearch.query.trim().length > 0 &&
          (catalogSearch.domain === 'movie' || catalogSearch.domain === 'anime')
        ) {
          setSearchDomainOverride(catalogSearch.domain);
          setSearchFilters({ theme: null, year: null, maxLength: null });
          searchRefineSupportedRef.current = true;
          setSearchRefineSupported(true);
          setSearchRefineNotice(null);
          setSearchQuery(catalogSearch.query.trim());
          // On narrow/mobile viewports, close the assistant drawer so results are immediately visible.
          if (
            typeof window !== 'undefined' &&
            typeof window.matchMedia === 'function' &&
            window.matchMedia('(max-width: 860px)').matches
          ) {
            mobileSearchFocusPendingRef.current = true;
            setMobileDrawerOpen(false);
          }
        }
      } catch (err) {
        if (
          chatController.signal.aborted ||
          (err instanceof Error && err.name === 'AbortError')
        ) {
          setMessages((prev) => [
            ...prev,
            {
              id: createId(),
              role: 'system',
              text: locale === 'en' ? 'Generation stopped.' : '已停止本次生成。',
              timestamp: formatTime(),
              domain: payload.domain,
              status: 'stopped',
            },
          ]);
          return;
        }
        const apiErr =
          err instanceof PrismApiError
            ? err
            : new PrismApiError(0, 'UNKNOWN', t.errors.failedGeneric);
        const retryable = isRetryableError(apiErr);
        setError(apiErr);
        setErrorSource('chat');
        setPendingRetry(retryable ? { kind: 'chat', payload } : null);

        // Preserve failed message text in empty composer draft only for retryable transient errors
        // (409 STALE_STATE / IDEMPOTENCY_CONFLICT require refresh before re-submitting).
        if (retryable) {
          restoreSeqRef.current += 1;
          setRestoreDraft({ seq: restoreSeqRef.current, text: payload.message });
        }

        setMessages((prev) => [
          ...prev,
          {
            id: createId(),
            role: 'system',
            text:
              apiErr.code === 'IDEMPOTENCY_CONFLICT'
                ? t.toasts.conflictChatMsg
                : apiErr.code === 'STALE_STATE'
                  ? t.toasts.staleChatMsg
                  : apiErr.message,
            timestamp: formatTime(),
            domain: payload.domain,
            status: 'error',
            retryRequest: retryable ? payload : undefined,
            errorCode: apiErr.code,
          },
        ]);
      } finally {
        if (chatAbortRef.current === chatController) {
          chatAbortRef.current = null;
        }
        chatInFlightRef.current = false;
        setChatPending(false);
        syncDevFaultState();
      }
    },
    [applySessionState, client, locale, recordFeedbackEvent, showToast, syncDevFaultState, t.errors.failedGeneric, t.toasts.conflictChatMsg, t.toasts.staleChatMsg],
  );

  const handleStopChat = useCallback(() => {
    chatSeqRef.current += 1;
    chatAbortRef.current?.abort();
    chatAbortRef.current = null;
    chatInFlightRef.current = false;
    setChatPending(false);
  }, []);

  const handleSendMessage = useCallback(
    (message: string) => {
      const trimmed = message.trim();
      if (!trimmed) return;
      const payload: ChatRequest = {
        request_id: createId(),
        state_version: session.state_version,
        domain: session.filters.domain,
        message: trimmed,
        snapshot_id: session.snapshot_id,
        locale,
      };
      void executeChat(payload);
    },
    [executeChat, locale, session.filters.domain, session.snapshot_id, session.state_version],
  );

  const executeRecommend = useCallback(
    async (payload: RecommendRequest, notice?: NoticeText) => {
      const requestWithLocale: RecommendRequest = {
        ...payload,
        locale: payload.locale ?? locale,
      };
      lastRecommendLimitRef.current = requestWithLocale.limit;
      setLoading(true);
      setError(null);
      setErrorSource(null);
      try {
        const result = await client.recommend(requestWithLocale);
        setPendingRetry(null);

        if (result.staleIgnored) {
          showToast({ kind: 'staleRecommend' });
          return;
        }

        applySessionState(result.data);
        syncDevFaultState();

        if (notice) {
          showToast(notice);
        }
      } catch (err) {
        const apiErr =
          err instanceof PrismApiError
            ? err
            : new PrismApiError(0, 'UNKNOWN', t.errors.failedRecommend);
        const retryable = isRetryableError(apiErr);
        setError(apiErr);
        setErrorSource('recommend');
        setPendingRetry(retryable ? { kind: 'recommend', payload: requestWithLocale } : null);
      } finally {
        setLoading(false);
        syncDevFaultState();
      }
    },
    [applySessionState, client, locale, showToast, syncDevFaultState, t.errors.failedRecommend],
  );

  const handleDomainSwitch = useCallback(
    (nextDomain: Domain) => {
      if (labOpen) {
        setLabOpen(false);
        if (nextDomain === session.filters.domain) {
          return;
        }
      }
      if (mainScrollRef.current) {
        scrollPositionsRef.current[session.filters.domain] = mainScrollRef.current.scrollTop;
      }

      // Preserve only shared themes supported by the target domain;
      // drop unsupported themes and domain-specific duration/episode limits cleanly.
      const nextThemes = filterThemesForDomain(nextDomain, session.filters.themes);
      const droppedCount = session.filters.themes.length - nextThemes.length;
      const nextFilters: Filters = {
        domain: nextDomain,
        themes: nextThemes,
      };

      const payload: RecommendRequest = {
        request_id: createId(),
        state_version: session.state_version,
        filters: nextFilters,
        limit: 10,
      };

      // Manual domain switch calls POST /recommend only (never /chat).
      void executeRecommend(payload, { kind: 'switched', domain: nextDomain, droppedCount });
    },
    [executeRecommend, labOpen, session.filters.domain, session.filters.themes, session.state_version],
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
        request_id: createId(),
        state_version: session.state_version,
        filters: sanitized,
        limit: 10,
      };
      void executeRecommend(payload);
    },
    [executeRecommend, session.state_version],
  );

  const executeFeedback = useCallback(
    async (
      payload: FeedbackRequest,
      itemTitle?: string,
      options?: { isDuplicateProbe?: boolean; manageLoading?: boolean },
    ): Promise<boolean> => {
      const manageLoading = options?.manageLoading !== false;
      if (manageLoading) {
        setLoading(true);
      }
      setError(null);
      setErrorSource(null);
      try {
        const result = await client.feedback(payload);
        setPendingRetry(null);

        if (result.staleIgnored) {
          showToast({ kind: 'staleFeedback' });
          return true;
        }

        const data = result.data;
        lastFeedbackRef.current = { payload, itemTitle };
        setHasLastFeedback(true);

        applySessionState(data);
        syncDevFaultState();

        if (payload.action === 'undo') {
          if (!data.feedback) {
            recordFeedbackEvent({
              event_id: data.event_id,
              action: 'undo',
              target_event_id: payload.target_event_id,
              state_version: data.state_version,
              undone: false,
            });
          }
          setMessages((prev) => [
            ...prev,
            {
              id: createId(),
              role: 'system',
              text: t.toasts.undoMessage,
              timestamp: formatTime(),
              domain: data.filters.domain,
              state_version: data.state_version,
            },
          ]);
          showToast({ kind: options?.isDuplicateProbe ? 'duplicate' : 'undo' });
        } else {
          if (!data.feedback) {
            recordFeedbackEvent({
              event_id: data.event_id,
              action: payload.action,
              item_key: payload.item_key,
              item_title: itemTitle,
              state_version: data.state_version,
              undone: false,
            });
          }
          const isUndoable = data.feedback
            ? data.feedback.active_events.some(
                (ev) => ev.event_id === data.event_id && isUndoableAction(ev.action),
              )
            : true;
          const removedFromCurrentList =
            payload.action !== 'save' &&
            !data.items.some((it) => it.item_key === payload.item_key);
          const toastText: NoticeText = options?.isDuplicateProbe
            ? { kind: 'duplicate' }
            : {
                kind: 'feedback',
                action: payload.action,
                item_key: payload.item_key,
                title: itemTitle ?? '',
                removed: removedFromCurrentList,
              };
          showToast(
            toastText,
            options?.isDuplicateProbe || !isUndoable ? undefined : data.event_id,
          );
        }
        return true;
      } catch (err) {
        const apiErr =
          err instanceof PrismApiError
            ? err
            : new PrismApiError(0, 'UNKNOWN', t.errors.failedFeedback);
        const retryable = isRetryableError(apiErr);
        setError(apiErr);
        setErrorSource('feedback');
        setPendingRetry(retryable ? { kind: 'feedback', payload, itemTitle } : null);

        if (payload.action === 'undo' && apiErr.code === 'EVENT_NOT_FOUND') {
          markEventUnavailable(payload.target_event_id);
        }
        if (
          payload.action !== 'undo' &&
          'snapshot_id' in payload &&
          (apiErr.code === 'SNAPSHOT_NOT_FOUND' || apiErr.status === 404)
        ) {
          invalidateSnapshot(payload.snapshot_id);
        }
        return false;
      } finally {
        if (manageLoading) {
          setLoading(false);
        }
        syncDevFaultState();
      }
    },
    [
      applySessionState,
      client,
      invalidateSnapshot,
      markEventUnavailable,
      recordFeedbackEvent,
      showToast,
      t.toasts.undoMessage,
      syncDevFaultState,
    ],
  );

  const openItemDetail = useCallback(
    (item: Item, options?: { focusWhy?: boolean; fromSearch?: boolean }) => {
      // Defend against any stale buffered click callback for an explicitly withdrawn item.
      if (withdrawnKeysRef.current.has(item.item_key)) {
        showToast({ kind: 'itemUnavailable' });
        return;
      }
      // Capture poster rect for smooth FLIP shared-element theatre transition.
      let originRect: PosterOriginRect | null = null;
      if (typeof document !== 'undefined') {
        const safeKey = item.item_key.replace(/"/g, '\\"');
        const artworkEl =
          document.querySelector(`[data-testid="search-card-${safeKey}"] .rec-artwork`) ??
          document.querySelector(`[data-testid="rec-card-${safeKey}"] .rec-artwork`) ??
          document.querySelector(`[data-testid="assistant-card-${safeKey}"]`);
        if (artworkEl && typeof artworkEl.getBoundingClientRect === 'function') {
          const r = artworkEl.getBoundingClientRect();
          if (r.width > 0 && r.height > 0) {
            originRect = { left: r.left, top: r.top, width: r.width, height: r.height };
          }
        }
      }
      setLibraryOpen(false);
      setDetailOriginRect(originRect);
      setDetailItem(item);
      setDetailFocusSection(options?.focusWhy ? 'why' : null);
      setDetailOpenedFromSearch(Boolean(options?.fromSearch));
      setExplanationData(null);
      setExplanationError(null);
      setProseLoading(false);
      setProseError(null);

      explanationAbortRef.current?.abort();
      proseAbortRef.current?.abort();
      explanationSeqRef.current += 1;

      if (options?.fromSearch) {
        setExplanationLoading(false);
        return;
      }

      const snapId = resolveSnapshotForItem(item.item_key);
      if (!snapId) {
        setExplanationLoading(false);
        return;
      }

      // Only call /api/v2/explanations when requested ("为什么推荐").
      if (!options?.focusWhy) {
        setExplanationLoading(false);
        return;
      }

      const mySeq = explanationSeqRef.current;
      const reqSnapshotId = snapId;
      const reqItemKey = item.item_key;
      const controller = new AbortController();
      explanationAbortRef.current = controller;
      setExplanationLoading(true);

      void client
        .explanations(
          { snapshot_id: reqSnapshotId, item_key: reqItemKey },
          { signal: controller.signal, include: ['comparison'] },
        )
        .then((res) => {
          // Strict anti-stale guards: snapshot, item, and sequence must all still match.
          if (controller.signal.aborted || explanationSeqRef.current !== mySeq) return;
          if (detailItemRef.current?.item_key !== reqItemKey) return;
          if (sessionRef.current.snapshot_id !== reqSnapshotId) return;
          if (res.snapshot_id !== reqSnapshotId || res.item_key !== reqItemKey) return;
          setExplanationData(res);
          setExplanationError(null);
          setExplanationLoading(false);
        })
        .catch((err) => {
          if (controller.signal.aborted || explanationSeqRef.current !== mySeq) return;
          if (detailItemRef.current?.item_key !== reqItemKey) return;
          setExplanationData(null);
          setExplanationLoading(false);
          if (err instanceof PrismApiError) {
            if (err.status === 409 || err.code === 'STALE_STATE') {
              setExplanationError('stale');
              return;
            }
            if (
              err.code === 'ITEM_UNAVAILABLE' ||
              err.code === 'SNAPSHOT_NOT_FOUND' ||
              err.status === 404
            ) {
              setExplanationError('unavailable');
              return;
            }
          }
          setExplanationError(null);
        });
    },
    [client, resolveSnapshotForItem, showToast],
  );

  const handleOpenSearchDetail = useCallback(
    (result: SearchResultItem) => {
      const item: Item = {
        item_key: result.item_key,
        title: result.title,
        score: 0,
        evidence: result.evidence ? [...result.evidence] : [],
        episodes: result.episodes ?? null,
        minutes: result.minutes ?? null,
      };
      // Strictly view-only: never caches into observedItemsRef or borrows current snapshot_id.
      openItemDetail(item, { fromSearch: true });
    },
    [openItemDetail],
  );

  const handleSearchLike = useCallback(
    async ({
      item,
      searchId,
      eventId,
      stateVersion,
    }: {
      item: SearchResultItem;
      searchId: string;
      eventId: string;
      stateVersion: number;
    }): Promise<SearchLikeOutcome> => {
      if (!client.canLikeFromSearch) {
        return { status: 'error', message: t.errors.failedFeedback };
      }
      // Strictly omits snapshot_id when sending search_id feedback.
      const payload: FeedbackRequest = {
        event_id: eventId,
        state_version: stateVersion,
        action: 'like',
        item_key: item.item_key,
        search_id: searchId,
      };
      try {
        const result = await client.feedback(payload);
        setPendingRetry(null);
        if (result.staleIgnored) {
          showToast({ kind: 'staleFeedback' });
          return { status: 'ok' };
        }
        const data = result.data;
        const prevRecItems = sessionRef.current.items;
        const wasInRecommendations = prevRecItems.some((it) => it.item_key === item.item_key);
        const removedFromRecommendations =
          wasInRecommendations && !data.items.some((it) => it.item_key === item.item_key);
        lastFeedbackRef.current = { payload, itemTitle: item.title };
        setHasLastFeedback(true);
        applySessionState(data);
        syncDevFaultState();
        if (!data.feedback) {
          recordFeedbackEvent({
            event_id: data.event_id,
            action: 'like',
            item_key: item.item_key,
            item_title: item.title,
            state_version: data.state_version,
            undone: false,
          });
        }
        const isUndoable = data.feedback
          ? data.feedback.active_events.some(
              (ev) => ev.event_id === data.event_id && isUndoableAction(ev.action),
            )
          : true;
        showToast(
          t.toasts.searchLike(item.title, removedFromRecommendations),
          isUndoable ? data.event_id : undefined,
        );
        return { status: 'ok' };
      } catch (err) {
        const apiErr =
          err instanceof PrismApiError
            ? err
            : new PrismApiError(0, 'UNKNOWN', t.errors.failedFeedback);
        if (apiErr.code === 'STALE_STATE' || apiErr.status === 409) {
          setError(apiErr);
          setErrorSource('feedback');
          setPendingRetry(null);
          return { status: 'stale', message: t.search.staleNotice };
        }
        if (apiErr.code === 'SEARCH_NOT_FOUND') {
          return { status: 'search_not_found', message: t.search.expiredNotice };
        }
        if (apiErr.code === 'ITEM_UNAVAILABLE') {
          return { status: 'item_unavailable', message: t.search.itemUnavailableNotice };
        }
        if (apiErr.status === 404) {
          return { status: 'search_not_found', message: t.search.expiredNotice };
        }
        if (isRetryableError(apiErr)) {
          return { status: 'retryable', message: t.errors.unavailableFeedback };
        }
        return { status: 'error', message: apiErr.message || t.errors.failedFeedback };
      }
    },
    [
      applySessionState,
      client,
      recordFeedbackEvent,
      showToast,
      syncDevFaultState,
      t.errors.failedFeedback,
      t.errors.unavailableFeedback,
      t.search.expiredNotice,
      t.search.itemUnavailableNotice,
      t.search.staleNotice,
    ],
  );

  const handleCardFeedback = useCallback(
    (action: DirectFeedbackAction, item: Item) => {
      const targetSnapshotId = resolveSnapshotForItem(item.item_key);
      if (!targetSnapshotId) {
        showToast({ kind: 'missingSnapshot' });
        return;
      }
      const payload: FeedbackRequest = {
        event_id: createId(),
        state_version: session.state_version,
        action,
        item_key: item.item_key,
        snapshot_id: targetSnapshotId,
      };
      void executeFeedback(payload, item.title);
    },
    [executeFeedback, resolveSnapshotForItem, session.state_version, showToast],
  );

  const handleRequestExplanationProse = useCallback(() => {
    const activeItem = detailItemRef.current;
    if (!activeItem) return;
    const reqSnapshotId = resolveSnapshotForItem(activeItem.item_key);
    if (!reqSnapshotId) return;
    const reqItemKey = activeItem.item_key;
    const mySeq = explanationSeqRef.current;

    proseAbortRef.current?.abort();
    const controller = new AbortController();
    proseAbortRef.current = controller;
    setProseLoading(true);
    setProseError(null);

    void client
      .explanations(
        { snapshot_id: reqSnapshotId, item_key: reqItemKey },
        { signal: controller.signal, include: ['comparison', 'prose'], timeoutMs: 9000 },
      )
      .then((res) => {
        if (controller.signal.aborted || explanationSeqRef.current !== mySeq) return;
        if (detailItemRef.current?.item_key !== reqItemKey) return;
        if (sessionRef.current.snapshot_id !== reqSnapshotId) return;
        if (res.snapshot_id !== reqSnapshotId || res.item_key !== reqItemKey) return;
        setExplanationData(res);
        setProseLoading(false);
        setProseError(null);
      })
      .catch((err) => {
        if (explanationSeqRef.current !== mySeq) return;
        if (detailItemRef.current?.item_key !== reqItemKey) return;
        if (sessionRef.current.snapshot_id !== reqSnapshotId) return;
        setProseLoading(false);
        // Preserve base explanation & comparison on prose timeout/failure.
        if (err instanceof PrismApiError && (err.status === 409 || err.code === 'STALE_STATE')) {
          setExplanationData(null);
          setExplanationError('stale');
          return;
        }
        const isAbort = err instanceof Error && err.name === 'AbortError';
        setProseError(
          isAbort
            ? locale === 'en'
              ? 'Highlights timed out. Showing base ranking reasons only.'
              : '看点加载超时，已保留基础推荐理由。'
            : locale === 'en'
              ? 'Could not load highlights right now. Showing base ranking reasons only.'
              : '暂未能加载看点，已保留基础推荐理由。',
        );
      });
  }, [client, locale, resolveSnapshotForItem]);

  const handleUndoEvent = useCallback(
    (targetEventId: string) => {
      if (!activeEventIds.includes(targetEventId)) {
        return;
      }
      // Discard any in-flight/cached comparison or prose before undo mutates feedback state.
      explanationAbortRef.current?.abort();
      proseAbortRef.current?.abort();
      explanationSeqRef.current += 1;
      setExplanationData(null);
      setExplanationLoading(false);
      setExplanationError(null);
      setProseLoading(false);
      setProseError(null);

      const payload: FeedbackRequest = {
        event_id: createId(),
        state_version: session.state_version,
        action: 'undo',
        target_event_id: targetEventId,
      };
      void executeFeedback(payload);
    },
    [activeEventIds, executeFeedback, session.state_version],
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
      showToast({ kind: 'devNeedFeedback' });
      return;
    }
    void executeFeedback(last.payload, last.itemTitle, { isDuplicateProbe: true });
  }, [executeFeedback, showToast]);

  const handleSetFaultMode = useCallback(
    (nextMode: MockFaultMode) => {
      client.setMockFault(nextMode);
      setFaultMode(nextMode);
      showToast({ kind: nextMode === 'none' ? 'devFaultCleared' : 'devFaultArmed' });
    },
    [client, showToast],
  );

  const handleOnboardingChooseDomain = useCallback(
    (chosenDomain: Domain) => {
      setOnboardingDomain(chosenDomain);
      setOnboardingInProgress(true);
      setError(null);
      setErrorSource(null);
      setPendingRetry(null);
      onboardingHadFeedbackFailureRef.current = false;

      if (chosenDomain === 'movie') {
        // Movie onboarding lets users pick optional seed genres first (UI-only, zero feedback writes).
        onboardingSeedGenresRef.current = [];
        setOnboardingActiveSeedGenres([]);
        setOnboardingStep('genres');
        return;
      }

      // Anime keeps its streamlined 2-step flow.
      onboardingSeedGenresRef.current = [];
      setOnboardingActiveSeedGenres([]);
      setOnboardingSelectedGenres([]);
      setOnboardingStep('preferences');
      const payload: RecommendRequest = {
        request_id: createId(),
        state_version: sessionRef.current.state_version,
        filters: {
          domain: 'anime',
          themes: [],
        },
        limit: 6,
      };
      void executeRecommend(payload);
    },
    [executeRecommend],
  );

  const handleOnboardingToggleGenre = useCallback((genre: string) => {
    setOnboardingSelectedGenres((prev) =>
      prev.includes(genre) ? prev.filter((g) => g !== genre) : [...prev, genre],
    );
  }, []);

  const handleOnboardingDiscoverWithGenres = useCallback(
    (genres: string[]) => {
      const uniqueGenres = Array.from(new Set(genres.map((g) => g.trim()).filter(Boolean)));
      onboardingSeedGenresRef.current = uniqueGenres;
      if (uniqueGenres.length > 0) {
        hasServerSeedFilterRef.current = true;
      }
      setOnboardingActiveSeedGenres(uniqueGenres);
      setOnboardingSelectedGenres(uniqueGenres);
      setOnboardingInProgress(true);
      setOnboardingStep('preferences');
      setError(null);
      setErrorSource(null);
      setPendingRetry(null);
      onboardingHadFeedbackFailureRef.current = false;

      const payload: RecommendRequest = {
        request_id: createId(),
        state_version: sessionRef.current.state_version,
        filters: {
          domain: 'movie',
          themes: uniqueGenres,
        },
        limit: 6,
      };
      void executeRecommend(payload);
    },
    [executeRecommend],
  );

  const handleOnboardingLikeItem = useCallback(
    (item: Item) => {
      // Start a fresh queue epoch when no onboarding requests are currently active.
      if (onboardingInFlightCountRef.current === 0) {
        onboardingQueueEpochRef.current += 1;
      }
      const myEpoch = onboardingQueueEpochRef.current;
      onboardingInFlightCountRef.current += 1;

      setOnboardingSubmittingKeys((prev) => {
        if (prev.has(item.item_key)) return prev;
        const next = new Set(prev);
        next.add(item.item_key);
        return next;
      });

      const releaseItemKey = () => {
        onboardingInFlightCountRef.current = Math.max(0, onboardingInFlightCountRef.current - 1);
        setOnboardingSubmittingKeys((prev) => {
          const next = new Set(prev);
          next.delete(item.item_key);
          return next;
        });
      };

      sequentialQueueRef.current = sequentialQueueRef.current
        .then(async () => {
          // If an earlier queued feedback in this epoch failed, do not silently
          // replay subsequent items against a stale or inconsistent state.
          if (onboardingQueueAbortedEpochRef.current === myEpoch) {
            return;
          }

          const latest = sessionRef.current;
          const targetSnapshotId =
            latest.snapshot_id && latest.items.some((it) => it.item_key === item.item_key)
              ? latest.snapshot_id
              : (observedItemsRef.current[item.item_key]?.snapshotId ?? null);

          if (!targetSnapshotId) {
            showToast({ kind: 'missingSnapshot' });
            return;
          }

          const payload: FeedbackRequest = {
            event_id: createId(),
            state_version: latest.state_version,
            action: 'like',
            item_key: item.item_key,
            snapshot_id: targetSnapshotId,
          };

          const ok = await executeFeedback(payload, item.title, { manageLoading: false });
          if (ok) {
            onboardingHadFeedbackFailureRef.current = false;
          } else {
            onboardingHadFeedbackFailureRef.current = true;
            onboardingQueueAbortedEpochRef.current = myEpoch;
          }
        })
        .catch(() => {
          onboardingHadFeedbackFailureRef.current = true;
          onboardingQueueAbortedEpochRef.current = myEpoch;
        })
        .finally(releaseItemKey);
    },
    [executeFeedback, showToast],
  );

  const finishOnboarding = useCallback(
    async (reason: 'complete' | 'skip') => {
      // Never overwrite session state or lose already-submitted Likes while a request is in flight.
      if (onboardingInFlightCountRef.current > 0) {
        if (reason === 'skip') {
          return;
        }
        await sequentialQueueRef.current;
      }

      const usedServerSeedFilters = hasServerSeedFilterRef.current;
      const hadFeedbackFailure = onboardingHadFeedbackFailureRef.current;
      const latest = sessionRef.current;
      const shouldClearSeedFilters =
        usedServerSeedFilters &&
        !hadFeedbackFailure &&
        latest.filters.domain === 'movie' &&
        latest.filters.themes.length > 0;
      const shouldLoadDefaultMoviesOnHttpSkip =
        reason === 'skip' &&
        client.mode === 'http' &&
        onboardingStep === 'domain' &&
        !shouldClearSeedFilters &&
        !hadFeedbackFailure &&
        latest.state_version === 0 &&
        latest.items.length === 0 &&
        !latest.snapshot_id;

      writeOnboardingCompleted();
      setOnboardingCompleted(true);
      setOnboardingInProgress(false);
      setOnboardingStep('domain');
      onboardingSeedGenresRef.current = [];
      hasServerSeedFilterRef.current = false;
      onboardingHadFeedbackFailureRef.current = false;
      setOnboardingActiveSeedGenres([]);
      setOnboardingSelectedGenres([]);

      if (shouldClearSeedFilters) {
        const payload: RecommendRequest = {
          request_id: createId(),
          state_version: latest.state_version,
          filters: {
            domain: 'movie',
            themes: [],
          },
          limit: 10,
        };
        void executeRecommend(payload, {
          kind: reason === 'skip' ? 'onboardingClearedSkip' : 'onboardingClearedComplete',
        });
      } else if (shouldLoadDefaultMoviesOnHttpSkip) {
        // First-time HTTP visitor who skips onboarding lands directly on movies (via /recommend, no /chat).
        const payload: RecommendRequest = {
          request_id: createId(),
          state_version: latest.state_version,
          filters: {
            domain: 'movie',
            themes: [],
          },
          limit: 10,
        };
        void executeRecommend(payload);
      }
    },
    [client.mode, executeRecommend, onboardingStep],
  );

  const handleOnboardingComplete = useCallback(async () => {
    await finishOnboarding('complete');
  }, [finishOnboarding]);

  const handleOnboardingSkip = useCallback(() => {
    void finishOnboarding('skip');
  }, [finishOnboarding]);

  const handleOnboardingBackToDomain = useCallback(() => {
    setError(null);
    setErrorSource(null);
    setPendingRetry(null);
    onboardingHadFeedbackFailureRef.current = false;
    // Keep hasServerSeedFilterRef intact so skipping from the domain step still clears server-side temp filters.
    onboardingSeedGenresRef.current = [];
    setOnboardingActiveSeedGenres([]);
    setOnboardingStep('domain');
  }, []);

  const handleOnboardingBackToGenres = useCallback(() => {
    setError(null);
    setErrorSource(null);
    setPendingRetry(null);
    onboardingHadFeedbackFailureRef.current = false;
    setOnboardingStep('genres');
  }, []);

  const handleOnboardingRetryDiscover = useCallback(() => {
    if (onboardingDomain === 'movie') {
      handleOnboardingDiscoverWithGenres(onboardingSeedGenresRef.current);
      return;
    }
    handleOnboardingChooseDomain('anime');
  }, [handleOnboardingChooseDomain, handleOnboardingDiscoverWithGenres, onboardingDomain]);

  const handleResetSession = useCallback(() => {
    const fresh = client.resetMockSession();
    scrollPositionsRef.current = { anime: 0, movie: 0 };
    lastFeedbackRef.current = null;
    sessionRef.current = fresh;
    observedItemsRef.current = {};
    withdrawnKeysRef.current = new Set();
    emptiedSnapshotsRef.current = new Set();
    visibilityAbortRef.current?.abort();
    visibilitySeqRef.current += 1;
    visibilityEpochRef.current += 1;
    visibilityUnsupportedRef.current = false;
    setWithdrawnKeys([]);
    onboardingQueueEpochRef.current += 1;
    onboardingQueueAbortedEpochRef.current = -1;
    onboardingInFlightCountRef.current = 0;
    onboardingSeedGenresRef.current = [];
    hasServerSeedFilterRef.current = false;
    onboardingHadFeedbackFailureRef.current = false;
    setHasLastFeedback(false);
    setSession(fresh);
    setServerFeedback(fresh.feedback ? sanitizeServerFeedback(fresh.feedback) : null);
    setObservedItemsMap({});
    setDisplayEntries({});
    setDisplayLookupPending(false);
    setDisplayLookupFailed(false);
    explanationAbortRef.current?.abort();
    proseAbortRef.current?.abort();
    chatSeqRef.current += 1;
    legacyDisplayRefreshRef.current = null;
    lastRecommendLimitRef.current = null;
    setExplanationData(null);
    setExplanationLoading(false);
    setExplanationError(null);
    setProseLoading(false);
    setProseError(null);
    setDetailFocusSection(null);
    setDetailOpenedFromSearch(false);
    setOnboardingInProgress(false);
    setOnboardingStep('domain');
    setOnboardingSelectedGenres([]);
    setOnboardingActiveSeedGenres([]);
    setOnboardingSubmittingKeys(new Set());
    setContextHighlight(null);
    setRestoreDraft(null);
    setDetailItem(null);
    setLibraryOpen(false);
    setChooseDraft(null);
    setChosenSelection(null);
    setError(null);
    setErrorSource(null);
    setPendingRetry(null);
    setFeedbackHistory([]);
    setFaultMode('none');
    setMessages([createWelcomeMessage()]);
    showToast({ kind: 'devSessionReset' });
  }, [client, showToast]);

  const activeDomain = session.filters.domain;
  const effectiveSearchDomain = searchDomainOverride ?? activeDomain;
  const searchActive = searchQuery.trim().length > 0;

  // Preserve pre-search scroll position and restore on exit without altering discovery filters.
  useEffect(() => {
    if (searchActive && !wasSearchingRef.current) {
      preSearchScrollRef.current = mainScrollRef.current?.scrollTop ?? 0;
      if (mainScrollRef.current) mainScrollRef.current.scrollTop = 0;
      wasSearchingRef.current = true;
    } else if (!searchActive && wasSearchingRef.current) {
      wasSearchingRef.current = false;
      mobileSearchFocusPendingRef.current = false;
      const restoreTop = preSearchScrollRef.current;
      window.requestAnimationFrame(() => {
        if (mainScrollRef.current) mainScrollRef.current.scrollTop = restoreTop;
      });
    }
    if (searchActive && mobileSearchFocusPendingRef.current) {
      mobileSearchFocusPendingRef.current = false;
      window.requestAnimationFrame(() => {
        const target =
          document.querySelector<HTMLElement>('[data-testid="search-results-heading"]') ??
          document.querySelector<HTMLElement>('[data-testid="catalog-search-input"]');
        target?.focus({ preventScroll: true });
      });
    }
  }, [searchActive, mobileDrawerOpen]);

  // Debounced full-page search with shared mock & HTTP refine/facets semantics,
  // AbortController race protection, and honest legacy degradation on 422/missing facets.
  useEffect(() => {
    const trimmed = searchQuery.trim();
    if (!trimmed) {
      searchAbortRef.current?.abort();
      searchPageAbortRef.current?.abort();
      searchSeqRef.current += 1;
      setSearchLoading(false);
      setSearchLoadingMore(false);
      setSearchEntries([]);
      setSearchTotalCount(null);
      setSearchNextCursor(null);
      setSearchErrorState('none');
      setSearchErrorMessage('');
      setSearchLikeNotice(null);
      return;
    }

    const mySeq = (searchSeqRef.current += 1);
    searchAbortRef.current?.abort();
    searchPageAbortRef.current?.abort();
    const controller = new AbortController();
    searchAbortRef.current = controller;

    const hasActiveRefine =
      searchFilters.theme !== null ||
      searchFilters.year !== null ||
      searchFilters.maxLength !== null;
    const wireRefine = {
      ...(searchFilters.theme ? { theme: searchFilters.theme } : {}),
      ...(searchFilters.year != null ? { year: searchFilters.year } : {}),
      ...(searchFilters.maxLength != null ? { max_length: searchFilters.maxLength } : {}),
    };
    const unsupportedMsg =
      locale === 'en'
        ? 'This backend does not support full-match-set refinement (refine/facets). Showing unfiltered server pages instead of filtering only page 1.'
        : '当前后端不支持全匹配集筛选（refine/facets）；已明确降级为服务端未筛选分页，不对单页做误导性局部过滤。';

    setSearchLoading(true);
    setSearchLoadingMore(false);
    setSearchErrorState('none');
    setSearchErrorMessage('');
    setSearchLikeNotice(null);

    const timer = window.setTimeout(() => {
      void client
        .search(
          {
            query: trimmed,
            domain: effectiveSearchDomain,
            locale,
            limit: 10,
            cursor: null,
            refine: searchRefineSupportedRef.current ? wireRefine : undefined,
          },
          { signal: controller.signal },
        )
        .then((res) => {
          if (controller.signal.aborted || searchSeqRef.current !== mySeq) return;
          if (searchRefineSupportedRef.current && !res.facets) {
            searchRefineSupportedRef.current = false;
            setSearchRefineSupported(false);
            setSearchRefineNotice(unsupportedMsg);
            if (hasActiveRefine) {
              setSearchEntries([]);
              setSearchTotalCount(null);
              setSearchNextCursor(null);
              setSearchLoading(false);
              return;
            }
          }
          const sid = res.search_id;
          const expiresAt =
            res.expires_in != null && Number.isFinite(res.expires_in)
              ? Date.now() + res.expires_in * 1000
              : null;
          setSearchEntries(
            sid && res.items.length > 0
              ? res.items.map((item) => ({ item, searchId: sid, expiresAt }))
              : [],
          );
          if (res.facets) {
            setSearchFacets({ themes: res.facets.themes, years: res.facets.years });
            setSearchTotalCount(res.facets.total);
            searchRefineSupportedRef.current = true;
            setSearchRefineSupported(true);
            setSearchRefineNotice(null);
          } else {
            setSearchTotalCount(null);
          }
          setSearchNextCursor(res.next_cursor ?? null);
          setSearchLoading(false);
        })
        .catch(async (err) => {
          if (controller.signal.aborted || searchSeqRef.current !== mySeq) return;
          if (err instanceof PrismApiError && err.status === 422 && searchRefineSupportedRef.current) {
            searchRefineSupportedRef.current = false;
            setSearchRefineSupported(false);
            setSearchRefineNotice(unsupportedMsg);
            if (hasActiveRefine) {
              setSearchEntries([]);
              setSearchTotalCount(null);
              setSearchNextCursor(null);
              setSearchLoading(false);
              return;
            }
            // Retry once without `refine` so legacy search still renders honestly.
            try {
              const fallbackRes = await client.search(
                {
                  query: trimmed,
                  domain: effectiveSearchDomain,
                  locale,
                  limit: 10,
                  cursor: null,
                },
                { signal: controller.signal },
              );
              if (controller.signal.aborted || searchSeqRef.current !== mySeq) return;
              const sid = fallbackRes.search_id;
              const expiresAt =
                fallbackRes.expires_in != null && Number.isFinite(fallbackRes.expires_in)
                  ? Date.now() + fallbackRes.expires_in * 1000
                  : null;
              setSearchEntries(
                sid && fallbackRes.items.length > 0
                  ? fallbackRes.items.map((item) => ({ item, searchId: sid, expiresAt }))
                  : [],
              );
              setSearchTotalCount(null);
              setSearchNextCursor(fallbackRes.next_cursor ?? null);
              setSearchLoading(false);
              return;
            } catch {
              if (controller.signal.aborted || searchSeqRef.current !== mySeq) return;
            }
          }
          if (err instanceof PrismApiError) {
            if (err.status === 404 || err.status === 405 || err.status === 501) {
              setSearchErrorState('unavailable');
              setSearchErrorMessage(t.search.unavailableBackend);
            } else if (err.status === 409 || err.code === 'STALE_STATE') {
              setSearchErrorState('stale');
              setSearchErrorMessage(t.search.staleNotice);
            } else {
              setSearchErrorState('error');
              setSearchErrorMessage(err.message || t.search.errorGeneric);
            }
          } else {
            setSearchErrorState('error');
            setSearchErrorMessage(t.search.errorGeneric);
          }
          setSearchEntries([]);
          setSearchTotalCount(null);
          setSearchNextCursor(null);
          setSearchLoading(false);
        });
    }, 250);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [
    client,
    effectiveSearchDomain,
    locale,
    searchFilters,
    searchQuery,
    t.search.errorGeneric,
    t.search.staleNotice,
    t.search.unavailableBackend,
  ]);

  const handleSearchLoadMore = useCallback(() => {
    const trimmed = searchQuery.trim();
    if (!trimmed || !searchNextCursor || searchLoadingMore || searchLoading) return;
    const mySeq = searchSeqRef.current;
    searchPageAbortRef.current?.abort();
    const controller = new AbortController();
    searchPageAbortRef.current = controller;
    setSearchLoadingMore(true);

    const wireRefine = searchRefineSupported
      ? {
          ...(searchFilters.theme ? { theme: searchFilters.theme } : {}),
          ...(searchFilters.year != null ? { year: searchFilters.year } : {}),
          ...(searchFilters.maxLength != null ? { max_length: searchFilters.maxLength } : {}),
        }
      : undefined;

    void client
      .search(
        {
          query: trimmed,
          domain: effectiveSearchDomain,
          locale,
          limit: 10,
          cursor: searchNextCursor,
          ...(wireRefine !== undefined ? { refine: wireRefine } : {}),
        },
        { signal: controller.signal },
      )
      .then((res) => {
        if (controller.signal.aborted || searchSeqRef.current !== mySeq) return;
        const sid = res.search_id;
        const expiresAt =
          res.expires_in != null && Number.isFinite(res.expires_in)
            ? Date.now() + res.expires_in * 1000
            : null;
        if (sid && res.items.length > 0) {
          setSearchEntries((prev) => {
            const seen = new Set(prev.map((e) => e.item.item_key));
            const next = [...prev];
            for (const item of res.items) {
              if (!seen.has(item.item_key)) {
                next.push({ item, searchId: sid, expiresAt });
                seen.add(item.item_key);
              }
            }
            return next;
          });
        }
        if (res.facets) {
          setSearchTotalCount(res.facets.total);
        }
        setSearchNextCursor(res.next_cursor ?? null);
        setSearchLoadingMore(false);
      })
      .catch((err) => {
        if (controller.signal.aborted || searchSeqRef.current !== mySeq) return;
        setSearchLoadingMore(false);
        setSearchLikeNotice({
          kind: 'error',
          message: err instanceof PrismApiError ? err.message : t.search.errorGeneric,
        });
      });
  }, [
    client,
    effectiveSearchDomain,
    locale,
    searchFilters,
    searchLoading,
    searchLoadingMore,
    searchNextCursor,
    searchQuery,
    searchRefineSupported,
    t.search.errorGeneric,
  ]);

  const handleClearSearch = useCallback(() => {
    searchAbortRef.current?.abort();
    searchPageAbortRef.current?.abort();
    searchSeqRef.current += 1;
    setSearchQuery('');
    setSearchDomainOverride(null);
    setSearchFilters({ theme: null, year: null, maxLength: null });
    setSearchFacets({ themes: [], years: [] });
    searchRefineSupportedRef.current = true;
    setSearchRefineSupported(true);
    setSearchRefineNotice(null);
    setSearchLikeNotice(null);
  }, []);

  const executeSearchViewLike = useCallback(
    async (
      entry: SearchHitEntry,
      retryOverride?: { item: SearchResultItem; searchId: string; eventId: string; stateVersion: number },
    ) => {
      if (searchLikeInFlightRef.current || loading) return;
      if (entry.expiresAt !== null && Date.now() >= entry.expiresAt) {
        setSearchLikeNotice({ kind: 'expired', message: t.search.expiredNotice });
        return;
      }
      const attemptKey = `${entry.searchId}:${entry.item.item_key}`;
      const attempt =
        retryOverride ??
        pendingSearchLikesRef.current.get(attemptKey) ?? {
          item: entry.item,
          searchId: entry.searchId,
          eventId: createId(),
          stateVersion: sessionRef.current.state_version,
        };
      pendingSearchLikesRef.current.set(attemptKey, attempt);
      searchLikeInFlightRef.current = true;
      setSearchSubmittingKey(entry.item.item_key);
      setSearchLikeNotice(null);

      try {
        const outcome = await handleSearchLike(attempt);
        if (outcome.status === 'ok') {
          pendingSearchLikesRef.current.delete(attemptKey);
          setSearchLikeNotice(null);
        } else if (outcome.status === 'retryable') {
          setSearchLikeNotice({
            kind: 'retryable',
            message: outcome.message || t.errors.unavailableFeedback,
            retryKey: attemptKey,
          });
        } else if (outcome.status === 'stale') {
          pendingSearchLikesRef.current.delete(attemptKey);
          setSearchLikeNotice({
            kind: 'stale',
            message: outcome.message || t.search.staleNotice,
          });
        } else if (outcome.status === 'search_not_found') {
          pendingSearchLikesRef.current.delete(attemptKey);
          setSearchLikeNotice({
            kind: 'expired',
            message: outcome.message || t.search.expiredNotice,
          });
        } else if (outcome.status === 'item_unavailable') {
          pendingSearchLikesRef.current.delete(attemptKey);
          setSearchLikeNotice({
            kind: 'unavailable',
            message: outcome.message || t.search.itemUnavailableNotice,
          });
        } else {
          pendingSearchLikesRef.current.delete(attemptKey);
          setSearchLikeNotice({
            kind: 'error',
            message: outcome.message || t.errors.failedFeedback,
          });
        }
      } finally {
        searchLikeInFlightRef.current = false;
        setSearchSubmittingKey(null);
      }
    },
    [
      handleSearchLike,
      loading,
      t.errors.failedFeedback,
      t.errors.unavailableFeedback,
      t.search.expiredNotice,
      t.search.itemUnavailableNotice,
      t.search.staleNotice,
    ],
  );

  const handleAssistantTitleClick = useCallback(
    (title: string, contextDomain?: Domain) => {
      const normalized = title.trim();
      if (!normalized) return;
      // Plain-text 《Title》 carries no reliable item_key; NEVER guess uniqueness from
      // current recommendations, history order, year text, or page 1 results.
      // Always route to the full-page candidate search so users pick the exact card.
      const targetDomain = contextDomain ?? searchDomainOverride ?? activeDomain;
      const alreadyShowingSameSearch =
        effectiveSearchDomain === targetDomain &&
        searchQuery.trim().toLowerCase() === normalized.toLowerCase();

      if (!alreadyShowingSameSearch) {
        setSearchDomainOverride(targetDomain);
        setSearchFilters({ theme: null, year: null, maxLength: null });
        searchRefineSupportedRef.current = true;
        setSearchRefineSupported(true);
        setSearchRefineNotice(null);
        setSearchQuery(normalized);
      }

      if (
        typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(max-width: 860px)').matches
      ) {
        setMobileDrawerOpen(false);
        window.requestAnimationFrame(() => {
          const target =
            document.querySelector<HTMLElement>('[data-testid="search-results-heading"]') ??
            document.querySelector<HTMLElement>('[data-testid="catalog-search-input"]');
          target?.focus({ preventScroll: true });
        });
      }
    },
    [activeDomain, effectiveSearchDomain, searchDomainOverride, searchQuery],
  );

  const isFreshSession =
    session.state_version === 0 &&
    session.items.length === 0 &&
    savedKeys.length === 0 &&
    likedKeys.length === 0 &&
    activeEventIds.length === 0;
  const showOnboarding =
    !onboardingCompleted && (onboardingInProgress || (isFreshSession && !error));

  const handleShellPointerMove = useCallback((ev: React.PointerEvent<HTMLDivElement>) => {
    const target = ev.target as HTMLElement | null;
    const card = target?.closest('.rec-card, .search-result-card') as HTMLElement | null;
    if (!card) return;
    const r = card.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return;
    const x = ((ev.clientX - r.left) / r.width) * 100;
    const y = ((ev.clientY - r.top) / r.height) * 100;
    card.style.setProperty('--mx', `${x.toFixed(1)}%`);
    card.style.setProperty('--my', `${y.toFixed(1)}%`);
  }, []);

  return (
    <div
      className="prism-shell"
      data-domain={activeDomain}
      data-theme={theme}
      onPointerMove={handleShellPointerMove}
    >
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
        session={session}
        searchQuery={searchQuery}
        onSearchQueryChange={(next) => {
          setSearchQuery(next);
          if (!next.trim()) {
            setSearchDomainOverride(null);
            setSearchFilters({ theme: null, year: null, maxLength: null });
            setSearchFacets({ themes: [], years: [] });
            searchRefineSupportedRef.current = true;
            setSearchRefineSupported(true);
            setSearchRefineNotice(null);
          } else {
            searchRefineSupportedRef.current = true;
            setSearchRefineSupported(true);
            setSearchRefineNotice(null);
          }
        }}
        onClearSearch={handleClearSearch}
        showDevTools={devToolsEnabled}
        showRecommendationLab={labEnabled}
        labOpen={labOpen}
        busy={loading}
        faultMode={faultMode}
        assistantOpen={assistantOpen}
        libraryCount={libraryCount}
        libraryOpen={libraryOpen}
        canDuplicateTest={hasLastFeedback}
        onDomainSwitch={(next) => {
          if (searchActive) handleClearSearch();
          handleDomainSwitch(next);
        }}
        onToggleAssistant={() => setAssistantOpen((prev) => !prev)}
        onToggleLab={() => {
          setDetailItem(null);
          setLibraryOpen(false);
          setLabOpen((prev) => !prev);
        }}
        onOpenLibrary={() => {
          setDetailItem(null);
          setLibraryInitialTab('saved');
          setLibraryOpen(true);
        }}
        onSetFaultMode={handleSetFaultMode}
        onRefreshSession={() => void refreshSession()}
        onResetSession={handleResetSession}
        onOpenAiPreview={devToolsEnabled ? () => setAiPreviewOpen(true) : undefined}
        onRunDuplicateFeedbackTest={handleRunDuplicateFeedbackTest}
        onSendSamplePrompt={handleSendMessage}
      />

      {labEnabled && labOpen && (
        <main
          className="prism-main"
          style={{ flex: 1, minHeight: 0, zIndex: 1 }}
          data-testid="lab-scroll-container"
        >
          <Suspense
            fallback={
              <div className="lab-page" style={{ color: 'var(--ink-muted)' }}>
                正在加载 Recommendation Lab…
              </div>
            }
          >
            <RecommendationLab onBackToDashboard={() => setLabOpen(false)} />
          </Suspense>
        </main>
      )}

      <div
        className={`prism-body ${assistantOpen ? '' : 'is-assistant-collapsed'} ${
          mobileDrawerOpen ? 'has-mobile-drawer' : ''
        }`}
        hidden={labEnabled && labOpen}
      >
        <main
          ref={mainScrollRef}
          className="prism-main"
          data-testid="dashboard-scroll-container"
          onScroll={handleMainScroll}
        >
          {searchActive ? (
            <div className="prism-main-inner">
              <SearchResultsView
                query={searchQuery.trim()}
                domain={effectiveSearchDomain}
                refineSupported={searchRefineSupported}
                refineNotice={searchRefineNotice}
                loading={searchLoading}
                loadingMore={searchLoadingMore}
                entries={searchEntries}
                totalCount={searchTotalCount}
                availableThemes={searchFacets.themes}
                availableYears={searchFacets.years}
                filters={searchFilters}
                nextCursor={searchNextCursor}
                errorState={searchErrorState}
                errorMessage={searchErrorMessage}
                likeNotice={searchLikeNotice}
                likedKeys={likedKeys}
                activeEvents={serverFeedback?.active_events ?? []}
                submittingKey={searchSubmittingKey}
                busy={loading}
                onUpdateFilters={(next) => {
                  setSearchNextCursor(null);
                  setSearchFilters(next);
                }}
                onLoadMore={handleSearchLoadMore}
                onSearchLike={(entry) => executeSearchViewLike(entry)}
                onRetryLike={(retryKey) => {
                  const attempt = pendingSearchLikesRef.current.get(retryKey);
                  if (!attempt) return;
                  const hit = searchEntries.find(
                    (e) =>
                      e.searchId === attempt.searchId &&
                      e.item.item_key === attempt.item.item_key,
                  );
                  if (hit) {
                    void executeSearchViewLike(hit, attempt);
                  }
                }}
                onUndoLike={handleUndoEvent}
                onOpenDetail={handleOpenSearchDetail}
                onBack={handleClearSearch}
                onRefreshSession={() => void refreshSession()}
              />
            </div>
          ) : (
          <DashboardView
            session={session}
            loading={loading}
            actionsBusy={chatPending}
            error={error}
            errorSource={errorSource}
            canRetry={pendingRetry !== null}
            savedKeys={savedKeys}
            likedKeys={likedKeys}
            feedbackHistory={displayedHistory}
            activeEventIds={activeEventIds}
            isServerFeedback={serverFeedback !== null}
            metadataProvider={effectiveMetadataProvider}
            displayEntries={displayEntries}
            displayLookupPending={displayLookupPending}
            displayLookupFailed={displayLookupFailed}
            unsupportedDisplayPolicy={unsupportedDisplayPolicy}
            preferMovieFirst={client.mode === 'http'}
            isHttpMode={client.mode === 'http'}
            showOnboarding={showOnboarding}
            onboardingStep={onboardingStep}
            onboardingDomain={onboardingDomain}
            onboardingSelectedGenres={onboardingSelectedGenres}
            onboardingActiveSeedGenres={onboardingActiveSeedGenres}
            onboardingSubmittingKeys={onboardingSubmittingKeys}
            onOnboardingChooseDomain={handleOnboardingChooseDomain}
            onOnboardingToggleGenre={handleOnboardingToggleGenre}
            onOnboardingDiscoverWithGenres={handleOnboardingDiscoverWithGenres}
            onOnboardingLikeItem={handleOnboardingLikeItem}
            onOnboardingBackToDomain={handleOnboardingBackToDomain}
            onOnboardingBackToGenres={handleOnboardingBackToGenres}
            onOnboardingRetryDiscover={handleOnboardingRetryDiscover}
            onOnboardingComplete={() => void handleOnboardingComplete()}
            onOnboardingSkip={handleOnboardingSkip}
            onOpenLikedLibrary={() => {
              setDetailItem(null);
              setLibraryInitialTab('liked');
              setLibraryOpen(true);
            }}
            chosenItem={chosenSelection}
            onChooseItem={(item) => setChooseDraft({ item, domain: session.filters.domain })}
            onClearChosenItem={() => setChosenSelection(null)}
            onSwitchDomain={handleDomainSwitch}
            onUpdateFilters={handleUpdateFilters}
            onFeedback={handleCardFeedback}
            onUndoEvent={handleUndoEvent}
            onOpenDetail={(item) => openItemDetail(item)}
            onWhyThis={(item) => openItemDetail(item, { focusWhy: true })}
            onRefreshSession={() => void refreshSession()}
            onRetry={handleRetry}
            onDismissError={() => {
              setError(null);
              setErrorSource(null);
            }}
            onOpenAssistant={() => {
              setAssistantOpen(true);
              setMobileDrawerOpen(true);
            }}
          />
          )}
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
            chatPending={chatPending}
            contextHighlight={contextHighlight}
            restoreDraft={restoreDraft}
            activeEventIds={activeEventIds}
            mobileOpen={mobileDrawerOpen}
            onSendMessage={handleSendMessage}
            onStopChat={handleStopChat}
            onRetryChat={(req) => void executeChat(req, { skipUserBubble: true })}
            onUndoEvent={handleUndoEvent}
            onOpenItem={(item) => openItemDetail(item)}
            onTitleClick={handleAssistantTitleClick}
            onCloseMobile={() => {
              setMobileDrawerOpen(false);
              setAssistantOpen(false);
            }}
          />
        </div>
      </div>

      {/* Mobile Floating Assistant Trigger */}
      {!mobileDrawerOpen && !(labEnabled && labOpen) && (
        <button
          type="button"
          className="mobile-assistant-fab"
          onClick={() => {
            setAssistantOpen(true);
            setMobileDrawerOpen(true);
          }}
          aria-label={t.header.openAssistantAria}
        >
          <MessageSquareText size={16} style={{ color: 'var(--accent-primary)' }} />
          <span>{t.assistant.title}</span>
        </button>
      )}

      {/* Accessible Item Detail Drawer (Phase 6 FLIP Theatre Showcase) */}
      <ItemDetailDrawer
        item={detailItem}
        originRect={detailOriginRect}
        metadata={
          detailItem && effectiveMetadataProvider
            ? effectiveMetadataProvider(detailItem)
            : null
        }
        displayEntry={detailItem ? displayEntries[detailItem.item_key] : undefined}
        displayLookupPending={displayLookupPending}
        metadataLoading={metadataLoading}
        explanationData={explanationData}
        explanationLoading={explanationLoading}
        explanationError={explanationError}
        proseLoading={proseLoading}
        proseError={proseError}
        onRequestProse={handleRequestExplanationProse}
        focusSection={detailFocusSection}
        openedFromSearch={detailOpenedFromSearch}
        filters={detailItem ? resolveFiltersForItem(detailItem) : session.filters}
        snapshotId={
          detailItem && !detailOpenedFromSearch
            ? resolveSnapshotForItem(detailItem.item_key)
            : null
        }
        busy={loading}
        isSaved={detailItem ? savedKeys.includes(detailItem.item_key) : false}
        isLiked={detailItem ? likedKeys.includes(detailItem.item_key) : false}
        isChosen={detailItem ? chosenSelection?.item.item_key === detailItem.item_key : false}
        activeSaveEventId={detailSaveEventId}
        activeLikeEventId={detailLikeEventId}
        onClose={() => {
          explanationAbortRef.current?.abort();
          proseAbortRef.current?.abort();
          explanationSeqRef.current += 1;
          setDetailItem(null);
          setDetailOriginRect(null);
          setDetailFocusSection(null);
          setDetailOpenedFromSearch(false);
          setExplanationData(null);
          setExplanationLoading(false);
          setExplanationError(null);
          setProseLoading(false);
          setProseError(null);
        }}
        onFeedback={handleCardFeedback}
        onUndoEvent={handleUndoEvent}
        onChooseItem={(item) => {
          const parsed = parseDomainFromItemKey(item.item_key);
          const domain: Domain = parsed === 'unknown' ? session.filters.domain : parsed;
          setDetailItem(null);
          setChooseDraft({ item, domain });
        }}
      />

      {/* Local-Only "就看这个" Final Selection Confirmation Dialog */}
      <ChooseThisDialog
        item={chooseDraft?.item ?? null}
        domain={chooseDraft?.domain ?? session.filters.domain}
        metadata={
          chooseDraft && effectiveMetadataProvider
            ? effectiveMetadataProvider(chooseDraft.item)
            : null
        }
        displayEntry={chooseDraft ? displayEntries[chooseDraft.item.item_key] : undefined}
        isAlreadyChosen={
          chooseDraft !== null &&
          chosenSelection?.item.item_key === chooseDraft.item.item_key
        }
        onConfirm={(item, domain) => {
          setChosenSelection({ item, domain });
          setChooseDraft(null);
          showToast({ kind: 'chosen', item_key: item.item_key, title: item.title });
        }}
        onClearSelection={() => {
          setChosenSelection(null);
          setChooseDraft(null);
        }}
        onClose={() => setChooseDraft(null)}
      />

      {/* Lightweight Personal Library & Preference Management Drawer */}
      <LibraryDrawer
        isOpen={libraryOpen}
        initialTab={libraryInitialTab}
        entries={libraryEntries}
        displayEntries={displayEntries}
        activityEvents={displayedHistory}
        activeEventIds={activeEventIds}
        busy={loading}
        onClose={() => setLibraryOpen(false)}
        onOpenDetail={(item) => openItemDetail(item)}
        onUndoEvent={handleUndoEvent}
      />

      {/* Mock / Dev-Only AI Settings Preview (strictly hidden on production HTTP UI) */}
      {devToolsEnabled && (
        <AiSettingsPreviewModal
          isOpen={aiPreviewOpen}
          onClose={() => setAiPreviewOpen(false)}
        />
      )}

      {/* Floating Feedback / Undo Toast */}
      {toast && (
        <div className="prism-toast" role="status" aria-live="polite">
          <span>
            {typeof toast.text === 'string'
              ? toast.text
              : toast.text.kind === 'feedback'
                ? t.toasts.feedback(
                    toast.text.action,
                    displayTitle(toast.text, locale, displayEntries[toast.text.item_key]),
                    toast.text.removed,
                  )
                : toast.text.kind === 'chosen'
                  ? t.toasts.chosen(
                      displayTitle(toast.text, locale, displayEntries[toast.text.item_key]),
                    )
                  : toast.text.kind === 'switched'
                    ? t.toasts.switched(
                        t.domain[toast.text.domain].label,
                        toast.text.droppedCount,
                      )
                    : t.toasts[toast.text.kind]}
          </span>
          {toast.eventId && activeEventIds.includes(toast.eventId) && (
            <button
              type="button"
              className="toast-undo-btn"
              disabled={loading}
              onClick={() => {
                const target = toast.eventId as string;
                setToast(null);
                handleUndoEvent(target);
              }}
            >
              <Undo2 size={11} style={{ verticalAlign: '-1px', marginRight: 4 }} />
              {t.dashboard.undo}
            </button>
          )}
          <button
            type="button"
            aria-label={t.toasts.closeAria}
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
