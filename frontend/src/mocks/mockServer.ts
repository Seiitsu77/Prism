import {
  SUPPORTED_DISPLAY_POLICY,
  type ActiveFeedbackEvent,
  type ChatRequest,
  type ChatResponse,
  type DirectFeedbackAction,
  type DisplayLocale,
  type Domain,
  type ExplanationComparison,
  type ExplanationEvidenceField,
  type ExplanationInclude,
  type ExplanationProse,
  type ExplanationReason,
  type ExplanationRequest,
  type ExplanationResponse,
  type FeedbackRequest,
  type FeedbackResponse,
  type Filters,
  type Item,
  type MockFaultMode,
  type RecommendRequest,
  type SearchRequest,
  type SearchResponse,
  type SearchResultItem,
  type ServerFeedbackState,
  type SessionState,
} from '../types/contract';
import { PrismApiError } from '../types/contract';
import { FLOW_STEPS, SYNTHETIC_CATALOG } from './flowData';

/**
 * Isolated synthetic search fixtures for Phase 4 mock demonstration only.
 * Includes two homonymous films with distinct years and item_keys so users can
 * test disambiguation and search-originated Like without touching FLOW_STEPS.
 * Strictly fictional synthetic data — zero TMDB content.
 */
interface MockSearchEntry extends SearchResultItem {
  domain: Domain;
  title_zh_cn?: string | null;
  title_en?: string | null;
}

const SYNTHETIC_SEARCH_ENTRIES: readonly MockSearchEntry[] = [
  {
    domain: 'movie',
    item_key: 'movie:demo:1',
    title: '倒数第七步',
    title_zh_cn: '倒数第七步',
    title_en: 'The Seventh Step Back',
    release_year: 2025,
    minutes: 100,
    genres: ['悬疑', '惊悚'],
    evidence: ['心理博弈'],
    poster_url: null,
  },
  {
    domain: 'movie',
    item_key: 'movie:demo:2',
    title: '弈局尽头',
    title_zh_cn: '弈局尽头',
    title_en: 'End of the Gambit',
    release_year: 2023,
    minutes: 100,
    genres: ['剧情', '悬疑'],
    evidence: ['心理博弈'],
    poster_url: null,
  },
  {
    domain: 'movie',
    item_key: 'movie:mock:tidal-2016',
    title: '潮汐轨道',
    title_zh_cn: '潮汐轨道',
    title_en: 'Tidal Orbit',
    release_year: 2016,
    minutes: 98,
    genres: ['科幻', '悬疑'],
    evidence: ['科幻', '心理博弈'],
    poster_url: null,
  },
  {
    domain: 'movie',
    item_key: 'movie:mock:tidal-2023',
    title: '潮汐轨道',
    title_zh_cn: '潮汐轨道',
    title_en: 'Tidal Orbit',
    release_year: 2023,
    minutes: 112,
    genres: ['科幻', '剧情'],
    evidence: ['科幻'],
    poster_url: null,
  },
  {
    domain: 'movie',
    item_key: 'movie:mock:last-signal',
    title: '最后的讯号',
    title_zh_cn: '最后的讯号',
    title_en: 'The Last Signal',
    release_year: 2024,
    minutes: 94,
    genres: ['科幻', '心理博弈'],
    evidence: ['科幻', '心理博弈'],
    poster_url: null,
  },
  {
    domain: 'movie',
    item_key: 'movie:mock:sunny-bake',
    title: '周日面包房',
    title_zh_cn: '周日面包房',
    title_en: 'Sunday Bakery',
    release_year: 2022,
    minutes: 88,
    genres: ['喜剧'],
    evidence: ['喜剧'],
    poster_url: null,
  },
  {
    domain: 'anime',
    item_key: 'anime:demo:2',
    title: '纸上迷宫',
    title_zh_cn: '纸上迷宫',
    title_en: 'Paper Labyrinth',
    release_year: 2024,
    episodes: 12,
    genres: ['悬疑'],
    evidence: ['心理博弈'],
    poster_url: null,
  },
];

const SEARCH_RESULT_TTL_SECONDS = 900;
const SEARCH_RESULT_TTL_MS = SEARCH_RESULT_TTL_SECONDS * 1000;

interface StoredSearchResult {
  search_id: string;
  domain: Domain;
  item_keys: string[];
  created_at: number;
}

const STORAGE_KEY = 'prism.mock.session.v2';

interface StoredEvent {
  event_id: string;
  action: 'watched' | 'save' | 'like' | 'skip' | 'undo';
  item_key?: string;
  target_event_id?: string;
  undone: boolean;
  state_version: number;
}

interface IdempotencyEntry {
  payloadHash: string;
  response: unknown;
}

