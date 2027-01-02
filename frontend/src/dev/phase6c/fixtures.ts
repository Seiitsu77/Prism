/**
 * Prism Phase 6C — Fixed synthetic fixtures (`synthetic-prism-6b-v1`).
 * LOCAL DEV & TEST ONLY — excluded from production builds via `import.meta.env.DEV`.
 * - Looks up deterministic outputs strictly by FULL input key (`liked`, `max_minutes`, `taste`,
 *   `tonight`, `evidence`, `variant`, `locale`). NEVER sorts candidates or computes V3 scores.
 * - ZERO real catalog entries, ZERO Wikipedia/external URLs, ZERO network calls.
 * - Never imports from `src/test/`.
 */

import type {
  Phase6cBasisEntry,
  Phase6cFilmCode,
  Phase6cFilmMeta,
  Phase6cLocale,
  Phase6cPreferenceMode,
  Phase6cRenderTrialOutput,
  Phase6cSourceInfo,
  Phase6cTransitionRecord,
  Phase6cTrialState,
  Phase6cVariant,
} from './types';

export const PHASE6C_SNAPSHOT = 'synthetic-prism-6b-v1';

export const PHASE6C_INITIAL_STATE: Phase6cTrialState = {
  liked: [],
  max_minutes: 110,
  taste: false,
  tonight: false,
  evidence: true,
};

export const PHASE6C_DEFAULT_VARIANT: Phase6cVariant = 'direct';

export const PHASE6C_SOURCE_INFO: Phase6cSourceInfo = {
  attribution_zh: '虚构编辑部 · 影评资料室（合成样例）',
  attribution_en: 'Fictional Editorial Desk · Archive (synthetic sample)',
  revision_zh: '修订 v1 · 2027-01-01',
  revision_en: 'Revision v1 · 2027-01-01',
  license_zh: '合成试用许可：仅限本地预览展示，不用于训练或对外分发。',
  license_en: 'Synthetic trial license: local preview display only; no training or redistribution.',
  edit_note_zh:
    '剧情介绍已摘录不含剧透的开场描述；节奏与叙事标签经本轮样例核对。《雾站》暂无可用资料，未作补写。',
  edit_note_en:
    'Plot notes use spoiler-free opening excerpts; pacing and narrative labels are checked for this sample. Fog Station has no record and is left blank.',
};

export const PHASE6C_SHORT_NOTE = {
  quoteZh: '喜欢伏笔回收，但今晚不想看慢热的',
  quoteEn: 'I love foreshadowing payoffs, but tonight I do not want a slow burn.',
  tasteLabelZh: '喜欢伏笔回收',
  tasteLabelEn: 'Enjoys setups & payoffs',
  tasteHintZh: '可在没有点赞时直接参考（沿用原排序模式下仅在同时点赞参考片时生效）',
  tasteHintEn: 'Used directly without a Like in the direct option (reference-only in keep-original mode)',
  tonightLabelZh: '今晚不想慢热',
  tonightLabelEn: 'No slow burn tonight',
  tonightHintZh: '硬性筛选：只要开启，两种方式都会仅保留已核验的快开场影片',
  tonightHintEn: 'Hard filter: whenever on, both modes keep only verified brisk-opening films',
  refFilmNoteZh: '参考片：《潮汐档案》（2019 · 118 分钟，不在候选池内）',
  refFilmNoteEn: 'Reference film: Tide Archive (2019 · 118 min, outside the candidate pool)',
};

export const PHASE6C_FILMS: Record<Phase6cFilmCode, Phase6cFilmMeta> = {
  f2: {
    code: 'f2',
    zh: '潮汐档案',
    en: 'Tide Archive',
    year: 2019,
    minutes: 118,
    pacing: 'slow',
    narrative: 'payoff',
    premise_zh: '档案员对照几个月的潮汐日志，早先的笔误后来成为线索。',
    premise_en: 'An archivist compares months of tide logs. Early slips of the pen become clues.',
    spoiler_zh: null,
    spoiler_en: null,
  },
  b1: {
    code: 'b1',
    zh: '静水索引',
    en: 'Stillwater Index',
    year: 2021,
    minutes: 98,
    pacing: 'slow',
    narrative: 'payoff',
    premise_zh: '编目员逐周整理渡口来信，先前错位的页码慢慢显出联系。',
    premise_en: 'A clerk sorts ferry letters week by week. Misplaced page numbers gradually connect.',
    spoiler_zh: '错位的页码最终拼出渡口改线前最后一班船的时刻表。',
    spoiler_en: 'The misplaced page numbers form the timetable of the last ferry before the route changed.',
  },
  b2: {
    code: 'b2',
    zh: '零点急件',
    en: 'Midnight Dispatch',
    year: 2021,
    minutes: 98,
    pacing: 'fast',
    narrative: 'chase',
    premise_zh: '发车铃一响，骑手立刻追赶送错的邮车。',
    premise_en: 'At the first bell, a rider races after a misrouted mail truck.',
    spoiler_zh: '骑手追上后发现邮车改道是为了护送一箱错寄的老胶片。',
    spoiler_en: 'The rider discovers the truck was rerouted to protect a mislabelled crate of film reels.',
  },
  b3: {
    code: 'b3',
    zh: '失拍一秒',
    en: 'A Beat Missing',
    year: 2021,
    minutes: 98,
    pacing: 'fast',
    narrative: 'payoff',
    premise_zh: '开场直播就断了一秒。导播立刻追查，开头两次不起眼的杂音后来都派上用场。',
    premise_en:
      'A live broadcast drops a second as the film opens. The director investigates at once. Two faint noises from the opening matter later.',
    spoiler_zh: '开头两次杂音来自导播室提前录好的备用音轨，用来掩盖切台时间差。',
    spoiler_en:
      'The two faint noises came from a pre-recorded backup feed used to mask a switching delay.',
  },
  b4: {
    code: 'b4',
    zh: '长夜回铃',
    en: 'Long Night Callback',
    year: 2021,
    minutes: 124,
    pacing: 'fast',
    narrative: 'payoff',
    premise_zh: '开场电话就被切断，接线员马上追查，先前的停顿后来成为线索。',
    premise_en:
      'The first call cuts out. An operator investigates immediately. An early pause becomes a clue.',
    spoiler_zh: null,
    spoiler_en: null,
  },
  b5: {
    code: 'b5',
    zh: '雾站',
    en: 'Fog Station',
    year: 2021,
    minutes: 98,
    pacing: null,
    narrative: null,
    premise_zh: null,
    premise_en: null,
    spoiler_zh: null,
    spoiler_en: null,
  },
};

