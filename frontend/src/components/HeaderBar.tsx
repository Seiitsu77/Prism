import { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  Bookmark,
  CopyCheck,
  Film,
  FlaskConical,
  Globe,
  LineChart,
  MessageSquareText,
  Moon,
  PanelRightClose,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Sun,
} from 'lucide-react';
import type { Domain, MockFaultMode, SessionState } from '../types/contract';
import { GUIDED_FLOW_PROMPTS } from '../mocks/flowData';
import { SUPPORTED_DOMAINS } from '../presentation/domainRegistry';
import { useI18n } from '../i18n/I18nContext';
import { useTheme } from '../theme/ThemeContext';
import { CatalogSearchBar } from './CatalogSearchBar';
import { PrismLogo } from './PrismLogo';

interface HeaderBarProps {
  domain: Domain;
  session: SessionState;
  searchQuery?: string;
  onSearchQueryChange?: (next: string) => void;
  onClearSearch?: () => void;
  showDevTools: boolean;
  showRecommendationLab: boolean;
  labOpen: boolean;
  busy: boolean;
  faultMode: MockFaultMode;
  assistantOpen: boolean;
  libraryCount: number;
  libraryOpen: boolean;
  canDuplicateTest: boolean;
  onDomainSwitch: (next: Domain) => void;
  onToggleAssistant: () => void;
  onToggleLab: () => void;
  onOpenLibrary: () => void;
  onSetFaultMode: (mode: MockFaultMode) => void;
  onRefreshSession: () => void;
  onResetSession: () => void;
  onOpenAiPreview?: () => void;
  onRunDuplicateFeedbackTest: () => void;
  onSendSamplePrompt: (message: string) => void;
}

const FAULT_OPTIONS: Array<{ value: MockFaultMode; zh: string; en: string }> = [
  { value: 'none', zh: '正常响应', en: 'Normal' },
  { value: 'slow', zh: '加载延迟', en: 'Slow' },
  { value: 'empty', zh: '空结果', en: 'Empty' },
  { value: 'stale_409', zh: '状态过期 (409)', en: 'Stale (409)' },
  { value: 'idempotency_conflict_409', zh: '标识冲突 (409)', en: 'Conflict (409)' },
  { value: 'unavailable_503', zh: '服务不可用 (503)', en: 'Error (503)' },
  { value: 'not_found_404', zh: '快照失效 (404)', en: 'Not found (404)' },
];

