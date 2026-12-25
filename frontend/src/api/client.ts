import type {
  ApiErrorBody,
  ChatRequest,
  ChatResponse,
  ExplanationRequest,
  ExplanationResponse,
  FeedbackRequest,
  FeedbackResponse,
  MockFaultMode,
  RecommendRequest,
  SearchRequest,
  SearchResponse,
  SessionState,
} from '../types/contract';
import { PrismApiError } from '../types/contract';
import { PrismMockServer } from '../mocks/mockServer';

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
   * Phase 4 rule: disabled in HTTP mode until backend contract is implemented.
   */
  get canLikeFromSearch(): boolean {
    return this.mode === 'mock';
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
    } catch {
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
    options?: { includeFeedback?: boolean },
  ): Promise<ClientCallResult<ChatResponse>> {
    const includeFeedback = options?.includeFeedback ?? this.includeFeedback;
    const data =
      this.mode === 'mock'
        ? await this.mockServer.postChat(payload, { includeFeedback })
        : await this.requestJson<ChatResponse>(this.buildPath('/chat', includeFeedback), {
            method: 'POST',
            body: JSON.stringify(payload),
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
   * Full-catalog bilingual title search (proposed Phase 4 endpoint: POST /api/v2/search).
   * Does not modify session state_version, snapshot_id, filters, or preferences.
   */
  async search(
    payload: SearchRequest,
    options?: { signal?: AbortSignal },
  ): Promise<SearchResponse> {
    if (this.mode === 'mock') {
      return this.mockServer.postSearch(payload);
    }
    return this.requestJson<SearchResponse>('/search', {
      method: 'POST',
      body: JSON.stringify(payload),
      signal: options?.signal,
    });
  }

  /**
   * On-demand grounded explanation lookup (proposed Phase 4 endpoint: POST /api/v2/explanations).
   */
  async explanations(
    payload: ExplanationRequest,
    options?: { signal?: AbortSignal },
  ): Promise<ExplanationResponse> {
    if (this.mode === 'mock') {
      return this.mockServer.postExplanations(payload);
    }
    return this.requestJson<ExplanationResponse>('/explanations', {
      method: 'POST',
      body: JSON.stringify(payload),
      signal: options?.signal,
    });
  }
}

export const defaultPrismClient = new PrismApiClient({
  mode: import.meta.env.VITE_PRISM_API_MODE === 'http' ? 'http' : 'mock',
  baseUrl: '/api/v2',
  includeFeedback: true,
});