/** Build the exact full-input lookup key (never truncates inputs, never uses numeric rank rules). */
export function buildPhase6cKey(
  state: Phase6cTrialState,
  variant: Phase6cVariant,
  locale: Phase6cLocale,
): string {
  const likedPart = state.liked.includes('f2') ? 'f2' : 'none';
  return [
    `liked=${likedPart}`,
    `max=${state.max_minutes ?? 'none'}`,
    `taste=${state.taste}`,
    `tonight=${state.tonight}`,
    `evidence=${state.evidence}`,
    `variant=${variant}`,
    `locale=${locale}`,
  ].join('|');
}

function emptyOutput(): Phase6cRenderTrialOutput {
  return {
    snapshot: PHASE6C_SNAPSHOT,
    order: [],
    lead: null,
    reply: '',
    alternative: null,
    basis: [],
    preference_mode: 'none',
  };
}

function makeOutput(
  order: Phase6cFilmCode[],
  preference_mode: Phase6cPreferenceMode,
  reply: string,
  alternative: string | null,
  basis: Phase6cBasisEntry[],
): Phase6cRenderTrialOutput {
  return {
    snapshot: PHASE6C_SNAPSHOT,
    order,
    lead: order[0] ?? null,
    reply,
    alternative,
    basis,
    preference_mode,
  };
}

function emptyReplyFor(locale: Phase6cLocale): Phase6cRenderTrialOutput {
  return {
    ...emptyOutput(),
    reply:
      locale === 'en'
        ? 'Story and pacing notes are currently paused, so I cannot verify which films open briskly. I left the list empty instead of silently relaxing your limit. Choose “Tonight can be slower” whenever you want to see the baseline list.'
        : '剧情与节奏资料目前已撤下，我现在没法核验哪几部开场够快，所以先不放候选，也不会悄悄放宽限制。想看回基础片单，请点“今晚可以慢一点”。',
  };
}

