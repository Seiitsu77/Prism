import type { DomainDescriptor, FutureDomain, SupportedDomain } from '../types/presentation';
import type { Locale } from './bilingualTitles';
import { MESSAGES } from '../i18n/messages';

/**
 * Extensible domain configuration registry.
 * Adding 'tv' or 'game' in a future phase only requires registering descriptors here.
 */
export const DOMAIN_REGISTRY: Record<SupportedDomain, DomainDescriptor> = {
  anime: {
    id: 'anime',
    label: '动漫',
    shortLabel: '动漫精选',
    eyebrow: 'ANIME · 纵幅画廊',
    heroTitle: '动漫发现空间',
    heroSubtitle: '按集数与主题探索作品，切换至电影时自动保留共享主题偏好。',
    lengthFilterLabel: '集数上限',
    lengthUnit: '集',
    layoutLabel: '画廊视图',
    emptyPrompt: '在右侧 Prism 助手说说你想看的动漫主题或集数上限，也可以直接使用上方筛选。',
  },
  movie: {
    id: 'movie',
    label: '电影',
    shortLabel: '电影精选',
    eyebrow: 'MOVIE · 2:3 海报片单',
    heroTitle: '电影放映空间',
    heroSubtitle: '按片长、类型与上映年份筛选影片，跨频道探索无需重复描述偏好。',
    lengthFilterLabel: '片长上限',
    lengthUnit: '分钟',
    layoutLabel: '海报视图',
    emptyPrompt: '在右侧 Prism 助手说说你想看的电影主题或片长上限，也可以直接使用上方筛选。',
  },
};

export const SUPPORTED_DOMAINS: readonly SupportedDomain[] = ['anime', 'movie'];

/** Reserved future domain descriptors (not rendered as functional tabs in Phase 2.1). */
export const PLANNED_FUTURE_DOMAINS: readonly Exclude<FutureDomain, SupportedDomain>[] = [
  'tv',
  'game',
];

export function parseDomainFromItemKey(itemKey: string): SupportedDomain | 'unknown' {
  const prefix = itemKey.split(':')[0];
  if (prefix === 'anime' || prefix === 'movie') {
    return prefix;
  }
  return 'unknown';
}

export function getDomainLabel(domain: SupportedDomain | 'unknown', locale: Locale = 'zh-CN'): string {
  if (domain === 'unknown') return MESSAGES[locale].unknownDomainLabel;
  return MESSAGES[locale].domain[domain].label;
}
