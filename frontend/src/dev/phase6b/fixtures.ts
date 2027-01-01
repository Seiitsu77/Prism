/**
 * Prism Phase 6B — Fixed synthetic fixtures (`synthetic-prism-6b-v1`).
 * LOCAL DEV & TEST ONLY — excluded from production builds via `import.meta.env.DEV`.
 * - Contains ZERO real catalog entries, ZERO user records, ZERO network calls.
 * - Pre-authored deterministic `render_trial`-shaped outputs; the UI never sorts or rewrites explanations.
 */

import type {
  Phase6bFilmCode,
  Phase6bFilmDisplayMeta,
  Phase6bFilmRecord,
  Phase6bLocale,
  Phase6bRenderTrialOutput,
  Phase6bScenarioId,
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
  tasteDescZh: '记录为本次会话确认的叙事偏好（需独立 Like《潮汐档案》仍有效才生效）',
  tasteDescEn: 'Session-confirmed narrative preference (takes effect only while Tide Archive Like stays active)',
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
 * Replaceable deterministic display fixtures matching `render_trial(state, ranked, locale)`.
 * Integration owners can pass Claude's real JSON directly into `<Phase6bDisplayView trial={...} />`.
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
          text: '当前未确认短评偏好，仅按基础结构顺序排列（与《潮汐档案》的独立喜欢记录保留）。',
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
          text: 'Neither note preference is confirmed yet; showing the baseline structural order (your independent Tide Archive Like stays saved).',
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
        '你已亲自取消今晚的节奏限制。由于剧情与节奏标注目前仍未授权，这一版只按基础结构和 110 分钟上限排序，不介绍剧情或开场节奏。',
      alternative: '列表第二部是《零点急件》（98 分钟），当前仅展示基础片名与时长信息。',
      basis: [
        {
          kind: 'filter',
          text: '已按手动 110 分钟上限筛选（124 分钟的《长夜回铃》未入选）。今晚节奏限制已由你主动取消。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: '剧情标注已撤权，叙事偏好通道已暂停，仅按基础结构顺序排列（《潮汐档案》独立喜欢仍保留）。',
          refs: ['like.f2', 'v3.b1.ranking'],
        },
      ],
    },
    en: {
      snapshot: PHASE6B_SNAPSHOT,
      order: ['b1', 'b2', 'b3', 'b5'],
      lead: 'b1',
      reply:
        'You relaxed tonight’s pacing rule. Because plot and pacing annotations remain revoked, this view uses only your 110-minute cap and baseline structural order—no plot details or pacing claims are included.',
      alternative: 'Midnight Dispatch (98 min) is second in line, showing basic title and runtime only.',
      basis: [
        {
          kind: 'filter',
          text: 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded). Tonight’s pacing rule was relaxed by you.',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: 'With annotations revoked, the narrative preference channel is paused; showing baseline structural order only (your Tide Archive Like remains saved).',
          refs: ['like.f2', 'v3.b1.ranking'],
        },
      ],
    },
  },
};

export function resolveScenarioId(state: Phase6bTrialState): Phase6bScenarioId {
  if (!state.evidence) {
    return state.tonight ? 'S4' : 'S5';
  }
  if (state.taste && state.tonight) return 'S3';
  if (!state.taste && state.tonight) return 'S1';
  if (state.taste && !state.tonight) return 'S2';
  return 'S0';
}

/**
 * Pure deterministic fixture selector for local preview.
 * Does NOT sort items or infer licensing. Respects:
 * - `max_minutes === null` (only when user manually removes 110 min cap) — keeps `b4` note honest.
 * - `liked` missing `f2` — falls back to non-taste structural order (`S3 -> S1`, `S2 -> S0`).
 */
export function selectTrialFixture(
  state: Phase6bTrialState,
  locale: Phase6bLocale,
): { scenarioId: Phase6bScenarioId; output: Phase6bRenderTrialOutput } {
  const hasLikedF2 = state.liked.includes('f2');
  const effectiveState: Phase6bTrialState = {
    ...state,
    taste: state.taste && hasLikedF2,
  };
  const scenarioId = resolveScenarioId(effectiveState);
  const base = PHASE6B_SCENARIO_FIXTURES[scenarioId][locale];

  // Explicit non-f2-liked note so we never claim the user likes Tide Archive after unliking.
  if (state.taste && !hasLikedF2 && state.evidence) {
    const reply =
      locale === 'en'
        ? state.tonight
          ? 'Since you removed your Like on Tide Archive, the payoff signal isn’t applied. Keeping Midnight Dispatch first for its brisk opening within 110 minutes.'
          : 'Since you removed your Like on Tide Archive, the payoff signal isn’t applied. Showing the baseline structural order within 110 minutes.'
        : state.tonight
          ? '你已取消对《潮汐档案》的独立喜欢，因此不再叠加伏笔偏好信号；当前仅按今晚快开场把《零点急件》排在首位。'
          : '你已取消对《潮汐档案》的独立喜欢，因此不再叠加伏笔偏好信号；当前仅按基础结构顺序排列。';
    return {
      scenarioId,
      output: {
        ...base,
        reply,
        basis: base.basis.map((b) =>
          b.kind === 'ranking'
            ? {
                ...b,
                text:
                  locale === 'en'
                    ? 'Tide Archive Like is inactive, so the narrative preference channel is paused.'
                    : '《潮汐档案》的独立喜欢已取消，叙事偏好通道已暂停。',
              }
            : b,
        ),
      },
    };
  }

  return { scenarioId, output: base };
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

export function getTransitionReason(
  prevScenario: Phase6bScenarioId | null,
  nextScenario: Phase6bScenarioId,
  locale: Phase6bLocale,
): string | null {
  if (prevScenario === 'S1' && nextScenario === 'S3') {
    return locale === 'en'
      ? 'Lead changed from Midnight Dispatch to A Beat Missing because you confirmed “Enjoys setups & payoffs” inside the two verified brisk-opening picks.'
      : '首选从《零点急件》变成了《失拍一秒》：在两部快开场影片里，因为你确认了“喜欢伏笔回收”，同属该标注的《失拍一秒》排到了前面。';
  }
  if (prevScenario === 'S3' && nextScenario === 'S1') {
    return locale === 'en'
      ? 'Withdrew “Enjoys setups & payoffs”; keeping tonight’s brisk-opening rule so Midnight Dispatch moves back to the top.'
      : '已撤回“喜欢伏笔回收”；保留今晚快开场要求，《零点急件》回到首位。';
  }
  if (prevScenario === 'S3' && nextScenario === 'S2') {
    return locale === 'en'
      ? 'Relaxed tonight’s pacing rule only; your payoff preference stays active, so Stillwater Index moves to the top.'
      : '已仅撤回“今晚不想慢热”；“喜欢伏笔回收”仍然保留，《静水索引》回到首位。';
  }
  if (prevScenario === 'S4' && nextScenario === 'S5') {
    return locale === 'en'
      ? 'You explicitly relaxed tonight’s pacing rule. Showing baseline structural order with no plot or pacing claims.'
      : '你已主动放宽今晚节奏限制。当前仅展示基础结构排序，不包含剧情与节奏说明。';
  }
  return null;
}