function buildEntry(
  hasLike: boolean,
  taste: boolean,
  tonight: boolean,
  evidence: boolean,
  variant: Phase6cVariant,
  locale: Phase6cLocale,
): Phase6cRenderTrialOutput {
  const isEn = locale === 'en';

  // Hard filter rule: tonight on without story/pacing evidence -> always empty.
  if (tonight && !evidence) {
    return emptyReplyFor(locale);
  }

  // Case: No Like, taste on, tonight on, evidence on.
  if (!hasLike && taste && tonight && evidence) {
    if (variant === 'direct') {
      return makeOutput(
        ['b3', 'b2'],
        'direct',
        isEn
          ? 'Because you confirmed “Enjoys setups & payoffs” and “No slow burn tonight”, I put A Beat Missing first—even without any Like. The broadcast drops a second right at the start and the director investigates at once, and those two faint opening noises matter later. It runs 98 minutes, inside your 110-minute cap.'
          : '你还没有点赞，但已经确认了“喜欢伏笔回收”和“今晚不想慢热”，所以我直接把《失拍一秒》放在前面。开场直播就断了一秒，导播马上追查，开头两次不起眼的杂音后面也会派上用场。98 分钟，刚好在你留的 110 分钟里。',
        isEn
          ? 'Midnight Dispatch (98 min) also opens briskly: at the first bell, a rider races after a misrouted mail truck. Its notes do not mention early setups paying off, which does not mean it lacks them.'
          : '另一部《零点急件》（98 分钟）开场同样利落，发车铃一响骑手就追赶送错的邮车。现有资料没有提到前后呼应，但这不代表它没有伏笔。',
        [
          {
            kind: 'ranking',
            text: isEn
              ? 'Ranked directly from your confirmed preference for setups & payoffs (no Like or reference film was used).'
              : '这次直接按你已确认的“喜欢伏笔回收”将对应影片提前，没有使用点赞记录或虚拟参考片。',
            refs: ['r9.taste', 'b3.narrative'],
          },
          {
            kind: 'filter',
            text: isEn
              ? 'Both options are verified brisk openings within your manual 110-minute cap (Long Night Callback at 124 min, Slow-opening Stillwater Index, and unknown-pacing Fog Station are excluded).'
              : '已遵守手动 110 分钟上限和今晚快开场筛选（124 分钟《长夜回铃》、慢开场《静水索引》与节奏未知《雾站》未入选）。',
            refs: ['manual.max_minutes', 'r9.tonight', 'b3.pacing', 'b2.pacing'],
          },
          {
            kind: 'content',
            text: isEn
              ? 'A Beat Missing: two faint noises from the opening matter later (spoiler-free excerpt · Fictional Editorial Desk).'
              : '《失拍一秒》：开场直播断了一秒，开头两次不起眼的杂音后来派上用场（虚构编辑部摘录）。',
            refs: ['b3.premise'],
          },
        ],
      );
    }

    return makeOutput(
      ['b2', 'b3'],
      'none',
      isEn
        ? 'You are viewing “Keep original order”. Both films still satisfy “No slow burn tonight” and your 110-minute cap, so you can start with Midnight Dispatch (98 min). Because there is no active Like, your payoff preference is not moving the order here.'
        : '当前是“沿用原排序”方式，两部影片都遵守了“今晚不想慢热”和 110 分钟上限。因为没有点赞参考片，你的伏笔偏好不会改变这里的顺序，可以先看《零点急件》（98 分钟）。',
      isEn
        ? 'A Beat Missing (98 min) also opens briskly when a live broadcast drops a second. Its notes mention early faint noises paying off later—there is no Like to rank by here, so this order does not mean one is better.'
        : '另一部《失拍一秒》（98 分钟）同样开场利落，且资料提到了前后呼应。眼下没有点赞参考，这里的先后不代表强弱。',
      [
        {
          kind: 'ranking',
          text: isEn
            ? 'Kept the original order. “Enjoys setups & payoffs” is confirmed, though it is not used here without a Like reference.'
            : '沿用原排序。“喜欢伏笔回收”仍保持确认，但在当前方式且无点赞参考时未参与排序。',
          refs: ['v3.b2.ranking', 'r9.taste'],
        },
        {
          kind: 'filter',
          text: isEn
            ? 'Both films pass the brisk-opening filter and your manual 110-minute cap.'
            : '已按手动 110 分钟上限与今晚快开场筛选，仅保留两部已核验快开场影片。',
          refs: ['manual.max_minutes', 'r9.tonight', 'b2.pacing', 'b3.pacing'],
        },
        {
          kind: 'content',
          text: isEn
            ? 'Midnight Dispatch: at the first bell, a rider races after a misrouted mail truck (spoiler-free excerpt).'
            : '《零点急件》：发车铃一响，骑手立刻追赶送错的邮车（虚构编辑部摘录）。',
          refs: ['b2.premise'],
        },
      ],
    );
  }

  // Case: No Like, taste on, tonight off, evidence on.
  if (!hasLike && taste && !tonight && evidence) {
    if (variant === 'direct') {
      return makeOutput(
        ['b3', 'b1', 'b5', 'b2'],
        'direct',
        isEn
          ? 'With no pacing limit tonight, two films match your confirmed preference for setups & payoffs: A Beat Missing and Stillwater Index (both 98 min). You can start with either—I am showing A Beat Missing first, and the pair are equally matched.'
          : '今晚不限制开场节奏，共有两部符合你确认的“喜欢伏笔回收”：《失拍一秒》和《静水索引》（都是 98 分钟）。两部同样符合，这里先列出《失拍一秒》，先后不代表谁更好。',
        isEn
          ? 'Stillwater Index (98 min) also fits: a clerk sorts ferry letters week by week as misplaced page numbers gradually connect. It opens more slowly than A Beat Missing.'
          : '另一部《静水索引》（98 分钟）同样符合：编目员逐周整理渡口来信，先前错位的页码慢慢显出联系，但开场节奏偏慢。',
        [
          {
            kind: 'ranking',
            text: isEn
              ? 'Moved both payoff-labelled films ahead directly from your confirmed note preference (no Like used). A Beat Missing and Stillwater Index are equally matched—order does not imply a preference gap.'
              : '直接按你确认的“喜欢伏笔回收”将两部对应标注的影片提前（未使用点赞）。《失拍一秒》与《静水索引》同样符合，先后不代表高下。',
            refs: ['r9.taste', 'b3.narrative', 'b1.narrative'],
          },
          {
            kind: 'filter',
            text: isEn
              ? 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded). No tonight pacing limit is active.'
              : '已按手动 110 分钟上限筛选（124 分钟《长夜回铃》未入选）。当前未开启今晚节奏限制。',
            refs: ['manual.max_minutes'],
          },
          {
            kind: 'content',
            text: isEn
              ? 'Both A Beat Missing and Stillwater Index carry verified setups-and-payoffs notes. Fog Station has no story record, so it is not treated as a mismatch.'
              : '《失拍一秒》与《静水索引》均有伏笔回收标注；《雾站》暂无资料，没有被当成不符合。',
            refs: ['b3.premise', 'b1.premise'],
          },
        ],
      );
    }

    return makeOutput(
      ['b5', 'b2', 'b3', 'b1'],
      'none',
      isEn
        ? 'You could start with Fog Station (98 min). Nothing is on record yet about its story or pacing, so I will not guess. Under “Keep original order” without a Like, your payoff preference is paused and the order does not say which film is better.'
        : '可以先看《雾站》（98 分钟）。它的剧情和节奏都还没有记录，我就不猜了。在“沿用原排序”且无点赞的情况下，你的伏笔偏好未改变排序，先后也不代表高下。',
      isEn
        ? 'Midnight Dispatch (98 min) is also under 110 minutes: at the first bell, a rider races after a misrouted mail truck. There is no Like to rank by here, so both are equally placed.'
        : '另一部可以先看《零点急件》（98 分钟）：发车铃一响，骑手立刻追赶送错的邮车。眼下没有点赞参考，先后不代表强弱。',
      [
        {
          kind: 'ranking',
          text: isEn
            ? 'Kept the original order without an active Like. “Enjoys setups & payoffs” remains confirmed but is not applied in this mode.'
            : '沿用原排序，无点赞参考。“喜欢伏笔回收”仍保持确认，但未在本模式下参与排序，先后不代表高下。',
          refs: ['v3.b5.ranking', 'r9.taste'],
        },
        {
          kind: 'filter',
          text: isEn
            ? 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded).'
            : '已按手动 110 分钟上限筛选（124 分钟《长夜回铃》未入选）。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'content',
          text: isEn
            ? 'Fog Station has no outline or pacing record yet, so nothing is guessed.'
            : '《雾站》暂无剧情梗概与节奏记录，不做任何猜测。',
          refs: ['b5.year'],
        },
      ],
    );
  }

  // Case: No Like, taste off, tonight on, evidence on. (Same order in both variants!)
  if (!hasLike && !taste && tonight && evidence) {
    return makeOutput(
      ['b2', 'b3'],
      'none',
      isEn
        ? 'Two verified brisk-opening films fit your 110-minute cap tonight: Midnight Dispatch and A Beat Missing (both 98 min). You can start with Midnight Dispatch—at the first bell, a rider races after a misrouted mail truck. With no Like and no confirmed payoff preference, both fit equally.'
        : '符合今晚快开场和 110 分钟上限的一共有两部：《零点急件》和《失拍一秒》（都是 98 分钟）。可以先看《零点急件》，发车铃一响骑手就追赶送错的邮车。目前没有点赞也没有确认叙事偏好，两部同样符合。',
      isEn
        ? 'A Beat Missing (98 min) also opens briskly: a live broadcast drops a second and the director investigates at once. Both films are equally matched right now.'
        : '另一部《失拍一秒》（98 分钟）同样开场利落：直播一开场就断了一秒，导播立刻追查。当前两部同样符合，先后不代表高下。',
      [
        {
          kind: 'ranking',
          text: isEn
            ? 'No active Like and no confirmed narrative preference yet; both brisk-opening picks are equally matched.'
            : '没有点赞记录，也未确认叙事偏好；两部快开场影片同样符合，先后不代表高下。',
          refs: ['v3.b2.ranking'],
        },
        {
          kind: 'filter',
          text: isEn
            ? 'Filtered by your manual 110-minute cap and verified brisk openings (Stillwater Index opens slowly, Fog Station has unknown pacing, and Long Night Callback runs 124 min).'
            : '已按手动 110 分钟上限与已核验快开场筛选（《静水索引》偏慢、《雾站》节奏未知、《长夜回铃》124 分钟未入选）。',
          refs: ['manual.max_minutes', 'r9.tonight', 'b2.pacing', 'b3.pacing'],
        },
        {
          kind: 'content',
          text: isEn
            ? 'Midnight Dispatch: at the first bell, a rider races after a misrouted mail truck (spoiler-free excerpt).'
            : '《零点急件》：发车铃一响，骑手立刻追赶送错的邮车（虚构编辑部摘录）。',
          refs: ['b2.premise'],
        },
      ],
    );
  }

  // Case: No Like, taste off, tonight off, evidence on. (Initial state!)
  if (!hasLike && !taste && !tonight && evidence) {
    return makeOutput(
      ['b5', 'b2', 'b3', 'b1'],
      'none',
      isEn
        ? 'You could start with Fog Station (98 min)—its story and pacing have no record yet, so I will not guess. With no Like and neither note switch confirmed yet, this baseline order does not say which film is better.'
        : '可以先看《雾站》（98 分钟），它的剧情和节奏都还没有记录，我就不猜了。目前没有点赞，短评里的两项偏好也还没确认，这里的先后不代表强弱。',
      isEn
        ? 'Midnight Dispatch (98 min) is another option: at the first bell, a rider races after a misrouted mail truck. This order does not indicate a preference gap.'
        : '另一部可以先看《零点急件》（98 分钟）：发车铃一响，骑手立刻追赶送错的邮车。当前先后不代表高下。',
      [
        {
          kind: 'ranking',
          text: isEn
            ? 'No active Like and no confirmed note preferences yet; showing the baseline list without implying which film is stronger.'
            : '暂无点赞与已确认的短评偏好，仅展示基础片单，先后不代表强弱。',
          refs: ['v3.b5.ranking'],
        },
        {
          kind: 'filter',
          text: isEn
            ? 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded).'
            : '已按手动 110 分钟上限筛选（124 分钟《长夜回铃》未入选）。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'content',
          text: isEn
            ? 'Fog Station has no outline or pacing record yet, so nothing is inferred.'
            : '《雾站》暂无剧情梗概与节奏记录，不做任何猜测。',
          refs: ['b5.year'],
        },
      ],
    );
  }

  // Case: No Like, tonight off, evidence off (taste true or false).
  if (!hasLike && !tonight && !evidence) {
    const tasteNoteZh = taste
      ? '“喜欢伏笔回收”仍保持确认，但剧情资料已撤下，本轮排序没有使用它。'
      : '当前未确认短评偏好。';
    const tasteNoteEn = taste
      ? '“Enjoys setups & payoffs” stays confirmed, though it is not used while story notes are paused.'
      : 'No note preference is confirmed.';
    return makeOutput(
      ['b5', 'b2', 'b3', 'b1'],
      'none',
      isEn
        ? `Story notes are paused right now, so I am showing titles and runtimes within 110 minutes only—starting with Fog Station (98 min). ${tasteNoteEn} There is no active Like, so the order does not say which is better.`
        : `剧情与节奏资料已撤下，目前仅展示 110 分钟内的片名与时长，可以先看《雾站》（98 分钟）。${tasteNoteZh}眼下没有点赞参考，先后不代表高下。`,
      isEn
        ? 'Midnight Dispatch (98 min) is next, showing basic title and runtime only. The order does not say which is better.'
        : '另一部是《零点急件》（98 分钟），当前仅展示基础片名与时长，先后不代表高下。',
      [
        {
          kind: 'filter',
          text: isEn
            ? 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded).'
            : '已按手动 110 分钟上限筛选（124 分钟《长夜回铃》未入选）。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'ranking',
          text: isEn
            ? `${tasteNoteEn} No active Like; order does not indicate preference strength.`
            : `${tasteNoteZh}眼下没有点赞参考，先后不代表高下。`,
          refs: taste ? ['r9.taste', 'v3.b5.ranking'] : ['v3.b5.ranking'],
        },
      ],
    );
  }

  // Case: With Like (f2), taste on, tonight on, evidence on. (Both variants => reference mode!)
  if (hasLike && taste && tonight && evidence) {
    return makeOutput(
      ['b3', 'b2'],
      'reference',
      isEn
        ? 'Because you liked Tide Archive and confirmed both “Enjoys setups & payoffs” and “No slow burn tonight”, A Beat Missing (98 min) leads based on that liked film and your confirmed preference. The live broadcast drops a second right away, and two faint opening noises matter later.'
        : '你喜欢过《潮汐档案》，同时也确认了“喜欢伏笔回收”和“今晚不想慢热”，所以当前结合你喜欢过的电影和刚确认的偏好，把《失拍一秒》（98 分钟）排在前面：开场断了一秒立刻追查，开头两次杂音后面也派上用场。',
      isEn
        ? 'Midnight Dispatch (98 min) also opens briskly: at the first bell, a rider races after a misrouted mail truck. There is no evidence here to claim it lacks foreshadowing.'
        : '另一部《零点急件》（98 分钟）同样开场利落，发车铃一响骑手就追赶送错的邮车。当前没有证据断定它没有伏笔。',
      [
        {
          kind: 'ranking',
          text: isEn
            ? 'Ordered using Tide Archive—a film you liked—together with your confirmed setups-and-payoffs preference (not double-counted).'
            : '结合你喜欢过的《潮汐档案》与你确认过的“喜欢伏笔回收”一起参与排序（未重复叠加）。',
          refs: ['like.f2', 'r9.taste', 'f2.narrative', 'b3.narrative'],
        },
        {
          kind: 'filter',
          text: isEn
            ? 'Filtered by your manual 110-minute cap and verified brisk openings (Stillwater Index, Fog Station, and 124-min Long Night Callback are excluded).'
            : '已按手动 110 分钟上限与已核验快开场筛选（《静水索引》、《雾站》与 124 分钟《长夜回铃》未入选）。',
          refs: ['manual.max_minutes', 'r9.tonight', 'b3.pacing', 'b2.pacing'],
        },
        {
          kind: 'content',
          text: isEn
            ? 'A Beat Missing: two faint noises from the opening matter later (spoiler-free excerpt).'
            : '《失拍一秒》：开场断了一秒，开头两次不起眼的杂音后来派上用场（虚构编辑部摘录）。',
          refs: ['b3.premise'],
        },
      ],
    );
  }

  // Case: With Like (f2), taste on, tonight off, evidence on. (Both variants => reference mode!)
  if (hasLike && taste && !tonight && evidence) {
    return makeOutput(
      ['b1', 'b3', 'b2', 'b5'],
      'reference',
      isEn
        ? 'Guided by Tide Archive—a film you liked—and your confirmed payoff preference (with no pacing limit tonight), Stillwater Index (98 min) leads. Misplaced page numbers in ferry letters gradually connect.'
        : '结合你喜欢过的《潮汐档案》和确认过的“喜欢伏笔回收”（今晚不限节奏），先推荐《静水索引》（98 分钟）：先前错位的页码会慢慢连起来。',
      isEn
        ? 'A Beat Missing (98 min) also carries early details that pay off later, and opens briskly when a live broadcast drops a second.'
        : '另一部《失拍一秒》（98 分钟）同样属于前后呼应类型，而且开场直播断了一秒就立刻追查，节奏更利落。',
      [
        {
          kind: 'ranking',
          text: isEn
            ? 'Ordered using Tide Archive—a film you liked—together with your confirmed setups-and-payoffs preference (not double-counted).'
            : '结合你喜欢过的《潮汐档案》与你确认过的“喜欢伏笔回收”一起参与排序（未重复叠加）。',
          refs: ['like.f2', 'r9.taste', 'f2.narrative', 'b1.narrative', 'b3.narrative'],
        },
        {
          kind: 'filter',
          text: isEn
            ? 'Filtered by your manual 110-minute cap; slow-opening and unknown-pacing titles remain since no tonight limit is active.'
            : '已按手动 110 分钟上限筛选；未开启今晚节奏限制，偏慢与节奏未知影片均保留。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'content',
          text: isEn
            ? 'Stillwater Index: misplaced page numbers gradually connect (spoiler-free excerpt).'
            : '《静水索引》：先前错位的页码慢慢显出联系（虚构编辑部摘录）。',
          refs: ['b1.premise'],
        },
      ],
    );
  }

  // Case: With Like (f2), taste off, tonight on, evidence on.
  if (hasLike && !taste && tonight && evidence) {
    return makeOutput(
      ['b2', 'b3'],
      'none',
      isEn
        ? 'Keeping your Tide Archive Like and tonight’s brisk-opening rule inside 110 minutes, Midnight Dispatch (98 min) is up first. Your payoff preference is not confirmed right now, so both brisk-opening options sit in baseline order.'
        : '按你保留的《潮汐档案》喜欢和今晚快开场要求，先给你《零点急件》（98 分钟）。目前未确认“喜欢伏笔回收”，两部快开场影片按基础顺序排列。',
      isEn
        ? 'A Beat Missing (98 min) also opens briskly when a live broadcast drops a second.'
        : '另一部《失拍一秒》（98 分钟）同样开场利落，直播断了一秒就立刻追查。',
      [
        {
          kind: 'ranking',
          text: isEn
            ? 'Only your Tide Archive Like is active; no narrative note preference is confirmed right now.'
            : '仅使用《潮汐档案》独立喜欢，未确认叙事偏好，两部影片先后不代表明显高下。',
          refs: ['like.f2', 'v3.b2.ranking'],
        },
        {
          kind: 'filter',
          text: isEn
            ? 'Filtered by your manual 110-minute cap and verified brisk openings.'
            : '已按手动 110 分钟上限与已核验快开场筛选。',
          refs: ['manual.max_minutes', 'r9.tonight', 'b2.pacing', 'b3.pacing'],
        },
        {
          kind: 'content',
          text: isEn
            ? 'Midnight Dispatch: at the first bell, a rider races after a misrouted mail truck (spoiler-free excerpt).'
            : '《零点急件》：发车铃一响，骑手立刻追赶送错的邮车（虚构编辑部摘录）。',
          refs: ['b2.premise'],
        },
      ],
    );
  }

  // Case: With Like (f2), taste off, tonight off, evidence on.
  if (hasLike && !taste && !tonight && evidence) {
    return makeOutput(
      ['b1', 'b2', 'b3', 'b5'],
      'none',
      isEn
        ? 'Using your Tide Archive Like and your 110-minute cap—with neither note switch confirmed yet—you can start with Stillwater Index (98 min). Turn on either switch above whenever you want tonight’s pick tailored further.'
        : '目前只按你喜欢的《潮汐档案》和 110 分钟上限排列，还没套用短评里的两项偏好，可以先看《静水索引》（98 分钟）。想进一步调整，可以分别勾选上面的确认项。',
      isEn
        ? 'Midnight Dispatch (98 min) is next: at the first bell, a rider races after a misrouted mail truck.'
        : '另一部可以看《零点急件》（98 分钟），发车铃一响骑手就追赶送错的邮车。',
      [
        {
          kind: 'ranking',
          text: isEn
            ? 'Tide Archive Like is active; neither note preference is confirmed yet, so the order does not imply a gap in match strength.'
            : '仅按《潮汐档案》独立喜欢与基础结构排列，尚未确认短评偏好，先后不代表明显高下。',
          refs: ['like.f2', 'v3.b1.ranking'],
        },
        {
          kind: 'filter',
          text: isEn
            ? 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded).'
            : '已按手动 110 分钟上限筛选（124 分钟《长夜回铃》未入选）。',
          refs: ['manual.max_minutes'],
        },
        {
          kind: 'content',
          text: isEn
            ? 'Stillwater Index: misplaced page numbers gradually connect (spoiler-free excerpt).'
            : '《静水索引》：先前错位的页码慢慢显出联系（虚构编辑部摘录）。',
          refs: ['b1.premise'],
        },
      ],
    );
  }

  // Remaining case: With Like (f2), tonight off, evidence off (taste true or false).
  const tasteNoteZh = taste
    ? '“喜欢伏笔回收”仍保持确认，但剧情资料已撤下，本轮排序没有使用它。'
    : '当前未确认短评偏好。';
  const tasteNoteEn = taste
    ? '“Enjoys setups & payoffs” remains confirmed, though it is not used while story notes are paused.'
    : 'No note preference is confirmed.';
  return makeOutput(
    ['b1', 'b2', 'b3', 'b5'],
    'none',
    isEn
      ? `Story notes are paused, so this list uses only your Tide Archive Like and 110-minute cap—starting with Stillwater Index (98 min). ${tasteNoteEn} Order does not say which is better.`
      : `剧情与节奏资料已撤下，当前只按你的《潮汐档案》喜欢和 110 分钟上限展示基础片名与时长，可以先看《静水索引》（98 分钟）。${tasteNoteZh}先后不代表高下。`,
    isEn
      ? 'Midnight Dispatch (98 min) is second, showing basic title and runtime only.'
      : '另一部是《零点急件》（98 分钟），当前仅展示基础片名与时长。',
    [
      {
        kind: 'filter',
        text: isEn
          ? 'Filtered by your manual 110-minute cap (124-minute Long Night Callback is excluded).'
          : '已按手动 110 分钟上限筛选（124 分钟《长夜回铃》未入选）。',
        refs: ['manual.max_minutes'],
      },
      {
        kind: 'ranking',
        text: isEn
          ? `Tide Archive Like remains active. ${tasteNoteEn} Order does not say which is better.`
          : `《潮汐档案》独立喜欢仍保留。${tasteNoteZh}先后不代表高下。`,
        refs: taste ? ['like.f2', 'r9.taste', 'v3.b1.ranking'] : ['like.f2', 'v3.b1.ranking'],
      },
    ],
  );
}