interface PersistedMockState {
  state_version: number;
  snapshot_id: string | null;
  snapshot_seq: number;
  event_seq: number;
  search_seq?: number;
  filters: Filters;
  items: Item[];
  snapshots: Record<string, Item[]>;
  searches?: Record<string, StoredSearchResult>;
  events: Record<string, StoredEvent>;
  idempotency: Record<string, IdempotencyEntry>;
  /** Domain-scoped exclusion sets populated by active watched / skip events */
  excludedByKey: string[];
  savedKeys: string[];
  likedKeys: string[];
  displayLocale?: DisplayLocale;
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function stableHash(value: unknown): string {
  const normalize = (input: unknown): unknown => {
    if (Array.isArray(input)) {
      return input.map(normalize);
    }
    if (input !== null && typeof input === 'object') {
      const sorted: Record<string, unknown> = {};
      for (const key of Object.keys(input as Record<string, unknown>).sort()) {
        const v = (input as Record<string, unknown>)[key];
        if (v !== undefined) {
          sorted[key] = normalize(v);
        }
      }
      return sorted;
    }
    return input;
  };
  return JSON.stringify(normalize(value));
}

function createInitialState(): PersistedMockState {
  return {
    state_version: 0,
    snapshot_id: null,
    snapshot_seq: 0,
    event_seq: 0,
    search_seq: 0,
    filters: {
      domain: 'anime',
      themes: [],
    },
    items: [],
    snapshots: {},
    searches: {},
    events: {},
    idempotency: {},
    excludedByKey: [],
    savedKeys: [],
    likedKeys: [],
  };
}

function normalizeFilters(raw: Filters): Filters {
  const domain: Domain = raw.domain;
  const themes = Array.from(
    new Set(
      (raw.themes ?? [])
        .map((t) => t.trim())
        .filter((t) => t.length > 0),
    ),
  );
  const next: Filters = { domain, themes };
  if (domain === 'anime' && raw.max_episodes != null) {
    next.max_episodes = raw.max_episodes;
  }
  if (domain === 'movie' && raw.max_minutes != null) {
    next.max_minutes = raw.max_minutes;
  }
  return next;
}

function validateFilters(filters: Filters): void {
  if (filters.domain !== 'anime' && filters.domain !== 'movie') {
    throw new PrismApiError(422, 'INVALID_PARAMS', '不支持的频道类型');
  }
  if (!Array.isArray(filters.themes)) {
    throw new PrismApiError(422, 'INVALID_PARAMS', 'themes 必须是字符串列表');
  }
  if (filters.domain === 'anime' && filters.max_episodes != null) {
    if (!Number.isInteger(filters.max_episodes) || filters.max_episodes <= 0) {
      throw new PrismApiError(422, 'INVALID_PARAMS', 'max_episodes 必须为正整数');
    }
  }
  if (filters.domain === 'movie' && filters.max_minutes != null) {
    if (!Number.isInteger(filters.max_minutes) || filters.max_minutes <= 0) {
      throw new PrismApiError(422, 'INVALID_PARAMS', 'max_minutes 必须为正整数');
    }
  }
}

function runMockRecommend(filters: Filters, limit: number, excluded: ReadonlySet<string>): Item[] {
  const normalized = normalizeFilters(filters);
  const results = SYNTHETIC_CATALOG.filter((item) => {
    const itemDomain = item.item_key.split(':')[0];
    if (itemDomain !== normalized.domain) return false;
    if (excluded.has(item.item_key)) return false;

    if (normalized.themes.length > 0) {
      const hasAll = normalized.themes.every((theme) => item.evidence.includes(theme));
      if (!hasAll) return false;
    }

    if (normalized.domain === 'anime' && normalized.max_episodes != null) {
      if (item.episodes == null || item.episodes > normalized.max_episodes) {
        return false;
      }
    }

    if (normalized.domain === 'movie' && normalized.max_minutes != null) {
      if (item.minutes == null || item.minutes > normalized.max_minutes) {
        return false;
      }
    }

    return true;
  });

  // Stable sort: score desc, then item_key asc
  results.sort((a, b) => {
    if (b.score !== a.score) return b.score - a.score;
    return a.item_key.localeCompare(b.item_key);
  });

  // Deduplicate by item_key and slice to limit
  const seen = new Set<string>();
  const deduped: Item[] = [];
  for (const item of results) {
    if (seen.has(item.item_key)) continue;
    seen.add(item.item_key);
    deduped.push(clone(item));
    if (deduped.length >= limit) break;
  }
  return deduped;
}

function recomputeSetsFromEvents(state: PersistedMockState): void {
  const excluded = new Set<string>();
  const saved = new Set<string>();
  const liked = new Set<string>();
  for (const ev of Object.values(state.events)) {
    if (ev.undone || !ev.item_key) continue;
    if (ev.action === 'watched' || ev.action === 'skip') {
      excluded.add(ev.item_key);
    } else if (ev.action === 'save') {
      saved.add(ev.item_key);
    } else if (ev.action === 'like') {
      liked.add(ev.item_key);
    }
  }
  state.excludedByKey = Array.from(excluded);
  state.savedKeys = Array.from(saved);
  state.likedKeys = Array.from(liked);
}

/**
 * In-browser mock server faithfully implementing contracts/README.md & contracts/flow.json.
 * Note: Mock chat ONLY matches the scripted flow.json utterances (plus exact undo confirmation),
 * never performing ad-hoc client-side natural language understanding.
 */
export class PrismMockServer {
  private state: PersistedMockState;
  private faultMode: MockFaultMode = 'none';
  private delayMs = 260;
  private persistEnabled: boolean;

