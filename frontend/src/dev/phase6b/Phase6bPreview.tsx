import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Clock,
  Globe,
  Heart,
  MessageSquareHeart,
  Moon,
  RotateCcw,
  ShieldOff,
  Sun,
  Undo2,
  X,
} from 'lucide-react';
import type { ThemeMode } from '../../theme/ThemeContext';
import { PrismLogo } from '../../components/PrismLogo';
import { Phase6bDisplayView } from './Phase6bDisplayView';
import {
  PHASE6B_FILM_DISPLAY_META,
  PHASE6B_INITIAL_STATE,
  PHASE6B_R9_NOTE,
  PHASE6B_SCENARIO_STATES,
  getQuickPromptLabels,
  getTransitionReason,
  selectTrialFixture,
} from './fixtures';
import type {
  Phase6bLocale,
  Phase6bQuickPromptId,
  Phase6bRenderTrialOutput,
  Phase6bScenarioId,
  Phase6bTransitionRecord,
  Phase6bTrialState,
  Phase6bUserAction,
} from './types';
import './phase6b.css';

interface AdvisorHistoryEntry {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  /** True when the reply relied on plot/pacing evidence (scrubbed immediately on revoke). */
  usesEvidence?: boolean;
  /** Permanently scrubbed when evidence permission is revoked. */
  redacted?: boolean;
  /** Locale used when authored (only fixed quick-prompt entries). */
  scenarioId: Phase6bScenarioId;
}

export interface Phase6bPreviewProps {
  /** Optional replaceable fixture resolver for integration testing with Claude's outputs. */
  resolveTrial?: (
    state: Phase6bTrialState,
    locale: Phase6bLocale,
  ) => Phase6bRenderTrialOutput;
}

function cloneInitialState(): Phase6bTrialState {
  return {
    liked: [...PHASE6B_INITIAL_STATE.liked],
    max_minutes: PHASE6B_INITIAL_STATE.max_minutes,
    taste: PHASE6B_INITIAL_STATE.taste,
    tonight: PHASE6B_INITIAL_STATE.tonight,
    evidence: PHASE6B_INITIAL_STATE.evidence,
  };
}

/**
 * Standalone Phase 6B local-dev & test preview (`/?preview=phase6b`).
 * - Pure React memory state: ZERO network requests, ZERO localStorage/sessionStorage writes,
 *   ZERO analytics, ZERO free-text input, ZERO fake posters/ratings/scores.
 * - Excluded completely from production builds via `import.meta.env.DEV` in `main.tsx`.
 */