export function HeaderBar({
  domain,
  session,
  searchQuery = '',
  onSearchQueryChange,
  onClearSearch,
  showDevTools,
  showRecommendationLab,
  labOpen,
  busy,
  faultMode,
  assistantOpen,
  libraryCount,
  libraryOpen,
  canDuplicateTest,
  onDomainSwitch,
  onToggleAssistant,
  onToggleLab,
  onOpenLibrary,
  onSetFaultMode,
  onRefreshSession,
  onResetSession,
  onOpenAiPreview,
  onRunDuplicateFeedbackTest,
  onSendSamplePrompt,
}: HeaderBarProps) {
  const { locale, toggleLocale, t } = useI18n();
  const { theme, toggleTheme } = useTheme();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(ev.target as Node)) {
        setMenuOpen(false);
      }
    };
    window.addEventListener('mousedown', onPointerDown);
    return () => window.removeEventListener('mousedown', onPointerDown);
  }, [menuOpen]);

  return (
    <header className="prism-header">
      <div className="prism-brand">
        <div className="prism-logo-wrap">
          <PrismLogo domain={domain} size={22} />
        </div>
        <div className="prism-brand-copy">
          <span className="prism-wordmark">PRISM</span>
          <span className="prism-tagline">{t.brandTagline}</span>
        </div>
      </div>

      <nav className="domain-switcher" role="tablist" aria-label={t.domainSwitchAria}>
        <div className="domain-switcher-thumb" data-active={domain} aria-hidden="true" />
        {SUPPORTED_DOMAINS.map((domainId) => (
          <button
            key={domainId}
            type="button"
            role="tab"
            aria-selected={domain === domainId}
            className="domain-tab"
            onClick={() => {
              if (labOpen || domain !== domainId) onDomainSwitch(domainId);
            }}
          >
            {domainId === 'anime' ? <Sparkles size={14} /> : <Film size={14} />}
            <span>{t.domain[domainId].label}</span>
          </button>
        ))}
      </nav>

      {onSearchQueryChange && onClearSearch && (
        <CatalogSearchBar
          domain={domain}
          query={searchQuery}
          onQueryChange={onSearchQueryChange}
          onClearSearch={onClearSearch}
        />
      )}

      <div className="prism-header-actions">
        <button
          type="button"
          className="icon-btn theme-switch-btn"
          aria-label={
            theme === 'dark'
              ? locale === 'en'
                ? 'Switch to light theme'
                : '切换为浅色主题'
              : locale === 'en'
                ? 'Switch to dark theme'
                : '切换为深色主题'
          }
          title={
            theme === 'dark'
              ? locale === 'en'
                ? 'Light mode'
                : '浅色模式'
              : locale === 'en'
                ? 'Dark mode'
                : '深色模式'
          }
          data-testid="theme-toggle-btn"
          data-theme={theme}
          onClick={toggleTheme}
        >
          {theme === 'dark' ? (
            <Sun size={14} aria-hidden="true" />
          ) : (
            <Moon size={14} aria-hidden="true" />
          )}
        </button>

        <button
          type="button"
          className="icon-btn locale-switch-btn"
          aria-label={t.localeSwitchAria}
          data-testid="locale-toggle-btn"
          data-locale={locale}
          onClick={toggleLocale}
        >
          <Globe size={13} aria-hidden="true" />
          <span className="locale-switch-label">{t.localeToggleLabel}</span>
        </button>

        {showRecommendationLab && (
          <button
            type="button"
            className={`icon-btn ${labOpen ? 'is-active' : ''}`}
            aria-pressed={labOpen}
            aria-label={t.header.labAria}
            data-testid="open-lab-btn"
            onClick={onToggleLab}
          >
            <LineChart size={14} />
            <span className="header-btn-text">Lab</span>
          </button>
        )}

        <button
          type="button"
          className={`icon-btn ${libraryOpen ? 'is-active' : ''}`}
          aria-pressed={libraryOpen}
          aria-label={t.header.libraryAria}
          data-testid="open-library-btn"
          onClick={onOpenLibrary}
        >
          <Bookmark size={14} />
          <span className="header-btn-text">{t.header.library}</span>
          {libraryCount > 0 && (
            <span className="header-count-pill mono-num" data-testid="library-count-pill">
              {libraryCount}
            </span>
          )}
        </button>

        {showDevTools && (
          <div className="mock-menu-anchor" ref={menuRef}>
            <button
              type="button"
              className={`icon-btn ${menuOpen || faultMode !== 'none' ? 'is-active' : ''}`}
              aria-expanded={menuOpen}
              aria-label={t.header.devToolsAria}
              data-testid="dev-tools-toggle"
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              <FlaskConical size={14} />
              <span className="desktop-only">
                {faultMode === 'none' ? t.header.devTools : t.header.devToolsFault}
              </span>
            </button>

            {menuOpen && (
              <div className="mock-popover" role="dialog" aria-label={t.header.devConsoleTitle}>
                <div className="mock-popover-title">
                  <span>{t.header.devConsoleTitle}</span>
                  <span className="mono-num" style={{ fontSize: 10, color: 'var(--ink-muted)' }}>
                    v{session.state_version} · {session.snapshot_id ?? 'null'}
                  </span>
                </div>

                <div>
                  <div className="mock-popover-sub" style={{ marginBottom: 6 }}>
                    {t.header.devPromptsSub}
                  </div>
                  <div className="prompt-chip-list">
                    {GUIDED_FLOW_PROMPTS.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        className="prompt-chip"
                        disabled={busy}
                        onClick={() => {
                          setMenuOpen(false);
                          onSendSamplePrompt(item.message);
                        }}
                      >
                        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {item.message}
                        </span>
                        <ArrowRight size={11} style={{ flexShrink: 0, opacity: 0.7 }} />
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <div className="mock-popover-sub" style={{ marginBottom: 6 }}>
                    {t.header.devFaultSub}
                  </div>
                  <div className="fault-grid">
                    {FAULT_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        className={`fault-chip ${faultMode === opt.value ? 'is-active' : ''}`}
                        onClick={() => onSetFaultMode(opt.value)}
                      >
                        {locale === 'en' ? opt.en : opt.zh}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="mock-popover-actions">
                  <button
                    type="button"
                    className="icon-btn"
                    style={{ flex: '1 1 100%', justifyContent: 'center' }}
                    disabled={!canDuplicateTest || busy}
                    onClick={() => {
                      setMenuOpen(false);
                      onRunDuplicateFeedbackTest();
                    }}
                  >
                    <CopyCheck size={13} />
                    <span>{t.header.devResend}</span>
                  </button>
                  <button
                    type="button"
                    className="icon-btn"
                    style={{ flex: 1, justifyContent: 'center' }}
                    disabled={busy}
                    onClick={() => {
                      setMenuOpen(false);
                      onRefreshSession();
                    }}
                  >
                    <RefreshCw size={13} />
                    <span>{t.header.devRefresh}</span>
                  </button>
                  <button
                    type="button"
                    className="icon-btn"
                    style={{ flex: 1, justifyContent: 'center' }}
                    disabled={busy}
                    onClick={() => {
                      setMenuOpen(false);
                      onResetSession();
                    }}
                  >
                    <RotateCcw size={13} />
                    <span>{t.header.devReset}</span>
                  </button>
                  {onOpenAiPreview && (
                    <button
                      type="button"
                      className="icon-btn"
                      style={{ flex: '1 1 100%', justifyContent: 'center' }}
                      data-testid="open-ai-preview-btn"
                      onClick={() => {
                        setMenuOpen(false);
                        onOpenAiPreview();
                      }}
                    >
                      <FlaskConical size={13} />
                      <span>{t.header.devAiPreview}</span>
                    </button>
                  )}
                </div>

                <pre className="code-preview" style={{ maxHeight: 130, fontSize: 10 }}>
                  {JSON.stringify(
                    {
                      state_version: session.state_version,
                      snapshot_id: session.snapshot_id,
                      filters: session.filters,
                      items: session.items.map((it) => it.item_key),
                    },
                    null,
                    2,
                  )}
                </pre>
              </div>
            )}
          </div>
        )}

        <button
          type="button"
          className={`icon-btn desktop-only ${assistantOpen ? 'is-active' : ''}`}
          aria-pressed={assistantOpen}
          aria-label={assistantOpen ? t.header.collapseAssistantAria : t.header.expandAssistantAria}
          onClick={onToggleAssistant}
        >
          {assistantOpen ? <PanelRightClose size={14} /> : <MessageSquareText size={14} />}
          <span>{assistantOpen ? t.header.collapseAssistant : t.header.assistant}</span>
        </button>
      </div>
    </header>
  );
}
