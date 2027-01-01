/**
 * Prism Phase 6B — Fixed synthetic fixtures (`synthetic-prism-6b-v1`).
 * LOCAL DEV & TEST ONLY — excluded from production builds via `import.meta.env.DEV`.
 * - Contains ZERO real catalog entries, ZERO user records, ZERO network calls.
 * - Pre-authored deterministic `render_trial`-shaped outputs; the UI never sorts or rewrites explanations.
 * - Covers all 16 combinations of (liked:['f2']|[], taste, tonight, evidence) × 2 locales (`zh-CN`/`en`).
 */

import type {
  Phase6bFilmCode,
  Phase6bFilmDisplayMeta,
  Phase6bFilmRecord,
  Phase6bLocale,
  Phase6bRenderTrialOutput,
  Phase6bScenarioId,
  Phase6bTransitionRecord,
  Phase6bTrialState,
} from './types';

export const PHASE6B_SNAPSHOT = 'synthetic-prism-6b-v1';
export const PHASE6B_ATTRIBUTION_ZH = '虚构编辑部 · 6B v1';
export const PHASE6B_ATTRIBUTION_EN = 'Fictional Editorial Desk · 6B v1';

/** Fixed synthetic dataset (verbatim copy of the 6B brief). */
export const PHASE6B_FILMS: Record<Phase6bFilmCode, Phase6bFilmRecord> = {
  f2: {
    id: 'f2',
    zh: '潮汐档案',
    en: 'Tide Archive',
    year: 2019,
    minutes: 118,
    pacing: 'slow',
    narrative: 'payoff',
    premise_zh: '档案员对照几个月的潮汐日志，早先的笔误后来成为线索。',
    premise_en: 'An archivist compares months of tide logs. Early slips of the pen become clues.',
  },
  b1: {
    id: 'b1',
    zh: '静水索引',
    en: 'Stillwater Index',
    year: 2021,
    minutes: 98,
    pacing: 'slow',
    narrative: 'payoff',
    premise_zh: '编目员逐周整理渡口来信，先前错位的页码慢慢显出联系。',
    premise_en: 'A clerk sorts ferry letters week by week. Misplaced page numbers gradually connect.',
  },
  b2: {
    id: 'b2',
    zh: '零点急件',
    en: 'Midnight Dispatch',
    year: 2021,
    minutes: 98,
    pacing: 'fast',
    narrative: 'chase',
    premise_zh: '发车铃一响，骑手立刻追赶送错的邮车。',
    premise_en: 'At the first bell, a rider races after a misrouted mail truck.',
  },
  b3: {
    id: 'b3',
    zh: '失拍一秒',
    en: 'A Beat Missing',
    year: 2021,
    minutes: 98,
    pacing: 'fast',
    narrative: 'payoff',
    premise_zh: '开场直播就断了一秒。导播立刻追查，开头两次不起眼的杂音后来都派上用场。',
    premise_en:
      'A live broadcast drops a second as the film opens. The director investigates at once. Two faint noises from the opening matter later.',
  },
  b4: {
    id: 'b4',
    zh: '长夜回铃',
    en: 'Long Night Callback',
    year: 2021,
    minutes: 124,
    pacing: 'fast',
    narrative: 'payoff',
    premise_zh: '开场电话就被切断，接线员马上追查，先前的停顿后来成为线索。',
    premise_en:
      'The first call cuts out. An operator investigates immediately. An early pause becomes a clue.',
  },
  b5: {
    id: 'b5',
    zh: '雾站',
    en: 'Fog Station',
    year: 2021,
    minutes: 98,
    pacing: null,
    narrative: null,
    premise_zh: null,
    premise_en: null,
  },
};

export const PHASE6B_FILM_DISPLAY_META: Record<Phase6bFilmCode, Phase6bFilmDisplayMeta> = {
  f2: { ...PHASE6B_FILMS.f2, code: 'f2' },
  b1: { ...PHASE6B_FILMS.b1, code: 'b1' },
  b2: { ...PHASE6B_FILMS.b2, code: 'b2' },
  b3: { ...PHASE6B_FILMS.b3, code: 'b3' },
  b4: { ...PHASE6B_FILMS.b4, code: 'b4' },
  b5: { ...PHASE6B_FILMS.b5, code: 'b5' },
};

export const PHASE6B_INITIAL_STATE: Phase6bTrialState = {
  liked: ['f2'],
  max_minutes: 110,
  taste: false,
  tonight: false,
  evidence: true,
};

export const PHASE6B_R9_NOTE = {
  quoteZh: '喜欢伏笔回收，但今晚不想看慢热的',
  quoteEn: 'I love foreshadowing payoffs, but tonight I do not want a slow burn.',
  tasteLabelZh: '喜欢伏笔回收',
  tasteLabelEn: 'Enjoys setups & payoffs',
  tasteDescZh: '记录为本次会话确认的叙事偏好（仅在独立喜欢与剧情许可同时有效时参与排序）',
  tasteDescEn: 'Session-confirmed narrative preference (used in ranking only while Like and annotations are both active)',
  tonightLabelZh: '今晚不想慢热',
  tonightLabelEn: 'No slow burn tonight',
  tonightDescZh: '仅作用于今晚节奏要求，只保留可核验的快开场影片',
  tonightDescEn: 'Applies to tonight only; keeps films with verified brisk openings',
  refNoteZh: '参考片：《潮汐档案》（2019 · 118 分钟，不在候选池内）',
  refNoteEn: 'Reference film: Tide Archive (2019 · 118 min, outside the candidate pool)',
};

