import type {
  ApiErrorBody,
  ChatRequest,
  ChatResponse,
  FeedbackRequest,
  FeedbackResponse,
  MockFaultMode,
  RecommendRequest,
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
}

/**
 * Single API client for Prism /api/v2.
 * All UI requests flow exclusively through this class.
 *
 * Guarantees:
 * - Strictly honors contracts/README.md endpoint paths and payloads.
 * - Never sends model credentials or direct Gemini requests.
 * - Tracks highest accepted state_version and flags stale responses so callers ignore them.
 */
export class PrismApiClient {
  readonly mode: ClientMode;
  private readonly baseUrl: string;
  private readonly mockServer: PrismMockServer;
  private lastAcceptedVersion = -1;

  constructor(options?: PrismClientOptions) {
    this.mode = options?.mode ?? 'mock';
    this.baseUrl = options?.baseUrl ?? '/api/v2';
    this.mockServer = options?.mockServer ?? new PrismMockServer();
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
    const fresh = this.mockServer.reset();
    this.lastAcceptedVersion = fresh.state_version;
    return fresh;
  }

  syncVersionFloor(version: number): void {
    this.lastAcceptedVersion = version;
  }

  getLastAcceptedVersion(): number {
    return this.lastAcceptedVersion;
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

  async getSession(): Promise<ClientCallResult<SessionState>> {
    const data =
      this.mode === 'mock'
        ? await this.mockServer.getSession()
        : await this.requestJson<SessionState>('/session', { method: 'GET' });
    // GET /session is authoritative refresh; reset floor to server truth.
    return this.evaluateFreshness(data, true);
  }

  async chat(payload: ChatRequest): Promise<ClientCallResult<ChatResponse>> {
    const data =
      this.mode === 'mock'
        ? await this.mockServer.postChat(payload)
        : await this.requestJson<ChatResponse>('/chat', {
            method: 'POST',
            body: JSON.stringify(payload),
          });
    return this.evaluateFreshness(data);
  }

  async recommend(payload: RecommendRequest): Promise<ClientCallResult<SessionState>> {
    const data =
      this.mode === 'mock'
        ? await this.mockServer.postRecommend(payload)
        : await this.requestJson<SessionState>('/recommend', {
            method: 'POST',
            body: JSON.stringify(payload),
          });
    return this.evaluateFreshness(data);
  }

  async feedback(payload: FeedbackRequest): Promise<ClientCallResult<FeedbackResponse>> {
    const data =
      this.mode === 'mock'
        ? await this.mockServer.postFeedback(payload)
        : await this.requestJson<FeedbackResponse>('/feedback', {
            method: 'POST',
            body: JSON.stringify(payload),
          });
    return this.evaluateFreshness(data);
  }
}

export const defaultPrismClient = new PrismApiClient({
  mode: import.meta.env.VITE_PRISM_API_MODE === 'http' ? 'http' : 'mock',
  baseUrl: '/api/v2',
});
