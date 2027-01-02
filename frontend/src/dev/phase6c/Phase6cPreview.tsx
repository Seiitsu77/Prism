import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeftRight,
  Clock,
  Globe,
  Heart,
  MessageSquareHeart,
  Moon,
  RotateCcw,
  ShieldCheck,
  ShieldOff,
  Sun,
  X,
} from 'lucide-react';
import type { ThemeMode } from '../../theme/ThemeContext';
import { PrismLogo } from '../../components/PrismLogo';
import { Phase6cDisplayView } from './Phase6cDisplayView';
import {
  PHASE6C_DEFAULT_VARIANT,
  PHASE6C_FILMS,
  PHASE6C_INITIAL_STATE,
  PHASE6C_SHORT_NOTE,
  PHASE6C_SNAPSHOT,
  PHASE6C_SOURCE_INFO,
  getPhase6cQuickLabels,
  getPhase6cTransitionReason,
  lookupPhase6cFixture,
} from './fixtures';
import type {
  Phase6cDomainPalette,
  Phase6cLocale,
  Phase6cQuickPromptId,
  Phase6cRenderTrialOutput,
  Phase6cTransitionRecord,
  Phase6cTrialState,
  Phase6cUserAction,
  Phase6cVariant,
} from './types';
import './phase6c.css';

interface AdvisorHistoryEntry {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  /** Fixed quick-prompt ID so predefined button labels follow locale switches cleanly. */
  promptId?: Phase6cQuickPromptId;
  /** True when the reply relied on story/pacing notes (removed immediately on revoke). */
  usesEvidence?: boolean;
  /** Permanently scrubbed when story notes permission is paused. */
  redacted?: boolean;
}

export interface Phase6cPreviewProps {
  /** Synchronous replaceable fixture resolver matching `render_trial(state, ranked, locale, variant)`. */
  resolveTrial?: (
    state: Phase6cTrialState,
    locale: Phase6cLocale,
    variant: Phase6cVariant,
  ) => Phase6cRenderTrialOutput;
  /** Optional async resolver for controllable-delay stale-response tests. */
  resolveTrialAsync?: (
    state: Phase6cTrialState,
    locale: Phase6cLocale,
    variant: Phase6cVariant,
  ) => Promise<Phase6cRenderTrialOutput>;
  /** Optional initial palette domain for verifying Movie (#ED9874/#E9EEB9) vs Anime (#31e5ff/#ffc2ee). */
  initialDomain?: Phase6cDomainPalette;
}

function cloneInitialState(): Phase6cTrialState {
  return {
    liked: [...PHASE6C_INITIAL_STATE.liked],
    max_minutes: PHASE6C_INITIAL_STATE.max_minutes,
    taste: PHASE6C_INITIAL_STATE.taste,
    tonight: PHASE6C_INITIAL_STATE.tonight,
    evidence: PHASE6C_INITIAL_STATE.evidence,
  };
}

