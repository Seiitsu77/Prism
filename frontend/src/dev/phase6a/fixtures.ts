/**
 * Phase 6A synthetic fixture dataset: `prism-6a-synth-v1`
 * LOCAL DEV & TEST ONLY — excluded from production builds via `import.meta.env.DEV`.
 * Zero real user records, zero TMDB/MAL data, zero third-party links, zero network calls.
 */

export type PreviewLocale = 'zh-CN' | 'en';

export interface SynthFilm {
  key: 'F1' | 'F2' | 'F3' | 'F4' | 'F5';
  titleEn: string;
  titleZh: string;
  releaseYear: number;
  runtimeMinutes: number;
  tags: readonly string[];
}

export const SYNTH_DATASET_ID = 'prism-6a-synth-v1';

export const SYNTH_FILMS: Record<SynthFilm['key'], SynthFilm> = {
  F1: {
    key: 'F1',
    titleEn: 'Tide Archive',
    titleZh: '潮汐档案',
    releaseYear: 2001,
    runtimeMinutes: 104,
    tags: ['Mystery', 'Archive'],
  },
  F2: {
    key: 'F2',
    titleEn: 'Tide Archive',
    titleZh: '潮汐档案',
    releaseYear: 2019,
    runtimeMinutes: 118,
    tags: ['Mystery', 'Thriller'],
  },
  F3: {
    key: 'F3',
    titleEn: 'Glass Ferry',
    titleZh: '玻璃渡船',
    releaseYear: 2020,
    runtimeMinutes: 92,
    tags: ['Drama', 'Quiet'],
  },
  F4: {
    key: 'F4',
    titleEn: 'Glass Ferry',
    titleZh: '玻璃渡船',
    releaseYear: 2020,
    runtimeMinutes: 109,
    tags: ['Drama', 'Mystery'],
  },
  F5: {
    key: 'F5',
    titleEn: 'Paper Orbit',
    titleZh: '纸上轨道',
    releaseYear: 2023,
    runtimeMinutes: 97,
    tags: ['Sci-Fi', 'Draft'],
  },
};

export interface AudienceSampleDelivery {
  recordId: 'R1' | 'R2';
  filmKey: 'F1';
  releaseYear: 2001;
  sourceId: string;
  upstreamRecordKey: string;
  upstreamVersion: string;
  /** Used strictly for synthetic dedup hashing; NEVER displayed in the UI. */
  dedupeFingerprint: string;
  permittedForSyntheticAggregate: true;
  allowRawTextDisplay: false;
}

export const AUDIENCE_DELIVERIES: readonly AudienceSampleDelivery[] = [
  {
    recordId: 'R1',
    filmKey: 'F1',
    releaseYear: 2001,
    sourceId: 'synth-community-a',
    upstreamRecordKey: 'synth-rev-001',
    upstreamVersion: 'v1',
    dedupeFingerprint: 'sha256:synth-r1-payoff-slow-start',
    permittedForSyntheticAggregate: true,
    allowRawTextDisplay: false,
  },
  {
    recordId: 'R2',
    filmKey: 'F1',
    releaseYear: 2001,
    sourceId: 'synth-community-a',
    upstreamRecordKey: 'synth-rev-001',
    upstreamVersion: 'v1',
    dedupeFingerprint: 'sha256:synth-r1-payoff-slow-start',
    permittedForSyntheticAggregate: true,
    allowRawTextDisplay: false,
  },
];

export interface AudienceAggregateSummary {
  filmKey: 'F1';
  receivedDeliveries: number;
  uniqueSampleCount: number;
  duplicateDroppedCount: number;
  allowRawTextDisplay: false;
  isConsensus: false;
  representsCurrentUser: false;
}

