import type { Domain, Filters, Item } from './contract';

/**
 * Currently functional media domains.
 * Future domains (TV Shows, Games) extend FutureDomain without refactoring core shells.
 */
export type SupportedDomain = Domain;
export type FutureDomain = SupportedDomain | 'tv' | 'game';

export interface DomainDescriptor {
  id: SupportedDomain;
  label: string;
  shortLabel: string;
  eyebrow: string;
  heroTitle: string;
  heroSubtitle: string;
  lengthFilterLabel: string;
  lengthUnit: string;
  layoutLabel: string;
  emptyPrompt: string;
}

/**
 * Separate optional frontend-only presentation metadata.
 * Kept strictly decoupled from contracts/README.md v2 API types.
 * Only populated when explicitly provided (e.g., synthetic mock fixtures or future API).
 */
export interface MediaPresentationMetadata {
  original_title?: string;
  release_year?: number;
  release_label?: string;
  description?: string;
  genres?: string[];
  themes?: string[];
  series_info?: string;
  /** Optional synthetic artwork key; omit when no approved local poster exists. */
  poster_kind?: 'origami' | 'staircase' | 'chess';
}

export type MetadataProvider = (
  item: Item,
) => MediaPresentationMetadata | null;

export interface GroundedExplanationLine {
  id: string;
  label: string;
  text: string;
}

export interface ObservedItemEntry {
  item: Item;
  /** Originating snapshot_id guaranteed to contain this item, or null if unavailable/expired. */
  snapshotId: string | null;
  /** Originating filters active when this item was recommended (for grounded explanations). */
  filters: Filters;
}

export interface LibraryEntryView {
  item_key: string;
  domain: SupportedDomain | 'unknown';
  /** Exact server-provided title if known; undefined if unavailable (never fabricated). */
  title?: string;
  /** Available only when item exists in current session or observed in-memory responses. */
  item?: Item;
  /** Originating snapshot_id containing this item, or null if unavailable/expired. */
  snapshotId: string | null;
  isSaved: boolean;
  isLiked: boolean;
  saveEventIds: string[];
  likeEventIds: string[];
}

export interface ActiveDomainMeta {
  filters: Filters;
}
