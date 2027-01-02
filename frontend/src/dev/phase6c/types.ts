/**
 * Prism Phase 6C — Local-dev-only & test-only presentation types.
 * Mirrors Claude's `tests/agent/phase6c_advisor.py:render_trial(state, ranked, locale, variant)` output shape.
 * - JSON-round-trippable.
 * - NEVER accepts V3 internal `rows`, `selection.rank`, scores, or session identifiers.
 */

export type Phase6cFilmCode = 'f2' | 'b1' | 'b2' | 'b3' | 'b4' | 'b5';
export type Phase6cLocale = 'zh-CN' | 'en';
export type Phase6cVariant = 'control' | 'direct';
export type Phase6cPreferenceMode = 'direct' | 'reference' | 'none';
export type Phase6cBasisKind = 'ranking' | 'filter' | 'content';
export type Phase6cQuickPromptId = 'why' | 'alternative' | 'withdraw_taste' | 'relax_tonight';
export type Phase6cDomainPalette = 'movie' | 'anime';

export interface Phase6cTrialState {
  liked: Phase6cFilmCode[];
  max_minutes: number | null;
  taste: boolean;
  tonight: boolean;
  evidence: boolean;
}

export interface Phase6cBasisEntry {
  kind: Phase6cBasisKind;
  text: string;
  /** Traceable short locators carried for audit; strictly hidden in consumer UI. */
  refs: string[];
}

/** Exact JSON-serializable handoff shape produced by `render_trial(state, ranked, locale, variant)`. */
export interface Phase6cRenderTrialOutput {
  snapshot: string;
  order: Phase6cFilmCode[];
  lead: Phase6cFilmCode | null;
  reply: string;
  alternative: string | null;
  basis: Phase6cBasisEntry[];
  preference_mode: Phase6cPreferenceMode;
}

export interface Phase6cFilmMeta {
  code: Phase6cFilmCode;
  zh: string;
  en: string;
  year: number;
  minutes: number;
  pacing: 'slow' | 'fast' | null;
  narrative: 'payoff' | 'chase' | null;
  premise_zh: string | null;
  premise_en: string | null;
  spoiler_zh: string | null;
  spoiler_en: string | null;
}

export interface Phase6cSourceInfo {
  attribution_zh: string;
  attribution_en: string;
  revision_zh: string;
  revision_en: string;
  license_zh: string;
  license_en: string;
  edit_note_zh: string;
  edit_note_en: string;
}

export type Phase6cUserAction =
  | 'switch_variant_direct'
  | 'switch_variant_control'
  | 'confirm_taste'
  | 'withdraw_taste'
  | 'confirm_tonight'
  | 'withdraw_tonight'
  | 'relax_tonight'
  | 'like_f2'
  | 'unlike_f2'
  | 'revoke_evidence'
  | 'restore_evidence'
  | 'reset';

export interface Phase6cTransitionRecord {
  action: Phase6cUserAction;
  prevState: Phase6cTrialState;
  nextState: Phase6cTrialState;
  prevVariant: Phase6cVariant;
  nextVariant: Phase6cVariant;
  prevLead: Phase6cFilmCode | null;
  nextLead: Phase6cFilmCode | null;
  prevMode: Phase6cPreferenceMode;
  nextMode: Phase6cPreferenceMode;
}