export const PHASE6B_SCENARIO_STATES: Record<Phase6bScenarioId, Phase6bTrialState> = {
  S0: { liked: ['f2'], max_minutes: 110, taste: false, tonight: false, evidence: true },
  S1: { liked: ['f2'], max_minutes: 110, taste: false, tonight: true, evidence: true },
  S2: { liked: ['f2'], max_minutes: 110, taste: true, tonight: false, evidence: true },
  S3: { liked: ['f2'], max_minutes: 110, taste: true, tonight: true, evidence: true },
  S4: { liked: ['f2'], max_minutes: 110, taste: true, tonight: true, evidence: false },
  S5: { liked: ['f2'], max_minutes: 110, taste: true, tonight: false, evidence: false },
};

/**
 * Replaceable deterministic display fixtures for the 6 canonical `liked: ['f2']` presets (S0–S5).
 * Note: S5 NEVER claims the user actively relaxed tonight's pacing rule, because users can
 * enter S5 either by relaxing tonight OR by revoking evidence directly when `tonight` is already off.
 */
export const PHASE6B_SCENARIO_FIXTURES: Record<
  Phase6bScenarioId,
  Record<Phase6bLocale, Phase6bRenderTrialOutput>
> = {
  S0: {
    'zh-CN': {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b1', 'b2', 'b3', 'b5'],
      lead: 'b1',
      reply:
        '目前只按你的独立喜欢和手动 110 分钟筛选排序，还没套用短评里的两项偏好。先给你《静水索引》作为默认首选；想让我兼顾开场节奏或伏笔细节，可以分别勾选上面的确认项。',
      alternative:
        '另一部可以看《零点急件》（98 分钟），发车铃一响骑手就追赶送错的邮车，开场节奏更利落。',
      basis: [
        {
          kind: 'filter',
          text: '已按手动 110 分钟上限筛选（124 分钟的《长夜回铃》未进入列表）。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: '当前未确认短评偏好，仅按基础结构顺序排列（与《潮汐档案》的独立喜欢记录保留，先后不代表明显高下）。',
          refs: ['like.f2', 'v3.b1.ranking'],
        },
        {
          kind: 'content',
          text: '《静水索引》：编目员逐周整理渡口来信，先前错位的页码慢慢显出联系。（虚构编辑部 · 6B v1）',
          refs: ['b1.premise'],
        },
      ],
    },
    en: {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b1', 'b2', 'b3', 'b5'],
      lead: 'b1',
      reply:
        'Right now this list only uses your explicit Like and your manual 110-minute cap—neither preference from the short note is active yet. Stillwater Index is up first by default; confirm either item on the left whenever you want me to tailor tonight’s pick.',
      alternative:
        'Midnight Dispatch (98 min) is next up: at the first bell, a rider races after a misrouted mail truck.',
      basis: [
        {
          kind: 'filter',
          text: 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded).',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: 'Neither note preference is confirmed yet; showing the baseline structural order (your independent Tide Archive Like stays saved; order does not imply a preference gap).',
          refs: ['like.f2', 'v3.b1.ranking'],
        },
        {
          kind: 'content',
          text: 'Stillwater Index: a clerk sorts ferry letters week by week as misplaced page numbers gradually connect. (Fictional Editorial Desk · 6B v1)',
          refs: ['b1.premise'],
        },
      ],
    },
  },
  S1: {
    'zh-CN': {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b2', 'b3'],
      lead: 'b2',
      reply:
        '今晚先挑开场利落的《零点急件》吧！发车铃一响骑手就追着送错的邮车跑起来，98 分钟刚好落在你的 110 分钟里。目前只确认了“今晚不想慢热”，还没把伏笔偏好算进来。',
      alternative:
        '另一部是《失拍一秒》（98 分钟）：开场直播就断了一秒，导播立刻追查。现在还没有套用“喜欢伏笔回收”，所以它先排在第二位。',
      basis: [
        {
          kind: 'filter',
          text: '已按手动 110 分钟上限和今晚快开场要求筛选；《雾站》节奏未知未入选，《静水索引》开场偏慢未入选。',
          refs: ['manual.max_minutes', 'r9.tonight', 'b2.pacing', 'b3.pacing'],
        },
        {
          kind: 'ranking',
          text: '未确认“喜欢伏笔回收”，两部快开场影片按基础结构顺序排列，《零点急件》在前。',
          refs: ['v3.b2.ranking'],
        },
        {
          kind: 'content',
          text: '《零点急件》：发车铃一响，骑手立刻追赶送错的邮车。（虚构编辑部 · 6B v1）',
          refs: ['b2.premise'],
        },
      ],
    },
    en: {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b2', 'b3'],
      lead: 'b2',
      reply:
        'For a brisk start tonight, I’d open with Midnight Dispatch! At the first bell, a rider races straight after a misrouted mail truck, and at 98 minutes it sits comfortably under your 110-minute cap. Only your pacing request is active right now—no foreshadowing preference yet.',
      alternative:
        'The other option is A Beat Missing (98 min): a live broadcast drops a second right as it opens and the director investigates immediately.',
      basis: [
        {
          kind: 'filter',
          text: 'Filtered by your 110-minute cap and verified brisk opening; Fog Station has unknown pacing and Stillwater Index opens slowly, so both are left out.',
          refs: ['manual.max_minutes', 'r9.tonight', 'b2.pacing', 'b3.pacing'],
        },
        {
          kind: 'ranking',
          text: 'Without the payoff preference confirmed, the two brisk-opening films keep their baseline structural order with Midnight Dispatch first.',
          refs: ['v3.b2.ranking'],
        },
        {
          kind: 'content',
          text: 'Midnight Dispatch: at the first bell, a rider races after a misrouted mail truck. (Fictional Editorial Desk · 6B v1)',
          refs: ['b2.premise'],
        },
      ],
    },
  },
  S2: {
    'zh-CN': {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b1', 'b3', 'b2', 'b5'],
      lead: 'b1',
      reply:
        '现在只确认了“喜欢伏笔回收”，还没限制今晚的开场节奏。先推荐《静水索引》：编目员逐周整理渡口来信，先前错位的页码会慢慢连起来。如果你今晚想早点进入状态，再勾上“今晚不想慢热”就好。',
      alternative:
        '另一部是《失拍一秒》（98 分钟），同样属于前后细节能呼应的类型，而且开场直播断了一秒就立刻追查，节奏会更利落。',
      basis: [
        {
          kind: 'filter',
          text: '已按手动 110 分钟上限筛选；未开启今晚节奏限制，因此开场偏慢与节奏未知的影片均保留。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: '已结合你对《潮汐档案》的独立喜欢与“喜欢伏笔回收”的确认，将同属伏笔回收标签的影片提前。',
          refs: ['like.f2', 'r9.taste', 'f2.narrative', 'b1.narrative', 'b3.narrative', 'v3.b1.ranking'],
        },
        {
          kind: 'content',
          text: '《静水索引》：编目员逐周整理渡口来信，先前错位的页码慢慢显出联系。（虚构编辑部 · 6B v1）',
          refs: ['b1.premise'],
        },
      ],
    },
    en: {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b1', 'b3', 'b2', 'b5'],
      lead: 'b1',
      reply:
        'Only your preference for setups that pay off is active—there’s no pacing cap for tonight. I’d start with Stillwater Index, where misplaced page numbers in ferry letters gradually connect. Turn on the brisk-opening option if you’d rather jump straight into the action.',
      alternative:
        'A Beat Missing (98 min) also connects early details later, while opening more briskly when a live broadcast drops a second.',
      basis: [
        {
          kind: 'filter',
          text: 'Filtered by your manual 110-minute cap; with no tonight pacing rule active, slow-opening and unknown-pacing titles remain.',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: 'Combined your explicit Tide Archive Like with your confirmed payoff preference to move matching payoff-tagged films forward.',
          refs: ['like.f2', 'r9.taste', 'f2.narrative', 'b1.narrative', 'b3.narrative', 'v3.b1.ranking'],
        },
        {
          kind: 'content',
          text: 'Stillwater Index: a clerk sorts ferry letters week by week as misplaced page numbers gradually connect. (Fictional Editorial Desk · 6B v1)',
          refs: ['b1.premise'],
        },
      ],
    },
  },
  S3: {
    'zh-CN': {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b3', 'b2'],
      lead: 'b3',
      reply:
        '今晚我会先挑《失拍一秒》。直播开场就断了一秒，导播马上追查，不用等它慢慢铺开。你说喜欢前面的小细节在后面派上用场，这部开头的两声杂音就值得留心。98 分钟，刚好在你留的 110 分钟里。',
      alternative:
        '那另一部《零点急件》（98 分钟）呢？它一开场发车铃一响就追车，节奏很直接。不过当前没有证据断定它没有伏笔，所以只说明我们已核验到的内容。',
      basis: [
        {
          kind: 'filter',
          text: '已按手动 110 分钟上限与“今晚不想慢热”筛选，仅保留可核验的快开场影片（124 分钟的《长夜回铃》与节奏未知的《雾站》均未入选）。',
          refs: ['manual.max_minutes', 'r9.tonight', 'b3.pacing', 'b2.pacing'],
        },
        {
          kind: 'ranking',
          text: '你同时确认了“喜欢伏笔回收”且保留了《潮汐档案》的独立喜欢，因此在两部快开场影片里，同属伏笔回收标注的《失拍一秒》排到了《零点急件》前面。',
          refs: ['like.f2', 'r9.taste', 'f2.narrative', 'b3.narrative', 'v3.b3.ranking'],
        },
        {
          kind: 'content',
          text: '《失拍一秒》：开场直播就断了一秒，导播立刻追查，开头两次不起眼的杂音后来都派上用场。（虚构编辑部 · 6B v1）',
          refs: ['b3.premise'],
        },
      ],
    },
    en: {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b3', 'b2'],
      lead: 'b3',
      reply:
        'Tonight I’d start with A Beat Missing. The live broadcast drops a second right as the film opens and the director investigates at once, so you don’t have to wait for a slow build-up. You said you enjoy small setups that pay off later, and the two faint noises in the opening are worth watching for. At 98 minutes, it fits neatly inside your 110-minute cap.',
      alternative:
        'What about Midnight Dispatch (98 min)? At the first bell, a rider races straight after a misrouted mail truck. There’s no evidence here to conclude it lacks foreshadowing—I’m only describing what is verified.',
      basis: [
        {
          kind: 'filter',
          text: 'Filtered by your manual 110-minute cap and brisk-opening request; only verified fast-opening films remain (124-minute Long Night Callback and unknown-pacing Fog Station are excluded).',
          refs: ['manual.max_minutes', 'r9.tonight', 'b3.pacing', 'b2.pacing'],
        },
        {
          kind: 'ranking',
          text: 'Because you confirmed the payoff preference and still like Tide Archive, A Beat Missing moves ahead of Midnight Dispatch inside the brisk-opening pair.',
          refs: ['like.f2', 'r9.taste', 'f2.narrative', 'b3.narrative', 'v3.b3.ranking'],
        },
        {
          kind: 'content',
          text: 'A Beat Missing: a live broadcast drops a second as the film opens; the director investigates at once and two faint noises from the opening matter later. (Fictional Editorial Desk · 6B v1)',
          refs: ['b3.premise'],
        },
      ],
    },
  },
  S4: {
    'zh-CN': {
      snapshot: PHASE6B_SNAPSHOT,
      order: [],
      lead: null,
      reply:
        '相关剧情与节奏标注已撤权，我现在没法核验哪几部是快开场，所以先不给你放候选，也不会悄悄放宽限制。如果你想先看回基础列表，可以点“今晚可以慢一点”或下方按钮，由你亲自放宽今晚的节奏要求。',
      alternative: null,
      basis: [],
    },
    en: {
      snapshot: PHASE6B_SNAPSHOT,
      order: [],
      lead: null,
      reply:
        'Because the plot and pacing annotations were revoked, I can’t verify which films have a brisk opening right now. I’ve left the list empty instead of silently relaxing your limit. Whenever you’d like, choose “Tonight can be slower” or the button below to relax tonight’s pacing yourself.',
      alternative: null,
      basis: [],
    },
  },
  S5: {
    'zh-CN': {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b1', 'b2', 'b3', 'b5'],
      lead: 'b1',
      reply:
        '当前未开启今晚的节奏限制。由于剧情与节奏标注仍未授权，这一版只按基础结构和 110 分钟上限排序，不介绍剧情或开场节奏；“喜欢伏笔回收”仍保持确认，但本轮排序没有使用它。',
      alternative: '列表第二部是《零点急件》（98 分钟），当前仅展示基础片名与时长信息。',
      basis: [
        {
          kind: 'filter',
          text: '已按手动 110 分钟上限筛选（124 分钟的《长夜回铃》未入选）。当前未开启今晚节奏限制。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: '剧情与节奏标注已撤权，“喜欢伏笔回收”仍保持确认但本轮排序未使用；仅按基础结构与《潮汐档案》的独立喜欢排列，先后不代表高下。',
          refs: ['like.f2', 'r9.taste', 'v3.b1.ranking'],
        },
      ],
    },
    en: {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b1', 'b2', 'b3', 'b5'],
      lead: 'b1',
      reply:
        'No tonight pacing limit is active. Because plot and pacing annotations remain revoked, this view uses only your 110-minute cap and baseline structural order—no plot details or pacing claims are included. “Enjoys setups & payoffs” remains confirmed, though it wasn’t used in ranking this round.',
      alternative: 'Midnight Dispatch (98 min) is second in line, showing basic title and runtime only.',
      basis: [
        {
          kind: 'filter',
          text: 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded). No tonight pacing limit is active.',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: 'With annotations revoked, “Enjoys setups & payoffs” remains confirmed but isn’t used in ranking; showing baseline order with your Tide Archive Like only (order does not say which is better).',
          refs: ['like.f2', 'r9.taste', 'v3.b1.ranking'],
        },
      ],
    },
  },
};

