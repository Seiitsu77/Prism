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

export const SUPPORTED_DISPLAY_POLICY = 'movie-title-1';

export type DisplayLocale = 'zh-CN' | 'en';

export interface DisplayState {
  locale: DisplayLocale;
  policy: string;
}

export interface SessionState {
  state_version: number;
  snapshot_id: string | null;
  filters: Filters;
  items: Item[];
  display?: DisplayState;
  feedback?: ServerFeedbackState;
}

export interface ChatRequest {
  request_id: string;
  state_version: number;
  domain: Domain;
  message: string;
  snapshot_id: string | null;
  locale?: DisplayLocale;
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
  locale?: DisplayLocale;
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

/** Phase 5 optional full-set search filter proposal (used in mock mode only until backend supports it). */
export interface SearchFilterParams {
  genres?: string[];
  year?: number | null;
  max_minutes?: number | null;
  max_episodes?: number | null;
}

/** Phase 4 full-catalog search contract types (aligned with 72299b4 phase4-api-proposal.md). */
export interface SearchRequest {
  query: string;
  domain: Domain;
  locale: DisplayLocale;
  limit?: number;
  cursor?: string | null;
  /** Optional Phase 5 proposal: sent ONLY in mock mode until backend extends POST /api/v2/search. */
  filters?: SearchFilterParams;
}

export interface SearchResultItem {
  item_key: string;
  title: string;
  release_year?: number | null;
  minutes?: number | null;
  episodes?: number | null;
  genres?: string[];
  evidence?: string[];
  poster_url?: string | null;
}

export interface SearchResponse {
  search_id: string | null;
  expires_in: number | null;
  items: SearchResultItem[];
  next_cursor: string | null;
  /** Optional Phase 5 proposal fields (mock mode / future backend). */
  total_count?: number;
  facets?: {
    genres: string[];
    years: number[];
  };
}

/** Phase 4 on-demand explanation contract types (strictly NO locale in request). */
export interface ExplanationRequest {
  snapshot_id: string;
  item_key: string;
}

export type ExplanationCategory = 'preference' | 'filters' | 'exploration' | 'none';
export type ExplanationKind = 'preference' | 'filters' | 'exploration' | 'diversity';

export interface ExplanationReference {
  item_key: string;
  title: string;
}

export interface ExplanationEvidenceField {
  field: string;
  values: Array<string | number>;
}

export interface ExplanationReason {
  kind: ExplanationKind;
  reference: ExplanationReference | null;
  evidence: ExplanationEvidenceField[];
}

export interface ExplanationResponse {
  snapshot_id: string;
  item_key: string;
  category: ExplanationCategory;
  reasons: ExplanationReason[];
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
  | 'SEARCH_NOT_FOUND'
  | 'ITEM_UNAVAILABLE'
  | 'INVALID_PARAMS'
  | 'INVALID_REQUEST'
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
  /** UI-only: server-returned recommendation items attached to this assistant turn */
  items?: Item[];
  /** UI-only flag for retryable failed user messages */
  status?: 'sent' | 'error' | 'clarification' | 'stopped';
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