export function aggregateAudienceSamples(
  deliveries: readonly AudienceSampleDelivery[],
): AudienceAggregateSummary {
  const seen = new Set<string>();
  let uniqueSampleCount = 0;
  let duplicateDroppedCount = 0;

  for (const item of deliveries) {
    if (!item.permittedForSyntheticAggregate) continue;
    const dedupeKey = `${item.sourceId}|${item.upstreamRecordKey}|${item.upstreamVersion}|${item.dedupeFingerprint}`;
    if (seen.has(dedupeKey)) {
      duplicateDroppedCount += 1;
    } else {
      seen.add(dedupeKey);
      uniqueSampleCount += 1;
    }
  }

  return {
    filmKey: 'F1',
    receivedDeliveries: deliveries.length,
    uniqueSampleCount,
    duplicateDroppedCount,
    allowRawTextDisplay: false,
    isConsensus: false,
    representsCurrentUser: false,
  };
}

export interface DisambiguationCase {
  recordId: 'R3' | 'R4';
  rawTitle: string;
  rawYear: number | null;
  candidateKeys: readonly SynthFilm['key'][];
  reasonZh: string;
  reasonEn: string;
}

export const DISAMBIGUATION_CASES: readonly DisambiguationCase[] = [
  {
    recordId: 'R3',
    rawTitle: 'Tide Archive',
    rawYear: null,
    candidateKeys: ['F1', 'F2'],
    reasonZh: '仅给出片名 “Tide Archive”，存在不同年份的两部候选作品，需人工确认。',
    reasonEn: 'Only the title “Tide Archive” was provided; two films from different years match.',
  },
  {
    recordId: 'R4',
    rawTitle: 'Glass Ferry',
    rawYear: 2020,
    candidateKeys: ['F3', 'F4'],
    reasonZh: '同为 2020 年同名作品 “Glass Ferry”，需按片长 92 分钟与 109 分钟区分。',
    reasonEn: 'Both candidates are “Glass Ferry” (2020); distinguish them by 92 min vs 109 min.',
  },
];

export interface ExcludedRecordCase {
  recordId: 'R5' | 'R6' | 'R7' | 'R8';
  filmKey: SynthFilm['key'] | null;
  identityStatus: 'matched_conflict' | 'bundle_product' | 'unmatched' | 'matched_unlicensed';
  inputSummaryZh: string;
  inputSummaryEn: string;
  outcomeZh: string;
  outcomeEn: string;
  policyNoteZh: string;
  policyNoteEn: string;
  /** Strictly false for every excluded case; unpermitted content is NEVER stored or rendered. */
  allowTextRender: false;
  allowPreferenceLearning: false;
}

export const EXCLUDED_RECORD_CASES: readonly ExcludedRecordCase[] = [
  {
    recordId: 'R5',
    filmKey: 'F1',
    identityStatus: 'matched_conflict',
    inputSummaryZh: '已核验 F1（潮汐档案 · 2001），但记录年份误标为 2019',
    inputSummaryEn: 'Verified F1 (Tide Archive · 2001), but record year conflicts as 2019',
    outcomeZh: '冲突隔离 · 不得自行改为 F2',
    outcomeEn: 'Quarantined · must not silently remap to F2',
    policyNoteZh: '资料年份与已核验作品键矛盾，保留待核验状态，不计入推荐或观众反馈。',
    policyNoteEn: 'Metadata year conflicts with verified ID; quarantined without remapping or learning.',
    allowTextRender: false,
    allowPreferenceLearning: false,
  },
  {
    recordId: 'R6',
    filmKey: null,
    identityStatus: 'bundle_product',
    inputSummaryZh: '商品套装同时收录 F1、F2，评价内容为外包装损坏（“盒子坏了”）',
    inputSummaryEn: 'Product bundle covering both F1 & F2; review describes damaged packaging (“box arrived damaged”)',
    outcomeZh: '商品评价 · 不作为电影体验',
    outcomeEn: 'Product review · excluded from film experience',
    policyNoteZh: '物流与包装评价无法对应单一影片的观影体验，不进入电影特征或解释。',
    policyNoteEn: 'Shipping/packaging complaints are not film experiences and cannot inform recommendations.',
    allowTextRender: false,
    allowPreferenceLearning: false,
  },
  {
    recordId: 'R7',
    filmKey: null,
    identityStatus: 'unmatched',
    inputSummaryZh: '仅有 “North Pier Almanac”（1980），目录中无匹配条目',
    inputSummaryEn: 'Only “North Pier Almanac” (1980), no catalog match',
    outcomeZh: '未匹配 · 不补造作品',
    outcomeEn: 'Unmatched · no film fabricated',
    policyNoteZh: '保持未匹配未知状态，不创建虚构条目，也不强行关联至近似片名。',
    policyNoteEn: 'Stays unmatched; never fabricates an entry or force-links a similar title.',
    allowTextRender: false,
    allowPreferenceLearning: false,
  },
  {
    recordId: 'R8',
    filmKey: 'F5',
    identityStatus: 'matched_unlicensed',
    inputSummaryZh: '已核验 F5（纸上轨道 · 2023），第三方评论无用途授权',
    inputSummaryEn: 'Verified F5 (Paper Orbit · 2023), third-party review with no usage license',
    outcomeZh: '身份可匹配 · 正文禁止使用与渲染',
    outcomeEn: 'Identity matched · content blocked and omitted from DOM',
    policyNoteZh: '授权与身份匹配分开校验：未获许可的正文既不传入前端 DOM，也不以 CSS 隐藏占位。',
    policyNoteEn: 'Licensing is checked separately from identity: unpermitted text is never sent or rendered, even hidden.',
    allowTextRender: false,
    allowPreferenceLearning: false,
  },
];

