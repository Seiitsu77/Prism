import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  Check,
  Clock,
  Eye,
  EyeOff,
  Globe,
  Heart,
  MessageSquareHeart,
  Moon,
  RotateCcw,
  ShieldAlert,
  ShieldOff,
  Sparkles,
  Sun,
  Undo2,
  Users,
  X,
} from 'lucide-react';
import type { Domain } from '../../types/contract';
import type { ThemeMode } from '../../theme/ThemeContext';
import { PrismLogo } from '../../components/PrismLogo';
import { ItemArtwork } from '../../components/ItemArtwork';
import {
  AUDIENCE_DELIVERIES,
  DISAMBIGUATION_CASES,
  EXCLUDED_RECORD_CASES,
  R10_PLOT_MATERIAL,
  R9_RECORD,
  SYNTH_DATASET_ID,
  SYNTH_FILMS,
  aggregateAudienceSamples,
  getFilmSecondaryTitle,
  getFilmTitle,
  type DisambiguationCase,
  type PreviewLocale,
  type SynthFilm,
} from './fixtures';
import './phase6a.css';

interface DisambiguationDecision {
  status: 'pending' | 'confirmed' | 'cancelled' | 'skipped';
  selectedFilmKey: SynthFilm['key'] | null;
}

interface ConfirmedR9State {
  detailEnabled: boolean;
  tonightEnabled: boolean;
  advisorReply: string;
}

interface ManualSessionState {
  likedKeys: SynthFilm['key'][];
  manualMaxMinutes: number | null;
}

const INITIAL_DISAMBIGUATION: Record<'R3' | 'R4', DisambiguationDecision> = {
  R3: { status: 'pending', selectedFilmKey: null },
  R4: { status: 'pending', selectedFilmKey: null },
};

const INITIAL_MANUAL_SESSION: ManualSessionState = {
  likedKeys: ['F1'],
  manualMaxMinutes: 120,
};

function formatRuntime(minutes: number, locale: PreviewLocale): string {
  return locale === 'en' ? `${minutes} min` : `${minutes} 分钟`;
}

function buildAdvisorReply(
  detailEnabled: boolean,
  tonightEnabled: boolean,
  locale: PreviewLocale,
): string {
  if (detailEnabled && tonightEnabled) {
    return locale === 'en' ? R9_RECORD.replyBothEn : R9_RECORD.replyBothZh;
  }
  if (detailEnabled) {
    return locale === 'en' ? R9_RECORD.replyDetailOnlyEn : R9_RECORD.replyDetailOnlyZh;
  }
  if (tonightEnabled) {
    return locale === 'en' ? R9_RECORD.replyTonightOnlyEn : R9_RECORD.replyTonightOnlyZh;
  }
  return locale === 'en' ? R9_RECORD.replyNoneEn : R9_RECORD.replyNoneZh;
}

/**
 * Standalone Phase 6A local-dev & test preview (`?preview=phase6a`).
 * - Pure React memory state: ZERO localStorage, ZERO sessionStorage, ZERO network calls,
 *   ZERO analytics, ZERO free-text input, ZERO file upload, ZERO OAuth, ZERO Agent calls.
 * - Excluded from production bundles via `import.meta.env.DEV` dynamic import in `main.tsx`.
 */
