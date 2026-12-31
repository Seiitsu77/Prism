import type { Locale } from '../presentation/bilingualTitles';
import type { Domain, FeedbackRecord } from '../types/contract';

/**
 * Display translations for backend genre/theme keys.
 * Backend values sent via API requests remain the exact original Chinese strings.
 */
export const THEME_LABELS: Record<string, Record<Locale, string>> = {
  剧情: { 'zh-CN': '剧情', en: 'Drama' },
  喜剧: { 'zh-CN': '喜剧', en: 'Comedy' },
  纪录: { 'zh-CN': '纪录', en: 'Documentary' },
  恐怖: { 'zh-CN': '恐怖', en: 'Horror' },
  动作: { 'zh-CN': '动作', en: 'Action' },
  冒险: { 'zh-CN': '冒险', en: 'Adventure' },
  奇幻: { 'zh-CN': '奇幻', en: 'Fantasy' },
  犯罪: { 'zh-CN': '犯罪', en: 'Crime' },
  恋爱: { 'zh-CN': '恋爱', en: 'Romance' },
  科幻: { 'zh-CN': '科幻', en: 'Sci-Fi' },
  历史: { 'zh-CN': '历史', en: 'History' },
  战争: { 'zh-CN': '战争', en: 'War' },
  惊悚: { 'zh-CN': '惊悚', en: 'Thriller' },
  心理博弈: { 'zh-CN': '心理博弈', en: 'Mind Games' },
  悬疑: { 'zh-CN': '悬疑', en: 'Mystery' },
  推理: { 'zh-CN': '推理', en: 'Detective' },
  热血: { 'zh-CN': '热血', en: 'Action-Packed' },
  治愈: { 'zh-CN': '治愈', en: 'Healing' },
  日常: { 'zh-CN': '日常', en: 'Slice of Life' },
  校园: { 'zh-CN': '校园', en: 'School' },
  运动: { 'zh-CN': '运动', en: 'Sports' },
  音乐: { 'zh-CN': '音乐', en: 'Music' },
};

export function translateTheme(theme: string, locale: Locale): string {
  return THEME_LABELS[theme]?.[locale] ?? theme;
}

export function translateAction(action: FeedbackRecord['action'], locale: Locale): string {
  const table: Record<FeedbackRecord['action'], Record<Locale, string>> = {
    like: { 'zh-CN': '喜欢', en: 'Liked' },
    save: { 'zh-CN': '收藏', en: 'Saved' },
    watched: { 'zh-CN': '已看', en: 'Watched' },
    skip: { 'zh-CN': '跳过', en: 'Skipped' },
    undo: { 'zh-CN': '撤销', en: 'Undo' },
    chat_event: { 'zh-CN': '对话操作', en: 'Chat action' },
  };
  return table[action][locale];
}

export function formatEpisodes(count: number, locale: Locale, full = false): string {
  if (locale === 'en') {
    return `${count} ${count === 1 ? 'ep' : 'eps'}`;
  }
  return full ? `全 ${count} 集` : `${count} 集`;
}

export function formatMinutes(count: number, locale: Locale): string {
  return locale === 'en' ? `${count} min` : `${count} 分钟`;
}

