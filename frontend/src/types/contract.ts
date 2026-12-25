/**
 * Prism v2 API contract types.
 * Strictly mirrors contracts/README.md and contracts/flow.json.
 * Do not add invented server fields here.
 */

export type Domain = 'anime' | 'movie';

export interface Filters {
  domain: Domain;
  themes: string[];
  max_episodes?: number | null;
  max_minutes?: number | null;
}

export interface Item {
  item_key: string;
  title: string;
  score: number;
  evidence: string[];
  episodes?: number | null;
  minutes?: number | null;
}

export type DirectFeedbackAction = 'watched' | 'save' | 'like' | 'skip';
export type FeedbackAction = DirectFeedbackAction | 'undo';

export interface ActiveFeedbackEvent {
  event_id: string;
  action: DirectFeedbackAction;
  item_key: string;
  title: string;
  state_version: number;
}

export interface ServerFeedbackState {
  saved_item_keys: string[];
  liked_item_keys: string[];
  active_events: ActiveFeedbackEvent[];
}

export interface SessionState {
  state_version: number;
  snapshot_id: string | null;
  filters: Filters;
  items: Item[];
  feedback?: ServerFeedbackState;
}

export interface ChatRequest {
  request_id: string;
  state_version: number;
  domain: Domain;
  message: string;
  snapshot_id: string | null;
}

export interface ChatResponse extends SessionState {
  reply: string;
  event_id?: string;
}

export interface RecommendRequest {
  request_id: string;
  state_version: number;
  filters: Filters;
  limit: number;
}

export interface DirectFeedbackRequest {
  event_id: string;
  state_version: number;
  action: DirectFeedbackAction;
  item_key: string;
  snapshot_id: string;
}

export interface UndoFeedbackRequest {
  event_id: string;
  state_version: number;
  action: 'undo';
  target_event_id: string;
}

/**
 * Proposed Phase 4 search-originated feedback variant (pending backend contract review).
 * Strictly permits `action: 'like'` with `search_id` and forbids `snapshot_id`.
 * Never sent in HTTP mode until backend support is officially negotiated.
 */
export interface SearchLikeFeedbackRequest {
  event_id: string;
  state_version: number;
  action: 'like';
  item_key: string;
  search_id: string;
}

export type FeedbackRequest =
  | DirectFeedbackRequest
  | UndoFeedbackRequest
  | SearchLikeFeedbackRequest;

/** Proposed Phase 4 full-catalog search contract types (pending backend review). */
export interface SearchRequest {
  query: string;
  domain: Domain;
  locale: 'zh-CN' | 'en';
  limit?: number;
  cursor?: string | null;
}

export interface SearchResultItem {
  item_key: string;
  title: string;
  title_zh_cn?: string | null;
  title_en?: string | null;
  year?: number | null;
  minutes?: number | null;
  episodes?: number | null;
  genres?: string[];
  evidence?: string[];
  poster_url?: string | null;
}

export interface SearchResponse {
  search_id: string;
  items: SearchResultItem[];
  next_cursor?: string | null;
}

/** Proposed Phase 4 on-demand explanation contract types (pending backend review). */
export interface ExplanationRequest {
  snapshot_id: string;
  item_key: string;
  locale?: 'zh-CN' | 'en';
}

export interface ExplanationReason {
  category: 'preference' | 'filter' | 'exploration' | 'diversity' | 'tag';
  label: string;
  text: string;
  reference_title?: string | null;
}

export interface ExplanationResponse {
  snapshot_id: string;
  item_key: string;
  reasons: ExplanationReason[];
  personalized: boolean;
}

export interface FeedbackResponse extends SessionState {
  event_id: string;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
  };
}

export type ApiErrorCode =
  | 'STALE_STATE'
  | 'IDEMPOTENCY_CONFLICT'
  | 'SNAPSHOT_NOT_FOUND'
  | 'INVALID_PARAMS'
  | 'SERVICE_UNAVAILABLE'
  | 'EVENT_NOT_FOUND'
  | 'NETWORK_ERROR'
  | string;

export class PrismApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode;

  constructor(status: number, code: ApiErrorCode, message: string) {
    super(message);
    this.name = 'PrismApiError';
    this.status = status;
    this.code = code;
  }
}

export type MockFaultMode =
  | 'none'
  | 'slow'
  | 'empty'
  | 'stale_409'
  | 'idempotency_conflict_409'
  | 'unavailable_503'
  | 'not_found_404'
  | 'invalid_422';

export interface FlowStep {
  path: 'chat' | 'recommend' | 'feedback' | 'session';
  request?: ChatRequest | RecommendRequest | FeedbackRequest;
  response: SessionState | ChatResponse | FeedbackResponse;
}

export interface ChatTranscriptEntry {
  id: string;
  role: 'user' | 'assistant' | 'system';
  text: string;
  timestamp: string;
  domain: Domain;
  snapshot_id?: string | null;
  state_version?: number;
  event_id?: string;
  /** UI-only: true when the server initially marked this event as active/undoable */
  wasUndoable?: boolean;
  /** UI-only: true when the server confirmed a filter, domain, snapshot, or event change */
  listChanged?: boolean;
  /** UI-only flag for retryable failed user messages */
  status?: 'sent' | 'error' | 'clarification';
  /** UI-only: original request retained ONLY for retryable transient errors */
  retryRequest?: ChatRequest;
  errorCode?: string;
}

export interface FeedbackRecord {
  event_id: string;
  action: FeedbackAction | 'chat_event';
  item_key?: string;
  item_title?: string;
  target_event_id?: string;
  state_version: number;
  undone: boolean;
}
