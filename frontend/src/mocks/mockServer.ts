import type {
  ActiveFeedbackEvent,
  ChatRequest,
  ChatResponse,
  DirectFeedbackAction,
  Domain,
  FeedbackRequest,
  FeedbackResponse,
  Filters,
  Item,
  MockFaultMode,
  RecommendRequest,
  ServerFeedbackState,
  SessionState,
} from '../types/contract';
import { PrismApiError } from '../types/contract';
import { FLOW_STEPS, SYNTHETIC_CATALOG } from './flowData';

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
  filters: Filters;
  items: Item[];
  snapshots: Record<string, Item[]>;
  events: Record<string, StoredEvent>;
  idempotency: Record<string, IdempotencyEntry>;
  /** Domain-scoped exclusion sets populated by active watched / skip events */
  excludedByKey: string[];
  savedKeys: string[];
  likedKeys: string[];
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
    filters: {
      domain: 'anime',
      themes: [],
    },
    items: [],
    snapshots: {},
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

    // Direct item feedback: validate snapshot ownership & item presence in immutable snapshot
    const snapshot = this.state.snapshots[request.snapshot_id];
    if (!snapshot) {
      throw new PrismApiError(404, 'SNAPSHOT_NOT_FOUND', '快照不存在或不属于当前会话');
    }
    const found = snapshot.find((item) => item.item_key === request.item_key);
    if (!found) {
      throw new PrismApiError(422, 'INVALID_PARAMS', '作品不在指定快照中');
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

  private parseNumericSuffix(id: string): number {
    const match = /^e(\d+)$/.exec(id);
    return match ? Number(match[1]) : 0;
  }
}
