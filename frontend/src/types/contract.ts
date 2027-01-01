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

/** Optional chat directive from backend when user asks to search by title. */
export interface CatalogLookup {
  query: string;
  domain: Domain;
}

export interface ChatResponse extends SessionState {
  reply: string;
  catalog_search?: CatalogLookup | null;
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

/** Phase 5 optional full-set search refinement (aligned with d7d4eeb phase5-agent.md). */
export interface SearchRefinement {
  theme?: string | null;
  year?: number | null;
  /** Movies: max minutes; Anime: max episodes. Unknown length excluded by backend. */
  max_length?: number | null;
}

export interface SearchFacets {
  themes: string[];
  years: number[];
  /** Total matched items after applying refine (across all pages, not just current page). */
  total: number;
}

/** Phase 4/5 full-catalog search contract types (aligned with a4171cb + d7d4eeb). */
export interface SearchRequest {
  query: string;
  domain: Domain;
  locale: DisplayLocale;
  limit?: number;
  cursor?: string | null;
  /** Optional refinement; even an empty `{}` asks backend to return `facets`. */
  refine?: SearchRefinement | null;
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
  /** Returned when request includes `refine` (including `{}`). */
  facets?: SearchFacets | null;
}

/** Phase 4/5 on-demand explanation contract types (strictly NO locale in request body). */
export type ExplanationInclude = 'comparison' | 'prose';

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

/** Contrast-only metadata (returned with ?include=comparison for movies). Not used in ranking. */
export interface ExplanationComparison {
  pick_only: string[];
  liked_only: string[];
  minutes_delta: number | null;
}

export interface ExplanationReason {
  kind: ExplanationKind;
  reference: ExplanationReference | null;
  evidence: ExplanationEvidenceField[];
  comparison?: ExplanationComparison | null;
}

export interface ExplanationViewing {
  text: string;
  source: 'model' | 'template';
}

/** Two-stage explanation prose (returned with ?include=prose). */
export interface ExplanationProse {
  ranking: string;
  viewing: ExplanationViewing | null;
  version: string;
}

export interface ExplanationResponse {
  snapshot_id: string;
  item_key: string;
  category: ExplanationCategory;
  reasons: ExplanationReason[];
  prose?: ExplanationProse | null;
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

/** Draft local-only read-only batch check for assistant reply visibility (not in public contract). */
export interface ChatVisibilityRequest {
  request_ids: string[];
}

export interface ChatVisibilityResponse {
  visible_request_ids: string[];
}

export interface ChatTranscriptEntry {
  id: string;
  role: 'user' | 'assistant' | 'system';
  text: string;
  timestamp: string;
  domain: Domain;
  /** Original chat request_id (distinct from event_id, snapshot_id, and UI id). */
  request_id?: string;
  snapshot_id?: string | null;
  state_version?: number;
  event_id?: string;
  /** UI-only: true when the server initially marked this event as active/undoable */
  wasUndoable?: boolean;
  /** UI-only: true when the server confirmed a filter, domain, snapshot, or event change */
  listChanged?: boolean;
  /** UI-only: server-returned recommendation items attached to this assistant turn */
  items?: Item[];
  /** UI-only: structured item keys from server `data.items` (never parsed from reply text) */
  referenced_item_keys?: string[];
  /** UI-only: true when confirmed withdrawn/redacted (text permanently erased in memory) */
  redacted?: boolean;
  /** UI-only: true when temporarily hidden because /chat/visibility failed or is in-flight */
  visibilityHeld?: boolean;
  /** UI-only: true when held due to an emptied snapshot/withdrawn item (must redact on legacy 404) */
  riskHeld?: boolean;
  /** UI-only: backend-directed catalog search metadata attached to this assistant turn */
  catalog_search?: CatalogLookup | null;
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