/** Build the honest output for `!evidence && !tonight && hasLikedF2 && !taste`. */
function buildLikedNoEvidenceNoTaste(locale: Phase6bLocale): Phase6bRenderTrialOutput {
  if (locale === 'en') {
    return {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b1', 'b2', 'b3', 'b5'],
      lead: 'b1',
      reply:
        'No tonight pacing limit or note preference is confirmed. Because plot and pacing annotations are revoked, this list shows only basic info within 110 minutes using your Tide Archive Like (order does not say which is better).',
      alternative:
        'Midnight Dispatch (98 min) is second in line, showing basic title and runtime only.',
      basis: [
        {
          kind: 'filter',
          text: 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded). No tonight pacing limit is active.',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: 'Annotations are revoked and no narrative preference is confirmed; showing baseline structural order with your Tide Archive Like only (order does not say which is better).',
          refs: ['like.f2', 'v3.b1.ranking'],
        },
      ],
    };
  }
  return {
    snapshot: PHASE6B_SNAPSHOT,
    order: ['b1', 'b2', 'b3', 'b5'],
    lead: 'b1',
    reply:
      '当前未开启今晚的节奏限制，也未确认短评偏好。由于剧情与节奏标注已撤权，本轮只按手动 110 分钟上限和《潮汐档案》的独立喜欢展示基础信息，不介绍剧情或节奏（先后不代表高下）。',
    alternative: '列表第二部是《零点急件》（98 分钟），当前仅展示基础片名与时长信息。',
    basis: [
      {
        kind: 'filter',
        text: '已按手动 110 分钟上限筛选（124 分钟的《长夜回铃》未入选）。当前未开启今晚节奏限制。',
        refs: ['manual.max_minutes'],
      },
      {
        kind: 'ranking',
        text: '剧情与节奏标注已撤权且未确认叙事偏好，仅按基础结构与《潮汐档案》的独立喜欢排列（先后不代表高下）。',
        refs: ['like.f2', 'v3.b1.ranking'],
      },
    ],
  };
}