export const R9_RECORD = {
  recordId: 'R9' as const,
  filmKey: 'F2' as const,
  noteZh: '喜欢伏笔回收，但今晚不想看慢热的',
  noteEn: 'I loved how the foreshadowing paid off, but tonight I do not want a slow burn.',
  detailLabelZh: '你喜欢的细节',
  detailLabelEn: 'Detail you enjoyed',
  detailValueZh: '喜欢前面埋下的小细节与伏笔回收',
  detailValueEn: 'Setups and foreshadowing that pay off later',
  tonightLabelZh: '今晚的要求',
  tonightLabelEn: 'Tonight’s constraint',
  tonightValueZh: '今晚不想看慢热的（仅本次会话）',
  tonightValueEn: 'No slow burn tonight (this session only)',
  replyBothZh: '原来你喜欢前面埋下的小细节，最后能一一对上呀。今晚咱们就挑开场利落的，好吗？',
  replyBothEn:
    'So you enjoy small setups early on that click together later. Shall we pick something with a brisk opening tonight?',
  replyDetailOnlyZh: '记住啦，你更喜欢前面埋下细节、后面一一对上的写法。今晚暂未加节奏限制。',
  replyDetailOnlyEn:
    'Noted — you enjoy setups that connect cleanly later. No pacing constraint added for tonight.',
  replyTonightOnlyZh: '好的，今晚只先避开慢热开场，暂不记入你喜欢的细节偏好。',
  replyTonightOnlyEn:
    'Got it — for tonight we will skip slow-burn openings without recording a detail preference.',
  replyNoneZh: '两项都已取消，确认后不会新增偏好或今晚限制。',
  replyNoneEn: 'Both items are unchecked; confirming will not apply any preference or constraint.',
};

export const R10_PLOT_MATERIAL = {
  recordId: 'R10' as const,
  filmKey: 'F1' as const,
  attributionZh: '虚构资料馆 · 潮汐档案 · v1',
  attributionEn: 'Synthetic Archive · Tide Archive · v1',
  spoilerTextZh: '最后一卷录音来自未来的灯塔',
  spoilerTextEn: 'The final tape recording comes from a lighthouse in the future.',
  derivedNoteZh: '派生说明（基于该资料）：结尾涉及时间错位的录音线索。仅随资料授权有效时展示，不作观众意见，不送模型。',
  derivedNoteEn:
    'Derived note (from this material): The ending involves a time-shifted tape clue. Removed on revocation; never treated as audience opinion or sent to a model.',
};

export function getFilmTitle(film: SynthFilm, locale: PreviewLocale): string {
  return locale === 'en' ? film.titleEn : film.titleZh;
}

export function getFilmSecondaryTitle(film: SynthFilm, locale: PreviewLocale): string {
  return locale === 'en' ? film.titleZh : film.titleEn;
}