export interface UiDictionary {
  pageTitle: string;
  brandTagline: string;
  domainSwitchAria: string;
  localeSwitchAria: string;
  localeToggleLabel: string;
  header: {
    labAria: string;
    library: string;
    libraryAria: string;
    devTools: string;
    devToolsFault: string;
    devToolsAria: string;
    collapseAssistant: string;
    assistant: string;
    collapseAssistantAria: string;
    expandAssistantAria: string;
    openAssistantAria: string;
    devConsoleTitle: string;
    devPromptsSub: string;
    devFaultSub: string;
    devResend: string;
    devRefresh: string;
    devReset: string;
    devAiPreview: string;
  };
  domain: Record<
    Domain,
    {
      label: string;
      eyebrow: string;
      heroTitle: string;
      heroSubtitle: string;
      lengthFilterLabel: string;
      layoutLabel: string;
      emptyPrompt: string;
      sectionTitle: string;
      detailLabel: string;
    }
  >;
  unknownDomainLabel: string;
  filters: {
    movieAria: string;
    animeAria: string;
    movieGenresAria: string;
    animeThemesAria: string;
    movieThemeLabel: string;
    animeThemeLabel: string;
    more: string;
    collapse: string;
    episodeLimit: string;
    minuteLimit: string;
    anyEpisodes: string;
    anyMinutes: string;
    matchAnyHint: string;
    clearAll: string;
  };
  dashboard: {
    summaryAria: string;
    currentRecs: string;
    saved: string;
    liked: string;
    chosenHeading: (title: string) => string;
    chosenSub: string;
    viewDetail: string;
    clearChoice: string;
    refreshList: string;
    retryOriginal: string;
    dismiss: string;
    likedNoteSuffix: string;
    likedCountNote: (count: number, hasFilters: boolean) => string;
    filteredNote: string;
    updating: string;
    countMeta: (count: number) => string;
    waitingMeta: string;
    emptyTitleNoFilter: string;
    emptyTitleFiltered: string;
    emptyDescFiltered: string;
    animePreparingTitle: string;
    animePreparingDesc: string;
    backToMoviesBtn: string;
    clearFiltersBtn: string;
    relaxEpisodeBtn: string;
    relaxMinuteBtn: string;
    switchToMovie: string;
    switchToAnime: string;
    openAssistantBtn: string;
    recentTitle: string;
    undo: string;
    undone: string;
    lookupErrorNote: string;
    displayPolicyUnsupported: (policy: string) => string;
    actionPhrases: {
      saved: (title: string) => string;
      liked: (title: string) => string;
      watched: (title: string) => string;
      skipped: (title: string) => string;
      undone: string;
      chatEvent: string;
    };
    actionPhrasesNoTitle: {
      saved: string;
      liked: string;
      watched: string;
      skipped: string;
    };
    reRecommendBtn: string;
  };
  card: {
    viewDetailAria: (title: string) => string;
    chosenBadge: string;
    savedBadge: string;
    likedBadge: string;
    evidenceLabel: string;
    subtleEmpty: string;
    watched: string;
    save: string;
    saved: string;
    like: string;
    liked: string;
    skip: string;
    choose: string;
    chosen: string;
    whyBtn: string;
    loadingTitle: string;
    itemKeyLabel: string;
    noPoster: string;
    posterAlt: (title: string) => string;
    editorialAlt: (title: string) => string;
    animeSeriesFallback: string;
    movieFallback: string;
  };
  detail: {
    closeAria: string;
    actionsAria: string;
    snapshotUnavailable: string;
    undoSave: string;
    undoLike: string;
    whyHeading: string;
    explanationLoading: string;
    explanationNotPersonalized: string;
    explanationPersonalized: string;
    explanationViewOnlyNotice: string;
    explanationStale: string;
    explanationUnavailable: string;
    synopsisHeading: string;
    synopsisUnavailable: string;
    tagsHeading: string;
    sourceLabel: string;
  };
  library: {
    title: string;
    subtitle: string;
    closeAria: string;
    tabsAria: string;
    tabSaved: string;
    tabLiked: string;
    tabActivity: string;
    noteSaved: string;
    noteLiked: string;
    noteActivity: string;
    domainFilterAria: string;
    allDomains: string;
    emptyActivity: string;
    emptySaved: string;
    emptyLiked: string;
    titlePending: string;
    titleUnavailable: string;
    viewDetail: string;
    undo: string;
    undone: string;
  };
  choose: {
    eyebrow: string;
    backAria: string;
    evidencePrefix: (items: string) => string;
    localNote: string;
    confirmKeep: string;
    confirmPick: string;
    clear: string;
    back: string;
  };
  onboarding: {
    step1Pill: string;
    step2Pill: string;
    step3Pill: string;
    step2of2Pill: string;
    skipAndExplore: string;
    skip: string;
    backDomain: string;
    backGenres: string;
    domainTitle: string;
    domainDesc: string;
    animeChoiceTitle: string;
    animeChoiceMeta: string;
    movieChoiceTitle: string;
    movieChoiceMeta: string;
    openAssistant: string;
    domainHint: string;
    httpMovieHint: string;
    genresTitle: string;
    genresDescPrefix: string;
    genresDescStrong: string;
    genresDescSuffix: string;
    unsureBtn: string;
    fetchWithCount: (count: number) => string;
    fetchNoCount: string;
    prefsTitle: (domainLabel: string) => string;
    prefsDesc: string;
    seedFilterNote: (genres: string) => string;
    progressEmpty: string;
    progressPartial: (count: number) => string;
    progressReady: (count: number) => string;
    progressCount: (count: number) => string;
    syncing: string;
    emptySeeds: string;
    emptySeedsWithLikes: (count: number) => string;
    relaxGenresBtn: string;
    retryDiscoverBtn: string;
    likedBadge: string;
    likeBtn: string;
    likedBtn: string;
    submittingBtn: string;
    likedSummary: (count: number, hidden: number) => string;
    skipHint: string;
    continueBtn: string;
    continueEmptyBtn: string;
  };
  assistant: {
    aria: string;
    title: string;
    subtitle: string;
    subtitleEnCaveat: string;
    closeAria: string;
    resultCount: (count: number) => string;
    noResults: string;
    syncCue: string;
    undo: string;
    undone: string;
    retry: string;
    thinkingAria: string;
    progressShort: string;
    progressLong: string;
    followupsLabel: string;
    startersLabel: string;
    shortcutsAria: string;
    placeholderAnime: string;
    placeholderMovie: string;
    inputAria: string;
    sendAria: string;
    welcome: string;
    redactedMessage: string;
    visibilityHeldMessage: string;
    starters: Record<Domain, string[]>;
    followups: Record<Domain, string[]>;
  };
  errors: {
    idempotencyTitle: string;
    staleTitle: string;
    eventNotFoundTitle: string;
    snapshotNotFoundTitle: string;
    unavailableFeedback: string;
    unavailableRecommend: string;
    unavailableGeneric: string;
    invalidParams: string;
    failedFeedback: string;
    failedRecommend: string;
    failedGeneric: string;
  };
  toasts: {
    feedback: (action: 'watched' | 'save' | 'like' | 'skip', title: string, removed: boolean) => string;
    searchLike: (title: string, removedFromRecommendations: boolean) => string;
    undo: string;
    undoMessage: string;
    duplicate: string;
    staleFeedback: string;
    staleChat: string;
    staleRecommend: string;
    missingSnapshot: string;
    itemUnavailable: string;
    conflictChatMsg: string;
    staleChatMsg: string;
    devNeedFeedback: string;
    devFaultCleared: string;
    devFaultArmed: string;
    devSessionReset: string;
    switched: (label: string, droppedCount: number) => string;
    chosen: (title: string) => string;
    onboardingClearedSkip: string;
    onboardingClearedComplete: string;
    closeAria: string;
  };
  search: {
    label: string;
    badge: string;
    placeholder: (domainLabel: string) => string;
    shortcutHint: string;
    clearAria: string;
    searching: string;
    empty: (query: string) => string;
    unavailableBackend: string;
    errorGeneric: string;
    staleNotice: string;
    expiredNotice: string;
    itemUnavailableNotice: string;
    retryLikeBtn: string;
    loadMoreBtn: string;
    loadingMore: string;
    refreshBtn: string;
    likePendingNotice: string;
    likeBtn: string;
    likedBtn: string;
    viewDetail: string;
    noMutationNote: string;
    yearUnknown: string;
    resultsAria: string;
  };
}