/** Build the honest output for `!hasLikedF2 && tonight && !evidence` (empty state without claiming Like). */
function buildNoLikeRevokedEmpty(locale: Phase6bLocale): Phase6bRenderTrialOutput {
  if (locale === 'en') {
    return {
      snapshot: PHASE6B_SNAPSHOT,
      order: [],
      lead: null,
      reply:
        'Because the plot and pacing annotations were revoked, I can’t verify which films have a brisk opening right now. I’ve left the list empty instead of silently relaxing your limit. Whenever you’d like, choose “Tonight can be slower” or the button below to relax tonight’s pacing yourself.',
      alternative: null,
      basis: [],
    };
  }
  return {
    snapshot: PHASE6B_SNAPSHOT,
    order: [],
    lead: null,
    reply:
      '相关剧情与节奏标注已撤权，我现在没法核验哪几部是快开场，所以先不给你放候选，也不会悄悄放宽限制。如果你想先看回基础列表，可以点“今晚可以慢一点”或下方按钮，由你亲自放宽今晚的节奏要求。',
    alternative: null,
    basis: [],
  };
}

/**
 * Build honest outputs for all 4 `!hasLikedF2 && tonight && evidence` / `!tonight` states:
 * - `tonight && evidence`: `['b2', 'b3']`, `lead: 'b2'`
 * - `!tonight`: `['b5', 'b2', 'b3', 'b1']`, `lead: 'b5'` (NEVER guesses `b5` plot/pacing!)
 */
