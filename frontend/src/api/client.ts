import type {
  ApiErrorBody,
  ChatRequest,
  ChatResponse,
  ChatVisibilityRequest,
  ChatVisibilityResponse,
  ExplanationInclude,
  ExplanationRequest,
  ExplanationResponse,
  FeedbackRequest,
  FeedbackResponse,
  MockFaultMode,
  RecommendRequest,
  SearchRefinement,
  SearchRequest,
  SearchResponse,
  SessionState,
} from '../types/contract';
import { PrismApiError } from '../types/contract';
import { PrismMockServer } from '../mocks/mockServer';

function normalizeWireRefine(
  refine: SearchRefinement | null | undefined,
): SearchRefinement | undefined {
  if (refine === undefined || refine === null) return undefined;
  const out: SearchRefinement = {};
  if (typeof refine.theme === 'string' && refine.theme.trim()) {
    out.theme = refine.theme.trim();
  }
  if (typeof refine.year === 'number' && Number.isInteger(refine.year) && refine.year > 0) {
    out.year = refine.year;
  }
  if (
    typeof refine.max_length === 'number' &&
    Number.isInteger(refine.max_length) &&
    refine.max_length > 0
  ) {
    out.max_length = refine.max_length;
  }
  return out;
}

export type ClientMode = 'mock' | 'http';

export interface ClientCallResult<T> {
  data: T;
  /** True when the response's state_version is strictly older than the last accepted version. */
  staleIgnored: boolean;
}

export interface PrismClientOptions {
  mode?: ClientMode;
  baseUrl?: string;
  mockServer?: PrismMockServer;
  /** Whether to append ?include=feedback on all four v2 endpoints (defaults to true). */
  includeFeedback?: boolean;
}

/**
 * Single API client for Prism /api/v2.
 * All UI requests flow exclusively through this class.
 *
 * Guarantees:
 * - Strictly honors contracts/README.md endpoint paths and payloads.
 * - Requests ?include=feedback on all four endpoints by default.
 * - Never sends model credentials or direct Gemini requests.
 * - Tracks highest accepted state_version and flags stale responses so callers ignore them.
 */
export class PrismApiClient {
  readonly mode: ClientMode;
  private readonly baseUrl: string;
  private readonly mockServer: PrismMockServer;
  private readonly includeFeedback: boolean;
  private lastAcceptedVersion = -1;

  constructor(options?: PrismClientOptions) {
    this.mode = options?.mode ?? 'mock';
    this.baseUrl = options?.baseUrl ?? '/api/v2';
    this.mockServer = options?.mockServer ?? new PrismMockServer();
    this.includeFeedback = options?.includeFeedback ?? true;
  }

  getMockServer(): PrismMockServer {
    return this.mockServer;
  }

  setMockFault(mode: MockFaultMode): void {
    this.mockServer.setFaultMode(mode);
  }

  getMockFault(): MockFaultMode {
    return this.mockServer.getFaultMode();
  }

  resetMockSession(): SessionState {
    const fresh = this.mockServer.reset({ includeFeedback: this.includeFeedback });
    this.lastAcceptedVersion = fresh.state_version;
    return fresh;
  }

  syncVersionFloor(version: number): void {
    this.lastAcceptedVersion = version;
  }

  getLastAcceptedVersion(): number {
    return this.lastAcceptedVersion;
  }

  private buildPath(path: string, includeFeedback = this.includeFeedback): string {
    return includeFeedback ? `${path}?include=feedback` : path;
  }

  private evaluateFreshness<T extends SessionState>(
    response: T,
    allowReset = false,
  ): ClientCallResult<T> {
    if (!allowReset && response.state_version < this.lastAcceptedVersion) {
      return { data: response, staleIgnored: true };
    }
    this.lastAcceptedVersion = response.state_version;
    return { data: response, staleIgnored: false };
  }

  /**
   * Whether liking directly from search results (via search_id) is supported.
   * Aligned with Phase 4 backend (72299b4): enabled in both mock and http modes.
   * Real HTTP requests require a non-null server-issued `search_id` and never send `snapshot_id`.
   */
  get canLikeFromSearch(): boolean {
    return true;
  }

  private async requestJson<T>(path: string, init?: RequestInit): Promise<T> {
    let res: Response;
    try {
      res = await fetch(`${this.baseUrl}${path}`, {
        headers: {
          'Content-Type': 'application/json',
          ...(init?.headers ?? {}),
        },
        ...init,
      });
    } catch (err) {
      if (err instanceof Error && err.name === 'AbortError') {
        throw err;
      }
      throw new PrismApiError(0, 'NETWORK_ERROR', '网络连接失败，请稍后重试');
    }

    const body = (await res.json().catch(() => null)) as T | ApiErrorBody | null;
    if (!res.ok) {
      const apiErr = (body as ApiErrorBody | null)?.error;
      throw new PrismApiError(
        res.status,
        apiErr?.code ?? `HTTP_${res.status}`,
        apiErr?.message ?? `请求失败（${res.status}）`,
      );
    }
    if (body === null) {
      throw new PrismApiError(res.status, 'INVALID_RESPONSE', '服务端返回了空响应');
    }
    return body as T;
  }

  async getSession(options?: {
    includeFeedback?: boolean;
  }): Promise<ClientCallResult<SessionState>> {
    const includeFeedback = options?.includeFeedback ?? this.includeFeedback;
    const data =
      this.mode === 'mock'
        ? await this.mockServer.getSession({ includeFeedback })
        : await this.requestJson<SessionState>(this.buildPath('/session', includeFeedback), {
            method: 'GET',
          });
    // GET /session is authoritative refresh; reset floor to server truth.
    return this.evaluateFreshness(data, true);
  }