export const MESSAGES: Record<Locale, UiDictionary> = {
  'zh-CN': {
    pageTitle: 'Prism · 多领域光栅推荐空间',
    brandTagline: '个性化娱乐发现空间',
    domainSwitchAria: '频道切换',
    localeSwitchAria: '切换显示语言',
    localeToggleLabel: 'English',
    header: {
      labAria: '打开 Recommendation Lab',
      library: '片库',
      libraryAria: '打开我的片库',
      devTools: '模拟工具',
      devToolsFault: '已设异常',
      devToolsAria: '开发模拟工具',
      collapseAssistant: '收起助手',
      assistant: '助手',
      collapseAssistantAria: '收起助手面板',
      expandAssistantAria: '展开助手面板',
      openAssistantAria: '打开 Prism 助手',
      devConsoleTitle: '开发模拟控制台',
      devPromptsSub: '快捷演示指令（使用随机 UUID 请求标识）',
      devFaultSub: '异常注入（单次生效）',
      devResend: '重发上次反馈（幂等验证）',
      devRefresh: '刷新会话',
      devReset: '重置会话',
      devAiPreview: 'AI 设置预览（模拟）',
    },
    domain: {
      anime: {
        label: '动漫',
        eyebrow: 'ANIME · 纵幅画廊',
        heroTitle: '动漫发现空间',
        heroSubtitle: '按集数与主题探索作品，切换至电影时保留共享主题偏好。',
        lengthFilterLabel: '集数上限',
        layoutLabel: '画廊视图',
        emptyPrompt: '在右侧助手说说你想看的动漫主题或集数上限，也可直接使用上方筛选。',
        sectionTitle: '动漫推荐画廊',
        detailLabel: '动漫详情',
      },
      movie: {
        label: '电影',
        eyebrow: 'MOVIE · 2:3 海报片单',
        heroTitle: '电影放映空间',
        heroSubtitle: '按片长与类型筛选影片，跨频道探索无需重复描述偏好。',
        lengthFilterLabel: '片长上限',
        layoutLabel: '海报视图',
        emptyPrompt: '在右侧助手说说你想看的电影主题或片长上限，也可直接使用上方筛选。',
        sectionTitle: '电影精选片单',
        detailLabel: '电影详情',
      },
    },
    unknownDomainLabel: '作品',
    filters: {
      movieAria: '电影筛选项',
      animeAria: '动漫筛选项',
      movieGenresAria: '类型与主题筛选',
      animeThemesAria: '主题筛选',
      movieThemeLabel: '类型 / 主题',
      animeThemeLabel: '主题',
      more: '更多',
      collapse: '收起',
      episodeLimit: '集数上限',
      minuteLimit: '片长上限',
      anyEpisodes: '不限集数',
      anyMinutes: '不限片长',
      matchAnyHint: '匹配任意已选主题即可',
      clearAll: '清空筛选',
    },
    dashboard: {
      summaryAria: '当前频道摘要',
      currentRecs: '当前推荐',
      saved: '已收藏',
      liked: '已喜欢',
      chosenHeading: (title) => `本次已选定：《${title}》`,
      chosenSub: '仅保存在当前页面内存，未写入服务端记录，可随时更改。',
      viewDetail: '查看详情',
      clearChoice: '取消选择',
      refreshList: '刷新当前列表',
      retryOriginal: '重试原请求',
      dismiss: '忽略',
      likedNoteSuffix: '查看已喜欢',
      likedCountNote: (count, hasFilters) =>
        `已记录 ${count} 项明确喜欢${hasFilters ? ' · 已应用当前筛选' : ''}`,
      filteredNote: '已按当前筛选条件展示',
      updating: '正在更新推荐…',
      countMeta: (count) => `共 ${count} 部 · 点击卡片查看详情`,
      waitingMeta: '等待筛选或对话指令',
      emptyTitleNoFilter: '准备就绪，开启片单探索',
      emptyTitleFiltered: '当前条件下暂无匹配结果',
      emptyDescFiltered: '可以放宽限制或清空当前筛选后重试。',
      animePreparingTitle: '动漫片库还在准备中',
      animePreparingDesc: '当前正式片库优先开放电影，你可以先返回电影频道浏览、搜索和标记喜欢。',
      backToMoviesBtn: '返回电影频道',
      clearFiltersBtn: '清空筛选',
      relaxEpisodeBtn: '放宽集数限制',
      relaxMinuteBtn: '放宽片长限制',
      switchToMovie: '切换到电影',
      switchToAnime: '切换到动漫',
      openAssistantBtn: '打开 Prism 助手',
      recentTitle: '近期操作记录',
      undo: '撤销',
      undone: '已撤销',
      lookupErrorNote: '双语片名查询暂不可用，当前显示原始片名。',
      displayPolicyUnsupported: (policy) =>
        `当前服务端返回了前端暂不支持的展示策略（${policy}），已按原顺序保留展示，请刷新或升级前端。`,
      actionPhrases: {
        saved: (t) => `已收藏《${t}》`,
        liked: (t) => `已喜欢《${t}》`,
        watched: (t) => `已标记看过《${t}》`,
        skipped: (t) => `已跳过《${t}》`,
        undone: '已撤销一次操作',
        chatEvent: '已完成一次对话操作',
      },
      actionPhrasesNoTitle: {
        saved: '已收藏一部作品',
        liked: '已喜欢一部作品',
        watched: '已标记看过一部作品',
        skipped: '已跳过一部作品',
      },
      reRecommendBtn: '重新推荐',
    },
    card: {
      viewDetailAria: (t) => `查看《${t}》详情`,
      chosenBadge: '本次已选',
      savedBadge: '已收藏',
      likedBadge: '已喜欢',
      evidenceLabel: '相关标签',
      subtleEmpty: '点击卡片查看可用信息与标签说明。',
      watched: '看过',
      save: '收藏',
      saved: '已收藏',
      like: '喜欢',
      liked: '已喜欢',
      skip: '跳过',
      choose: '就看这个',
      chosen: '已选定 · 查看决定',
      whyBtn: '为什么推荐',
      loadingTitle: '加载片名…',
      itemKeyLabel: '作品键',
      noPoster: '暂无海报',
      posterAlt: (t) => `${t} 海报`,
      editorialAlt: (t) => `${t} 影片视觉卡片`,
      animeSeriesFallback: '动漫',
      movieFallback: '电影',
    },
    detail: {
      closeAria: '关闭详情',
      actionsAria: '作品反馈操作',
      snapshotUnavailable: '当前作品缺少有效列表快照，暂不支持提交新反馈；已有记录仍可撤销。',
      undoSave: '撤销收藏',
      undoLike: '撤销喜欢',
      whyHeading: '为什么推荐',
      explanationLoading: '正在读取推荐理由…',
      explanationNotPersonalized: '以下仅说明当前返回标签与筛选条件，不代表个人偏好画像。',
      explanationPersonalized: '以下理由来自当前快照与你的有效喜欢记录。',
      explanationViewOnlyNotice: '来自搜索结果预览：仅查看详情不会写入喜欢或改动推荐列表。',
      explanationStale: '当前列表已更新，刚才的推荐理由已过期，请刷新后重新查看。',
      explanationUnavailable: '该作品当前不可展示或已下架，暂无法读取推荐理由。',
      synopsisHeading: '剧情简介',
      synopsisUnavailable: '暂无获准展示的剧情简介，仅展示当前可用的基础信息。',
      tagsHeading: '类型与主题',
      sourceLabel: '信息来源',
    },
    library: {
      title: '我的片库与偏好',
      subtitle: '管理当前会话的收藏、明确喜欢与近期操作',
      closeAria: '关闭我的片库',
      tabsAria: '片库与偏好分类',
      tabSaved: '已收藏',
      tabLiked: '已喜欢',
      tabActivity: '近期偏好',
      noteSaved: '收藏仅表示加入待看清单，不会自动视为「喜欢」。仅展示当前会话的可观测操作。',
      noteLiked: '「喜欢」代表你的明确偏好记录，与「收藏」「已看」相互独立，支持撤销。',
      noteActivity: '按时间展示当前会话的可观测反馈（喜欢 / 收藏 / 已看 / 跳过），不会推断未经确认的偏好画像。',
      domainFilterAria: '按频道筛选',
      allDomains: '全部频道',
      emptyActivity: '当前会话暂无明确反馈记录。你在卡片或对话中的操作会显示在这里。',
      emptySaved: '还没有收藏的作品。点击卡片上的「收藏」即可加入片库。',
      emptyLiked: '还没有标记喜欢的作品。点击「喜欢」记录你的明确偏好。',
      titlePending: '作品详情暂未同步',
      titleUnavailable: '作品暂时不能展示',
      viewDetail: '查看详情',
      undo: '撤销',
      undone: '已撤销',
    },
    choose: {
      eyebrow: '就看这个 · 本次决定确认',
      backAria: '返回继续浏览',
      evidencePrefix: (items) => `相关标签：${items}`,
      localNote: '本次选择仅保存在当前页面内存中，不会写入服务端记录或上传任何统计数据。',
      confirmKeep: '保持这个选择',
      confirmPick: '确定就看这部',
      clear: '取消本次选择',
      back: '返回继续浏览',
    },
    onboarding: {
      step1Pill: 'STEP 1 / 2+',
      step2Pill: 'STEP 2 / 3',
      step3Pill: 'STEP 3 / 3',
      step2of2Pill: 'STEP 2 / 2',
      skipAndExplore: '跳过引导，直接探索',
      skip: '跳过引导',
      backDomain: '重选频道',
      backGenres: '重选类型',
      domainTitle: '欢迎来到 Prism，你想先探索哪个频道？',
      domainDesc: '选一个起步频道发现首批推荐。随时可以在顶部或助手切换频道，并保留共享主题偏好。',
      animeChoiceTitle: '动漫 · Anime',
      animeChoiceMeta: '按主题与集数上限探索画廊片单',
      movieChoiceTitle: '电影 · Movie',
      movieChoiceMeta: '先选感兴趣的类型（可选），再挑几部喜欢的影片',
      openAssistant: '打开 Prism 助手',
      domainHint: '也可直接点击上方「动漫 / 电影」标签开始浏览',
      httpMovieHint: '默认优先推荐电影片单（无需模型 Key），仍可随时手选动漫或跳过引导。',
      genresTitle: '你平时更常看哪类电影？（可多选）',
      genresDescPrefix: '这里的选择',
      genresDescStrong: '仅用于寻找首批候选电影',
      genresDescSuffix: '，不会自动写入你的长期喜欢记录。只有下一步真实点击「喜欢」的影片，才会成为明确偏好。',
      unsureBtn: '不确定口味，直接看看',
      fetchWithCount: (c) => `找候选电影（已选 ${c} 类）`,
      fetchNoCount: '直接找候选电影',
      prefsTitle: (label) => `挑选几部感兴趣的${label}（可选）`,
      prefsDesc: '每次点击「喜欢」都会按当前列表快照顺序提交记录。不选择也可以直接开始探索。',
      seedFilterNote: (g) => `当前按临时类型筛选候选：${g}（完成后自动清除，不写入喜欢记录）`,
      progressEmpty: '推荐选 3 部喜欢的作品，帮助后续更好参考你的口味（非强制）',
      progressPartial: (c) => `已选择 ${c} / 3 部，再挑 ${3 - c} 部效果更清晰（也可直接进入）`,
      progressReady: (c) => `已选择 ${c} 部喜欢的作品，可以继续挑选或进入发现空间`,
      progressCount: (c) => `${c} / 3+ 部`,
      syncing: '正在同步你的喜欢记录…',
      emptySeeds: '当前筛选下暂未返回候选作品。',
      emptySeedsWithLikes: (c) => `当前初始推荐已全部处理（已记录 ${c} 项喜欢），你可以进入发现空间继续探索。`,
      relaxGenresBtn: '不限类型重新找片',
      retryDiscoverBtn: '重新加载候选',
      likedBadge: '已喜欢',
      likeBtn: '喜欢',
      likedBtn: '已喜欢',
      submittingBtn: '提交中…',
      likedSummary: (c, hidden) =>
        `已记录 ${c} 项明确喜欢${hidden > 0 ? `（含 ${hidden} 项已移出当前列表）` : ''}`,
      skipHint: '未选择也可以继续，随时能在片库管理偏好',
      continueBtn: '完成并进入发现空间',
      continueEmptyBtn: '继续进入发现空间',
    },
    assistant: {
      aria: 'Prism 常驻对话助手',
      title: 'Prism 助手',
      subtitle: '跨频道推荐对话 · 仅基于当前会话',
      subtitleEnCaveat: 'Interface in English · chat parsing currently supports Chinese prompts',
      closeAria: '关闭助手面板',
      resultCount: (c) => `当前推荐 ${c} 部`,
      noResults: '当前无结果',
      syncCue: '已同步列表',
      undo: '撤销',
      undone: '已撤销',
      retry: '重试',
      thinkingAria: '助手处理中',
      progressShort: '正在整理条件…',
      progressLong: '还在处理中，请稍候…',
      followupsLabel: '继续追问',
      startersLabel: '快捷表达',
      shortcutsAria: '快捷偏好表达',
      placeholderAnime: '说说你想看的动漫主题或集数上限…',
      placeholderMovie: '说说你想看的电影主题或片长上限…',
      inputAria: '发送给 Prism 助手的消息',
      sendAria: '发送消息',
      welcome: 'Hi！想看什么题材、集数或片长？可以直接说，比如“今天有点累”或“90 分钟以内的喜剧”。',
      redactedMessage: '该条回复引用的作品当前已停用，内容已隐藏。',
      visibilityHeldMessage: '该条回复暂时无法核验展示状态，已暂隐。',
      starters: {
        anime: ['想看心理博弈类动漫，最多12集', '推荐短篇悬疑动漫', '换成电影频道'],
        movie: ['推荐科幻或犯罪电影', '换成电影，两小时以内', '推荐节奏紧凑的悬疑电影'],
      },
      followups: {
        anime: ['换成电影频道', '放宽集数限制'],
        movie: ['换成动漫频道', '放宽片长限制'],
      },
    },
    errors: {
      idempotencyTitle: '请求标识冲突，已阻止自动重试',
      staleTitle: '列表已过期，请刷新当前内容',
      eventNotFoundTitle: '该操作已撤销或已失效',
      snapshotNotFoundTitle: '当前列表已失效，请重新同步',
      unavailableFeedback: '记录偏好失败：服务暂时不可用',
      unavailableRecommend: '加载初始推荐失败：服务暂时不可用',
      unavailableGeneric: '服务暂时不可用，请稍后重试',
      invalidParams: '筛选或操作参数无效',
      failedFeedback: '记录偏好失败，请稍后重试',
      failedRecommend: '加载推荐失败，请稍后重试',
      failedGeneric: '操作未完成，请稍后重试',
    },
    toasts: {
      feedback: (action, title, removed) =>
        (title ? '《' + title + '》' : '') + {
          watched: '已标记看过，后续将不再重复推荐',
          save: '已收藏，已加入待看片库',
          like: removed ? '已喜欢，已从当前推荐中移出' : '已喜欢，已加入明确偏好',
          skip: '已跳过，暂不出现在当前列表',
        }[action],
      searchLike: (title, removedFromRecommendations) =>
        (title ? '《' + title + '》' : '') +
        (removedFromRecommendations ? '已喜欢，已从当前推荐列表中移出' : '已喜欢，已加入明确偏好'),
      undo: '已撤销上一步操作',
      undoMessage: '已撤销上一步操作，列表已更新。',
      duplicate: '重复请求未产生副作用',
      staleFeedback: '已忽略较旧的反馈响应',
      staleChat: '已忽略较旧的响应，保留当前最新列表',
      staleRecommend: '已忽略较旧的推荐响应',
      missingSnapshot: '该作品缺少有效列表快照，暂不支持提交新反馈',
      itemUnavailable: '该作品当前暂时不能展示。',
      conflictChatMsg: '请求标识冲突，系统已阻止自动重发，请刷新列表后重新发起。',
      staleChatMsg: '列表状态已过期，请刷新当前列表后再继续。',
      devNeedFeedback: '请先执行一次卡片反馈或撤销，再测试幂等重发',
      devFaultCleared: '已恢复正常模拟响应',
      devFaultArmed: '已设置下一次请求的模拟状态',
      devSessionReset: '已重置模拟会话',
      switched: (label, dropped) =>
        dropped > 0
          ? `已切换至${label}频道，已清除 ${dropped} 项不支持的筛选条件`
          : `已切换至${label}频道`,
      chosen: (t) => `已选定《${t}》（仅当前页面有效）`,
      onboardingClearedSkip: '已跳过引导，已清除临时类型筛选',
      onboardingClearedComplete: '已完成初始化，已清除临时类型筛选',
      closeAria: '关闭提示',
    },
    search: {
      label: '全片库搜索',
      badge: '全片库',
      placeholder: (domainLabel) => `全片库搜索${domainLabel}（中/英文片名）…`,
      shortcutHint: '/ 聚焦 · Esc 退出',
      clearAria: '清空并退出搜索',
      searching: '正在全片库中检索…',
      empty: (q) => `未在当前可展示片库中找到“${q}”。`,
      unavailableBackend: '全片库搜索接口待后端上线，当前暂不可用。',
      errorGeneric: '搜索暂时失败，请稍后重试。',
      staleNotice: '页面状态已过期（409），请先刷新当前列表。',
      expiredNotice: '搜索结果已过期，请重新搜索后再点击喜欢。',
      itemUnavailableNotice: '该作品当前不可用或已撤下，无法写入喜欢。',
      retryLikeBtn: '重试喜欢',
      loadMoreBtn: '加载更多',
      loadingMore: '正在加载更多…',
      refreshBtn: '刷新列表',
      likePendingNotice: '搜索结果直接喜欢待后端上线（当前仅支持浏览与核对年份/作品键）。',
      likeBtn: '喜欢',
      likedBtn: '已喜欢',
      viewDetail: '查看详情',
      noMutationNote: '仅搜索和关闭不会改动你的偏好、筛选或当前列表。',
      yearUnknown: '年份未知',
      resultsAria: '全片库搜索结果',
    },
  },
  en: {
    pageTitle: 'Prism · Media Discovery',
    brandTagline: 'Personalized discovery',
    domainSwitchAria: 'Domain switcher',
    localeSwitchAria: 'Switch display language',
    localeToggleLabel: '简体中文',
    header: {
      labAria: 'Open Recommendation Lab',
      library: 'Library',
      libraryAria: 'Open my library',
      devTools: 'Mock Tools',
      devToolsFault: 'Fault Armed',
      devToolsAria: 'Developer mock tools',
      collapseAssistant: 'Hide chat',
      assistant: 'Assistant',
      collapseAssistantAria: 'Collapse assistant panel',
      expandAssistantAria: 'Expand assistant panel',
      openAssistantAria: 'Open Prism Assistant',
      devConsoleTitle: 'Developer Mock Console',
      devPromptsSub: 'Sample prompts (random UUID request IDs)',
      devFaultSub: 'Fault injection (one-shot)',
      devResend: 'Resend last feedback (idempotency)',
      devRefresh: 'Refresh session',
      devReset: 'Reset session',
      devAiPreview: 'AI settings preview (mock)',
    },
    domain: {
      anime: {
        label: 'Anime',
        eyebrow: 'ANIME · GALLERY',
        heroTitle: 'Anime Discovery',
        heroSubtitle: 'Explore by episode limit and theme. Shared themes carry over when switching domains.',
        lengthFilterLabel: 'Max episodes',
        layoutLabel: 'Gallery view',
        emptyPrompt: 'Use the filters above or ask Prism Assistant to narrow down themes or episode limits.',
        sectionTitle: 'Anime Picks',
        detailLabel: 'Anime Details',
      },
      movie: {
        label: 'Movies',
        eyebrow: 'MOVIES · 2:3 POSTERS',
        heroTitle: 'Movie Discovery',
        heroSubtitle: 'Filter by runtime and genre without repeating your preferences across domains.',
        lengthFilterLabel: 'Max runtime',
        layoutLabel: 'Poster grid',
        emptyPrompt: 'Use the filters above or ask Prism Assistant for genres or runtime limits.',
        sectionTitle: 'Movie Picks',
        detailLabel: 'Movie Details',
      },
    },
    unknownDomainLabel: 'Title',
    filters: {
      movieAria: 'Movie filters',
      animeAria: 'Anime filters',
      movieGenresAria: 'Genre and theme filters',
      animeThemesAria: 'Theme filters',
      movieThemeLabel: 'Genres',
      animeThemeLabel: 'Themes',
      more: 'More',
      collapse: 'Less',
      episodeLimit: 'Max episodes',
      minuteLimit: 'Max runtime',
      anyEpisodes: 'Any length',
      anyMinutes: 'Any runtime',
      matchAnyHint: 'Matches any selected tag',
      clearAll: 'Clear filters',
    },
    dashboard: {
      summaryAria: 'Current domain summary',
      currentRecs: 'Showing',
      saved: 'Saved',
      liked: 'Liked',
      chosenHeading: (title) => `Tonight’s pick: ${title}`,
      chosenSub: 'Stored in memory for this page only. Not sent to the server.',
      viewDetail: 'Details',
      clearChoice: 'Clear',
      refreshList: 'Refresh list',
      retryOriginal: 'Retry request',
      dismiss: 'Dismiss',
      likedNoteSuffix: 'View liked',
      likedCountNote: (count, hasFilters) =>
        `${count} liked ${count === 1 ? 'item' : 'items'} recorded${hasFilters ? ' · filters active' : ''}`,
      filteredNote: 'Filtered view',
      updating: 'Updating recommendations…',
      countMeta: (count) => `${count} ${count === 1 ? 'result' : 'results'} · click a card for details`,
      waitingMeta: 'Waiting for filters or chat',
      emptyTitleNoFilter: 'Ready to explore',
      emptyTitleFiltered: 'No matching titles',
      emptyDescFiltered: 'Try relaxing your limits or clearing active filters.',
      animePreparingTitle: 'Anime catalog is still being prepared',
      animePreparingDesc: 'Movies are currently available while the anime catalog is being prepared. Head back to Movies to browse and search.',
      backToMoviesBtn: 'Back to Movies',
      clearFiltersBtn: 'Clear filters',
      relaxEpisodeBtn: 'Remove episode limit',
      relaxMinuteBtn: 'Remove runtime limit',
      switchToMovie: 'Switch to Movies',
      switchToAnime: 'Switch to Anime',
      openAssistantBtn: 'Open Assistant',
      recentTitle: 'Recent Activity',
      undo: 'Undo',
      undone: 'Undone',
      lookupErrorNote: 'Bilingual titles are temporarily unavailable. Showing original titles.',
      displayPolicyUnsupported: (policy) =>
        `Unsupported server display policy (${policy}). Showing server order as provided without re-fetching.`,
      actionPhrases: {
        saved: (t) => `Saved “${t}”`,
        liked: (t) => `Liked “${t}”`,
        watched: (t) => `Watched “${t}”`,
        skipped: (t) => `Skipped “${t}”`,
        undone: 'Undid an action',
        chatEvent: 'Completed a chat action',
      },
      actionPhrasesNoTitle: {
        saved: 'Saved a title',
        liked: 'Liked a title',
        watched: 'Marked a title as watched',
        skipped: 'Skipped a title',
      },
      reRecommendBtn: 'Recommend again',
    },
    card: {
      viewDetailAria: (t) => `View details for ${t}`,
      chosenBadge: 'Picked',
      savedBadge: 'Saved',
      likedBadge: 'Liked',
      evidenceLabel: 'Related tags',
      subtleEmpty: 'Click card for available details and tag notes.',
      watched: 'Watched',
      save: 'Save',
      saved: 'Saved',
      like: 'Like',
      liked: 'Liked',
      skip: 'Skip',
      choose: 'Choose this',
      chosen: 'Picked · View',
      whyBtn: 'Why this',
      loadingTitle: 'Loading title…',
      itemKeyLabel: 'Key',
      noPoster: 'No poster',
      posterAlt: (t) => `${t} poster`,
      editorialAlt: (t) => `${t} editorial card`,
      animeSeriesFallback: 'Anime',
      movieFallback: 'Movie',
    },
    detail: {
      closeAria: 'Close details',
      actionsAria: 'Item feedback actions',
      snapshotUnavailable: 'Snapshot unavailable for new feedback; existing events can still be undone.',
      undoSave: 'Undo save',
      undoLike: 'Undo like',
      whyHeading: 'Why this',
      explanationLoading: 'Loading explanation…',
      explanationNotPersonalized: 'Reflects returned tags and active filters only — not inferred personal taste.',
      explanationPersonalized: 'Derived from the current snapshot and your active likes.',
      explanationViewOnlyNotice: 'Opened from search: viewing details never records a like or alters your recommendations.',
      explanationStale: 'This list changed — the previous explanation is outdated. Please refresh to view the latest reason.',
      explanationUnavailable: 'This title is currently unavailable, so its explanation cannot be loaded.',
      synopsisHeading: 'Synopsis',
      synopsisUnavailable: 'No approved synopsis is available yet. Showing verified fields only.',
      tagsHeading: 'Genres & Themes',
      sourceLabel: 'Source',
    },
    library: {
      title: 'Library & Preferences',
      subtitle: 'Review saved items, explicit likes, and recent session actions',
      closeAria: 'Close library',
      tabsAria: 'Library sections',
      tabSaved: 'Saved',
      tabLiked: 'Liked',
      tabActivity: 'Activity',
      noteSaved: 'Saving adds an item to your watchlist without marking it as liked.',
      noteLiked: 'Likes are explicit preference signals, separate from Saved and Watched, and can be undone.',
      noteActivity: 'Observable session actions in order (Like / Save / Watched / Skip). No inferred profiling.',
      domainFilterAria: 'Filter by domain',
      allDomains: 'All',
      emptyActivity: 'No explicit actions in this session yet.',
      emptySaved: 'No saved titles yet. Click Save on any card to add it here.',
      emptyLiked: 'No liked titles yet. Click Like to record an explicit preference.',
      titlePending: 'Title metadata not synced yet',
      titleUnavailable: 'Title temporarily unavailable',
      viewDetail: 'Details',
      undo: 'Undo',
      undone: 'Undone',
    },
    choose: {
      eyebrow: 'Choose this · Confirm pick',
      backAria: 'Back to browsing',
      evidencePrefix: (items) => `Related tags: ${items}`,
      localNote: 'Saved in memory for this page only. Nothing is sent to the backend or analytics.',
      confirmKeep: 'Keep this pick',
      confirmPick: 'Confirm pick',
      clear: 'Clear pick',
      back: 'Keep browsing',
    },
    onboarding: {
      step1Pill: 'STEP 1 / 2+',
      step2Pill: 'STEP 2 / 3',
      step3Pill: 'STEP 3 / 3',
      step2of2Pill: 'STEP 2 / 2',
      skipAndExplore: 'Skip & explore',
      skip: 'Skip',
      backDomain: 'Change domain',
      backGenres: 'Change genres',
      domainTitle: 'Welcome to Prism. Where would you like to start?',
      domainDesc: 'Pick a starting domain to see initial recommendations. Shared themes carry over when you switch.',
      animeChoiceTitle: 'Anime',
      animeChoiceMeta: 'Explore gallery picks by theme and episode limit',
      movieChoiceTitle: 'Movies',
      movieChoiceMeta: 'Optionally pick genres first, then like a few films',
      openAssistant: 'Open Assistant',
      domainHint: 'Or switch directly using the Anime / Movies tabs above',
      httpMovieHint: 'Movies are prioritized first (no API key required). You can still pick Anime or skip anytime.',
      genresTitle: 'Which movie genres do you enjoy? (Optional)',
      genresDescPrefix: 'Selections here are ',
      genresDescStrong: 'only used to fetch initial candidates',
      genresDescSuffix: ' and are not saved as long-term likes. Only films you click Like on become explicit preferences.',
      unsureBtn: 'Not sure — show me a mix',
      fetchWithCount: (c) => `Find movies (${c} selected)`,
      fetchNoCount: 'Find movies',
      prefsTitle: (label) => `Like a few ${label} picks (optional)`,
      prefsDesc: 'Each Like is submitted sequentially against the active snapshot. You can also continue without selecting.',
      seedFilterNote: (g) => `Temporary candidate filter: ${g} (cleared when you finish or skip)`,
      progressEmpty: 'Picking 3 favorites is recommended (optional)',
      progressPartial: (c) => `${c} / 3 selected — add ${3 - c} more or continue anytime`,
      progressReady: (c) => `${c} liked — keep picking or enter discovery`,
      progressCount: (c) => `${c} / 3+`,
      syncing: 'Syncing your like…',
      emptySeeds: 'No candidates matched this temporary filter.',
      emptySeedsWithLikes: (c) => `All initial candidates handled (${c} liked). You can enter discovery now.`,
      relaxGenresBtn: 'Try without genre filter',
      retryDiscoverBtn: 'Reload candidates',
      likedBadge: 'Liked',
      likeBtn: 'Like',
      likedBtn: 'Liked',
      submittingBtn: 'Saving…',
      likedSummary: (c, hidden) =>
        `${c} liked ${c === 1 ? 'item' : 'items'} recorded${hidden > 0 ? ` (${hidden} moved out of current list)` : ''}`,
      skipHint: 'You can continue without selecting and edit preferences in Library anytime.',
      continueBtn: 'Finish & explore',
      continueEmptyBtn: 'Continue to discovery',
    },
    assistant: {
      aria: 'Prism Assistant panel',
      title: 'Prism Assistant',
      subtitle: 'Cross-domain chat · session context only',
      subtitleEnCaveat: 'Chat parsing currently supports Chinese prompts only.',
      closeAria: 'Close assistant panel',
      resultCount: (c) => `${c} shown`,
      noResults: 'No results',
      syncCue: 'List synced',
      undo: 'Undo',
      undone: 'Undone',
      retry: 'Retry',
      thinkingAria: 'Assistant is working',
      progressShort: 'Updating filters…',
      progressLong: 'Still working on it…',
      followupsLabel: 'Follow-ups',
      startersLabel: 'Quick prompts',
      shortcutsAria: 'Quick preference prompts',
      placeholderAnime: 'Ask for themes or episode limits…',
      placeholderMovie: 'Ask for genres or runtime limits…',
      inputAria: 'Message Prism Assistant',
      sendAria: 'Send message',
      welcome: 'Hi! Tell me a mood, genre, episode count, or runtime limit — like “something light under 90 min”.',
      redactedMessage: 'Content from this reply is hidden because a referenced title is currently unavailable.',
      visibilityHeldMessage: 'This reply is temporarily hidden while availability is verified.',
      starters: {
        anime: ['想看心理博弈类动漫，最多12集', '推荐短篇悬疑动漫', '换成电影频道'],
        movie: ['推荐科幻或犯罪电影', '换成电影，两小时以内', '推荐节奏紧凑的悬疑电影'],
      },
      followups: {
        anime: ['换成电影频道', '放宽集数限制'],
        movie: ['换成动漫频道', '放宽片长限制'],
      },
    },
    errors: {
      idempotencyTitle: 'Request ID conflict — auto-retry blocked',
      staleTitle: 'Session is outdated — please refresh',
      eventNotFoundTitle: 'This action has already been undone or expired',
      snapshotNotFoundTitle: 'Snapshot expired — please sync again',
      unavailableFeedback: 'Could not save feedback: service unavailable',
      unavailableRecommend: 'Could not load recommendations: service unavailable',
      unavailableGeneric: 'Service temporarily unavailable',
      invalidParams: 'Invalid filter or action parameters',
      failedFeedback: 'Could not save feedback. Please retry.',
      failedRecommend: 'Could not load recommendations. Please retry.',
      failedGeneric: 'Action failed. Please try again.',
    },
    toasts: {
      feedback: (action, title, removed) => {
        const name = title ? '“' + title + '”' : 'this title';
        return {
          watched: 'Marked ' + name + ' as watched.',
          save: 'Saved ' + name + ' to your watchlist.',
          like: 'Liked ' + name + (removed ? ' and removed it from this list.' : '.'),
          skip: 'Skipped ' + name + ' for now.',
        }[action];
      },
      searchLike: (title, removedFromRecommendations) => {
        const name = title ? '“' + title + '”' : 'this title';
        return removedFromRecommendations
          ? 'Liked ' + name + ' and removed it from recommendations.'
          : 'Liked ' + name + '.';
      },
      undo: 'Last action undone.',
      undoMessage: 'Last action undone. Your list is up to date.',
      duplicate: 'Already recorded. No changes made.',
      staleFeedback: 'Kept your most recent feedback.',
      staleChat: 'Ignored an older response to keep the latest list.',
      staleRecommend: 'Ignored an older recommendation response.',
      missingSnapshot: 'Refresh this list to leave feedback.',
      itemUnavailable: 'This title is currently unavailable.',
      conflictChatMsg: 'Request ID conflict — auto-retry blocked. Please refresh and try again.',
      staleChatMsg: 'Session state is outdated. Please refresh before continuing.',
      devNeedFeedback: 'Submit a feedback action or undo first to test idempotency.',
      devFaultCleared: 'Normal mock responses restored.',
      devFaultArmed: 'Armed mock fault for the next request.',
      devSessionReset: 'Mock session reset.',
      switched: (label, dropped) =>
        dropped > 0
          ? `Switched to ${label} (${dropped} unsupported ${dropped === 1 ? 'filter' : 'filters'} cleared)`
          : `Switched to ${label}`,
      chosen: (t) => `Picked “${t}” (in-memory only)`,
      onboardingClearedSkip: 'Onboarding skipped; temporary genre filter cleared',
      onboardingClearedComplete: 'Onboarding complete; temporary genre filter cleared',
      closeAria: 'Dismiss notification',
    },
    search: {
      label: 'Full catalog search',
      badge: 'Full catalog',
      placeholder: (domainLabel) => `Search all ${domainLabel} (ZH / EN)…`,
      shortcutHint: '/ focus · Esc close',
      clearAria: 'Clear and close search',
      searching: 'Searching full catalog…',
      empty: (q) => `No displayable titles matched “${q}”.`,
      unavailableBackend: 'Full-catalog search awaits backend rollout.',
      errorGeneric: 'Search failed. Please try again.',
      staleNotice: 'Session state is outdated (409). Please refresh the list.',
      expiredNotice: 'Search results expired. Please search again before liking.',
      itemUnavailableNotice: 'This title is currently unavailable or withdrawn.',
      retryLikeBtn: 'Retry like',
      loadMoreBtn: 'Load more',
      loadingMore: 'Loading more…',
      refreshBtn: 'Refresh list',
      likePendingNotice: 'Liking directly from search awaits backend support (browse & verify year/key only).',
      likeBtn: 'Like',
      likedBtn: 'Liked',
      viewDetail: 'Details',
      noMutationNote: 'Searching or closing never alters preferences, filters, or your list.',
      yearUnknown: 'Year unknown',
      resultsAria: 'Full catalog search results',
    },
  },
};