function buildNoLikeFixture(
  state: Phase6bTrialState,
  locale: Phase6bLocale,
): Phase6bRenderTrialOutput {
  if (!state.evidence && state.tonight) {
    return buildNoLikeRevokedEmpty(locale);
  }

  if (state.tonight && state.evidence) {
    if (locale === 'en') {
      const tasteSentence = state.taste
        ? ' “Enjoys setups & payoffs” remains confirmed, though it isn’t used in ranking without an active Like.'
        : ' No note preference is confirmed yet.';
      return {
        snapshot: PHASE6B_SNAPSHOT,
        order: ['b2', 'b3'],
        lead: 'b2',
        reply: `There’s no active Like right now, so these two brisk-opening picks aren’t ordered by preference strength. Starting with Midnight Dispatch (98 min): at the first bell, a rider races after a misrouted mail truck.${tasteSentence}`,
        alternative:
          'A Beat Missing (98 min) also opens briskly when a live broadcast drops a second. There’s no Like to go by right now, so the order does not say which is better.',
        basis: [
          {
            kind: 'filter',
            text: 'Filtered by your 110-minute cap and verified brisk opening; Fog Station (unknown pacing), Stillwater Index (slow opening), and Long Night Callback (124 min) are excluded.',
            refs: ['manual.max_minutes', 'r9.tonight', 'b2.pacing', 'b3.pacing'],
          },
          {
            kind: 'ranking',
            text: state.taste
              ? 'No active Like to reference; “Enjoys setups & payoffs” remains confirmed but isn’t used in ranking this round. Order does not say which is better.'
              : 'No active Like to reference and no note preference confirmed; order does not say which is better.',
            refs: state.taste ? ['r9.taste', 'v3.b2.ranking'] : ['v3.b2.ranking'],
          },
          {
            kind: 'content',
            text: state.taste
              ? 'Midnight Dispatch’s notes don’t mention early setups paying off (that does not prove it lacks them). (Fictional Editorial Desk · 6B v1)'
              : 'Midnight Dispatch: at the first bell, a rider races after a misrouted mail truck. (Fictional Editorial Desk · 6B v1)',
            refs: ['b2.premise'],
          },
        ],
      };
    }

    const tasteSentence = state.taste
      ? '“喜欢伏笔回收”仍保持确认，但眼下没有有效喜欢作为参考，本轮排序没有使用它。'
      : '当前也未确认短评偏好。';
    return {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b2', 'b3'],
      lead: 'b2',
      reply: `眼下没有可以参考的喜欢，先后不代表高下。在符合今晚快开场与 110 分钟上限的两部片里，先列《零点急件》（98 分钟）：发车铃一响，骑手立刻追赶送错的邮车。${tasteSentence}`,
      alternative:
        '另一部是《失拍一秒》（98 分钟）：直播开场就断了一秒，导播立刻追查。眼下没有可以参考的喜欢，先后不代表高下。',
      basis: [
        {
          kind: 'filter',
          text: '已按手动 110 分钟上限和今晚快开场要求筛选；《雾站》（节奏未知）、《静水索引》（开场偏慢）和《长夜回铃》（124 分钟）未入选。',
          refs: ['manual.max_minutes', 'r9.tonight', 'b2.pacing', 'b3.pacing'],
        },
        {
          kind: 'ranking',
          text: state.taste
            ? '眼下没有可以参考的喜欢；“喜欢伏笔回收”仍保持确认，但本轮排序没有使用它，先后不代表高下。'
            : '眼下没有可以参考的喜欢，也未确认短评偏好；先后不代表高下。',
          refs: state.taste ? ['r9.taste', 'v3.b2.ranking'] : ['v3.b2.ranking'],
        },
        {
          kind: 'content',
          text: state.taste
            ? '《零点急件》的资料里没有提到前后呼应，但这不等于它没有伏笔。（虚构编辑部 · 6B v1）'
            : '《零点急件》：发车铃一响，骑手立刻追赶送错的邮车。（虚构编辑部 · 6B v1）',
          refs: ['b2.premise'],
        },
      ],
    };
  }

  // `!tonight && !hasLikedF2` => ALWAYS ['b5', 'b2', 'b3', 'b1'], lead: 'b5'
  if (state.evidence) {
    if (locale === 'en') {
      const tasteNote = state.taste
        ? ' “Enjoys setups & payoffs” remains confirmed, though it isn’t used in ranking because there’s no active Like.'
        : '';
      return {
        snapshot: PHASE6B_SNAPSHOT,
        order: ['b5', 'b2', 'b3', 'b1'],
        lead: 'b5',
        reply: `You could start with “Fog Station” (2021 · 98 min). Nothing is on record yet about its story or pacing, so I won’t guess. There’s no active Like right now, so the order does not say which film is better.${tasteNote}`,
        alternative:
          'Then there’s “Midnight Dispatch” (98 min): at the first bell, a rider races after a misrouted mail truck. There’s no Like to go by right now, so neither is ahead of the other.',
        basis: [
          {
            kind: 'filter',
            text: 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded). No tonight pacing limit is active.',
            refs: ['manual.max_minutes'],
          },
          {
            kind: 'ranking',
            text: state.taste
              ? 'Not placed here because of a Like—there is none active right now. “Enjoys setups & payoffs” remains confirmed but isn’t used in ranking. The order does not say which is better.'
              : 'Not placed here because of a Like—there is none active right now, so the order does not say which is better.',
            refs: state.taste ? ['r9.taste', 'v3.b5.ranking'] : ['v3.b5.ranking'],
          },
          {
            kind: 'content',
            text: '“Fog Station” has no outline or pacing record, so nothing is inferred about its story or pace.',
            refs: ['b5.year'],
          },
        ],
      };
    }

    const tasteNote = state.taste
      ? '“喜欢伏笔回收”仍保持确认，但眼下没有有效喜欢作为参考，本轮排序没有使用它。'
      : '';
    return {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b5', 'b2', 'b3', 'b1'],
      lead: 'b5',
      reply: `可以先看《雾站》（2021 · 98 分钟）。它的剧情和节奏都还没有记录，我就不猜了。眼下没有可以参考的喜欢，先后不代表高下。${tasteNote}`,
      alternative:
        '另一部是《零点急件》（98 分钟）：发车铃一响，骑手立刻追赶送错的邮车。眼下没有可以参考的喜欢，先后不代表高下。',
      basis: [
        {
          kind: 'filter',
          text: '已按手动 110 分钟上限筛选（124 分钟的《长夜回铃》未入选）。当前未开启今晚节奏限制。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: state.taste
            ? '不是因为你的喜欢而排在这里——眼下没有可以参考的喜欢。“喜欢伏笔回收”仍保持确认，但本轮排序没有使用它，先后不代表高下。'
            : '不是因为你的喜欢而排在这里——眼下没有可以参考的喜欢，先后不代表高下。',
          refs: state.taste ? ['r9.taste', 'v3.b5.ranking'] : ['v3.b5.ranking'],
        },
        {
          kind: 'content',
          text: '《雾站》暂无剧情梗概与节奏记录，不做任何猜测。',
          refs: ['b5.year'],
        },
      ],
    };
  }

  // `!tonight && !hasLikedF2 && !evidence` => ['b5', 'b2', 'b3', 'b1'], NO content/plot/pacing!
  if (locale === 'en') {
    const tasteNote = state.taste
      ? ' “Enjoys setups & payoffs” remains confirmed, though it isn’t used while annotations are revoked and no Like is active.'
      : '';
    return {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b5', 'b2', 'b3', 'b1'],
      lead: 'b5',
      reply: `You could start with “Fog Station” (2021 · 98 min). No story or pacing notes are used right now, and there’s no active Like, so the order does not say which film is better.${tasteNote}`,
      alternative:
        '“Midnight Dispatch” (2021 · 98 min) is second in line, showing basic title and runtime only. There’s no Like to go by right now, so neither is ahead of the other.',
      basis: [
        {
          kind: 'filter',
          text: 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded). No tonight pacing limit is active.',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: state.taste
            ? 'Annotations are revoked and there is no active Like. “Enjoys setups & payoffs” remains confirmed but isn’t used in ranking this round. Order does not say which is better.'
            : 'Annotations are revoked and there is no active Like; showing basic titles within 110 min. Order does not say which is better.',
          refs: state.taste ? ['r9.taste', 'v3.b5.ranking'] : ['v3.b5.ranking'],
        },
      ],
    };
  }

  const tasteNote = state.taste
    ? '“喜欢伏笔回收”仍保持确认，但剧情与节奏标注已撤权且没有有效喜欢，本轮排序没有使用它。'
    : '';
  return {
    snapshot: PHASE6B_SNAPSHOT,
    order: ['b5', 'b2', 'b3', 'b1'],
    lead: 'b5',
    reply: `可以先看《雾站》（2021 · 98 分钟）。当前没有使用剧情或节奏资料，眼下也没有可以参考的喜欢，先后不代表高下。${tasteNote}`,
    alternative:
      '另一部是《零点急件》（2021 · 98 分钟），当前仅展示基础片名与时长信息。眼下没有可以参考的喜欢，先后不代表高下。',
    basis: [
      {
        kind: 'filter',
        text: '已按手动 110 分钟上限筛选（124 分钟的《长夜回铃》未入选）。当前未开启今晚节奏限制。',
        refs: ['manual.max_minutes'],
      },
      {
        kind: 'ranking',
        text: state.taste
          ? '剧情与节奏标注已撤权且没有有效喜欢。“喜欢伏笔回收”仍保持确认，但本轮排序没有使用它，先后不代表高下。'
          : '剧情与节奏标注已撤权且没有有效喜欢，仅展示 110 分钟内的基础候选顺序，先后不代表高下。',
        refs: state.taste ? ['r9.taste', 'v3.b5.ranking'] : ['v3.b5.ranking'],
      },
    ],
  };
}

