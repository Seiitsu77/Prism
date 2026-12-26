/**
 * Bilingual movie title & presentation lookup contract helpers (Phase 2.6B).
 * Strictly mirrors the shared Prism-26B convention:
 * - Only exposes 'zh-CN' (Mainland Simplified Chinese) and 'en' (English).
 * - Never writes legacy item.title back into localized fields.
 * - Never invents auto-translated titles or guesses generic Chinese as zh-CN.
 */

export type Locale = 'zh-CN' | 'en';

export type DisplayItem = {
  item_key: string;
  title_zh_cn: string | null;
  title_en: string | null;
  poster_url: string | null;
};

export const displayEndpoint = '/api/v2/presentations/lookup';

export function selectLocale(saved: string | null, browser: string): Locale {
  if (saved === 'en' || saved === 'zh-CN') return saved;
  return /^zh(?:-|$)/i.test(browser) ? 'zh-CN' : 'en';
}

export function displayTitle(
  item: { item_key: string; title: string },
  locale: Locale,
  entry?: DisplayItem,
): string {
  // When the lookup response is unavailable or mismatched, preserve legacy title.
  // Never reuse another card's display entry.
  if (!entry || entry.item_key !== item.item_key) return item.title;
  const cn = entry.title_zh_cn?.trim();
  const en = entry.title_en?.trim();
  return (
    (locale === 'zh-CN' ? cn || en : en || cn) ||
    (locale === 'zh-CN' ? '片名待补' : 'Title unavailable')
  );
}

/**
 * Returns the alternate-language title as a quiet subtitle ONLY in zh-CN mode
 * when both localized fields are present and distinct.
 * Phase 4 policy: English cards must NOT display a Chinese subtitle.
 */
export function displaySecondaryTitle(
  item: { item_key: string },
  locale: Locale,
  entry?: DisplayItem,
): string | null {
  if (locale === 'en') return null;
  if (!entry || entry.item_key !== item.item_key) return null;
  const cn = entry.title_zh_cn?.trim() || null;
  const en = entry.title_en?.trim() || null;
  if (!cn || !en || cn === en) return null;
  return en;
}

const CJK_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;

export function containsCjk(text: string): boolean {
  return CJK_RE.test(text);
}

/**
 * Prevent flashing a legacy Chinese title in English mode while the independent
 * presentation lookup batch for a Wikidata movie is still in flight.
 */
export function isPendingLocalizedTitle(
  item: { item_key: string; title: string },
  locale: Locale,
  entry: DisplayItem | undefined,
  lookupPending: boolean,
): boolean {
  if (!lookupPending || locale !== 'en') return false;
  if (entry && entry.item_key === item.item_key) return false;
  if (!WIKIDATA_MOVIE_KEY_RE.test(item.item_key)) return false;
  return containsCjk(item.title);
}

const WIKIDATA_MOVIE_KEY_RE = /^movie:wikidata:Q[1-9][0-9]{0,111}$/;

/**
 * Filter valid Wikidata movie keys, deduplicate preserving first-seen order,
 * and split into lookup batches of at most 50 keys.
 */
export function batches(keys: string[]): { item_keys: string[] }[] {
  const ids = [...new Set(keys.filter((key) => WIKIDATA_MOVIE_KEY_RE.test(key)))];
  const requests: { item_keys: string[] }[] = [];
  for (let i = 0; i < ids.length; i += 50) {
    requests.push({ item_keys: ids.slice(i, i + 50) });
  }
  return requests;
}