export function Phase6bPreview({ resolveTrial }: Phase6bPreviewProps = {}) {
  const [locale, setLocale] = useState<Phase6bLocale>('zh-CN');
  const [theme, setTheme] = useState<ThemeMode>('dark');
  const [trialState, setTrialState] = useState<Phase6bTrialState>(cloneInitialState);
  const [lastTransition, setLastTransition] = useState<Phase6bTransitionRecord | null>(null);
  const [basisOpen, setBasisOpen] = useState(false);
  const [mobileAdvisorOpen, setMobileAdvisorOpen] = useState(false);
  const [simNotice, setSimNotice] = useState<string | null>(null);
  const [history, setHistory] = useState<AdvisorHistoryEntry[]>([]);
  const nextMsgIdRef = useRef(1);
  const stateEpochRef = useRef(1);
  const advisorRef = useRef<HTMLElement>(null);
  const chatLogRef = useRef<HTMLDivElement>(null);
  const fabRef = useRef<HTMLButtonElement>(null);
  const closeDrawerBtnRef = useRef<HTMLButtonElement>(null);
  const mainWrapRef = useRef<HTMLDivElement>(null);

  const isEn = locale === 'en';
  const labels = getQuickPromptLabels(locale);

  const resolved = useMemo(() => {
    const internal = selectTrialFixture(trialState, locale);
    if (resolveTrial) {
      return {
        scenarioId: internal.scenarioId,
        output: resolveTrial(trialState, locale),
      };
    }
    return internal;
  }, [locale, resolveTrial, trialState]);

  const { scenarioId, output } = resolved;
  const hasLikedF2 = trialState.liked.includes('f2');
  const tasteConfirmed = trialState.taste;
  const tasteUsedInRanking = tasteConfirmed && hasLikedF2 && trialState.evidence;

  const transitionReason = useMemo(
    () => getTransitionReason(lastTransition, locale),
    [lastTransition, locale],
  );

  // Immediately clear stale evidence-dependent advisor replies when evidence is revoked.
  const scrubEvidenceHistory = (prev: AdvisorHistoryEntry[]): AdvisorHistoryEntry[] =>
    prev.map((entry) =>
      entry.role === 'assistant' && entry.usesEvidence && !entry.redacted
        ? { ...entry, text: '', redacted: true }
        : entry,
    );

  const resolveForState = (
    targetState: Phase6bTrialState,
  ): { scenarioId: Phase6bScenarioId; output: Phase6bRenderTrialOutput } => {
    const internal = selectTrialFixture(targetState, locale);
    if (resolveTrial) {
      return {
        scenarioId: internal.scenarioId,
        output: resolveTrial(targetState, locale),
      };
    }
    return internal;
  };

  const applyNextState = (
    action: Phase6bUserAction,
    nextState: Phase6bTrialState,
    options?: { notice?: string | null; collapseBasis?: boolean; clearHistory?: boolean },
  ) => {
    stateEpochRef.current += 1;
    const prevState = trialState;
    const nextResolved = resolveForState(nextState);
    const prevLead = output.lead ?? output.order[0] ?? null;
    const nextLead = nextResolved.output.lead ?? nextResolved.output.order[0] ?? null;

    setLastTransition({
      action,
      prevState: { ...prevState, liked: [...prevState.liked] },
      nextState: { ...nextState, liked: [...nextState.liked] },
      prevScenario: scenarioId,
      nextScenario: nextResolved.scenarioId,
      prevLead,
      nextLead,
    });

    if (options?.clearHistory) {
      setHistory([]);
    } else if (prevState.evidence && !nextState.evidence) {
      setHistory((h) => scrubEvidenceHistory(h));
    }

    if (options?.collapseBasis || (prevState.evidence && !nextState.evidence)) {
      setBasisOpen(false);
    }

    setTrialState(nextState);
    setSimNotice(options?.notice ?? null);
    return nextResolved;
  };

  // Scroll advisor log to the latest reply when quick prompts append history.
  useEffect(() => {
    if (history.length > 0 && chatLogRef.current) {
      chatLogRef.current.scrollTop = chatLogRef.current.scrollHeight;
    }
  }, [history.length]);

  // Focus trap & Escape handling for mobile advisor drawer.
  useEffect(() => {
    const bgEl = mainWrapRef.current;
    const isNarrow =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(max-width: 960px)').matches;
    if (bgEl && isNarrow) {
      if (mobileAdvisorOpen) {
        bgEl.setAttribute('inert', '');
      } else {
        bgEl.removeAttribute('inert');
      }
    }
    if (!mobileAdvisorOpen) return;

    const raf = window.requestAnimationFrame(() => {
      closeDrawerBtnRef.current?.focus();
    });

    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.preventDefault();
        setMobileAdvisorOpen(false);
        window.requestAnimationFrame(() => fabRef.current?.focus());
        return;
      }
      if (ev.key === 'Tab' && advisorRef.current && isNarrow) {
        const focusables = Array.from(
          advisorRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const active = document.activeElement as HTMLElement | null;
        if (ev.shiftKey && active === first) {
          ev.preventDefault();
          last.focus();
        } else if (!ev.shiftKey && active === last) {
          ev.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener('keydown', onKeyDown, true);
      if (bgEl) bgEl.removeAttribute('inert');
    };
  }, [mobileAdvisorOpen]);

  const appendTurn = (
    promptId: Phase6bQuickPromptId,
    userText: string,
    assistantText: string,
    usesEvidence: boolean,
    targetScenario: Phase6bScenarioId,
  ) => {
    const uid = `u-${nextMsgIdRef.current++}`;
    const aid = `a-${nextMsgIdRef.current++}`;
    setHistory((prev) => [
      ...prev,
      { id: uid, role: 'user', text: userText, scenarioId: targetScenario },
      {
        id: aid,
        role: 'assistant',
        text: assistantText,
        usesEvidence,
        scenarioId: targetScenario,
      },
    ]);
    // Keep promptId reference clean for future extensibility.
    void promptId;
  };

  const handleQuickPrompt = (promptId: Phase6bQuickPromptId) => {
    if (promptId === 'relax_tonight') {
      // ONLY withdraws `tonight`; preserves `taste`, explicit Like, and manual 110 min.
      const nextState: Phase6bTrialState = { ...trialState, tonight: false };
      const nextResolved = applyNextState('relax_tonight', nextState);
      appendTurn(
        promptId,
        labels.relax_tonight,
        nextResolved.output.reply,
        nextState.evidence,
        nextResolved.scenarioId,
      );
      return;
    }

    if (promptId === 'alternative') {
      const altReply =
        output.alternative ??
        (isEn
          ? 'There’s no verified alternative while annotations are revoked. Relax tonight’s pacing to see the baseline order.'
          : '剧情与节奏标注已撤权，暂无可核验的替代片。放宽今晚节奏限制后可查看基础顺序。');
      appendTurn(
        promptId,
        labels.alternative,
        altReply,
        trialState.evidence && Boolean(output.alternative),
        scenarioId,
      );
      return;
    }

    // "为什么推荐" opens the readable Basis panel and summarizes the current explanation.
    setBasisOpen(true);
    appendTurn(
      promptId,
      labels.why,
      output.reply,
      trialState.evidence,
      scenarioId,
    );
  };

  const handleUndoNote = () => {
    applyNextState('undo_note', { ...trialState, taste: false, tonight: false });
  };

  const handleClearDerived = () => {
    applyNextState(
      'clear_derived',
      { ...trialState, taste: false, tonight: false },
      { collapseBasis: true, clearHistory: true },
    );
  };

  const handleSimulateLateStaleResponse = () => {
    const staleEpoch = stateEpochRef.current - 1;
    // Simulate a late response arriving with an outdated epoch: strictly discarded.
    if (staleEpoch < stateEpochRef.current) {
      setSimNotice(
        isEn
          ? 'Ignored a late stale response—current view and permissions were unchanged.'
          : '已丢弃一条过期迟到响应，当前页面与许可状态未被覆盖。',
      );
    }
  };

  const handleSimulateSessionExpiry = () => {
    applyNextState(
      'expire_session',
      { ...trialState, taste: false, tonight: false },
      { collapseBasis: true, clearHistory: true },
    );
  };

  const handleResetPreview = () => {
    stateEpochRef.current += 1;
    setLastTransition(null);
    setTrialState(cloneInitialState());
    setBasisOpen(false);
    setHistory([]);
    setSimNotice(null);
  };

  const jumpToScenario = (id: Phase6bScenarioId) => {
    const target = PHASE6B_SCENARIO_STATES[id];
    applyNextState('jump_scenario', { ...target, liked: [...target.liked] });
  };

  const tasteUsedLabel = (() => {
    if (tasteUsedInRanking) {
      return isEn ? 'Ranking: Uses note pref' : '本轮排序：已使用';
    }
    if (tasteConfirmed && !hasLikedF2 && !trialState.evidence) {
      return isEn
        ? 'Ranking: Unused (no Like & revoked)'
        : '本轮排序：未使用（无喜欢且已撤权）';
    }
    if (tasteConfirmed && !hasLikedF2) {
      return isEn
        ? 'Ranking: Unused (no active Like)'
        : '本轮排序：未使用（无有效喜欢）';
    }
    if (tasteConfirmed && !trialState.evidence) {
      return isEn
        ? 'Ranking: Unused (revoked)'
        : '本轮排序：未使用（已撤权）';
    }
    return isEn
      ? 'Ranking: Unused (not confirmed)'
      : '本轮排序：未使用（未确认）';
  })();

  return (
    <div
      className="p6b-shell"
      data-domain="movie"
      data-theme={theme}
      data-scenario={scenarioId}
      data-like-active={String(hasLikedF2)}
      data-taste-confirmed={String(tasteConfirmed)}
      data-taste-used={String(tasteUsedInRanking)}
      data-tonight-active={String(trialState.tonight)}
      data-evidence-active={String(trialState.evidence)}
      data-testid="phase6b-preview"
    >
      <div className="p6b-container">
        <div className="p6b-header-area">
          {/* Compact header */}
          <header className="p6b-header">
            <div className="p6b-brand">
              <PrismLogo domain="movie" theme={theme} size={28} />
              <div>
                <h1 className="p6b-brand-title">
                  {isEn ? 'Tonight’s Pick' : '今晚看哪部'}
                </h1>
                <p className="p6b-brand-sub">
                  {isEn
                    ? 'Synthetic trial · local preview only (no live service or storage)'
                    : '合成试用 · 仅本地内存预览（不连正式服务、不写入存储）'}
                </p>
              </div>
            </div>

            <div className="p6b-header-actions">
              <span className="p6b-pill p6b-pill--accent" data-testid="p6b-trial-badge">
                {isEn ? 'Synthetic Trial' : '合成试用'}
              </span>
              <button
                type="button"
                className="p6b-btn"
                data-testid="p6b-theme-toggle"
                onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
              >
                {theme === 'dark' ? <Sun size={14} aria-hidden="true" /> : <Moon size={14} aria-hidden="true" />}
                <span>{theme === 'dark' ? (isEn ? 'Light' : '浅色') : isEn ? 'Dark' : '深色'}</span>
              </button>
              <button
                type="button"
                className="p6b-btn"
                data-testid="p6b-locale-toggle"
                onClick={() => {
                  setSimNotice(null);
                  setLocale((prev) => (prev === 'zh-CN' ? 'en' : 'zh-CN'));
                }}
              >
                <Globe size={14} aria-hidden="true" />
                <span>{isEn ? '简体中文' : 'English'}</span>
              </button>
            </div>
          </header>

          {simNotice && (
            <div
              className="p6b-transition-note"
              role="status"
              data-testid="p6b-status-notice"
            >
              {simNotice}
            </div>
          )}
        </div>

        <div ref={mainWrapRef} className="p6b-main-wrap">
          <main className="p6b-main-col">
              {/* R9 Short-Note Confirmation Card (two independent switches, both OFF initially) */}
              <section
                className="p6b-card"
                aria-labelledby="p6b-note-heading"
                data-testid="p6b-r9-card"
              >
                <div className="p6b-card-head">
                  <h2 id="p6b-note-heading" className="p6b-section-title">
                    {isEn ? 'From your short note' : '来自你确认过的短评'}
                  </h2>
                  <span className="p6b-muted">
                    {isEn ? PHASE6B_R9_NOTE.refNoteEn : PHASE6B_R9_NOTE.refNoteZh}
                  </span>
                </div>

                <div className="p6b-quote">
                  “{isEn ? PHASE6B_R9_NOTE.quoteEn : PHASE6B_R9_NOTE.quoteZh}”
                </div>

                <div className="p6b-toggle-grid">
                  <div className={`p6b-toggle-card ${trialState.taste ? 'is-on' : ''}`}>
                    <div className="p6b-toggle-top">
                      <strong>
                        {isEn ? PHASE6B_R9_NOTE.tasteLabelEn : PHASE6B_R9_NOTE.tasteLabelZh}
                      </strong>
                      <button
                        type="button"
                        className={`p6b-btn ${trialState.taste ? 'is-active' : ''}`}
                        aria-pressed={trialState.taste}
                        data-testid="p6b-toggle-taste"
                        onClick={() =>
                          applyNextState(
                            trialState.taste ? 'withdraw_taste' : 'confirm_taste',
                            { ...trialState, taste: !trialState.taste },
                          )
                        }
                      >
                        {trialState.taste
                          ? isEn
                            ? 'Withdraw'
                            : '撤回'
                          : isEn
                            ? 'Confirm'
                            : '确认'}
                      </button>
                    </div>
                    <p className="p6b-muted">
                      {isEn ? PHASE6B_R9_NOTE.tasteDescEn : PHASE6B_R9_NOTE.tasteDescZh}
                    </p>
                  </div>

                  <div className={`p6b-toggle-card ${trialState.tonight ? 'is-on' : ''}`}>
                    <div className="p6b-toggle-top">
                      <strong>
                        {isEn ? PHASE6B_R9_NOTE.tonightLabelEn : PHASE6B_R9_NOTE.tonightLabelZh}
                      </strong>
                      <button
                        type="button"
                        className={`p6b-btn ${trialState.tonight ? 'is-active' : ''}`}
                        aria-pressed={trialState.tonight}
                        data-testid="p6b-toggle-tonight"
                        onClick={() =>
                          applyNextState(
                            trialState.tonight ? 'withdraw_tonight' : 'confirm_tonight',
                            { ...trialState, tonight: !trialState.tonight },
                          )
                        }
                      >
                        {trialState.tonight
                          ? isEn
                            ? 'Withdraw'
                            : '撤回'
                          : isEn
                            ? 'Confirm'
                            : '确认'}
                      </button>
                    </div>
                    <p className="p6b-muted">
                      {isEn ? PHASE6B_R9_NOTE.tonightDescEn : PHASE6B_R9_NOTE.tonightDescZh}
                    </p>
                  </div>
                </div>

                {/* Clear actions */}
                <div className="p6b-row">
                  <button
                    type="button"
                    className="p6b-btn"
                    disabled={!trialState.taste && !trialState.tonight}
                    data-testid="p6b-undo-note-btn"
                    onClick={handleUndoNote}
                  >
                    <Undo2 size={14} aria-hidden="true" />
                    <span>{isEn ? 'Undo this confirmation' : '撤销本次确认'}</span>
                  </button>
                  <button
                    type="button"
                    className="p6b-btn p6b-btn--ghost"
                    disabled={!trialState.taste && !trialState.tonight && history.length === 0}
                    data-testid="p6b-clear-derived-btn"
                    onClick={handleClearDerived}
                  >
                    <span>{isEn ? 'Clear derived preferences' : '清除派生偏好'}</span>
                  </button>
                </div>

                {/* Separate independent Like & manual 110-min cap */}
                <div className="p6b-baseline-bar" data-testid="p6b-baseline-bar">
                  <div className="p6b-row">
                    <span className="p6b-pill">
                      <Clock size={12} aria-hidden="true" />
                      <span data-testid="p6b-manual-cap">
                        {isEn ? 'Manual filter: ≤ 110 min' : '手动筛选：≤ 110 分钟'}
                      </span>
                    </span>
                    <button
                      type="button"
                      className={`p6b-btn ${hasLikedF2 ? 'is-active' : ''}`}
                      aria-pressed={hasLikedF2}
                      data-testid="p6b-like-f2-btn"
                      onClick={() =>
                        applyNextState(
                          hasLikedF2 ? 'unlike_f2' : 'like_f2',
                          {
                            ...trialState,
                            liked: hasLikedF2
                              ? trialState.liked.filter((k) => k !== 'f2')
                              : [...trialState.liked, 'f2'],
                          },
                        )
                      }
                    >
                      <Heart
                        size={13}
                        fill={hasLikedF2 ? 'currentColor' : 'none'}
                        aria-hidden="true"
                      />
                      <span>
                        {isEn
                          ? `Independent Like: Tide Archive (${hasLikedF2 ? 'On' : 'Off'})`
                          : `独立喜欢：${PHASE6B_FILM_DISPLAY_META.f2.zh}（${hasLikedF2 ? '保留' : '已取消'}）`}
                      </span>
                    </button>
                  </div>

                  <div
                    className="p6b-state-strip"
                    aria-label={isEn ? 'Preference state summary' : '偏好与排序状态'}
                    data-testid="p6b-state-strip"
                  >
                    <span
                      className={`p6b-state-chip ${hasLikedF2 ? 'is-on' : ''}`}
                      data-testid="p6b-state-like"
                    >
                      {isEn
                        ? `Like: ${hasLikedF2 ? 'Active' : 'Removed'}`
                        : `独立喜欢：${hasLikedF2 ? '保留' : '已取消'}`}
                    </span>
                    <span
                      className={`p6b-state-chip ${tasteConfirmed ? 'is-on' : ''}`}
                      data-testid="p6b-state-taste"
                    >
                      {isEn
                        ? `Note pref: ${tasteConfirmed ? 'Confirmed' : 'Off'}`
                        : `短评偏好：${tasteConfirmed ? '已确认' : '未确认'}`}
                    </span>
                    <span
                      className={`p6b-state-chip ${
                        tasteUsedInRanking ? 'is-on' : tasteConfirmed ? 'is-paused' : ''
                      }`}
                      data-testid="p6b-state-taste-used"
                    >
                      {tasteUsedLabel}
                    </span>
                  </div>
                </div>
              </section>

              {/* Pure Read-Only Display Component (accepts Claude's render_trial directly) */}
              <Phase6bDisplayView
                trial={output}
                locale={locale}
                evidenceActive={trialState.evidence}
                basisOpen={basisOpen}
                onToggleBasis={setBasisOpen}
                transitionReason={transitionReason}
                onRelaxTonight={
                  !trialState.evidence && trialState.tonight
                    ? () => handleQuickPrompt('relax_tonight')
                    : undefined
                }
              />

              {/* Clearly separated preview simulation zone */}
              <section
                className="p6b-sim-zone"
                aria-label={isEn ? 'Preview simulation controls' : '预览模拟区'}
                data-testid="p6b-sim-zone"
              >
                <div className="p6b-card-head">
                  <strong className="p6b-muted">
                    {isEn
                      ? 'Preview simulation controls (local memory only · not part of consumer UI)'
                      : '预览模拟区（仅本地内存 · 非正式用户界面）'}
                  </strong>
                  <span className="p6b-pill" data-testid="p6b-active-scenario">
                    {scenarioId}
                  </span>
                </div>

                <div className="p6b-row">
                  {(['S0', 'S1', 'S2', 'S3', 'S4', 'S5'] as const).map((id) => (
                    <button
                      key={id}
                      type="button"
                      className={`p6b-btn ${scenarioId === id ? 'is-active' : ''}`}
                      data-testid={`p6b-jump-${id}`}
                      onClick={() => jumpToScenario(id)}
                    >
                      {id}
                    </button>
                  ))}
                </div>

                <div className="p6b-row">
                  <button
                    type="button"
                    className="p6b-btn"
                    disabled={!trialState.evidence}
                    data-testid="p6b-sim-revoke-btn"
                    onClick={() =>
                      applyNextState('revoke_evidence', {
                        ...trialState,
                        evidence: false,
                      })
                    }
                  >
                    <ShieldOff size={14} aria-hidden="true" />
                    <span>{isEn ? 'Simulate revoke' : '模拟撤销剧情许可'}</span>
                  </button>
                  <button
                    type="button"
                    className="p6b-btn"
                    disabled={trialState.evidence}
                    data-testid="p6b-sim-restore-btn"
                    onClick={() =>
                      applyNextState('restore_evidence', {
                        ...trialState,
                        evidence: true,
                      })
                    }
                  >
                    <span>{isEn ? 'Restore demo license' : '恢复模拟许可'}</span>
                  </button>
                  <button
                    type="button"
                    className="p6b-btn p6b-btn--ghost"
                    data-testid="p6b-sim-stale-btn"
                    onClick={handleSimulateLateStaleResponse}
                  >
                    <span>{isEn ? 'Simulate stale response' : '模拟迟到旧响应'}</span>
                  </button>
                  <button
                    type="button"
                    className="p6b-btn p6b-btn--ghost"
                    data-testid="p6b-sim-expiry-btn"
                    onClick={handleSimulateSessionExpiry}
                  >
                    <span>{isEn ? 'Simulate expiry' : '模拟跨会话/到期'}</span>
                  </button>
                  <button
                    type="button"
                    className="p6b-btn p6b-btn--ghost"
                    data-testid="p6b-reset-btn"
                    onClick={handleResetPreview}
                  >
                    <RotateCcw size={14} aria-hidden="true" />
                    <span>{isEn ? 'Reset preview' : '重置预览'}</span>
                  </button>
                </div>
              </section>
            </main>
        </div>

        {/* Mobile advisor backdrop */}
        <div
          className={`p6b-drawer-backdrop ${mobileAdvisorOpen ? 'is-open' : ''}`}
          aria-hidden="true"
          onClick={() => {
            setMobileAdvisorOpen(false);
            window.requestAnimationFrame(() => fabRef.current?.focus());
          }}
        />

        {/* Warm, lively Advisor Panel (desktop right rail / mobile slide-up drawer) */}
        <aside
          ref={advisorRef}
          className={`p6b-advisor ${mobileAdvisorOpen ? 'is-mobile-open' : ''}`}
          aria-label={isEn ? 'Prism Movie Advisor' : 'Prism 电影顾问'}
          data-testid="p6b-advisor-panel"
        >
          <div className="p6b-card-head">
            <div className="p6b-row">
              <MessageSquareHeart size={18} aria-hidden="true" />
              <h2 className="p6b-section-title">
                {isEn ? 'Prism Advisor' : '推荐顾问'}
              </h2>
            </div>
            {mobileAdvisorOpen && (
              <button
                ref={closeDrawerBtnRef}
                type="button"
                className="p6b-btn p6b-btn--ghost"
                aria-label={isEn ? 'Close advisor drawer' : '收起推荐顾问'}
                data-testid="p6b-advisor-close-btn"
                onClick={() => {
                  setMobileAdvisorOpen(false);
                  window.requestAnimationFrame(() => fabRef.current?.focus());
                }}
              >
                <X size={15} aria-hidden="true" />
              </button>
            )}
          </div>

          <div
            ref={chatLogRef}
            className="p6b-chat-log"
            role="log"
            aria-live="polite"
            data-testid="p6b-advisor-log"
          >
            {/* Current advisor voice for active scenario */}
            <div className="p6b-bubble" data-testid="p6b-advisor-current-reply">
              {output.reply}
            </div>

            {history.map((entry) => (
              <div
                key={entry.id}
                className={`p6b-bubble ${
                  entry.role === 'user'
                    ? 'p6b-bubble--user'
                    : entry.redacted
                      ? 'p6b-bubble--hidden'
                      : ''
                }`}
                data-testid={
                  entry.redacted
                    ? 'p6b-history-redacted'
                    : `p6b-history-${entry.role}`
                }
              >
                {entry.redacted
                  ? isEn
                    ? 'Earlier reply referencing revoked material is hidden.'
                    : '此前基于已撤权资料的回复已隐藏。'
                  : entry.text}
              </div>
            ))}
          </div>

          <div className="p6b-quick-prompts" role="group" aria-label={isEn ? 'Quick follow-ups' : '快捷追问'}>
            <button
              type="button"
              className="p6b-btn"
              data-testid="p6b-prompt-alternative"
              onClick={() => handleQuickPrompt('alternative')}
            >
              {labels.alternative}
            </button>
            <button
              type="button"
              className="p6b-btn"
              data-testid="p6b-prompt-why"
              onClick={() => handleQuickPrompt('why')}
            >
              {labels.why}
            </button>
            <button
              type="button"
              className="p6b-btn p6b-btn--primary"
              disabled={!trialState.tonight}
              data-testid="p6b-prompt-relax-tonight"
              onClick={() => handleQuickPrompt('relax_tonight')}
            >
              {labels.relax_tonight}
            </button>
          </div>
        </aside>

        {/* Mobile Floating Advisor Button */}
        <button
          ref={fabRef}
          type="button"
          className="p6b-btn p6b-btn--primary p6b-mobile-fab"
          data-testid="p6b-mobile-advisor-fab"
          onClick={() => setMobileAdvisorOpen(true)}
        >
          <MessageSquareHeart size={15} aria-hidden="true" />
          <span>{isEn ? 'Advisor' : '问顾问'}</span>
        </button>
      </div>
    </div>
  );
}