function clearedOutputForRevoke(): Phase6cRenderTrialOutput {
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

/**
 * Standalone Phase 6C consumer-oriented synthetic preview (`/?preview=phase6c`).
 * - Pure React memory state: ZERO network requests, ZERO localStorage/sessionStorage writes,
 *   ZERO free-text inputs, ZERO fake posters/ratings/scores, ZERO external URLs.
 * - Defaults to `liked: []`, `taste: false`, `tonight: false`, `evidence: true`, `variant: 'direct'`.
 * - Excluded completely from production builds via `import.meta.env.DEV` in `main.tsx`.
 */
export function Phase6cPreview({
  resolveTrial,
  resolveTrialAsync,
  initialDomain = 'movie',
}: Phase6cPreviewProps = {}) {
  const [locale, setLocale] = useState<Phase6cLocale>('zh-CN');
  const [theme, setTheme] = useState<ThemeMode>('dark');
  const [domain] = useState<Phase6cDomainPalette>(initialDomain);
  const [trialState, setTrialState] = useState<Phase6cTrialState>(cloneInitialState);
  const [variant, setVariant] = useState<Phase6cVariant>(PHASE6C_DEFAULT_VARIANT);
  const [lastTransition, setLastTransition] = useState<Phase6cTransitionRecord | null>(null);
  const [basisOpen, setBasisOpen] = useState(false);
  const [mobileAdvisorOpen, setMobileAdvisorOpen] = useState(false);
  const [history, setHistory] = useState<AdvisorHistoryEntry[]>([]);
  const [isUpdating, setIsUpdating] = useState(false);
  const [asyncOutput, setAsyncOutput] = useState<Phase6cRenderTrialOutput | null>(() =>
    resolveTrialAsync
      ? null
      : resolveTrial
        ? resolveTrial(cloneInitialState(), 'zh-CN', PHASE6C_DEFAULT_VARIANT)
        : lookupPhase6cFixture(cloneInitialState(), 'zh-CN', PHASE6C_DEFAULT_VARIANT),
  );

  const nextMsgIdRef = useRef(1);
  const requestSeqRef = useRef(0);
  const mountedRef = useRef(true);
  const advisorRef = useRef<HTMLElement>(null);
  const chatLogRef = useRef<HTMLDivElement>(null);
  const mobileBarBtnRef = useRef<HTMLButtonElement>(null);
  const closeDrawerBtnRef = useRef<HTMLButtonElement>(null);
  const mainWrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const isEn = locale === 'en';
  const labels = getPhase6cQuickLabels(locale);

  const syncOutput = useMemo<Phase6cRenderTrialOutput>(() => {
    if (resolveTrial) return resolveTrial(trialState, locale, variant);
    return lookupPhase6cFixture(trialState, locale, variant);
  }, [locale, resolveTrial, trialState, variant]);

  const output = resolveTrialAsync ? asyncOutput ?? clearedOutputForRevoke() : syncOutput;

  // Trigger initial async resolution when `resolveTrialAsync` is injected.
  useEffect(() => {
    if (!resolveTrialAsync) return;
    const seq = ++requestSeqRef.current;
    setIsUpdating(true);
    void resolveTrialAsync(trialState, locale, variant).then(
      (res) => {
        if (!mountedRef.current || seq !== requestSeqRef.current) return;
        setAsyncOutput(res);
        setIsUpdating(false);
      },
      () => {
        if (!mountedRef.current || seq !== requestSeqRef.current) return;
        setIsUpdating(false);
      },
    );
    // Run only on initial mount when async mode is used; subsequent updates go through `applyChange`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resolveTrialAsync]);

  const hasLikedF2 = trialState.liked.includes('f2');
  const tasteConfirmed = trialState.taste;

  const transitionReason = useMemo(
    () => getPhase6cTransitionReason(lastTransition, locale),
    [lastTransition, locale],
  );

  // Immediately scrub any assistant history entries that relied on revoked story notes.
  const scrubEvidenceHistory = (prev: AdvisorHistoryEntry[]): AdvisorHistoryEntry[] =>
    prev.map((entry) =>
      entry.role === 'assistant' && entry.usesEvidence && !entry.redacted
        ? { ...entry, text: '', redacted: true }
        : entry,
    );

  const appendTurn = (
    promptId: Phase6cQuickPromptId,
    userText: string,
    assistantText: string,
    usesEvidence: boolean,
  ) => {
    const uid = `u-${nextMsgIdRef.current++}`;
    const aid = `a-${nextMsgIdRef.current++}`;
    setHistory((prev) => [
      ...prev,
      { id: uid, role: 'user', text: userText, promptId },
      { id: aid, role: 'assistant', text: assistantText, usesEvidence },
    ]);
  };

  const applyChange = (
    action: Phase6cUserAction,
    nextState: Phase6cTrialState,
    nextVariant: Phase6cVariant,
    nextLocale: Phase6cLocale = locale,
    options?: { afterResolved?: (resolved: Phase6cRenderTrialOutput) => void },
  ) => {
    const prevState = trialState;
    const prevVariant = variant;
    const prevOutput = output;
    const prevLead = prevOutput.lead ?? prevOutput.order[0] ?? null;
    const prevMode = prevOutput.preference_mode;

    const evidenceRevoked = prevState.evidence && !nextState.evidence;
    if (evidenceRevoked) {
      setHistory((h) => scrubEvidenceHistory(h));
      setBasisOpen(false);
    }

    setTrialState(nextState);
    setVariant(nextVariant);
    setLocale(nextLocale);

    if (resolveTrialAsync) {
      const seq = ++requestSeqRef.current;
      // Never leave revoked story excerpts or stale basis visible while awaiting async update.
      if (evidenceRevoked) {
        setAsyncOutput(clearedOutputForRevoke());
      }
      if (action === 'withdraw_taste' || action === 'switch_variant_control' || action === 'switch_variant_direct') {
        setBasisOpen(false);
      }
      setIsUpdating(true);
      setLastTransition(
        action === 'reset'
          ? null
          : {
              action,
              prevState: { ...prevState, liked: [...prevState.liked] },
              nextState: { ...nextState, liked: [...nextState.liked] },
              prevVariant,
              nextVariant,
              prevLead,
              nextLead: evidenceRevoked ? null : prevLead,
              prevMode,
              nextMode: evidenceRevoked ? 'none' : prevMode,
            },
      );

      void resolveTrialAsync(nextState, nextLocale, nextVariant).then(
        (resolved) => {
          // Strict stale-response guard: late promises from earlier requests never resurrect!
          if (!mountedRef.current || seq !== requestSeqRef.current) return;
          setAsyncOutput(resolved);
          setIsUpdating(false);
          const nextLead = resolved.lead ?? resolved.order[0] ?? null;
          if (action !== 'reset') {
            setLastTransition({
              action,
              prevState: { ...prevState, liked: [...prevState.liked] },
              nextState: { ...nextState, liked: [...nextState.liked] },
              prevVariant,
              nextVariant,
              prevLead,
              nextLead,
              prevMode,
              nextMode: resolved.preference_mode,
            });
          }
          options?.afterResolved?.(resolved);
        },
        () => {
          if (!mountedRef.current || seq !== requestSeqRef.current) return;
          setIsUpdating(false);
        },
      );
      return;
    }

    const nextOutput = resolveTrial
      ? resolveTrial(nextState, nextLocale, nextVariant)
      : lookupPhase6cFixture(nextState, nextLocale, nextVariant);
    const nextLead = nextOutput.lead ?? nextOutput.order[0] ?? null;

    setLastTransition(
      action === 'reset'
        ? null
        : {
            action,
            prevState: { ...prevState, liked: [...prevState.liked] },
            nextState: { ...nextState, liked: [...nextState.liked] },
            prevVariant,
            nextVariant,
            prevLead,
            nextLead,
            prevMode,
            nextMode: nextOutput.preference_mode,
          },
    );
    options?.afterResolved?.(nextOutput);
  };

  // Scroll advisor log to the newest reply when quick actions append turns.
  useEffect(() => {
    if (history.length > 0 && chatLogRef.current) {
      chatLogRef.current.scrollTop = chatLogRef.current.scrollHeight;
    }
  }, [history.length]);

  // Focus trap & Escape handling for mobile advisor bottom drawer.
  useEffect(() => {
    const bgEl = mainWrapRef.current;
    const isNarrow =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(max-width: 960px)').matches;
    if (bgEl && isNarrow) {
      if (mobileAdvisorOpen) bgEl.setAttribute('inert', '');
      else bgEl.removeAttribute('inert');
    }
    if (!mobileAdvisorOpen) return;

    const raf = window.requestAnimationFrame(() => {
      closeDrawerBtnRef.current?.focus();
    });

    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.preventDefault();
        setMobileAdvisorOpen(false);
        window.requestAnimationFrame(() => mobileBarBtnRef.current?.focus());
        return;
      }
      if (ev.key === 'Tab' && advisorRef.current && isNarrow) {
        const focusables = Array.from(
          advisorRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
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

  const handleQuickPrompt = (promptId: Phase6cQuickPromptId) => {
    if (promptId === 'why') {
      setBasisOpen(true);
      appendTurn(
        promptId,
        labels.why,
        output.reply ||
          (isEn ? 'Updating explanation…' : '正在更新说明…'),
        trialState.evidence,
      );
      return;
    }
    if (promptId === 'alternative') {
      const altReply =
        output.alternative ??
        (isEn
          ? 'No verified alternative is available while story notes are paused. Choose “Tonight can be slower” to view the baseline list.'
          : '剧情资料已撤下，暂无可核验的另一部候选。选择“今晚可以慢一点”可查看基础片单。');
      appendTurn(
        promptId,
        labels.alternative,
        altReply,
        trialState.evidence && Boolean(output.alternative),
      );
      return;
    }
    if (promptId === 'withdraw_taste') {
      if (!trialState.taste) return;
      const nextState: Phase6cTrialState = { ...trialState, taste: false };
      applyChange('withdraw_taste', nextState, variant, locale, {
        afterResolved: (res) => {
          appendTurn(promptId, labels.withdraw_taste, res.reply, nextState.evidence);
        },
      });
      return;
    }
    // relax_tonight: ONLY turns off `tonight`; preserves `taste`, `liked`, and `max_minutes`.
    if (!trialState.tonight) return;
    const nextState: Phase6cTrialState = { ...trialState, tonight: false };
    applyChange('relax_tonight', nextState, variant, locale, {
      afterResolved: (res) => {
        appendTurn(promptId, labels.relax_tonight, res.reply, nextState.evidence);
      },
    });
  };

  const handleReset = () => {
    setHistory([]);
    setBasisOpen(false);
    applyChange('reset', cloneInitialState(), PHASE6C_DEFAULT_VARIANT, locale);
  };

  const modeSummary = (() => {
    if (output.preference_mode === 'direct') {
      return isEn ? 'Using your note preference directly' : '本轮：直接按短评偏好生效';
    }
    if (output.preference_mode === 'reference') {
      return isEn ? 'Using reference-film channel' : '本轮：结合喜欢与偏好生效';
    }
    if (tasteConfirmed && !trialState.evidence) {
      return isEn ? 'Not used (story notes paused)' : '本轮：未使用（资料已撤下）';
    }
    if (tasteConfirmed && variant === 'control' && !hasLikedF2) {
      return isEn ? 'Not used (original order, no Like)' : '本轮：未使用（沿用原排序且无点赞）';
    }
    return isEn ? 'Not used yet' : '本轮：未启用叙事偏好';
  })();

  const modeBadgeLabel =
    output.preference_mode === 'direct'
      ? isEn
        ? 'Direct preference'
        : '按你的短评偏好'
      : output.preference_mode === 'reference'
        ? isEn
          ? 'Reference Like'
          : '结合你的喜欢与偏好'
        : isEn
          ? 'Baseline'
          : '基础片单';

  return (
    <div
      className="p6c-shell"
      data-domain={domain}
      data-theme={theme}
      data-variant={variant}
      data-preference-mode={output.preference_mode}
      data-like-active={String(hasLikedF2)}
      data-taste-confirmed={String(tasteConfirmed)}
      data-tonight-active={String(trialState.tonight)}
      data-evidence-active={String(trialState.evidence)}
      data-testid="phase6c-preview"
    >
      <div className="p6c-container">
        <div className="p6c-header-area">
          <header className="p6c-header">
            <div className="p6c-brand">
              <PrismLogo domain={domain} theme={theme} size={28} />
              <div>
                <h1 className="p6c-brand-title">
                  {isEn ? 'Tonight’s Pick' : '今晚看哪部'}
                </h1>
                <p className="p6c-brand-sub">
                  {isEn
                    ? 'Synthetic local experience · never affects your live list'
                    : '虚构短评体验 · 仅本地内存演示，不影响正式片单'}
                </p>
              </div>
            </div>

            <div className="p6c-header-actions">
              <a
                href="/?preview=phase6b"
                className="p6c-btn p6c-btn--ghost"
                data-testid="p6c-open-6b-link"
              >
                <ArrowLeftRight size={14} aria-hidden="true" />
                <span>{isEn ? 'Compare 6B' : '对照 6B'}</span>
              </a>
              <button
                type="button"
                className="p6c-btn"
                data-testid="p6c-theme-toggle"
                onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
              >
                {theme === 'dark' ? (
                  <Sun size={14} aria-hidden="true" />
                ) : (
                  <Moon size={14} aria-hidden="true" />
                )}
                <span>{theme === 'dark' ? (isEn ? 'Light' : '浅色') : isEn ? 'Dark' : '深色'}</span>
              </button>
              <button
                type="button"
                className="p6c-btn"
                data-testid="p6c-locale-toggle"
                onClick={() => {
                  const nextLocale: Phase6cLocale = locale === 'zh-CN' ? 'en' : 'zh-CN';
                  if (resolveTrialAsync) {
                    const seq = ++requestSeqRef.current;
                    setLocale(nextLocale);
                    setIsUpdating(true);
                    void resolveTrialAsync(trialState, nextLocale, variant).then(
                      (res) => {
                        if (!mountedRef.current || seq !== requestSeqRef.current) return;
                        setAsyncOutput(res);
                        setIsUpdating(false);
                      },
                      () => {
                        if (!mountedRef.current || seq !== requestSeqRef.current) return;
                        setIsUpdating(false);
                      },
                    );
                  } else {
                    setLocale(nextLocale);
                  }
                }}
              >
                <Globe size={14} aria-hidden="true" />
                <span>{isEn ? '简体中文' : 'English'}</span>
              </button>
            </div>
          </header>
        </div>

        <div ref={mainWrapRef} className="p6c-main-wrap">
          <main className="p6c-stack">
            {/* Strategy comparison switcher (clear consumer wording, zero jargon) */}
            <section
              className="p6c-card"
              aria-labelledby="p6c-mode-heading"
              data-testid="p6c-variant-card"
            >
              <div className="p6c-card-head">
                <h2 id="p6c-mode-heading" className="p6c-section-title">
                  {isEn ? 'How confirmed preferences are used' : '偏好生效方式'}
                </h2>
                <span className="p6c-pill" data-testid="p6c-mode-badge">
                  {modeBadgeLabel}
                </span>
              </div>

              <div
                className="p6c-variant-grid"
                role="radiogroup"
                aria-label={isEn ? 'Preference mode' : '偏好生效方式'}
              >
                <button
                  type="button"
                  role="radio"
                  aria-checked={variant === 'direct'}
                  className={`p6c-variant-option ${variant === 'direct' ? 'is-selected' : ''}`}
                  data-testid="p6c-variant-direct"
                  onClick={() => {
                    if (variant === 'direct') return;
                    applyChange('switch_variant_direct', trialState, 'direct', locale);
                  }}
                >
                  <span className="p6c-variant-title">
                    {isEn
                      ? 'Use confirmed preferences even without a Like'
                      : '没有点赞也参考已确认偏好'}
                  </span>
                  <span className="p6c-muted">
                    {isEn
                      ? 'Applies your confirmed narrative note right away when no reference film is liked.'
                      : '未点赞任何影片时，也会直接参考你已确认的短评偏好。'}
                  </span>
                </button>

                <button
                  type="button"
                  role="radio"
                  aria-checked={variant === 'control'}
                  className={`p6c-variant-option ${variant === 'control' ? 'is-selected' : ''}`}
                  data-testid="p6c-variant-control"
                  onClick={() => {
                    if (variant === 'control') return;
                    applyChange('switch_variant_control', trialState, 'control', locale);
                  }}
                >
                  <span className="p6c-variant-title">
                    {isEn ? 'Keep original order' : '沿用原排序'}
                  </span>
                  <span className="p6c-muted">
                    {isEn
                      ? 'Narrative preference applies only when paired with a liked reference film.'
                      : '叙事偏好仅在点赞了参考片时才会参与排序。'}
                  </span>
                </button>
              </div>

              <p className="p6c-muted" data-testid="p6c-variant-note">
                {isEn
                  ? 'Whenever “No slow burn tonight” is on, both options enforce the brisk-opening filter. Switching does not change your confirmations, Like, or 110-minute cap.'
                  : '只要开启了“今晚不想慢热”，两种方式都会遵守快开场筛选；切换方式不会改动你的偏好、喜欢或片长上限。'}
              </p>
            </section>

            {/* Fictional Short Note Card */}
            <section
              className="p6c-card"
              aria-labelledby="p6c-note-heading"
              data-testid="p6c-note-card"
            >
              <div className="p6c-card-head">
                <h2 id="p6c-note-heading" className="p6c-section-title">
                  {isEn ? 'A short note from your session' : '一条虚构短评（确认后才生效）'}
                </h2>
                <span className="p6c-muted">
                  {isEn ? PHASE6C_SHORT_NOTE.refFilmNoteEn : PHASE6C_SHORT_NOTE.refFilmNoteZh}
                </span>
              </div>

              <div className="p6c-quote">
                “{isEn ? PHASE6C_SHORT_NOTE.quoteEn : PHASE6C_SHORT_NOTE.quoteZh}”
              </div>

              <div className="p6c-toggle-grid">
                <div className={`p6c-toggle-card ${trialState.tonight ? 'is-on' : ''}`}>
                  <div className="p6c-toggle-top">
                    <strong>
                      {isEn ? PHASE6C_SHORT_NOTE.tonightLabelEn : PHASE6C_SHORT_NOTE.tonightLabelZh}
                    </strong>
                    <button
                      type="button"
                      className={`p6c-btn ${trialState.tonight ? 'is-active' : ''}`}
                      aria-pressed={trialState.tonight}
                      data-testid="p6c-toggle-tonight"
                      onClick={() =>
                        applyChange(
                          trialState.tonight ? 'withdraw_tonight' : 'confirm_tonight',
                          { ...trialState, tonight: !trialState.tonight },
                          variant,
                          locale,
                        )
                      }
                    >
                      {trialState.tonight
                        ? isEn
                          ? 'Turn off'
                          : '取消'
                        : isEn
                          ? 'Confirm'
                          : '确认'}
                    </button>
                  </div>
                  <p className="p6c-muted">
                    {isEn ? PHASE6C_SHORT_NOTE.tonightHintEn : PHASE6C_SHORT_NOTE.tonightHintZh}
                  </p>
                </div>

                <div className={`p6c-toggle-card ${trialState.taste ? 'is-on' : ''}`}>
                  <div className="p6c-toggle-top">
                    <strong>
                      {isEn ? PHASE6C_SHORT_NOTE.tasteLabelEn : PHASE6C_SHORT_NOTE.tasteLabelZh}
                    </strong>
                    <button
                      type="button"
                      className={`p6c-btn ${trialState.taste ? 'is-active' : ''}`}
                      aria-pressed={trialState.taste}
                      data-testid="p6c-toggle-taste"
                      onClick={() =>
                        applyChange(
                          trialState.taste ? 'withdraw_taste' : 'confirm_taste',
                          { ...trialState, taste: !trialState.taste },
                          variant,
                          locale,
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
                  <p className="p6c-muted">
                    {isEn ? PHASE6C_SHORT_NOTE.tasteHintEn : PHASE6C_SHORT_NOTE.tasteHintZh}
                  </p>
                </div>
              </div>

              <div className="p6c-baseline-bar">
                <div className="p6c-row">
                  <span className="p6c-pill">
                    <Clock size={12} aria-hidden="true" />
                    <span data-testid="p6c-manual-cap">
                      {isEn ? 'Runtime limit: ≤ 110 min' : '片长上限：≤ 110 分钟'}
                    </span>
                  </span>
                  <button
                    type="button"
                    className={`p6c-btn ${hasLikedF2 ? 'is-active' : ''}`}
                    aria-pressed={hasLikedF2}
                    data-testid="p6c-like-f2-btn"
                    onClick={() =>
                      applyChange(
                        hasLikedF2 ? 'unlike_f2' : 'like_f2',
                        {
                          ...trialState,
                          liked: hasLikedF2
                            ? trialState.liked.filter((k) => k !== 'f2')
                            : [...trialState.liked, 'f2'],
                        },
                        variant,
                        locale,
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
                        ? `Like “Tide Archive” (${hasLikedF2 ? 'On' : 'Off'})`
                        : `喜欢《${PHASE6C_FILMS.f2.zh}》（${hasLikedF2 ? '已喜欢' : '未喜欢'}）`}
                    </span>
                  </button>
                </div>

                <div
                  className="p6c-state-strip"
                  aria-label={isEn ? 'Current preference status' : '当前状态'}
                  data-testid="p6c-state-strip"
                >
                  <span
                    className={`p6c-state-chip ${hasLikedF2 ? 'is-on' : ''}`}
                    data-testid="p6c-state-like"
                  >
                    {isEn ? `Like: ${hasLikedF2 ? 'On' : 'None'}` : `喜欢状态：${hasLikedF2 ? '已喜欢' : '无点赞'}`}
                  </span>
                  <span
                    className={`p6c-state-chip ${tasteConfirmed ? 'is-on' : ''}`}
                    data-testid="p6c-state-taste"
                  >
                    {isEn
                      ? `Short note: ${tasteConfirmed ? 'Confirmed' : 'Off'}`
                      : `短评偏好：${tasteConfirmed ? '已确认' : '未确认'}`}
                  </span>
                  <span
                    className={`p6c-state-chip ${
                      output.preference_mode !== 'none'
                        ? 'is-on'
                        : tasteConfirmed
                          ? 'is-paused'
                          : ''
                    }`}
                    data-testid="p6c-state-mode"
                  >
                    {modeSummary}
                  </span>
                </div>
              </div>
            </section>

            {/* Primary consumer-facing recommendation display */}
            <Phase6cDisplayView
              trial={output}
              locale={locale}
              evidenceActive={trialState.evidence}
              sourceInfo={PHASE6C_SOURCE_INFO}
              basisOpen={basisOpen}
              onToggleBasis={setBasisOpen}
              transitionReason={transitionReason}
              isUpdating={isUpdating}
              tonightActive={trialState.tonight}
              onRelaxTonight={
                !trialState.evidence && trialState.tonight
                  ? () => handleQuickPrompt('relax_tonight')
                  : undefined
              }
            />

            {/* Calm editorial privacy & story notes access card */}
            <section
              className="p6c-card p6c-editorial-bar"
              aria-label={isEn ? 'Story notes permission' : '剧情资料与体验控制'}
              data-testid="p6c-editorial-card"
            >
              <div className="p6c-row">
                <span className="p6c-pill">
                  {trialState.evidence ? (
                    <ShieldCheck size={13} aria-hidden="true" />
                  ) : (
                    <ShieldOff size={13} aria-hidden="true" />
                  )}
                  <span data-testid="p6c-evidence-status">
                    {trialState.evidence
                      ? isEn
                        ? 'Sample story notes active'
                        : '示例剧情资料使用中'
                      : isEn
                        ? 'Story notes paused'
                        : '剧情资料已撤下'}
                  </span>
                </span>
                <button
                  type="button"
                  className="p6c-btn"
                  data-testid="p6c-toggle-evidence-btn"
                  onClick={() =>
                    applyChange(
                      trialState.evidence ? 'revoke_evidence' : 'restore_evidence',
                      { ...trialState, evidence: !trialState.evidence },
                      variant,
                      locale,
                    )
                  }
                >
                  <span>
                    {trialState.evidence
                      ? isEn
                        ? 'Pause story notes'
                        : '撤下剧情资料'
                      : isEn
                        ? 'Restore sample notes'
                        : '恢复示例资料'}
                  </span>
                </button>
                <button
                  type="button"
                  className="p6c-btn p6c-btn--ghost"
                  data-testid="p6c-reset-btn"
                  onClick={handleReset}
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  <span>{isEn ? 'Start over' : '重新开始'}</span>
                </button>
              </div>
              <p className="p6c-muted">
                {isEn
                  ? 'All titles, notes, and reviews in this preview are fictional samples kept solely in browser memory.'
                  : '本页面所有影片、短评与剧情资料均为虚构样例，仅存在于当前内存，不写入任何本地存储。'}
              </p>
            </section>
          </main>
        </div>

        {/* Mobile advisor drawer backdrop */}
        <div
          className={`p6c-drawer-backdrop ${mobileAdvisorOpen ? 'is-open' : ''}`}
          aria-hidden="true"
          onClick={() => {
            setMobileAdvisorOpen(false);
            window.requestAnimationFrame(() => mobileBarBtnRef.current?.focus());
          }}
        />

        {/* Advisor Panel (desktop sticky right rail / mobile slide-up drawer) */}
        <aside
          ref={advisorRef}
          className={`p6c-advisor ${mobileAdvisorOpen ? 'is-mobile-open' : ''}`}
          aria-label={isEn ? 'Prism Advisor' : '推荐顾问'}
          data-testid="p6c-advisor-panel"
        >
          <div className="p6c-card-head">
            <div className="p6c-row">
              <MessageSquareHeart size={18} aria-hidden="true" />
              <h2 className="p6c-section-title">{isEn ? 'Prism Advisor' : '推荐顾问'}</h2>
            </div>
            {mobileAdvisorOpen && (
              <button
                ref={closeDrawerBtnRef}
                type="button"
                className="p6c-btn p6c-btn--ghost"
                aria-label={isEn ? 'Close advisor' : '收起顾问'}
                data-testid="p6c-advisor-close-btn"
                onClick={() => {
                  setMobileAdvisorOpen(false);
                  window.requestAnimationFrame(() => mobileBarBtnRef.current?.focus());
                }}
              >
                <X size={15} aria-hidden="true" />
              </button>
            )}
          </div>

          <div
            ref={chatLogRef}
            className="p6c-chat-log"
            role="log"
            aria-live="polite"
            data-testid="p6c-advisor-log"
          >
            <div className="p6c-bubble" data-testid="p6c-advisor-current-reply">
              {isUpdating
                ? isEn
                  ? 'Updating reply…'
                  : '正在更新顾问说明…'
                : output.reply}
            </div>

            {history.map((entry) => (
              <div
                key={entry.id}
                className={`p6c-bubble ${
                  entry.role === 'user'
                    ? 'p6c-bubble--user'
                    : entry.redacted
                      ? 'p6c-bubble--hidden'
                      : ''
                }`}
                data-testid={
                  entry.redacted ? 'p6c-history-redacted' : `p6c-history-${entry.role}`
                }
              >
                {entry.redacted
                  ? isEn
                    ? 'Earlier reply using paused story notes is hidden.'
                    : '此前引用已撤下剧情资料的回复已隐藏。'
                  : entry.role === 'user' && entry.promptId
                    ? labels[entry.promptId]
                    : entry.text}
              </div>
            ))}
          </div>

          <div
            className="p6c-quick-prompts"
            role="group"
            aria-label={isEn ? 'Quick questions' : '快捷提问'}
          >
            <button
              type="button"
              className="p6c-btn"
              disabled={isUpdating}
              data-testid="p6c-prompt-why"
              onClick={() => handleQuickPrompt('why')}
            >
              {labels.why}
            </button>
            <button
              type="button"
              className="p6c-btn"
              disabled={isUpdating}
              data-testid="p6c-prompt-alternative"
              onClick={() => handleQuickPrompt('alternative')}
            >
              {labels.alternative}
            </button>
            <button
              type="button"
              className="p6c-btn"
              disabled={!trialState.taste || isUpdating}
              data-testid="p6c-prompt-withdraw-taste"
              onClick={() => handleQuickPrompt('withdraw_taste')}
            >
              {labels.withdraw_taste}
            </button>
            <button
              type="button"
              className="p6c-btn p6c-btn--primary"
              disabled={!trialState.tonight || isUpdating}
              data-testid="p6c-prompt-relax-tonight"
              onClick={() => handleQuickPrompt('relax_tonight')}
            >
              {labels.relax_tonight}
            </button>
          </div>
        </aside>
      </div>

      {/* Dedicated Mobile Bottom Bar (reserves full layout space so cards/runtime/buttons are NEVER covered) */}
      <div className="p6c-mobile-bar" data-testid="p6c-mobile-bar">
        <span className="p6c-mobile-bar-status" data-testid="p6c-mobile-bar-status">
          {modeBadgeLabel}
        </span>
        <button
          ref={mobileBarBtnRef}
          type="button"
          className="p6c-btn p6c-btn--primary"
          data-testid="p6c-mobile-advisor-btn"
          onClick={() => setMobileAdvisorOpen(true)}
        >
          <MessageSquareHeart size={15} aria-hidden="true" />
          <span>{isEn ? 'Ask Advisor' : '问顾问'}</span>
        </button>
      </div>
    </div>
  );
}