export function resolveScenarioId(state: Phase6bTrialState): Phase6bScenarioId {
  const hasLikedF2 = state.liked.includes('f2');
  if (!state.evidence) {
    return state.tonight ? 'S4' : 'S5';
  }
  const effectiveTaste = state.taste && hasLikedF2;
  if (effectiveTaste && state.tonight) return 'S3';
  if (!effectiveTaste && state.tonight) return 'S1';
  if (effectiveTaste && !state.tonight) return 'S2';
  return 'S0';
}

/**
 * Pure deterministic fixture selector covering all 16 combinations of
 * `(liked:['f2']|[], taste, tonight, evidence)` × 2 locales (`zh-CN`/`en`).
 * Does NOT sort items or infer licensing.
 */
export function selectTrialFixture(
  state: Phase6bTrialState,
  locale: Phase6bLocale,
): { scenarioId: Phase6bScenarioId; output: Phase6bRenderTrialOutput } {
  const scenarioId = resolveScenarioId(state);
  const hasLikedF2 = state.liked.includes('f2');

  if (!hasLikedF2) {
    return {
      scenarioId,
      output: buildNoLikeFixture(state, locale),
    };
  }

  // With Tide Archive Like active and annotations revoked while tonight is off:
  if (!state.evidence && !state.tonight && !state.taste) {
    return {
      scenarioId,
      output: buildLikedNoEvidenceNoTaste(locale),
    };
  }

  return {
    scenarioId,
    output: PHASE6B_SCENARIO_FIXTURES[scenarioId][locale],
  };
}

export function getQuickPromptLabels(locale: Phase6bLocale) {
  return locale === 'en'
    ? {
        alternative: 'What about the other one?',
        why: 'Why this pick?',
        relax_tonight: 'Tonight can be slower',
      }
    : {
        alternative: '另一部呢',
        why: '为什么推荐',
        relax_tonight: '今晚可以慢一点',
      };
}

