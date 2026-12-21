import { useEffect, useRef, useState } from 'react';
import {
  CopyCheck,
  Film,
  FlaskConical,
  MessageSquareText,
  PanelRightClose,
  RefreshCw,
  RotateCcw,
  Sparkles,
} from 'lucide-react';
import type { Domain, MockFaultMode } from '../types/contract';
import { PrismLogo } from './PrismLogo';

interface HeaderBarProps {
  domain: Domain;
  mode: 'mock' | 'http';
  busy: boolean;
  faultMode: MockFaultMode;
  assistantOpen: boolean;
  canDuplicateTest: boolean;
  onDomainSwitch: (next: Domain) => void;
  onToggleAssistant: () => void;
  onSetFaultMode: (mode: MockFaultMode) => void;
  onRefreshSession: () => void;
  onResetSession: () => void;
  onRunDuplicateFeedbackTest: () => void;
}

const FAULT_OPTIONS: Array<{ value: MockFaultMode; label: string }> = [
  { value: 'none', label: '正常响应' },
  { value: 'slow', label: '加载延迟' },
  { value: 'empty', label: '空结果' },
  { value: 'stale_409', label: '409 版本冲突' },
  { value: 'unavailable_503', label: '503 服务不可用' },
  { value: 'not_found_404', label: '404 快照失效' },
];

export function HeaderBar({
  domain,
  mode,
  busy,
  faultMode,
  assistantOpen,
  canDuplicateTest,
  onDomainSwitch,
  onToggleAssistant,
  onSetFaultMode,
  onRefreshSession,
  onResetSession,
  onRunDuplicateFeedbackTest,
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
          <span className="prism-tagline">光栅多领域娱乐空间</span>
        </div>
      </div>

      <nav className="domain-switcher" role="tablist" aria-label="频道切换">
        <div className="domain-switcher-thumb" data-active={domain} aria-hidden="true" />
        <button
          type="button"
          role="tab"
          aria-selected={domain === 'anime'}
          className="domain-tab"
          onClick={() => {
            if (domain !== 'anime') onDomainSwitch('anime');
          }}
        >
          <Sparkles size={14} />
          <span>动漫</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={domain === 'movie'}
          className="domain-tab"
          onClick={() => {
            if (domain !== 'movie') onDomainSwitch('movie');
          }}
        >
          <Film size={14} />
          <span>电影</span>
        </button>
      </nav>

      <div className="prism-header-actions">
        <span
          className={`status-pill desktop-only ${
            mode === 'mock' ? 'status-pill--mock' : 'status-pill--live'
          }`}
          title={
            mode === 'mock'
              ? '当前使用浏览器内置模拟（基准：contracts/flow.json），未连接真实后端'
              : '已连接同源 /api/v2 真实服务'
          }
        >
          <span className="status-pill--dot" aria-hidden="true" />
          {mode === 'mock' ? '模拟模式 · flow.json' : '实时联调 · /api/v2'}
        </span>

        {mode === 'mock' && (
          <div className="mock-menu-anchor" ref={menuRef}>
            <button
              type="button"
              className={`icon-btn ${menuOpen || faultMode !== 'none' ? 'is-active' : ''}`}
              aria-expanded={menuOpen}
              aria-label="模拟场景控制台"
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              <FlaskConical size={14} />
              <span className="desktop-only">
                {faultMode === 'none' ? '模拟场景' : '已注入异常'}
              </span>
            </button>

            {menuOpen && (
              <div className="mock-popover" role="dialog" aria-label="模拟场景与异常注入">
                <div className="mock-popover-title">
                  <span>模拟异常注入（单次生效）</span>
                  <span className="mono-num" style={{ fontSize: 10, color: 'var(--ink-muted)' }}>
                    /api/v2 mock
                  </span>
                </div>
                <p className="mock-popover-sub">
                  选择下一次请求返回的状态，用于验证加载骨架、空结果放宽、409 刷新与 503 幂等重试。
                </p>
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
                    <span>重置 v0</span>
                  </button>
                </div>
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
