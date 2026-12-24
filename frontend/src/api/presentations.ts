import {
  batches,
  displayEndpoint,
  type DisplayItem,
} from '../presentation/bilingualTitles';

export interface PresentationLookupResult {
  /** Authoritative entries returned by lookup (including confirmed-missing null/null pairs). */
  entries: Record<string, DisplayItem>;
  /** True when at least one batch failed (HTTP error, network error, or malformed JSON). */
  failed: boolean;
}

/**
 * Isolated synthetic fixtures matching Prism-26B sample.json.
 * Used ONLY in explicit mock mode — never merged into HTTP mode responses.
 */
const SYNTHETIC_MOCK_DISPLAY_ITEMS: Readonly<Record<string, DisplayItem>> = {
  'movie:wikidata:Q900001': {
    item_key: 'movie:wikidata:Q900001',
    title_zh_cn: '回声之城',
    title_en: 'City of Echoes',
    poster_url: null,
  },
  'movie:wikidata:Q900002': {
    item_key: 'movie:wikidata:Q900002',
    title_zh_cn: null,
    title_en: 'Harbor in June',
    poster_url: null,
  },
  'movie:wikidata:Q900003': {
    item_key: 'movie:wikidata:Q900003',
    title_zh_cn: '夜班列车',
    title_en: null,
    poster_url: null,
  },
  'movie:wikidata:Q900004': {
    item_key: 'movie:wikidata:Q900004',
    title_zh_cn: null,
    title_en: null,
    poster_url: null,
  },
};

function sanitizeDisplayItem(raw: unknown): DisplayItem | null {
  if (!raw || typeof raw !== 'object') return null;
  const obj = raw as Record<string, unknown>;
  if (typeof obj.item_key !== 'string' || !obj.item_key.trim()) return null;
  const zh =
    typeof obj.title_zh_cn === 'string'
      ? obj.title_zh_cn
      : obj.title_zh_cn === null
        ? null
        : null;
  const en =
    typeof obj.title_en === 'string'
      ? obj.title_en
      : obj.title_en === null
        ? null
        : null;
  const posterUrl =
    typeof obj.poster_url === 'string' && obj.poster_url.trim().length > 0
      ? obj.poster_url.trim()
      : null;
  return {
    item_key: obj.item_key,
    title_zh_cn: zh,
    title_en: en,
    poster_url: posterUrl,
  };
}

/**
 * Independent, same-origin, non-blocking batch lookup for movie presentation metadata.
 * - Does not block initial rendering of /session or /recommend results.
 * - Never throws: network/HTTP failures mark `failed: true` so cards safely fall back.
 * - Preserves confirmed-missing entries ({ title_zh_cn: null, title_en: null }).
 * - Omits unknown or restricted items so callers retain legacy item.title.
 */
export async function lookupPresentations(
  itemKeys: string[],
  options: {
    mode: 'mock' | 'http';
    endpoint?: string;
    signal?: AbortSignal;
  },
): Promise<PresentationLookupResult> {
  const requestBatches = batches(itemKeys);
  if (requestBatches.length === 0) {
    return { entries: {}, failed: false };
  }

  if (options.mode === 'mock') {
    const entries: Record<string, DisplayItem> = {};
    for (const batch of requestBatches) {
      for (const key of batch.item_keys) {
        const hit = SYNTHETIC_MOCK_DISPLAY_ITEMS[key];
        if (hit) entries[key] = { ...hit };
      }
    }
    return { entries, failed: false };
  }

  const endpoint = options.endpoint ?? displayEndpoint;
  const entries: Record<string, DisplayItem> = {};
  let failed = false;

  for (const batch of requestBatches) {
    if (options.signal?.aborted) {
      return { entries, failed: false };
    }
    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
        body: JSON.stringify(batch),
        signal: options.signal,
      });

      if (!response.ok) {
        failed = true;
        continue;
      }

      const payload = (await response.json()) as { items?: unknown };
      if (!payload || !Array.isArray(payload.items)) {
        failed = true;
        continue;
      }

      const requestedSet = new Set(batch.item_keys);
      for (const rawItem of payload.items) {
        const parsed = sanitizeDisplayItem(rawItem);
        if (parsed && requestedSet.has(parsed.item_key)) {
          entries[parsed.item_key] = parsed;
        }
      }
    } catch (err) {
      if (options.signal?.aborted || (err instanceof Error && err.name === 'AbortError')) {
        return { entries, failed: false };
      }
      failed = true;
    }
  }

  return { entries, failed };
}