function filmName(code: Phase6bFilmCode | null, locale: Phase6bLocale): string {
  if (!code) return '';
  const meta = PHASE6B_FILM_DISPLAY_META[code];
  return locale === 'en' ? `“${meta.en}”` : `《${meta.zh}》`;
}

/**
 * Builds an accurate, locale-reactive transition explanation strictly from
 * the user's ACTUAL action and the real `(prevState, nextState)` / `(prevLead, nextLead)` diff.
 * Works identically in BOTH built-in fixture mode AND `resolveTrial`-injected mode.
 * Never infers what happened solely from `prevScenario -> nextScenario`.
 */
export function getTransitionReason(
  transition: Phase6bTransitionRecord | null,
  locale: Phase6bLocale,
): string | null {
  if (!transition) return null;
  const { action, prevState, nextState, prevLead, nextLead } = transition;
  const isEn = locale === 'en';
  const hasLike = nextState.liked.includes('f2');
  const leadChanged = prevLead !== nextLead && prevLead !== null && nextLead !== null;
  const leadShift = leadChanged
    ? isEn
      ? ` Lead changed from ${filmName(prevLead, locale)} to ${filmName(nextLead, locale)}.`
      : ` 首位从${filmName(prevLead, locale)}变为${filmName(nextLead, locale)}。`
    : '';

  switch (action) {
    case 'unlike_f2': {
      if (prevState.taste && nextState.taste) {
        if (!nextState.evidence) {
          return isEn
            ? `Removed your independent Like on “Tide Archive”; “Enjoys setups & payoffs” remains confirmed, though it isn’t used in ranking because annotations are revoked and no Like is active.${leadShift}`
            : `已取消《潮汐档案》的独立喜欢；“喜欢伏笔回收”仍保持确认，但因剧情与节奏标注已撤权且无有效喜欢，本轮排序没有使用它。${leadShift}`;
        }
        const noStrengthNote = !nextState.tonight
          ? isEn
            ? ' With no active Like, order does not say which film is better.'
            : ' 眼下没有可参考的喜欢，先后不代表高下。'
          : '';
        return isEn
          ? `Removed your independent Like on “Tide Archive”; “Enjoys setups & payoffs” remains confirmed, but it isn’t used in ranking without an active Like.${leadShift}${noStrengthNote}`
          : `已取消《潮汐档案》的独立喜欢；“喜欢伏笔回收”仍保持确认，但因缺少有效喜欢作为参考，本轮排序没有使用它。${leadShift}${noStrengthNote}`;
      }
      if (!nextState.tonight && nextLead) {
        return isEn
          ? `Removed your independent Like on “Tide Archive”. Showing the basic candidate order with no active Like—order does not say which film is better.${leadShift}`
          : `已取消《潮汐档案》的独立喜欢。当前没有可参考的喜欢，列表改为基础候选顺序，先后不代表高下。${leadShift}`;
      }
      if (nextState.tonight && nextState.evidence) {
        return isEn
          ? `Removed your independent Like on “Tide Archive”. Keeping verified brisk-opening picks within 110 min; with no active Like, order does not say which is better.${leadShift}`
          : `已取消《潮汐档案》的独立喜欢。当前仅保留 110 分钟内可核验的快开场影片；无参考喜欢，先后不代表高下。${leadShift}`;
      }
      return isEn
        ? 'Removed your independent Like on “Tide Archive”.'
        : '已取消《潮汐档案》的独立喜欢。';
    }

    case 'like_f2': {
      if (nextState.taste && nextState.evidence) {
        return isEn
          ? `Re-liked “Tide Archive”. You did not re-confirm the short-note preference—your previously confirmed “Enjoys setups & payoffs” is active in ranking again.${leadShift}`
          : `已重新喜欢《潮汐档案》。你没有重新确认短评偏好；此前已确认的“喜欢伏笔回收”恢复参与本轮排序。${leadShift}`;
      }
      if (nextState.taste && !nextState.evidence) {
        return isEn
          ? 'Re-liked “Tide Archive”. “Enjoys setups & payoffs” remains confirmed, though it stays unused while annotations are revoked.'
          : '已重新喜欢《潮汐档案》。“喜欢伏笔回收”仍保持确认，但剧情与节奏标注尚未恢复，本轮排序仍未使用它。';
      }
      return isEn
        ? `Re-liked “Tide Archive” without changing short-note confirmation status.${leadShift}`
        : `已重新喜欢《潮汐档案》，未改变短评偏好确认状态。${leadShift}`;
    }

    case 'confirm_taste': {
      if (hasLike && nextState.evidence) {
        return isEn
          ? `Confirmed “Enjoys setups & payoffs”.${leadShift || ' Updated order using your active Like and narrative annotations.'}`
          : `已确认“喜欢伏笔回收”。${leadShift || '已结合独立喜欢与叙事标注更新排序。'}`;
      }
      if (!hasLike && !nextState.evidence) {
        return isEn
          ? 'Confirmed “Enjoys setups & payoffs”, but it isn’t used in ranking yet because annotations are revoked and no Like is active.'
          : '已确认“喜欢伏笔回收”，但剧情与节奏标注已撤权且当前没有有效喜欢，本轮排序暂未使用它。';
      }
      if (!hasLike) {
        return isEn
          ? 'Confirmed “Enjoys setups & payoffs”, but without an active Like on “Tide Archive” it isn’t used in ranking yet.'
          : '已确认“喜欢伏笔回收”，但当前没有有效的《潮汐档案》独立喜欢作为参考，本轮排序暂未使用它。';
      }
      return isEn
        ? 'Confirmed “Enjoys setups & payoffs”, but annotations are revoked so it isn’t used in ranking yet.'
        : '已确认“喜欢伏笔回收”，但剧情与节奏标注已撤权，本轮排序暂未使用它。';
    }

    case 'withdraw_taste': {
      const keepPart =
        nextState.tonight && nextState.evidence
          ? isEn
            ? 'keeping tonight’s brisk-opening rule'
            : '保留今晚快开场要求'
          : isEn
            ? 'other settings remain intact'
            : '其余条件不变';
      return isEn
        ? `Withdrew “Enjoys setups & payoffs”; ${keepPart}.${leadShift}`
        : `已撤回“喜欢伏笔回收”；${keepPart}。${leadShift}`;
    }

    case 'confirm_tonight': {
      if (!nextState.evidence) {
        return isEn
          ? 'Turned on “No slow burn tonight”. Because annotations are revoked, brisk openings can’t be verified—leaving the list empty without silently relaxing.'
          : '已开启“今晚不想慢热”。由于剧情与节奏标注已撤权，无法核验快开场影片，暂不展示候选且不会自动放宽。';
      }
      return isEn
        ? `Confirmed “No slow burn tonight”; keeping verified brisk-opening picks (≤ 110 min).${leadShift}`
        : `已确认“今晚不想慢热”，仅保留可核验的快开场影片（≤ 110 分钟）。${leadShift}`;
    }

    case 'withdraw_tonight':
    case 'relax_tonight': {
      if (!nextState.evidence) {
        const tastePart = nextState.taste
          ? isEn
            ? '“Enjoys setups & payoffs” remains confirmed, but '
            : '“喜欢伏笔回收”仍保持确认，但'
          : '';
        const noLikePart = !hasLike
          ? isEn
            ? ' No Like is active, so order does not say which film is better.'
            : ' 眼下没有可参考的喜欢，先后不代表高下。'
          : '';
        return isEn
          ? `You explicitly relaxed tonight’s pacing rule. ${tastePart}annotations remain revoked, so only basic titles within 110 min are shown with no plot or pacing claims.${noLikePart}`
          : `你已主动放宽今晚节奏限制。${tastePart}剧情与节奏标注仍未授权，当前仅展示 110 分钟内的基础候选顺序，不包含剧情或节奏说明。${noLikePart}`;
      }
      const tastePart = nextState.taste
        ? isEn
          ? '“Enjoys setups & payoffs” remains confirmed'
          : '“喜欢伏笔回收”仍保持确认'
        : isEn
          ? 'no note preference is confirmed'
          : '未确认短评偏好';
      const likePart = hasLike
        ? isEn
          ? ' and your independent Like is preserved.'
          : '，独立喜欢已保留。'
        : isEn
          ? '; no Like is active, so order does not say which film is better.'
          : '，眼下没有可参考的喜欢，先后不代表高下。';
      return isEn
        ? `Relaxed tonight’s pacing rule only; ${tastePart}${likePart}${leadShift}`
        : `已仅撤回“今晚不想慢热”；${tastePart}${likePart}${leadShift}`;
    }

    case 'revoke_evidence': {
      const tastePart = nextState.taste
        ? isEn
          ? ' “Enjoys setups & payoffs” remains confirmed, but isn’t used in ranking this round.'
          : '“喜欢伏笔回收”仍保持确认，但本轮排序未使用它。'
        : '';
      const tonightPart = nextState.tonight
        ? isEn
          ? ' “No slow burn tonight” was not silently relaxed.'
          : '当前未自动放宽“今晚不想慢热”。'
        : isEn
          ? ' Tonight’s pacing toggle was not changed by you.'
          : '你未修改今晚节奏开关。';
      return isEn
        ? `Simulated plot & annotation revocation: related text, old cards, basis content notes, and dependent replies were removed immediately.${tastePart}${tonightPart}`
        : `已模拟剧情与标注撤权：相关文字、旧卡、依据内容对照与依赖旧资料的历史回复已立即撤下。${tastePart}${tonightPart}`;
    }

    case 'restore_evidence': {
      if (nextState.taste && !hasLike) {
        return isEn
          ? 'Restored simulated editorial license. “Enjoys setups & payoffs” remains confirmed, though it isn’t used without an active Like.'
          : '已恢复模拟编辑部许可。“喜欢伏笔回收”仍保持确认，但因缺少有效喜欢，本轮排序暂未使用它。';
      }
      if (nextState.taste && hasLike) {
        return isEn
          ? `Restored simulated editorial license. Previously confirmed “Enjoys setups & payoffs” is active in ranking again.${leadShift}`
          : `已恢复模拟编辑部许可。此前确认的“喜欢伏笔回收”恢复参与排序。${leadShift}`;
      }
      return isEn
        ? `Restored simulated editorial license.${leadShift}`
        : `已恢复模拟编辑部许可。${leadShift}`;
    }

    case 'undo_note':
      return isEn
        ? `Undid both short-note confirmations; independent Like (${hasLike ? 'on' : 'off'}) and manual 110-min cap were unchanged.`
        : `已撤销本次短评的两项确认；独立喜欢（${hasLike ? '保留' : '当前已取消'}）与手动 110 分钟筛选状态未改变。`;

    case 'clear_derived':
      return isEn
        ? `Cleared all session-derived preferences and chat history; independent Like (${hasLike ? 'on' : 'off'}) and manual 110-min cap were unchanged.`
        : `已清除全部会话派生偏好与对话记录；独立喜欢（${hasLike ? '保留' : '当前已取消'}）与手动 110 分钟筛选未受影响。`;

    case 'expire_session':
      return isEn
        ? `Simulated session expiry: derived preferences cleared; independent Like (${hasLike ? 'on' : 'off'}) and manual 110-min cap were preserved.`
        : `已模拟跨会话/到期：会话派生偏好已清空，独立喜欢（${hasLike ? '保留' : '当前已取消'}）与手动 110 分钟筛选保留。`;

    case 'jump_scenario':
    case 'reset':
    default:
      return null;
  }
}
