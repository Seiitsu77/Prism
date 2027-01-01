/**
 * Prism Phase 6B — Local-dev-only & test-only presentation types.
 * Mirrors Claude's `tests/agent/phase6b_advisor.py:render_trial(state, ranked, locale)` output shape.
 * NEVER imports V3 internal `rows`, NEVER exposes session identifiers or raw source payloads.
 */

export type Phase6bFilmCode = 'f2' | 'b1' | 'b2' | 'b3' | 'b4' | 'b5';
export type Phase6bLocale = 'zh-CN' | 'en';
export type Phase6bBasisKind = 'ranking' | 'filter' | 'content';
export type Phase6bScenarioId = 'S0' | 'S1' | 'S2' | 'S3' | 'S4' | 'S5';
export type Phase6bQuickPromptId = 'alternative' | 'why' | 'relax_tonight';

export type Phase6bUserAction =
  | 'confirm_taste'
  | 'withdraw_taste'
  | 'confirm_tonight'
  | 'withdraw_tonight'
  | 'relax_tonight'
  | 'like_f2'
  | 'unlike_f2'
  | 'undo_note'
  | 'clear_derived'
  | 'revoke_evidence'
  | 'restore_evidence'
  | 'expire_session'
  | 'jump_scenario'
  | 'reset';

export interface Phase6bTransitionRecord {
  action: Phase6bUserAction;
  prevState: Phase6bTrialState;
  nextState: Phase6bTrialState;
  prevScenario: Phase6bScenarioId;
  nextScenario: Phase6bScenarioId;
  prevLead: Phase6bFilmCode | null;
  nextLead: Phase6bFilmCode | null;
}

export interface Phase6bTrialState {
  liked: Phase6bFilmCode[];
  max_minutes: number | null;
  taste: boolean;
  tonight: boolean;
  evidence: boolean;
}

export interface Phase6bBasisEntry {
  kind: Phase6bBasisKind;
  text: string;
  /** Traceable short locators carried for audit; intentionally hidden in consumer UI. */
  refs: string[];
}

/** Exact JSON-serializable handoff shape produced by `render_trial(state, ranked, locale)`. */
export interface Phase6bRenderTrialOutput {
  snapshot: string;
  order: Phase6bFilmCode[];
  lead: Phase6bFilmCode | null;
  reply: string;
  alternative: string | null;
  basis: Phase6bBasisEntry[];
}

export interface Phase6bFilmRecord {
  id: Phase6bFilmCode;
  zh: string;
  en: string;
  year: number;
  minutes: number;
  pacing: 'slow' | 'fast' | null;
  narrative: 'payoff' | 'chase' | null;
  premise_zh: string | null;
  premise_en: string | null;
}

export interface Phase6bFilmDisplayMeta {
  code: Phase6bFilmCode;
  zh: string;
  en: string;
  year: number;
  minutes: number;
  pacing: 'slow' | 'fast' | null;
  narrative: 'payoff' | 'chase' | null;
  premise_zh: string | null;
  premise_en: string | null;
}