/** Pre-materialized 64 deterministic outputs (16 states × 2 variants × 2 locales). */
export const PHASE6C_FIXTURE_TABLE: Record<string, Phase6cRenderTrialOutput> = (() => {
  const table: Record<string, Phase6cRenderTrialOutput> = {};
  for (const hasLike of [false, true]) {
    for (const taste of [false, true]) {
      for (const tonight of [false, true]) {
        for (const evidence of [false, true]) {
          const state: Phase6cTrialState = {
            liked: hasLike ? ['f2'] : [],
            max_minutes: 110,
            taste,
            tonight,
            evidence,
          };
          for (const variant of ['control', 'direct'] as const) {
            for (const locale of ['zh-CN', 'en'] as const) {
              table[buildPhase6cKey(state, variant, locale)] = buildEntry(
                hasLike,
                taste,
                tonight,
                evidence,
                variant,
                locale,
              );
            }
          }
        }
      }
    }
  }
  return table;
})();

/**
 * Pure key-based deterministic lookup (ZERO sorting, ZERO rank calculation).
 * Clones arrays/objects minimally so callers cannot mutate the fixture table.
 */
export function lookupPhase6cFixture(
  state: Phase6cTrialState,
  locale: Phase6cLocale,
  variant: Phase6cVariant,
): Phase6cRenderTrialOutput {
  const key = buildPhase6cKey(state, variant, locale);
  const found = PHASE6C_FIXTURE_TABLE[key];
  if (!found) {
    // Graceful honest empty fallback if an unrecognized manual cap is passed.
    return {
      snapshot: PHASE6C_SNAPSHOT,
      order: [],
      lead: null,
      reply:
        locale === 'en'
          ? 'No synthetic sample matches this combination.'
          : '当前组合没有对应的合成样例。',
      alternative: null,
      basis: [],
      preference_mode: 'none',
    };
  }
  return {
    ...found,
    order: [...found.order],
    basis: found.basis.map((b) => ({ ...b, refs: [...b.refs] })),
  };
}