  constructor(options?: { persist?: boolean; delayMs?: number }) {
    this.persistEnabled = options?.persist ?? true;
    this.delayMs = options?.delayMs ?? 260;
    this.state = this.loadState();
  }

  private loadState(): PersistedMockState {
    if (!this.persistEnabled || typeof window === 'undefined') {
      return createInitialState();
    }
    try {
      const raw = window.sessionStorage.getItem(STORAGE_KEY);
      if (!raw) return createInitialState();
      const parsed = JSON.parse(raw) as PersistedMockState;
      if (typeof parsed?.state_version !== 'number') {
        return createInitialState();
      }
      return parsed;
    } catch {
      return createInitialState();
    }
  }

  private saveState(): void {
    if (!this.persistEnabled || typeof window === 'undefined') return;
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(this.state));
    } catch {
      // Ignore storage quota errors in restricted browsers.
    }
  }

  setFaultMode(mode: MockFaultMode): void {
    this.faultMode = mode;
  }

  getFaultMode(): MockFaultMode {
    return this.faultMode;
  }

  setDelayMs(ms: number): void {
    this.delayMs = ms;
  }

  reset(options?: { includeFeedback?: boolean }): SessionState {
    this.state = createInitialState();
    this.faultMode = 'none';
    this.saveState();
    return this.withOptionalFeedback(this.snapshotSessionState(), options?.includeFeedback);
  }

  getSavedKeys(): string[] {
    return [...this.state.savedKeys];
  }

  getLikedKeys(): string[] {
    return [...this.state.likedKeys];
  }

  getActiveEvents(): StoredEvent[] {
    return Object.values(this.state.events).map((ev) => ({ ...ev }));
  }

  private resolveItemTitle(itemKey: string): string {
    const match = SYNTHETIC_CATALOG.find((item) => item.item_key === itemKey);
    if (match) return match.title;
    const searchMatch = SYNTHETIC_SEARCH_ENTRIES.find((item) => item.item_key === itemKey);
    if (searchMatch) return searchMatch.title;
    for (const snap of Object.values(this.state.snapshots)) {
      const snapMatch = snap.find((item) => item.item_key === itemKey);
      if (snapMatch) return snapMatch.title;
    }
    return itemKey;
  }

  private buildServerFeedback(): ServerFeedbackState {
    const activeEvents: ActiveFeedbackEvent[] = Object.values(this.state.events)
      .filter(
        (ev): ev is StoredEvent & { action: DirectFeedbackAction; item_key: string } =>
          !ev.undone && ev.action !== 'undo' && Boolean(ev.item_key),
      )
      .map((ev) => ({
        event_id: ev.event_id,
        action: ev.action,
        item_key: ev.item_key,
        title: this.resolveItemTitle(ev.item_key),
        state_version: ev.state_version,
      }));

    return {
      saved_item_keys: [...this.state.savedKeys],
      liked_item_keys: [...this.state.likedKeys],
      active_events: activeEvents,
    };
  }

  private withOptionalFeedback<T extends SessionState>(
    response: T,
    includeFeedback?: boolean,
  ): T {
    if (!includeFeedback) {
      return response;
    }
    return {
      ...response,
      feedback: this.buildServerFeedback(),
    };
  }

  private snapshotSessionState(): SessionState {
    return clone({
      state_version: this.state.state_version,
      snapshot_id: this.state.snapshot_id,
      filters: this.state.filters,
      items: this.state.items,
    });
  }

  private async applyLatencyAndFault(options?: { allowEmpty?: boolean }): Promise<'empty' | null> {
    const mode = this.faultMode;
    // One-shot fault consumption for deterministic error/recovery testing,
    // except 'none' and 'empty' (we also reset one-shot faults so Retry succeeds naturally).
    const delay = mode === 'slow' ? 1400 : this.delayMs;
    if (delay > 0) {
      await new Promise((resolve) => setTimeout(resolve, delay));
    }

    if (mode === 'none') return null;

    if (mode === 'slow') {
      this.faultMode = 'none';
      return null;
    }

    if (mode === 'empty' && options?.allowEmpty) {
      this.faultMode = 'none';
      return 'empty';
    }

    this.faultMode = 'none';

    if (mode === 'stale_409') {
      throw new PrismApiError(409, 'STALE_STATE', '请刷新当前列表');
    }
    if (mode === 'idempotency_conflict_409') {
      throw new PrismApiError(
        409,
        'IDEMPOTENCY_CONFLICT',
        '同一请求标识携带了不同参数，请刷新后重新操作',
      );
    }
    if (mode === 'unavailable_503') {
      throw new PrismApiError(503, 'SERVICE_UNAVAILABLE', '模拟服务暂时不可用，请重试');
    }
    if (mode === 'not_found_404') {
      throw new PrismApiError(404, 'SNAPSHOT_NOT_FOUND', '当前快照不存在或已失效，请刷新会话');
    }
    if (mode === 'invalid_422') {
      throw new PrismApiError(422, 'INVALID_PARAMS', '请求参数不合法');
    }
    return null;
  }

  private checkIdempotency<T>(key: string, payload: unknown): T | null {
    const existing = this.state.idempotency[key];
    if (!existing) return null;
    const hash = stableHash(payload);
    if (existing.payloadHash !== hash) {
      throw new PrismApiError(
        409,
        'IDEMPOTENCY_CONFLICT',
        '同一请求标识携带了不同参数，请刷新后重试',
      );
    }
    return clone(existing.response) as T;
  }

  private recordIdempotency(key: string, payload: unknown, response: unknown): void {
    this.state.idempotency[key] = {
      payloadHash: stableHash(payload),
      response: clone(response),
    };
  }

  private assertVersion(expectedVersion: number): void {
    if (!Number.isInteger(expectedVersion) || expectedVersion < 0) {
      throw new PrismApiError(422, 'INVALID_PARAMS', 'state_version 必须为非负整数');
    }
    if (expectedVersion !== this.state.state_version) {
      throw new PrismApiError(409, 'STALE_STATE', '请刷新当前列表');
    }
  }

  private allocateSnapshot(items: Item[], preferredId?: string): string {
    this.state.snapshot_seq += 1;
    const id = preferredId && !this.state.snapshots[preferredId]
      ? preferredId
      : `s${this.state.snapshot_seq}`;
    this.state.snapshots[id] = clone(items);
    this.state.snapshot_id = id;
    return id;
  }

  private allocateEventId(preferredId?: string): string {
    this.state.event_seq += 1;
    if (preferredId && !this.state.events[preferredId]) {
      return preferredId;
    }
    return `e${this.state.event_seq}`;
  }

  async getSession(options?: { includeFeedback?: boolean }): Promise<SessionState> {
    await this.applyLatencyAndFault();
    return this.withOptionalFeedback(this.snapshotSessionState(), options?.includeFeedback);
  }

  async postChat(
    request: ChatRequest,
    options?: { includeFeedback?: boolean },
  ): Promise<ChatResponse> {
    if (!request.request_id || !request.request_id.trim()) {
      throw new PrismApiError(422, 'INVALID_PARAMS', '缺少 request_id');
    }
    if (!request.message || !request.message.trim()) {
      throw new PrismApiError(422, 'INVALID_PARAMS', '请输入要发送的内容');
    }

    // Rule: check idempotency replay BEFORE version check.
    const replay = this.checkIdempotency<ChatResponse>(`chat:${request.request_id}`, request);
    if (replay) {
      await this.applyLatencyAndFault();
      return this.withOptionalFeedback(replay, options?.includeFeedback);
    }

    const faultResult = await this.applyLatencyAndFault({ allowEmpty: true });
    this.assertVersion(request.state_version);

    if (request.snapshot_id !== null && !this.state.snapshots[request.snapshot_id]) {
      throw new PrismApiError(404, 'SNAPSHOT_NOT_FOUND', '快照不存在或不属于当前会话');
    }

    if (request.locale === 'zh-CN' || request.locale === 'en') {
      this.state.displayLocale = request.locale;
    }

    const trimmedMsg = request.message.trim();

    if (faultResult === 'empty') {
      const filters = normalizeFilters({
        domain: request.domain,
        themes: this.state.filters.themes,
      });
      this.state.state_version += 1;
      this.state.filters = filters;
      this.state.items = [];
      const snapshotId = this.allocateSnapshot([]);
      const response: ChatResponse = {
        state_version: this.state.state_version,
        snapshot_id: snapshotId,
        filters: clone(filters),
        items: [],
        reply: '当前条件下暂无匹配结果，你想放宽哪一条限制？',
      };
      this.recordIdempotency(`chat:${request.request_id}`, request, response);
      this.saveState();
      return this.withOptionalFeedback(clone(response), options?.includeFeedback);
    }

    // Match canonical scripted steps from contracts/flow.json
    const q1 = FLOW_STEPS[0];
    const q2 = FLOW_STEPS[1];
    const q3 = FLOW_STEPS[2];

    if (trimmedMsg === (q1.request as ChatRequest).message) {
      const q1Res = q1.response as ChatResponse;
      const filters = normalizeFilters(q1Res.filters);
      const excluded = new Set(this.state.excludedByKey);
      const items = runMockRecommend(filters, 10, excluded);
      this.state.state_version += 1;
      this.state.filters = filters;
      this.state.items = items;
      const snapshotId = this.allocateSnapshot(items, q1Res.snapshot_id ?? undefined);
      const response: ChatResponse = {
        state_version: this.state.state_version,
        snapshot_id: snapshotId,
        filters: clone(filters),
        items: clone(items),
        reply: items.length > 0 ? q1Res.reply : '当前条件下暂无匹配结果，你想放宽哪一条限制？',
      };
      this.recordIdempotency(`chat:${request.request_id}`, request, response);
      this.saveState();
      return this.withOptionalFeedback(clone(response), options?.includeFeedback);
    }

    if (trimmedMsg === (q2.request as ChatRequest).message) {
      const q2Res = q2.response as ChatResponse;
      const filters = normalizeFilters(q2Res.filters);
      const excluded = new Set(this.state.excludedByKey);
      const items = runMockRecommend(filters, 10, excluded);
      this.state.state_version += 1;
      this.state.filters = filters;
      this.state.items = items;
      const snapshotId = this.allocateSnapshot(items, q2Res.snapshot_id ?? undefined);
      const response: ChatResponse = {
        state_version: this.state.state_version,
        snapshot_id: snapshotId,
        filters: clone(filters),
        items: clone(items),
        reply:
          items.length === 2
            ? q2Res.reply
            : items.length > 0
              ? `找到${items.length}部电影。`
              : '当前条件下暂无匹配结果，你想放宽哪一条限制？',
      };
      this.recordIdempotency(`chat:${request.request_id}`, request, response);
      this.saveState();
      return this.withOptionalFeedback(clone(response), options?.includeFeedback);
    }

    if (trimmedMsg === (q3.request as ChatRequest).message) {
      const targetSnapshotId = request.snapshot_id;
      if (!targetSnapshotId || !this.state.snapshots[targetSnapshotId]) {
        throw new PrismApiError(404, 'SNAPSHOT_NOT_FOUND', '当前没有可引用的列表快照');
      }
      const snapshotItems = this.state.snapshots[targetSnapshotId];
      // Immutable snapshot 1-based ordinal resolution: "第二个" => index 1
      const targetItem = snapshotItems[1];
      if (!targetItem) {
        const clarification: ChatResponse = {
          ...this.snapshotSessionState(),
          reply: '当前列表中没有第 2 部作品，请先确认你要标记哪一部。',
        };
        this.recordIdempotency(`chat:${request.request_id}`, request, clarification);
        this.saveState();
        return this.withOptionalFeedback(clone(clarification), options?.includeFeedback);
      }

      const eventId = this.allocateEventId((q3.response as ChatResponse).event_id);
      this.state.events[eventId] = {
        event_id: eventId,
        action: 'watched',
        item_key: targetItem.item_key,
        undone: false,
        state_version: this.state.state_version + 1,
      };
      recomputeSetsFromEvents(this.state);

      const items = runMockRecommend(
        this.state.filters,
        10,
        new Set(this.state.excludedByKey),
      );
      this.state.state_version += 1;
      this.state.items = items;
      const snapshotId = this.allocateSnapshot(items, (q3.response as ChatResponse).snapshot_id ?? undefined);

      const response: ChatResponse = {
        state_version: this.state.state_version,
        snapshot_id: snapshotId,
        filters: clone(this.state.filters),
        items: clone(items),
        reply: (q3.response as ChatResponse).reply,
        event_id: eventId,
      };
      this.recordIdempotency(`chat:${request.request_id}`, request, response);
      this.saveState();
      return this.withOptionalFeedback(clone(response), options?.includeFeedback);
    }

    // Clarification fallback: per architecture & kickoff rules,
    // frontend mock does NOT parse arbitrary NL and clarification does NOT increment state_version.
    const clarification: ChatResponse = {
      ...this.snapshotSessionState(),
      reply:
        '当前为模拟演示模式（基于 contracts/flow.json），不执行本地自然语言解析。可使用下方快捷指令体验完整跨频道流程，或使用左侧筛选项直接切换。',
    };
    this.recordIdempotency(`chat:${request.request_id}`, request, clarification);
    this.saveState();
    return this.withOptionalFeedback(clone(clarification), options?.includeFeedback);
  }

  async postRecommend(
    request: RecommendRequest,
    options?: { includeFeedback?: boolean },
  ): Promise<SessionState> {
    if (!request.request_id || !request.request_id.trim()) {
      throw new PrismApiError(422, 'INVALID_PARAMS', '缺少 request_id');
    }
    if (!Number.isInteger(request.limit) || request.limit < 1 || request.limit > 50) {
      throw new PrismApiError(422, 'INVALID_PARAMS', 'limit 必须在 1 到 50 之间');
    }
    validateFilters(request.filters);

    const replay = this.checkIdempotency<SessionState>(
      `recommend:${request.request_id}`,
      request,
    );
    if (replay) {
      await this.applyLatencyAndFault();
      return this.withOptionalFeedback(replay, options?.includeFeedback);
    }

    const faultResult = await this.applyLatencyAndFault({ allowEmpty: true });
    this.assertVersion(request.state_version);

    if (request.locale === 'zh-CN' || request.locale === 'en') {
      this.state.displayLocale = request.locale;
    }

    const filters = normalizeFilters(request.filters);
    const items =
      faultResult === 'empty'
        ? []
        : runMockRecommend(filters, request.limit, new Set(this.state.excludedByKey));

    this.state.state_version += 1;
    this.state.filters = filters;
    this.state.items = items;
    const preferredSnapshot = request.request_id === 'q4' ? 's5' : undefined;
    const snapshotId = this.allocateSnapshot(items, preferredSnapshot);

    const response: SessionState = {
      state_version: this.state.state_version,
      snapshot_id: snapshotId,
      filters: clone(filters),
      items: clone(items),
      ...(this.state.displayLocale
        ? { display: { locale: this.state.displayLocale, policy: SUPPORTED_DISPLAY_POLICY } }
        : {}),
    };
    this.recordIdempotency(`recommend:${request.request_id}`, request, response);
    this.saveState();
    return this.withOptionalFeedback(clone(response), options?.includeFeedback);
  }

  async postFeedback(
    request: FeedbackRequest,
    options?: { includeFeedback?: boolean },
  ): Promise<FeedbackResponse> {
    if (!request.event_id || !request.event_id.trim()) {
      throw new PrismApiError(422, 'INVALID_PARAMS', '缺少 event_id');
    }

    // Rule: idempotency check runs BEFORE state_version check.
    // Re-sending the same event_id with the same payload returns the exact original response
    // and never deletes the next card.
    const replay = this.checkIdempotency<FeedbackResponse>(
      `feedback:${request.event_id}`,
      request,
    );
    if (replay) {
      await this.applyLatencyAndFault();
      return this.withOptionalFeedback(replay, options?.includeFeedback);
    }

    await this.applyLatencyAndFault();
    this.assertVersion(request.state_version);

    if (request.action === 'undo') {
      const target = this.state.events[request.target_event_id];
      if (!target || target.undone || target.action === 'undo') {
        throw new PrismApiError(404, 'EVENT_NOT_FOUND', '找不到可撤销的有效事件');
      }
      target.undone = true;
      recomputeSetsFromEvents(this.state);

      const newVersion = this.state.state_version + 1;
      this.state.events[request.event_id] = {
        event_id: request.event_id,
        action: 'undo',
        target_event_id: request.target_event_id,
        undone: false,
        state_version: newVersion,
      };
      // Advance event_seq so generated IDs won't collide with explicit ones
      this.state.event_seq = Math.max(this.state.event_seq, this.parseNumericSuffix(request.event_id));

      const items = runMockRecommend(
        this.state.filters,
        10,
        new Set(this.state.excludedByKey),
      );
      this.state.state_version = newVersion;
      this.state.items = items;
      const preferredSnapshot = request.event_id === 'e2' ? 's4' : undefined;
      const snapshotId = this.allocateSnapshot(items, preferredSnapshot);

      const response: FeedbackResponse = {
        state_version: this.state.state_version,
        snapshot_id: snapshotId,
        filters: clone(this.state.filters),
        items: clone(items),
        event_id: request.event_id,
      };
      this.recordIdempotency(`feedback:${request.event_id}`, request, response);
      this.saveState();
      return this.withOptionalFeedback(clone(response), options?.includeFeedback);
    }

    // Direct item feedback: validate source (search_id OR snapshot_id, never both)
    if ('search_id' in request) {
      if ('snapshot_id' in request && (request as { snapshot_id?: string }).snapshot_id) {
        throw new PrismApiError(422, 'INVALID_PARAMS', '搜索喜欢不能同时携带 snapshot_id');
      }
      if (request.action !== 'like') {
        throw new PrismApiError(422, 'INVALID_PARAMS', '搜索结果首期仅支持 like 操作');
      }
      const searchRecord = this.state.searches?.[request.search_id];
      if (!searchRecord) {
        throw new PrismApiError(404, 'SEARCH_NOT_FOUND', '搜索结果凭据不存在或已失效');
      }
      if (Date.now() - searchRecord.created_at > SEARCH_RESULT_TTL_MS) {
        throw new PrismApiError(404, 'SEARCH_EXPIRED', '搜索结果已过期，请重新搜索');
      }
      if (!searchRecord.item_keys.includes(request.item_key)) {
        throw new PrismApiError(422, 'INVALID_PARAMS', '作品不在指定搜索结果中');
      }
    } else {
      const snapshot = this.state.snapshots[request.snapshot_id];
      if (!snapshot) {
        throw new PrismApiError(404, 'SNAPSHOT_NOT_FOUND', '快照不存在或不属于当前会话');
      }
      const found = snapshot.find((item) => item.item_key === request.item_key);
      if (!found) {
        throw new PrismApiError(422, 'INVALID_PARAMS', '作品不在指定快照中');
      }
    }

    const newVersion = this.state.state_version + 1;
    this.state.events[request.event_id] = {
      event_id: request.event_id,
      action: request.action,
      item_key: request.item_key,
      undone: false,
      state_version: newVersion,
    };
    this.state.event_seq = Math.max(this.state.event_seq, this.parseNumericSuffix(request.event_id));
    recomputeSetsFromEvents(this.state);

    const items = runMockRecommend(
      this.state.filters,
      10,
      new Set(this.state.excludedByKey),
    );
    this.state.state_version = newVersion;
    this.state.items = items;
    const snapshotId = this.allocateSnapshot(items);

    const response: FeedbackResponse = {
      state_version: this.state.state_version,
      snapshot_id: snapshotId,
      filters: clone(this.state.filters),
      items: clone(items),
      event_id: request.event_id,
    };
    this.recordIdempotency(`feedback:${request.event_id}`, request, response);
    this.saveState();
    return this.withOptionalFeedback(clone(response), options?.includeFeedback);
  }

  async postSearch(request: SearchRequest): Promise<SearchResponse> {
    await this.applyLatencyAndFault();
    const includeFacets = request.refine !== undefined && request.refine !== null;
    const q = (request.query ?? '').trim().toLowerCase();
    if (!q) {
      return {
        search_id: null,
        expires_in: null,
        items: [],
        next_cursor: null,
        ...(includeFacets ? { facets: { themes: [], years: [], total: 0 } } : {}),
      };
    }
    const limit = Math.min(Math.max(1, request.limit ?? 10), 20);
    const offset = request.cursor ? Number.parseInt(request.cursor, 10) || 0 : 0;

    const baseMatches: Array<{ entry: MockSearchEntry; rank: number; displayTitle: string }> = [];
    for (const entry of SYNTHETIC_SEARCH_ENTRIES) {
      if (entry.domain !== request.domain) continue;
      const zh = (entry.title_zh_cn ?? '').trim();
      const en = (entry.title_en ?? '').trim();
      const localized = request.locale === 'en' ? en || zh : zh || en;
      const zhLower = zh.toLowerCase();
      const enLower = en.toLowerCase();
      let rank = 99;
      if (zhLower === q || enLower === q) rank = 0;
      else if (zhLower.startsWith(q) || enLower.startsWith(q)) rank = 1;
      else if (zhLower.includes(q) || enLower.includes(q)) rank = 2;
      if (rank < 99) {
        baseMatches.push({ entry, rank, displayTitle: localized });
      }
    }

    // Build facets from the FULL matched set before applying refine/pagination.
    const facetThemes = Array.from(
      new Set(baseMatches.flatMap((m) => [...(m.entry.genres ?? []), ...(m.entry.evidence ?? [])])),
    );
    const facetYears = Array.from(
      new Set(
        baseMatches
          .map((m) => m.entry.release_year)
          .filter((y): y is number => typeof y === 'number'),
      ),
    ).sort((a, b) => b - a);

    // Apply optional refine against the FULL matched set BEFORE pagination.
    const refine = request.refine ?? undefined;
    const filtered = baseMatches.filter(({ entry }) => {
      if (refine?.theme) {
        const entryTags = new Set([...(entry.genres ?? []), ...(entry.evidence ?? [])]);
        if (!entryTags.has(refine.theme)) return false;
      }
      if (refine?.year != null && entry.release_year !== refine.year) {
        return false;
      }
      if (refine?.max_length != null) {
        const len = request.domain === 'movie' ? entry.minutes : entry.episodes;
        if (len == null || len > refine.max_length) return false;
      }
      return true;
    });

    filtered.sort((a, b) => {
      if (a.rank !== b.rank) return a.rank - b.rank;
      return a.entry.item_key.localeCompare(b.entry.item_key);
    });

    const sliced = filtered.slice(offset, offset + limit);
    if (sliced.length === 0) {
      return {
        search_id: null,
        expires_in: null,
        items: [],
        next_cursor: null,
        ...(includeFacets
          ? { facets: { themes: facetThemes, years: facetYears, total: filtered.length } }
          : {}),
      };
    }

    const nextOffset = offset + sliced.length;
    const nextCursor = nextOffset < filtered.length ? String(nextOffset) : null;

    this.state.search_seq = (this.state.search_seq ?? 0) + 1;
    const searchId = `srch-${this.state.search_seq}`;
    this.state.searches = this.state.searches ?? {};
    this.state.searches[searchId] = {
      search_id: searchId,
      domain: request.domain,
      item_keys: sliced.map((s) => s.entry.item_key),
      created_at: Date.now(),
    };
    this.saveState();

    // Note: search NEVER mutates state_version, snapshot_id, filters, items, or preferences.
    return {
      search_id: searchId,
      expires_in: SEARCH_RESULT_TTL_SECONDS,
      ...(includeFacets
        ? { facets: { themes: facetThemes, years: facetYears, total: filtered.length } }
        : {}),
      items: sliced.map(({ entry, displayTitle }) => ({
        item_key: entry.item_key,
        title: displayTitle,
        release_year: entry.release_year ?? null,
        minutes: entry.domain === 'movie' ? (entry.minutes ?? null) : undefined,
        episodes: entry.domain === 'anime' ? (entry.episodes ?? null) : undefined,
        genres: entry.genres ? [...entry.genres] : [],
        evidence: entry.evidence ? [...entry.evidence] : [],
        poster_url: entry.poster_url ?? null,
      })),
      next_cursor: nextCursor,
    };
  }

  async postExplanations(
    request: ExplanationRequest,
    options?: { include?: ExplanationInclude[] },
  ): Promise<ExplanationResponse> {
    await this.applyLatencyAndFault();
    const include = options?.include ?? [];
    const wantComparison = include.includes('comparison');
    const wantProse = include.includes('prose');
    if (!this.state.snapshots[request.snapshot_id]) {
      throw new PrismApiError(404, 'SNAPSHOT_NOT_FOUND', '快照不存在或不属于当前会话');
    }
    if (request.snapshot_id !== this.state.snapshot_id) {
      throw new PrismApiError(409, 'STALE_STATE', '请刷新当前列表');
    }
    const snapshot = this.state.snapshots[request.snapshot_id];
    const item = snapshot.find((it) => it.item_key === request.item_key);
    if (!item) {
      throw new PrismApiError(422, 'INVALID_REQUEST', '作品不在指定快照中');
    }

    const locale = this.state.displayLocale ?? 'zh-CN';
    const reasons: ExplanationReason[] = [];
    const activeLikes = this.state.likedKeys
      .map((k) => SYNTHETIC_SEARCH_ENTRIES.find((s) => s.item_key === k))
      .filter((s): s is MockSearchEntry => Boolean(s));

    for (const liked of activeLikes) {
      const shared = (item.evidence ?? []).filter((tag) => liked.evidence?.includes(tag));
      if (shared.length > 0 && liked.item_key !== item.item_key) {
        const refName =
          locale === 'en'
            ? liked.title_en || liked.title_zh_cn || liked.title
            : liked.title_zh_cn || liked.title;
        const evList: ExplanationEvidenceField[] = [
          { field: 'genres', values: shared },
        ];
        if (
          item.minutes != null &&
          liked.minutes != null &&
          Math.abs(item.minutes - liked.minutes) <= 10
        ) {
          evList.push({ field: 'minutes', values: [item.minutes, liked.minutes] });
        }
        let comparison: ExplanationComparison | undefined;
        if (wantComparison && item.item_key.startsWith('movie:')) {
          const pickTags = new Set(item.evidence ?? []);
          const likedTags = new Set(liked.evidence ?? []);
          comparison = {
            pick_only: [...pickTags].filter((t) => !likedTags.has(t)),
            liked_only: [...likedTags].filter((t) => !pickTags.has(t)),
            minutes_delta:
              item.minutes != null && liked.minutes != null
                ? item.minutes - liked.minutes
                : null,
          };
        }
        reasons.push({
          kind: 'preference',
          reference: { item_key: liked.item_key, title: refName },
          evidence: evList,
          ...(comparison ? { comparison } : {}),
        });
        break;
      }
    }

    if (this.state.filters.themes.length > 0) {
      const matched = this.state.filters.themes.filter((t) => item.evidence.includes(t));
      if (matched.length > 0) {
        reasons.push({
          kind: 'filters',
          reference: null,
          evidence: [{ field: 'themes', values: matched }],
        });
      }
    }

    if (reasons.length === 0) {
      reasons.push({
        kind: 'exploration',
        reference: null,
        evidence:
          item.evidence.length > 0
            ? [{ field: 'genres', values: [...item.evidence] }]
            : [],
      });
    }

    const category =
      reasons[0].kind === 'preference'
        ? 'preference'
        : reasons[0].kind === 'filters'
          ? 'filters'
          : reasons[0].kind === 'exploration'
            ? 'exploration'
            : 'none';

    let prose: ExplanationProse | undefined;
    if (wantProse) {
      const rankingText =
        reasons[0].kind === 'preference' && reasons[0].reference
          ? locale === 'en'
            ? `Ranked because it shares verified tags with "${reasons[0].reference.title}".`
            : `因为与你喜欢的《${reasons[0].reference.title}》具有共同标签而出现在列表中。`
          : reasons[0].kind === 'filters'
            ? locale === 'en'
              ? 'Ranked because it matches your active filter conditions.'
              : '因为符合你当前的筛选条件而出现在列表中。'
            : locale === 'en'
              ? 'Shown as catalog exploration based on available tags.'
              : '按现有标签作为目录探索展示。';
      const viewing =
        item.minutes != null || item.episodes != null
          ? {
              text:
                locale === 'en'
                  ? item.minutes != null
                    ? `Runtime is ${item.minutes} min (template note from item facts; not used in ranking).`
                    : `Total ${item.episodes} episodes (template note from item facts; not used in ranking).`
                  : item.minutes != null
                    ? `片长 ${item.minutes} 分钟（基于作品资料生成的模板说明，未参与排序）。`
                    : `共 ${item.episodes} 集（基于作品资料生成的模板说明，未参与排序）。`,
              source: 'template' as const,
            }
          : null;
      prose = { ranking: rankingText, viewing, version: 'voice-1' };
    }

    return {
      snapshot_id: request.snapshot_id,
      item_key: request.item_key,
      category,
      reasons,
      ...(prose ? { prose } : {}),
    };
  }

  private parseNumericSuffix(id: string): number {
    const match = /^e(\d+)$/.exec(id);
    return match ? Number(match[1]) : 0;
  }
}