export function Phase6aPreview() {
  const [locale, setLocale] = useState<PreviewLocale>('zh-CN');
  const [theme, setTheme] = useState<ThemeMode>('dark');
  const [domain, setDomain] = useState<Domain>('movie');

  // Independent baseline user state (must survive R9 undo/clear untouched).
  const [manualSession, setManualSession] = useState<ManualSessionState>(
    INITIAL_MANUAL_SESSION,
  );

  // R3 / R4 disambiguation state.
  const [decisions, setDecisions] =
    useState<Record<'R3' | 'R4', DisambiguationDecision>>(INITIAL_DISAMBIGUATION);
  const [activeCaseId, setActiveCaseId] = useState<'R3' | 'R4' | null>(null);
  const innerRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const firstCandidateBtnRef = useRef<HTMLButtonElement>(null);
  const triggerRefs = useRef<Partial<Record<'R3' | 'R4', HTMLButtonElement | null>>>({});
  const lastTriggerIdRef = useRef<'R3' | 'R4' | null>(null);

  // R9 personal note confirmation state.
  const [r9DetailChecked, setR9DetailChecked] = useState(true);
  const [r9TonightChecked, setR9TonightChecked] = useState(true);
  const [r9Confirmed, setR9Confirmed] = useState<ConfirmedR9State | null>(null);
  const [r9LastAction, setR9LastAction] = useState<
    'none' | 'confirmed' | 'undone' | 'cleared'
  >('none');

  // R10 attributed plot material state.
  const [r10Expanded, setR10Expanded] = useState(false);
  const [r10Revoked, setR10Revoked] = useState(false);

  const isEn = locale === 'en';
  const audienceSummary = useMemo(
    () => aggregateAudienceSamples(AUDIENCE_DELIVERIES),
    [],
  );

  const activeCase: DisambiguationCase | null = activeCaseId
    ? DISAMBIGUATION_CASES.find((c) => c.recordId === activeCaseId) ?? null
    : null;

  const closeDisambiguation = (restoreFocus = true) => {
    const returnId = lastTriggerIdRef.current;
    setActiveCaseId(null);
    if (restoreFocus && returnId) {
      window.requestAnimationFrame(() => {
        triggerRefs.current[returnId]?.focus();
      });
    }
  };

  const openDisambiguation = (caseId: 'R3' | 'R4') => {
    lastTriggerIdRef.current = caseId;
    setActiveCaseId(caseId);
  };

  // Lock background inertness, focus first candidate, trap Tab/Shift+Tab, and handle Escape.
  useEffect(() => {
    const bgEl = innerRef.current;
    if (bgEl) {
      if (activeCaseId) {
        bgEl.setAttribute('inert', '');
      } else {
        bgEl.removeAttribute('inert');
      }
    }
    if (!activeCaseId) return;

    const raf = window.requestAnimationFrame(() => {
      firstCandidateBtnRef.current?.focus();
    });

    const getFocusable = (): HTMLElement[] => {
      const root = dialogRef.current;
      if (!root) return [];
      return Array.from(
        root.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      );
    };

    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.preventDefault();
        closeDisambiguation(true);
        return;
      }
      if (ev.key === 'Tab') {
        const focusables = getFocusable();
        if (focusables.length === 0) {
          ev.preventDefault();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const active = document.activeElement as HTMLElement | null;
        if (!active || !dialogRef.current?.contains(active)) {
          ev.preventDefault();
          (ev.shiftKey ? last : first).focus();
          return;
        }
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
      if (bgEl) {
        bgEl.removeAttribute('inert');
      }
    };
  }, [activeCaseId]);

  const handleSelectCandidate = (caseId: 'R3' | 'R4', filmKey: SynthFilm['key']) => {
    // Strictly identity confirmation ONLY — NEVER adds a Like or learns preferences.
    setDecisions((prev) => ({
      ...prev,
      [caseId]: { status: 'confirmed', selectedFilmKey: filmKey },
    }));
    closeDisambiguation(true);
  };

  const handleCancelCase = (caseId: 'R3' | 'R4') => {
    setDecisions((prev) => ({
      ...prev,
      [caseId]: { status: 'cancelled', selectedFilmKey: null },
    }));
    closeDisambiguation(true);
  };

  const handleSkipCase = (caseId: 'R3' | 'R4') => {
    setDecisions((prev) => ({
      ...prev,
      [caseId]: { status: 'skipped', selectedFilmKey: null },
    }));
    closeDisambiguation(true);
  };

  const handleToggleLike = (filmKey: SynthFilm['key']) => {
    setManualSession((prev) => {
      const exists = prev.likedKeys.includes(filmKey);
      return {
        ...prev,
        likedKeys: exists
          ? prev.likedKeys.filter((k) => k !== filmKey)
          : [...prev.likedKeys, filmKey],
      };
    });
  };

  const handleConfirmR9 = () => {
    if (!r9DetailChecked && !r9TonightChecked) {
      setR9Confirmed(null);
      setR9LastAction('cleared');
      return;
    }
    setR9Confirmed({
      detailEnabled: r9DetailChecked,
      tonightEnabled: r9TonightChecked,
      advisorReply: buildAdvisorReply(r9DetailChecked, r9TonightChecked, locale),
    });
    setR9LastAction('confirmed');
  };

  // Undo R9: clears ONLY R9 derived state while keeping Likes & manual filter untouched.
  const handleUndoR9 = () => {
    setR9Confirmed(null);
    setR9LastAction('undone');
  };

  // Clear R9: clears confirmed state AND resets R9 checkboxes without touching Likes/filters.
  const handleClearR9 = () => {
    setR9Confirmed(null);
    setR9DetailChecked(false);
    setR9TonightChecked(false);
    setR9LastAction('cleared');
  };

  const handleResetPreview = () => {
    setManualSession(INITIAL_MANUAL_SESSION);
    setDecisions(INITIAL_DISAMBIGUATION);
    setActiveCaseId(null);
    setR9DetailChecked(true);
    setR9TonightChecked(true);
    setR9Confirmed(null);
    setR9LastAction('none');
    setR10Expanded(false);
    setR10Revoked(false);
  };

  const r9PreviewReply = buildAdvisorReply(r9DetailChecked, r9TonightChecked, locale);
  const r9ConfirmedReply = r9Confirmed
    ? buildAdvisorReply(r9Confirmed.detailEnabled, r9Confirmed.tonightEnabled, locale)
    : null;

  return (
    <div
      className="p6a-shell"
      data-domain={domain}
      data-theme={theme}
      data-testid="phase6a-preview"
    >
      <div
        ref={innerRef}
        className="p6a-inner"
        aria-hidden={activeCase !== null ? true : undefined}
      >
        {/* Header */}
        <header className="p6a-header">
          <div className="p6a-brand">
            <PrismLogo domain={domain} theme={theme} size={28} />
            <div>
              <h1 className="p6a-brand-title">
                {isEn
                  ? 'Prism Phase 6A · Review & Preference Preview'
                  : 'Prism Phase 6A · 影评与个人偏好交互预览'}
              </h1>
              <p className="p6a-brand-sub">
                {isEn
                  ? `Synthetic dataset ${SYNTH_DATASET_ID} · local dev only`
                  : `合成样例 ${SYNTH_DATASET_ID} · 仅本地开发与测试入口`}
              </p>
            </div>
          </div>

          <div className="p6a-header-controls">
            <button
              type="button"
              className={`p6a-btn ${domain === 'movie' ? 'is-active' : ''}`}
              aria-pressed={domain === 'movie'}
              data-testid="p6a-domain-movie"
              onClick={() => setDomain('movie')}
            >
              {isEn ? 'Movies palette' : '电影配色'}
            </button>
            <button
              type="button"
              className={`p6a-btn ${domain === 'anime' ? 'is-active' : ''}`}
              aria-pressed={domain === 'anime'}
              data-testid="p6a-domain-anime"
              onClick={() => setDomain('anime')}
            >
              {isEn ? 'Anime palette' : '动漫配色'}
            </button>
            <button
              type="button"
              className="p6a-btn"
              data-testid="p6a-theme-toggle"
              onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
              aria-label={isEn ? 'Toggle color theme' : '切换深浅主题'}
            >
              {theme === 'dark' ? <Sun size={14} aria-hidden="true" /> : <Moon size={14} aria-hidden="true" />}
              <span>{theme === 'dark' ? (isEn ? 'Light' : '浅色') : isEn ? 'Dark' : '深色'}</span>
            </button>
            <button
              type="button"
              className="p6a-btn"
              data-testid="p6a-locale-toggle"
              onClick={() => setLocale((prev) => (prev === 'zh-CN' ? 'en' : 'zh-CN'))}
            >
              <Globe size={14} aria-hidden="true" />
              <span>{isEn ? '简体中文' : 'English'}</span>
            </button>
            <button
              type="button"
              className="p6a-btn p6a-btn--ghost"
              data-testid="p6a-reset-btn"
              onClick={handleResetPreview}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>{isEn ? 'Reset preview' : '重置预览'}</span>
            </button>
          </div>
        </header>

        {/* Mandatory demo notice */}
        <div className="p6a-banner" role="status" data-testid="p6a-demo-banner">
          <div>
            <strong>
              {isEn
                ? 'Demo data — valid only for this preview.'
                : '演示数据，仅本次预览有效。'}
            </strong>{' '}
            <span>
              {isEn
                ? 'No live input, file uploads, third-party OAuth, Agent calls, network requests, storage writes, or analytics.'
                : '不开放真实文本录入、文件上传或第三方授权；不接入 Agent、不发网络请求、不写入浏览器存储或埋点。'}
            </span>
          </div>
          <span className="p6a-record-tag">{SYNTH_DATASET_ID}</span>
        </div>

        {/* Independent Session State Bar (proves R9 undo keeps existing Likes & filters) */}
        <section
          className="p6a-session-bar"
          aria-label={isEn ? 'Current session baseline state' : '当前会话独立状态'}
          data-testid="p6a-session-bar"
        >
          <strong>
            {isEn ? 'Independent Likes & filter:' : '独立已有 Like 与筛选：'}
          </strong>
          <div className="p6a-chip-row">
            {(['F1', 'F2', 'F3'] as const).map((key) => {
              const film = SYNTH_FILMS[key];
              const liked = manualSession.likedKeys.includes(key);
              return (
                <button
                  key={key}
                  type="button"
                  className={`p6a-btn ${liked ? 'is-active' : ''}`}
                  aria-pressed={liked}
                  data-testid={`p6a-like-${key}`}
                  onClick={() => handleToggleLike(key)}
                >
                  <Heart size={13} fill={liked ? 'currentColor' : 'none'} aria-hidden="true" />
                  <span>
                    {key} · {getFilmTitle(film, locale)} ({film.releaseYear})
                  </span>
                </button>
              );
            })}
            <button
              type="button"
              className={`p6a-btn ${manualSession.manualMaxMinutes === 110 ? 'is-active' : ''}`}
              aria-pressed={manualSession.manualMaxMinutes === 110}
              data-testid="p6a-manual-filter-btn"
              onClick={() =>
                setManualSession((prev) => ({
                  ...prev,
                  manualMaxMinutes: prev.manualMaxMinutes === 110 ? 120 : 110,
                }))
              }
            >
              <Clock size={13} aria-hidden="true" />
              <span>
                {isEn
                  ? `Manual filter: ≤ ${manualSession.manualMaxMinutes} min`
                  : `手动筛选：≤ ${manualSession.manualMaxMinutes} 分钟`}
              </span>
            </button>
          </div>
          <span className="p6a-muted" data-testid="p6a-liked-count">
            {isEn
              ? `Liked: ${manualSession.likedKeys.join(', ') || 'none'}`
              : `已喜欢：${manualSession.likedKeys.join('、') || '无'}`}
          </span>
        </section>

        <div className="p6a-grid">
          {/* Source 1: 你刚刚说过 (R9) */}
          <section
            className="p6a-card p6a-card--wide"
            aria-labelledby="p6a-r9-heading"
            data-testid="p6a-section-r9"
          >
            <div className="p6a-card-head">
              <div className="p6a-chip-row">
                <span className="p6a-source-badge" data-testid="p6a-source-said">
                  <MessageSquareHeart size={12} aria-hidden="true" />
                  {isEn ? 'What you just said' : '你刚刚说过'}
                </span>
                <span className="p6a-record-tag">R9 · F2 · 2019</span>
              </div>
              <span className="p6a-muted">
                {r9Confirmed
                  ? isEn
                    ? 'Active in this session memory only'
                    : '已在本次会话内存中生效'
                  : isEn
                    ? 'Not applied until confirmed'
                    : '确认前不生效'}
              </span>
            </div>

            <h2 id="p6a-r9-heading" className="p6a-card-title">
              {isEn
                ? 'Confirm your short note (separate detail vs. tonight constraint)'
                : '确认本人短评：分别控制“你喜欢的细节”和“今晚的要求”'}
            </h2>

            <div className="p6a-quote-box" data-testid="p6a-r9-quote">
              “{isEn ? R9_RECORD.noteEn : R9_RECORD.noteZh}”
            </div>

            <div className="p6a-r9-items">
              <label
                className={`p6a-check-card ${r9DetailChecked ? 'is-checked' : ''}`}
                htmlFor="p6a-r9-detail-check"
              >
                <input
                  id="p6a-r9-detail-check"
                  type="checkbox"
                  data-testid="p6a-r9-detail-toggle"
                  checked={r9DetailChecked}
                  onChange={(ev) => setR9DetailChecked(ev.target.checked)}
                />
                <div>
                  <strong>{isEn ? R9_RECORD.detailLabelEn : R9_RECORD.detailLabelZh}</strong>
                  <p className="p6a-muted">
                    {isEn ? R9_RECORD.detailValueEn : R9_RECORD.detailValueZh}
                  </p>
                </div>
              </label>

              <label
                className={`p6a-check-card ${r9TonightChecked ? 'is-checked' : ''}`}
                htmlFor="p6a-r9-tonight-check"
              >
                <input
                  id="p6a-r9-tonight-check"
                  type="checkbox"
                  data-testid="p6a-r9-tonight-toggle"
                  checked={r9TonightChecked}
                  onChange={(ev) => setR9TonightChecked(ev.target.checked)}
                />
                <div>
                  <strong>{isEn ? R9_RECORD.tonightLabelEn : R9_RECORD.tonightLabelZh}</strong>
                  <p className="p6a-muted">
                    {isEn ? R9_RECORD.tonightValueEn : R9_RECORD.tonightValueZh}
                  </p>
                </div>
              </label>
            </div>

            {/* Preview advisor wording BEFORE confirm */}
            <div className="p6a-advisor-box" data-testid="p6a-r9-advisor-preview">
              <span className="p6a-advisor-label">
                <Sparkles size={11} aria-hidden="true" />{' '}
                {isEn
                  ? 'Sample advisor reply (simulated local rule — not an Agent call)'
                  : '顾问示例回复（本地模拟规则 · 未接入 Agent）'}
              </span>
              <p className="p6a-body" data-testid="p6a-r9-advisor-text">
                {r9ConfirmedReply ?? r9PreviewReply}
              </p>
            </div>

            <div className="p6a-case-actions">
              <button
                type="button"
                className="p6a-btn p6a-btn--primary"
                data-testid="p6a-r9-confirm-btn"
                onClick={handleConfirmR9}
              >
                <Check size={14} aria-hidden="true" />
                <span>
                  {isEn ? 'Confirm for this session' : '确认并用于本次会话'}
                </span>
              </button>
              <button
                type="button"
                className="p6a-btn"
                disabled={!r9Confirmed}
                data-testid="p6a-r9-undo-btn"
                onClick={handleUndoR9}
              >
                <Undo2 size={14} aria-hidden="true" />
                <span>{isEn ? 'Undo' : '撤销'}</span>
              </button>
              <button
                type="button"
                className="p6a-btn p6a-btn--ghost"
                disabled={!r9Confirmed && !r9DetailChecked && !r9TonightChecked}
                data-testid="p6a-r9-clear-btn"
                onClick={handleClearR9}
              >
                <X size={14} aria-hidden="true" />
                <span>{isEn ? 'Clear' : '清除'}</span>
              </button>
            </div>

            {/* Active derived session effect readout */}
            <div className="p6a-status-list" data-testid="p6a-r9-status">
              <div className="p6a-kv" data-testid="p6a-r9-effect-detail">
                <span className="p6a-kv-label">
                  {isEn ? 'Active detail preference' : '当前生效 · 你喜欢的细节'}
                </span>
                <strong>
                  {r9Confirmed?.detailEnabled
                    ? isEn
                      ? R9_RECORD.detailValueEn
                      : R9_RECORD.detailValueZh
                    : isEn
                      ? 'Inactive'
                      : '未生效'}
                </strong>
              </div>
              <div className="p6a-kv" data-testid="p6a-r9-effect-tonight">
                <span className="p6a-kv-label">
                  {isEn ? 'Active tonight constraint' : '当前生效 · 今晚的要求'}
                </span>
                <strong>
                  {r9Confirmed?.tonightEnabled
                    ? isEn
                      ? R9_RECORD.tonightValueEn
                      : R9_RECORD.tonightValueZh
                    : isEn
                      ? 'Inactive'
                      : '未生效'}
                </strong>
              </div>
            </div>

            {r9LastAction !== 'none' && (
              <p className="p6a-muted" role="status" data-testid="p6a-r9-feedback">
                {r9LastAction === 'confirmed'
                  ? isEn
                    ? 'Applied to this preview session only. Existing Likes and manual filter are unchanged.'
                    : '已仅在本次预览会话中生效。原有 Like 和手动筛选未受影响。'
                  : r9LastAction === 'undone'
                    ? isEn
                      ? 'Undid R9 derived preference and tonight constraint. Existing Likes and manual filter were preserved.'
                      : '已撤销 R9 派生的偏好与今晚限制；已有 Like 和手动筛选已完整保留。'
                    : isEn
                      ? 'Cleared R9 state. Existing Likes and manual filter were preserved.'
                      : '已清除 R9 状态；已有 Like 和手动筛选已完整保留。'}
              </p>
            )}
          </section>

          {/* Disambiguation R3 & R4 */}
          <section
            className="p6a-card"
            aria-labelledby="p6a-disambig-heading"
            data-testid="p6a-section-disambig"
          >
            <div className="p6a-card-head">
              <div className="p6a-chip-row">
                <span className="p6a-record-tag">R3 · R4</span>
              </div>
              <span className="p6a-muted">
                {isEn
                  ? 'Confirm identity only (never auto-likes)'
                  : '仅确认作品身份（不自动喜欢或学习）'}
              </span>
            </div>

            <h2 id="p6a-disambig-heading" className="p6a-card-title">
              {isEn ? 'Title disambiguation' : '片名歧义消歧'}
            </h2>

            {DISAMBIGUATION_CASES.map((item) => {
              const decision = decisions[item.recordId];
              const confirmedFilm = decision.selectedFilmKey
                ? SYNTH_FILMS[decision.selectedFilmKey]
                : null;
              return (
                <div
                  key={item.recordId}
                  className="p6a-case-box"
                  data-testid={`p6a-case-${item.recordId}`}
                >
                  <div className="p6a-card-head">
                    <span className="p6a-record-tag">
                      {item.recordId} · {item.rawTitle}
                      {item.rawYear ? ` (${item.rawYear})` : ''}
                    </span>
                    <span
                      className="p6a-muted"
                      data-testid={`p6a-case-status-${item.recordId}`}
                    >
                      {decision.status === 'confirmed' && confirmedFilm
                        ? isEn
                          ? `Confirmed: ${confirmedFilm.key} · ${getFilmTitle(confirmedFilm, locale)} (${confirmedFilm.releaseYear}, ${formatRuntime(confirmedFilm.runtimeMinutes, locale)})`
                          : `已确认：${confirmedFilm.key} · ${getFilmTitle(confirmedFilm, locale)}（${confirmedFilm.releaseYear} · ${formatRuntime(confirmedFilm.runtimeMinutes, locale)}）`
                        : decision.status === 'cancelled'
                          ? isEn
                            ? 'Cancelled'
                            : '已取消'
                          : decision.status === 'skipped'
                            ? isEn
                              ? 'Skipped'
                              : '已跳过'
                            : isEn
                              ? 'Needs confirmation'
                              : '待消歧'}
                    </span>
                  </div>
                  <p className="p6a-body">
                    {isEn ? item.reasonEn : item.reasonZh}
                  </p>
                  <div className="p6a-case-actions">
                    <button
                      type="button"
                      ref={(el) => {
                        triggerRefs.current[item.recordId] = el;
                      }}
                      className="p6a-btn p6a-btn--primary"
                      data-testid={`p6a-open-${item.recordId}`}
                      onClick={() => openDisambiguation(item.recordId)}
                    >
                      {decision.status === 'pending'
                        ? isEn
                          ? 'Choose film'
                          : '选择候选作品'
                        : isEn
                          ? 'Change selection'
                          : '重新选择'}
                    </button>
                  </div>
                </div>
              );
            })}
          </section>

          {/* Source 2: 观众反馈 (R1 / R2) */}
          <section
            className="p6a-card"
            aria-labelledby="p6a-audience-heading"
            data-testid="p6a-section-audience"
          >
            <div className="p6a-card-head">
              <div className="p6a-chip-row">
                <span className="p6a-source-badge" data-testid="p6a-source-audience">
                  <Users size={12} aria-hidden="true" />
                  {isEn ? 'Audience feedback' : '观众反馈'}
                </span>
                <span className="p6a-record-tag">R1 · R2 · F1 · 2001</span>
              </div>
            </div>

            <h2 id="p6a-audience-heading" className="p6a-card-title">
              {isEn
                ? 'Deduplicated aggregate sample (no raw quote shown)'
                : '去重聚合样本（不展示原文、不推断共识或个人偏好）'}
            </h2>

            <div className="p6a-stats-row">
              <div className="p6a-stat">
                <strong data-testid="p6a-r1r2-received">
                  {audienceSummary.receivedDeliveries}
                </strong>
                <span>{isEn ? 'Deliveries received (R1 + R2)' : '收到投递（R1 + R2）'}</span>
              </div>
              <div className="p6a-stat">
                <strong data-testid="p6a-r1r2-unique">
                  {audienceSummary.uniqueSampleCount}
                </strong>
                <span>
                  {audienceSummary.uniqueSampleCount === 1
                    ? isEn
                      ? 'Valid comment record'
                      : '有效评论记录'
                    : isEn
                      ? 'Valid comment records'
                      : '有效评论记录'}
                </span>
              </div>
              <div className="p6a-stat">
                <strong data-testid="p6a-r1r2-dropped">
                  {audienceSummary.duplicateDroppedCount}
                </strong>
                <span>{isEn ? 'Duplicate dropped (R2)' : '已忽略重复投递（R2）'}</span>
              </div>
            </div>

            {audienceSummary.canShowConclusion ? (
              <p className="p6a-body" data-testid="p6a-r1r2-note">
                {isEn
                  ? 'Grouped by source, upstream record key, and revision. Matching deliveries deduplicate to 1 comment record (viewer count is not inferred). Raw review text is withheld; a single record is NOT consensus and does NOT represent your taste.'
                  : '按来源、上游记录键与修订分组，内容指纹一致时去重为 1 条评论（不推断观众人数）。页面不展示评论原文；单个样本既不等于口碑共识，也不代表你的个人偏好。'}
              </p>
            ) : (
              <p className="p6a-body" role="status" data-testid="p6a-r1r2-quarantined">
                {isEn
                  ? `Conflict detected: quarantined ${audienceSummary.quarantinedGroupCount} group(s) with 0 valid samples. No conclusions are shown.`
                  : `检测到冲突：已整组隔离 ${audienceSummary.quarantinedGroupCount} 组，有效样本为 0，不展示任何依赖该组的结论。`}
              </p>
            )}
          </section>

          {/* Source 3: 剧情资料 (R10) */}
          <section
            className="p6a-card p6a-card--wide"
            aria-labelledby="p6a-r10-heading"
            data-testid="p6a-section-r10"
          >
            <div className="p6a-card-head">
              <div className="p6a-chip-row">
                <span className="p6a-source-badge" data-testid="p6a-source-plot">
                  <BookOpen size={12} aria-hidden="true" />
                  {isEn ? 'Plot material' : '剧情资料'}
                </span>
                <span className="p6a-record-tag">R10 · F1 · 2001</span>
              </div>
              <span className="p6a-muted">
                {isEn
                  ? 'Attributed display only · NOT audience feedback · NOT sent to model'
                  : '仅授权署名展示 · 非观众意见 · 不送模型'}
              </span>
            </div>

            <h2 id="p6a-r10-heading" className="p6a-card-title">
              {isEn
                ? 'Spoiler-collapsed synthetic plot excerpt & revocation test'
                : '默认折叠的剧透剧情段与撤权验证'}
            </h2>

            {r10Revoked ? (
              <div
                className="p6a-spoiler-box"
                role="status"
                data-testid="p6a-r10-revoked"
              >
                <div className="p6a-chip-row">
                  <ShieldOff size={16} aria-hidden="true" />
                  <strong>
                    {isEn
                      ? 'License revoked — plot material and derived notes removed.'
                      : '已模拟撤权：该剧情资料及派生说明已从页面移除。'}
                  </strong>
                </div>
                <p className="p6a-muted">
                  {isEn
                    ? 'Revoked content is completely unmounted from the DOM rather than hidden with CSS. Use “Reset preview” to restore the demo.'
                    : '撤权内容已从 DOM 中彻底移除，而非用 CSS 隐藏。如需再次体验，请点击顶部「重置预览」。'}
                </p>
              </div>
            ) : (
              <div className="p6a-spoiler-box" data-testid="p6a-r10-active">
                <div className="p6a-card-head">
                  <span className="p6a-body" data-testid="p6a-r10-attribution">
                    <strong>{isEn ? 'Source:' : '出处署名：'}</strong>{' '}
                    {isEn ? R10_PLOT_MATERIAL.attributionEn : R10_PLOT_MATERIAL.attributionZh}
                  </span>
                  <div className="p6a-case-actions">
                    <button
                      type="button"
                      className="p6a-btn"
                      aria-expanded={r10Expanded}
                      data-testid="p6a-r10-toggle-btn"
                      onClick={() => setR10Expanded((prev) => !prev)}
                    >
                      {r10Expanded ? (
                        <EyeOff size={14} aria-hidden="true" />
                      ) : (
                        <Eye size={14} aria-hidden="true" />
                      )}
                      <span>
                        {r10Expanded
                          ? isEn
                            ? 'Hide spoiler'
                            : '收起剧透'
                          : isEn
                            ? 'Expand spoiler'
                            : '展开剧透'}
                      </span>
                    </button>
                    <button
                      type="button"
                      className="p6a-btn p6a-btn--danger"
                      data-testid="p6a-r10-revoke-btn"
                      onClick={() => {
                        setR10Expanded(false);
                        setR10Revoked(true);
                      }}
                    >
                      <ShieldOff size={14} aria-hidden="true" />
                      <span>{isEn ? 'Simulate revoke' : '模拟撤权'}</span>
                    </button>
                  </div>
                </div>

                {r10Expanded ? (
                  <div className="p6a-spoiler-content" data-testid="p6a-r10-spoiler">
                    <p className="p6a-body">
                      {isEn
                        ? R10_PLOT_MATERIAL.spoilerTextEn
                        : R10_PLOT_MATERIAL.spoilerTextZh}
                    </p>
                    <p className="p6a-muted" style={{ marginTop: 6 }} data-testid="p6a-r10-derived">
                      {isEn
                        ? R10_PLOT_MATERIAL.derivedNoteEn
                        : R10_PLOT_MATERIAL.derivedNoteZh}
                    </p>
                  </div>
                ) : (
                  <p className="p6a-muted" data-testid="p6a-r10-collapsed-hint">
                    {isEn
                      ? 'Spoiler is collapsed by default. Expand only if you want to inspect the synthetic text.'
                      : '剧透内容默认折叠。需要核验撤权效果时，可点击「展开剧透」后再点「模拟撤权」。'}
                  </p>
                )}
              </div>
            )}
          </section>

          {/* Excluded / quarantined / unlicensed cases (R5–R8) */}
          <section
            className="p6a-card p6a-card--wide"
            aria-labelledby="p6a-excluded-heading"
            data-testid="p6a-section-excluded"
          >
            <div className="p6a-card-head">
              <div className="p6a-chip-row">
                <span className="p6a-record-tag">R5 · R6 · R7 · R8</span>
              </div>
              <span className="p6a-muted">
                {isEn
                  ? 'Isolated — never force-linked or rendered without license'
                  : '隔离处理 · 禁止强行关联或无权渲染'}
              </span>
            </div>

            <h2 id="p6a-excluded-heading" className="p6a-card-title">
              {isEn
                ? 'Conflict, bundle review, unmatched & unlicensed records'
                : '冲突隔离、套装评价、未匹配与无权内容'}
            </h2>

            <div className="p6a-excluded-grid">
              {EXCLUDED_RECORD_CASES.map((row) => (
                <article
                  key={row.recordId}
                  className="p6a-excluded-card"
                  data-testid={`p6a-excluded-${row.recordId}`}
                >
                  <div className="p6a-card-head">
                    <span className="p6a-record-tag">
                      {row.recordId}
                      {row.filmKey ? ` · ${row.filmKey}` : ''}
                    </span>
                    <span className="p6a-muted">
                      {row.identityStatus === 'matched_unlicensed' ? (
                        <ShieldAlert size={14} aria-hidden="true" />
                      ) : (
                        <AlertTriangle size={14} aria-hidden="true" />
                      )}
                    </span>
                  </div>
                  <p className="p6a-body">
                    <strong>{isEn ? row.outcomeEn : row.outcomeZh}</strong>
                  </p>
                  <p className="p6a-muted">
                    {isEn ? row.inputSummaryEn : row.inputSummaryZh}
                  </p>
                  <p className="p6a-muted">
                    {isEn ? row.policyNoteEn : row.policyNoteZh}
                  </p>
                </article>
              ))}
            </div>
          </section>
        </div>
      </div>

      {/* Disambiguation Dialog (R3 / R4) */}
      {activeCase && (
        <div
          className="p6a-dialog-backdrop"
          role="presentation"
          onMouseDown={(ev) => {
            if (ev.target === ev.currentTarget) closeDisambiguation(true);
          }}
        >
          <div
            ref={dialogRef}
            className="p6a-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="p6a-dialog-title"
            data-testid="p6a-disambig-dialog"
          >
            <div className="p6a-card-head">
              <div>
                <span className="p6a-record-tag">{activeCase.recordId}</span>
                <h2 id="p6a-dialog-title" className="p6a-card-title" style={{ marginTop: 6 }}>
                  {isEn
                    ? `Select the exact film for “${activeCase.rawTitle}”${activeCase.rawYear ? ` (${activeCase.rawYear})` : ''}`
                    : `为“${activeCase.rawTitle}”${activeCase.rawYear ? `（${activeCase.rawYear}）` : ''}选择准确作品`}
                </h2>
              </div>
              <button
                type="button"
                className="p6a-btn p6a-btn--ghost"
                data-testid="p6a-dialog-back-btn"
                onClick={() => closeDisambiguation(true)}
              >
                <ArrowLeft size={14} aria-hidden="true" />
                <span>{isEn ? 'Back' : '返回'}</span>
              </button>
            </div>

            <p className="p6a-muted">
              {isEn ? activeCase.reasonEn : activeCase.reasonZh}{' '}
              {isEn
                ? 'Choosing a candidate only confirms the title and does NOT like or learn it.'
                : '选择候选仅确认作品身份，不会自动喜欢或写入偏好学习。'}
            </p>

            <div className="p6a-candidate-grid">
              {activeCase.candidateKeys.map((key, idx) => {
                const film = SYNTH_FILMS[key];
                const title = getFilmTitle(film, locale);
                const secondary = getFilmSecondaryTitle(film, locale);
                return (
                  <div
                    key={key}
                    className="p6a-candidate-card"
                    data-testid={`p6a-candidate-${key}`}
                  >
                    <div className="p6a-candidate-poster">
                      <ItemArtwork
                        itemKey={`synth:phase6a:${film.key}`}
                        domain="movie"
                        title={title}
                        tags={film.tags}
                        releaseYear={film.releaseYear}
                        runtimeMinutes={null}
                        compact
                      />
                    </div>
                    <div className="p6a-candidate-meta">
                      <h4>
                        {film.key} · {title}
                      </h4>
                      <span className="p6a-muted">{secondary}</span>
                      <span className="p6a-record-tag" data-testid={`p6a-candidate-meta-${key}`}>
                        {film.releaseYear} · {formatRuntime(film.runtimeMinutes, locale)}
                      </span>
                    </div>
                    <button
                      type="button"
                      ref={idx === 0 ? firstCandidateBtnRef : undefined}
                      className="p6a-btn p6a-btn--primary"
                      data-testid={`p6a-select-${key}`}
                      onClick={() => handleSelectCandidate(activeCase.recordId, key)}
                    >
                      <Check size={14} aria-hidden="true" />
                      <span>
                        {isEn
                          ? `Confirm ${film.key} (${formatRuntime(film.runtimeMinutes, locale)})`
                          : `确认 ${film.key}（${formatRuntime(film.runtimeMinutes, locale)}）`}
                      </span>
                    </button>
                  </div>
                );
              })}
            </div>

            <div className="p6a-case-actions">
              <button
                type="button"
                className="p6a-btn"
                data-testid="p6a-dialog-cancel-btn"
                onClick={() => handleCancelCase(activeCase.recordId)}
              >
                {isEn ? 'Cancel' : '取消'}
              </button>
              <button
                type="button"
                className="p6a-btn p6a-btn--ghost"
                data-testid="p6a-dialog-skip-btn"
                onClick={() => handleSkipCase(activeCase.recordId)}
              >
                {isEn ? 'Skip for now' : '跳过'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