export function getPhase6cQuickLabels(locale: Phase6cLocale) {
  return locale === 'en'
    ? {
        why: 'Why this?',
        alternative: 'What about the other one?',
        withdraw_taste: 'Withdraw note preference only',
        relax_tonight: 'Tonight can be slower',
      }
    : {
        why: '为什么',
        alternative: '另一部呢',
        withdraw_taste: '只撤回短评偏好',
        relax_tonight: '今晚可以慢一点',
      };
}

function titleOf(code: Phase6cFilmCode | null, locale: Phase6cLocale): string {
  if (!code) return '';
  const meta = PHASE6C_FILMS[code];
  return locale === 'en' ? `“${meta.en}”` : `《${meta.zh}》`;
}

/**
 * Generates an accurate, locale-reactive transition notice strictly from the
 * ACTUAL user action and the real before/after state, lead, and preference_mode.
 * Never guesses actions from scenario IDs. Works identically for built-in and injected outputs.
 */
export function getPhase6cTransitionReason(
  transition: Phase6cTransitionRecord | null,
  locale: Phase6cLocale,
): string | null {
  if (!transition) return null;
  const isEn = locale === 'en';
  const { action, prevState, nextState, prevLead, nextLead, prevMode, nextMode } = transition;
  const hasLike = nextState.liked.includes('f2');
  const comparableLeads = prevLead !== null && nextLead !== null;
  const leadChanged = comparableLeads && prevLead !== nextLead;
  const leadSame = comparableLeads && prevLead === nextLead;
  const leadShift = leadChanged
    ? isEn
      ? ` First pick changed from ${titleOf(prevLead, locale)} to ${titleOf(nextLead, locale)}.`
      : ` 首位从${titleOf(prevLead, locale)}变为${titleOf(nextLead, locale)}。`
    : '';
  const leadSameSentence = leadSame
    ? isEn
      ? ` First pick stayed ${titleOf(nextLead, locale)}.`
      : ` 首位仍是${titleOf(nextLead, locale)}。`
    : '';

  switch (action) {
    case 'switch_variant_control':
      if (leadChanged) {
        return isEn
          ? `Switched to “Keep original order”. Your confirmations, Like, and 110-min limit are unchanged.${leadShift}`
          : `已切换为“沿用原排序”，你的确认、喜欢和 110 分钟上限都未改变。${leadShift}`;
      }
      if (prevMode !== nextMode) {
        return isEn
          ? `Switched to “Keep original order”.${leadSameSentence} The explanation updated to reflect this option.`
          : `已切换为“沿用原排序”。${leadSameSentence}推荐依据已随当前方式更新。`;
      }
      return isEn
        ? 'Switched to “Keep original order”. Your confirmations, Like, and 110-min limit are unchanged.'
        : '已切换为“沿用原排序”，你的确认、喜欢和 110 分钟上限都未改变。';

    case 'switch_variant_direct':
      if (leadChanged) {
        return isEn
          ? `Switched to “Use confirmed preferences even without a Like”. Your confirmations, Like, and 110-min limit are unchanged.${leadShift}`
          : `已切换为“没有点赞也参考已确认偏好”，你的确认、喜欢和 110 分钟上限都未改变。${leadShift}`;
      }
      if (prevMode === 'reference' && nextMode === 'reference') {
        return isEn
          ? 'Switched to “Use confirmed preferences even without a Like”. Because you liked Tide Archive, this list already uses that liked film (not double-counted).'
          : '已切换为“没有点赞也参考已确认偏好”。因为你点赞了《潮汐档案》，当前已结合你喜欢过的电影，未重复叠加。';
      }
      return isEn
        ? 'Switched to “Use confirmed preferences even without a Like”. Your confirmations, Like, and 110-min limit are unchanged.'
        : '已切换为“没有点赞也参考已确认偏好”，你的确认、喜欢和 110 分钟上限都未改变。';

    case 'confirm_taste':
      if (nextMode === 'direct') {
        return isEn
          ? `Confirmed “Enjoys setups & payoffs”. Applied directly even without a Like.${leadShift}`
          : `已确认“喜欢伏笔回收”，在没有点赞的情况下直接用于调整顺序。${leadShift}`;
      }
      if (nextMode === 'reference') {
        return isEn
          ? `Confirmed “Enjoys setups & payoffs”. Applied together with your Tide Archive Like.${leadShift}`
          : `已确认“喜欢伏笔回收”，与《潮汐档案》的喜欢一起生效。${leadShift}`;
      }
      if (!nextState.evidence) {
        return isEn
          ? 'Confirmed “Enjoys setups & payoffs”, but story notes are paused so it is not used right now.'
          : '已确认“喜欢伏笔回收”，但剧情资料已撤下，本轮暂未使用。';
      }
      return isEn
        ? 'Confirmed “Enjoys setups & payoffs”, though “Keep original order” does not apply it without an active Like.'
        : '已确认“喜欢伏笔回收”，但在“沿用原排序”且无点赞时暂不参与排序。';

    case 'withdraw_taste':
      return isEn
        ? `Withdrew “Enjoys setups & payoffs” only. Stopped using it immediately; your tonight limit and Like status are unchanged.${leadShift}`
        : `已只撤回“喜欢伏笔回收”，并立即停止使用；今晚节奏要求与独立喜欢状态未改变。${leadShift}`;

    case 'confirm_tonight':
      if (!nextState.evidence) {
        return isEn
          ? 'Turned on “No slow burn tonight”. Story and pacing notes are paused, so brisk openings cannot be verified—leaving the list empty without silently relaxing.'
          : '已开启“今晚不想慢热”。由于剧情与节奏资料已撤下，无法核验快开场影片，暂不展示候选且不会自动放宽。';
      }
      return isEn
        ? `Confirmed “No slow burn tonight”. Both modes keep only verified brisk-opening films (≤ 110 min).${leadShift}`
        : `已确认“今晚不想慢热”，两种方式都会仅保留已核验的快开场影片（≤ 110 分钟）。${leadShift}`;

    case 'withdraw_tonight':
    case 'relax_tonight':
      if (!nextState.evidence) {
        const tasteKeep = nextState.taste
          ? isEn
            ? ' “Enjoys setups & payoffs” stays confirmed, though unused while story notes are paused.'
            : '“喜欢伏笔回收”仍保持确认，但资料撤下期间未使用。'
          : '';
        return isEn
          ? `You relaxed tonight’s pacing limit. Showing basic titles and runtimes within 110 min only.${tasteKeep}`
          : `你已主动放宽今晚节奏限制，当前仅展示 110 分钟内的基础片名与时长。${tasteKeep}`;
      }
      return isEn
        ? `Relaxed tonight’s pacing limit only; your other confirmations and Like status stayed intact.${leadShift}`
        : `已仅取消“今晚不想慢热”，其余确认与喜欢状态都已保留。${leadShift}`;

    case 'like_f2':
      if (prevMode === 'direct' && nextMode === 'reference') {
        const leadPart = leadChanged ? leadShift : leadSameSentence;
        return isEn
          ? `Liked “Tide Archive”.${leadPart} The reason switched from your confirmed preference to a film you liked.`
          : `已喜欢《潮汐档案》。${leadPart}推荐依据已从你刚确认的偏好，切换为结合你喜欢过的电影。`;
      }
      return isEn
        ? `Liked “Tide Archive” without changing your short-note confirmations.${leadShift}`
        : `已喜欢《潮汐档案》，未改变短评确认状态。${leadShift}`;

    case 'unlike_f2':
      if (prevMode === 'reference' && nextMode === 'direct') {
        const leadPart = leadChanged ? leadShift : leadSameSentence;
        return isEn
          ? `Removed your Like on “Tide Archive”.${leadPart} The reason now uses your confirmed preference and each film’s own notes.`
          : `已取消喜欢《潮汐档案》。${leadPart}推荐依据已改为你确认过的偏好和候选影片资料。`;
      }
      if (prevState.taste && nextState.taste && nextMode === 'none') {
        const reason = !nextState.evidence
          ? isEn
            ? 'story notes are paused'
            : '剧情资料已撤下'
          : isEn
            ? '“Keep original order” does not use it without a Like'
            : '“沿用原排序”在无点赞时不使用它';
        return isEn
          ? `Removed your Like on “Tide Archive”. “Enjoys setups & payoffs” remains confirmed, though it is paused because ${reason}.${leadShift}`
          : `已取消喜欢《潮汐档案》。“喜欢伏笔回收”仍保持确认，但因${reason}，本轮未用它排序。${leadShift}`;
      }
      return isEn
        ? `Removed your Like on “Tide Archive” without changing your short-note confirmations.${leadShift}`
        : `已取消喜欢《潮汐档案》，未改变短评确认状态。${leadShift}`;

    case 'revoke_evidence':
      return isEn
        ? `Paused story & pacing notes: excerpts, spoiler details, attribution, and earlier story replies were removed immediately. ${
            nextState.tonight
              ? '“No slow burn tonight” was not silently relaxed.'
              : 'Your tonight limit was not changed.'
          }${nextState.taste ? ' “Enjoys setups & payoffs” remains confirmed, though unused.' : ''}`
        : `已撤下剧情与节奏资料：梗概、剧透、署名和旧剧情回复已立即移除。${
            nextState.tonight
              ? '未自动放宽“今晚不想慢热”。'
              : '未改动你的今晚节奏开关。'
          }${nextState.taste ? '“喜欢伏笔回收”仍保持确认，但本轮未使用。' : ''}`;

    case 'restore_evidence':
      return isEn
        ? `Restored sample story notes.${
            hasLike && nextState.taste
              ? ' Your liked film and confirmed preference apply again.'
              : nextState.taste && nextMode === 'direct'
                ? ' Your confirmed preference applies again.'
                : ''
          }${leadShift}`
        : `已恢复示例剧情资料。${
            hasLike && nextState.taste
              ? '你喜欢过的电影与确认过的偏好已恢复生效。'
              : nextState.taste && nextMode === 'direct'
                ? '你确认过的偏好已恢复生效。'
                : ''
          }${leadShift}`;

    case 'reset':
    default:
      return null;
  }
}