  async chat(
    payload: ChatRequest,
    options?: { includeFeedback?: boolean; signal?: AbortSignal },
  ): Promise<ClientCallResult<ChatResponse>> {
    const includeFeedback = options?.includeFeedback ?? this.includeFeedback;
    const data =
      this.mode === 'mock'
        ? await this.mockServer.postChat(payload, { includeFeedback })
        : await this.requestJson<ChatResponse>(this.buildPath('/chat', includeFeedback), {
            method: 'POST',
            body: JSON.stringify(payload),
            signal: options?.signal,
          });
    return this.evaluateFreshness(data);
  }

  async recommend(
    payload: RecommendRequest,
    options?: { includeFeedback?: boolean },
  ): Promise<ClientCallResult<SessionState>> {
    const includeFeedback = options?.includeFeedback ?? this.includeFeedback;
    const data =
      this.mode === 'mock'
        ? await this.mockServer.postRecommend(payload, { includeFeedback })
        : await this.requestJson<SessionState>(this.buildPath('/recommend', includeFeedback), {
            method: 'POST',
            body: JSON.stringify(payload),
          });
    return this.evaluateFreshness(data);
  }

  async feedback(
    payload: FeedbackRequest,
    options?: { includeFeedback?: boolean },
  ): Promise<ClientCallResult<FeedbackResponse>> {
    const includeFeedback = options?.includeFeedback ?? this.includeFeedback;
    const data =
      this.mode === 'mock'
        ? await this.mockServer.postFeedback(payload, { includeFeedback })
        : await this.requestJson<FeedbackResponse>(this.buildPath('/feedback', includeFeedback), {
            method: 'POST',
            body: JSON.stringify(payload),
          });
    return this.evaluateFreshness(data);
  }

  /**
   * Full-catalog bilingual title search (POST /api/v2/search).
   * Sends optional `refine` (`{}` requests facets) in BOTH mock and HTTP modes.
   * Does not modify session state.
   */
  async search(
    payload: SearchRequest,
    options?: { signal?: AbortSignal },
  ): Promise<SearchResponse> {
    const wireRefine = normalizeWireRefine(payload.refine);
    const normalized: SearchRequest = {
      query: payload.query,
      domain: payload.domain,
      locale: payload.locale,
      limit: Math.min(Math.max(1, payload.limit ?? 10), 20),
      cursor: payload.cursor ?? null,
      ...(wireRefine !== undefined ? { refine: wireRefine } : {}),
    };
    if (this.mode === 'mock') {
      return this.mockServer.postSearch(normalized);
    }
    return this.requestJson<SearchResponse>('/search', {
      method: 'POST',
      body: JSON.stringify(normalized),
      signal: options?.signal,
    });
  }

  /**
   * On-demand grounded explanation lookup (POST /api/v2/explanations).
   * Strictly sends ONLY snapshot_id and item_key in body (extra fields return 422).
   * Optional query flags: `?include=comparison` and/or `?include=prose`.
   */
  async explanations(
    payload: ExplanationRequest,
    options?: { signal?: AbortSignal; include?: ExplanationInclude[]; timeoutMs?: number },
  ): Promise<ExplanationResponse> {
    const wire: ExplanationRequest = {
      snapshot_id: payload.snapshot_id,
      item_key: payload.item_key,
    };
    const include = options?.include ?? [];
    if (this.mode === 'mock') {
      return this.mockServer.postExplanations(wire, { include });
    }
    const params = new URLSearchParams();
    for (const flag of include) {
      params.append('include', flag);
    }
    const path = params.toString() ? `/explanations?${params.toString()}` : '/explanations';

    const timeoutMs = options?.timeoutMs;
    if (timeoutMs && timeoutMs > 0) {
      const controller = new AbortController();
      const onExternalAbort = () => controller.abort();
      if (options?.signal?.aborted) {
        controller.abort();
      } else {
        options?.signal?.addEventListener('abort', onExternalAbort, { once: true });
      }
      const timer = globalThis.setTimeout(() => controller.abort(), timeoutMs);
      try {
        return await this.requestJson<ExplanationResponse>(path, {
          method: 'POST',
          body: JSON.stringify(wire),
          signal: controller.signal,
        });
      } finally {
        globalThis.clearTimeout(timer);
        options?.signal?.removeEventListener('abort', onExternalAbort);
      }
    }

    return this.requestJson<ExplanationResponse>(path, {
      method: 'POST',
      body: JSON.stringify(wire),
      signal: options?.signal,
    });
  }

  /**
   * Draft local-only read-only batch check for historical assistant reply visibility.
   * POST /api/v2/chat/visibility with 1–50 unique request_ids, `cache: 'no-store'`.
   * Opt-in via VITE_ENABLE_CHAT_VISIBILITY_CHECK=true; never triggers writes/recommend/replay.
   */
  async checkChatVisibility(
    requestIds: string[],
    options?: { signal?: AbortSignal },
  ): Promise<ChatVisibilityResponse> {
    const unique = Array.from(
      new Set(requestIds.map((id) => id.trim()).filter(Boolean)),
    ).slice(0, 50);
    if (unique.length === 0) {
      return { visible_request_ids: [] };
    }
    if (this.mode === 'mock') {
      return { visible_request_ids: unique };
    }
    const wire: ChatVisibilityRequest = { request_ids: unique };
    return this.requestJson<ChatVisibilityResponse>('/chat/visibility', {
      method: 'POST',
      body: JSON.stringify(wire),
      cache: 'no-store',
      signal: options?.signal,
    });
  }
}

export const defaultPrismClient = new PrismApiClient({
  mode: import.meta.env.VITE_PRISM_API_MODE === 'http' ? 'http' : 'mock',
  baseUrl: '/api/v2',
  includeFeedback: true,
});
