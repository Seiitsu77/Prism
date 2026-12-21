import type { FlowStep, Item } from '../types/contract';

/**
 * Exact synthetic baseline copied from contracts/flow.json.
 * Shared contracts/flow.json remains untouched.
 * All titles, IDs, and scores are synthetic fixtures.
 */
export const FLOW_STEPS: readonly FlowStep[] = [
  {
    path: 'chat',
    request: {
      request_id: 'q1',
      state_version: 0,
      domain: 'anime',
      message: '想看心理博弈类动漫，最多12集',
      snapshot_id: null,
    },
    response: {
      state_version: 1,
      snapshot_id: 's1',
      filters: {
        domain: 'anime',
        themes: ['心理博弈'],
        max_episodes: 12,
      },
      items: [
        {
          item_key: 'anime:demo:2',
          title: '纸上迷宫',
          score: 0.8,
          evidence: ['心理博弈'],
          episodes: 12,
        },
      ],
      reply: '试试《纸上迷宫》。',
    },
  },
  {
    path: 'chat',
    request: {
      request_id: 'q2',
      state_version: 1,
      domain: 'anime',
      message: '换成电影，两小时以内',
      snapshot_id: 's1',
    },
    response: {
      state_version: 2,
      snapshot_id: 's2',
      filters: {
        domain: 'movie',
        themes: ['心理博弈'],
        max_minutes: 120,
      },
      items: [
        {
          item_key: 'movie:demo:1',
          title: '倒数第七步',
          score: 0.9,
          evidence: ['心理博弈'],
          minutes: 100,
        },
        {
          item_key: 'movie:demo:2',
          title: '弈局尽头',
          score: 0.8,
          evidence: ['心理博弈'],
          minutes: 100,
        },
      ],
      reply: '找到两部电影。',
    },
  },
  {
    path: 'chat',
    request: {
      request_id: 'q3',
      state_version: 2,
      domain: 'movie',
      message: '第二个看过了',
      snapshot_id: 's2',
    },
    response: {
      state_version: 3,
      snapshot_id: 's3',
      filters: {
        domain: 'movie',
        themes: ['心理博弈'],
        max_minutes: 120,
      },
      items: [
        {
          item_key: 'movie:demo:1',
          title: '倒数第七步',
          score: 0.9,
          evidence: ['心理博弈'],
          minutes: 100,
        },
      ],
      reply: '已标记看过。',
      event_id: 'e1',
    },
  },
  {
    path: 'session',
    response: {
      state_version: 3,
      snapshot_id: 's3',
      filters: {
        domain: 'movie',
        themes: ['心理博弈'],
        max_minutes: 120,
      },
      items: [
        {
          item_key: 'movie:demo:1',
          title: '倒数第七步',
          score: 0.9,
          evidence: ['心理博弈'],
          minutes: 100,
        },
      ],
    },
  },
  {
    path: 'feedback',
    request: {
      event_id: 'e2',
      action: 'undo',
      target_event_id: 'e1',
      state_version: 3,
    },
    response: {
      state_version: 4,
      snapshot_id: 's4',
      filters: {
        domain: 'movie',
        themes: ['心理博弈'],
        max_minutes: 120,
      },
      items: [
        {
          item_key: 'movie:demo:1',
          title: '倒数第七步',
          score: 0.9,
          evidence: ['心理博弈'],
          minutes: 100,
        },
        {
          item_key: 'movie:demo:2',
          title: '弈局尽头',
          score: 0.8,
          evidence: ['心理博弈'],
          minutes: 100,
        },
      ],
      event_id: 'e2',
    },
  },
  {
    path: 'recommend',
    request: {
      request_id: 'q4',
      filters: {
        domain: 'anime',
        themes: ['心理博弈'],
        max_episodes: 12,
      },
      limit: 10,
      state_version: 4,
    },
    response: {
      state_version: 5,
      snapshot_id: 's5',
      filters: {
        domain: 'anime',
        themes: ['心理博弈'],
        max_episodes: 12,
      },
      items: [
        {
          item_key: 'anime:demo:2',
          title: '纸上迷宫',
          score: 0.8,
          evidence: ['心理博弈'],
          episodes: 12,
        },
      ],
    },
  },
];

/**
 * The three canonical synthetic items referenced in contracts/README.md & contracts/flow.json.
 */
export const SYNTHETIC_CATALOG: readonly Item[] = [
  {
    item_key: 'anime:demo:2',
    title: '纸上迷宫',
    score: 0.8,
    evidence: ['心理博弈'],
    episodes: 12,
  },
  {
    item_key: 'movie:demo:1',
    title: '倒数第七步',
    score: 0.9,
    evidence: ['心理博弈'],
    minutes: 100,
  },
  {
    item_key: 'movie:demo:2',
    title: '弈局尽头',
    score: 0.8,
    evidence: ['心理博弈'],
    minutes: 100,
  },
];

export const AVAILABLE_THEMES: readonly string[] = ['心理博弈'];

export const GUIDED_FLOW_PROMPTS = [
  {
    id: 'flow-q1',
    step: 1,
    request_id: 'q1',
    label: '心理博弈动漫 · ≤12集',
    message: '想看心理博弈类动漫，最多12集',
    expectedDomain: 'anime' as const,
  },
  {
    id: 'flow-q2',
    step: 2,
    request_id: 'q2',
    label: '换成电影 · 两小时以内',
    message: '换成电影，两小时以内',
    expectedDomain: 'movie' as const,
  },
  {
    id: 'flow-q3',
    step: 3,
    request_id: 'q3',
    label: '第二个看过了',
    message: '第二个看过了',
    expectedDomain: 'movie' as const,
  },
] as const;
