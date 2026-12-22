import { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  Bookmark,
  CopyCheck,
  Film,
  FlaskConical,
  LineChart,
  MessageSquareText,
  PanelRightClose,
  RefreshCw,
  RotateCcw,
  Sparkles,
} from 'lucide-react';
import type { Domain, MockFaultMode, SessionState } from '../types/contract';
import { GUIDED_FLOW_PROMPTS } from '../mocks/flowData';
import { DOMAIN_REGISTRY, SUPPORTED_DOMAINS } from '../presentation/domainRegistry';
import { PrismLogo } from './PrismLogo';

interface HeaderBarProps {
  domain: Domain;
  session: SessionState;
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
  onRunDuplicateFeedbackTest: () => void;
  onSendSamplePrompt: (message: string) => void;
}

const FAULT_OPTIONS: Array<{ value: MockFaultMode; label: string }> = [
  { value: 'none', label: '正常响应' },
  { value: 'slow', label: '加载延迟' },
  { value: 'empty', label: '空结果' },
  { value: 'stale_409', label: '状态过期 (409)' },
  { value: 'idempotency_conflict_409', label: '标识冲突 (409)' },
  { value: 'unavailable_503', label: '服务不可用 (503)' },
  { value: 'not_found_404', label: '快照失效 (404)' },
];

export function HeaderBar({
  domain,
  session,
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
  onRunDuplicateFeedbackTest,
  onSendSamplePrompt,
}: HeaderBarProps) {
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
          <span className="prism-tagline">个性化娱乐发现空间</span>
        </div>
      </div>

      <nav className="domain-switcher" role="tablist" aria-label="频道切换">
        <div className="domain-switcher-thumb" data-active={domain} aria-hidden="true" />
        {SUPPORTED_DOMAINS.map((domainId) => {
          const descriptor = DOMAIN_REGISTRY[domainId];
          return (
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
              <span>{descriptor.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="prism-header-actions">
        {showRecommendationLab && (
          <button
            type="button"
            className={`icon-btn ${labOpen ? 'is-active' : ''}`}
            aria-pressed={labOpen}
            aria-label="打开 Recommendation Lab"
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
          aria-label="打开我的片库"
          data-testid="open-library-btn"
          onClick={onOpenLibrary}
        >
          <Bookmark size={14} />
          <span className="header-btn-text">片库</span>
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
              aria-label="开发模拟工具"
              data-testid="dev-tools-toggle"
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              <FlaskConical size={14} />
              <span className="desktop-only">
                {faultMode === 'none' ? '模拟工具' : '已设异常'}
              </span>
            </button>

            {menuOpen && (
              <div className="mock-popover" role="dialog" aria-label="开发模拟控制台">
                <div className="mock-popover-title">
                  <span>开发模拟控制台</span>
                  <span className="mono-num" style={{ fontSize: 10, color: 'var(--ink-muted)' }}>
                    v{session.state_version} · {session.snapshot_id ?? 'null'}
                  </span>
                </div>

                <div>
                  <div className="mock-popover-sub" style={{ marginBottom: 6 }}>
                    快捷演示指令（使用随机 UUID 请求标识）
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
                    异常注入（单次生效）
                  </div>
                  <div className="fault-grid">
                    {FAULT_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        className={`fault-chip ${faultMode === opt.value ? 'is-active' : ''}`}
                        onClick={() => onSetFaultMode(opt.value)}
                      >
                        {opt.label}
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
                    <span>重发上次反馈（幂等验证）</span>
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
                    <span>刷新会话</span>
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
                    <span>重置会话</span>
                  </button>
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
          aria-label={assistantOpen ? '收起助手面板' : '展开助手面板'}
          onClick={onToggleAssistant}
        >
          {assistantOpen ? <PanelRightClose size={14} /> : <MessageSquareText size={14} />}
          <span>{assistantOpen ? '收起助手' : '助手'}</span>
        </button>
      </div>
    </header>
  );
}
