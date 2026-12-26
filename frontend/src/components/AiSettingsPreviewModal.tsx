import { useEffect, useId, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  Loader2,
  RotateCcw,
  ShieldCheck,
  X,
} from 'lucide-react';
import { useDialogA11y } from '../hooks/useDialogA11y';
import { useI18n } from '../i18n/I18nContext';

type PreviewState = 'basic' | 'providers' | 'connecting' | 'error';
type FakeProviderId = 'local_sample' | 'cloud_sample';

interface AiSettingsPreviewModalProps {
  isOpen: boolean;
  onClose: () => void;
}

/**
 * Developer / mock-only AI settings preview dialog (Phase 3B).
 * Strictly isolated from production HTTP UI — only mounted when dev tools are enabled.
 * - Uses fake providers and read-only masked placeholder text.
 * - Zero editable secret inputs, zero storage writes, zero logs, zero network calls.
 */
export function AiSettingsPreviewModal({ isOpen, onClose }: AiSettingsPreviewModalProps) {
  const { locale } = useI18n();
  const isEn = locale === 'en';
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const timerRef = useRef<number | null>(null);

  const [state, setState] = useState<PreviewState>('basic');
  const [provider, setProvider] = useState<FakeProviderId>('local_sample');

  useDialogA11y(isOpen, onClose, dialogRef, closeBtnRef, '[data-testid="dev-tools-toggle"]');

  useEffect(() => {
    if (!isOpen) {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      setState('basic');
    }
  }, [isOpen]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  if (!isOpen) return null;

  const startSimulatedConnect = (shouldFail = true) => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    setState('connecting');
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      setState(shouldFail ? 'error' : 'basic');
    }, 350);
  };

  const resetToBasic = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setState('basic');
  };

  return (
    <div
      className="choose-overlay"
      role="presentation"
      onClick={(ev) => {
        if (ev.target === ev.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        className="ai-preview-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        data-testid="ai-settings-preview"
        data-preview-state={state}
      >
        <div className="choose-dialog-head">
          <span className="ai-preview-badge">
            <FlaskConical size={12} aria-hidden="true" />
            <span>
              {isEn ? 'Simulated preview · Mock only' : '模拟预览 · 仅限开发工具'}
            </span>
          </span>
          <button
            ref={closeBtnRef}
            type="button"
            className="icon-btn"
            aria-label={isEn ? 'Close AI settings preview' : '关闭 AI 设置预览'}
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>

        <div>
          <h2 id={titleId} className="ai-preview-title">
            {isEn ? 'Model Connection Preview' : '模型连接设置预览'}
          </h2>
          <p className="ai-preview-sub">
            {isEn
              ? 'Demonstrates upcoming connection states without storing, logging, or transmitting any real API key. Real HTTP mode does not expose this menu.'
              : '仅演示未来可选模型连接的界面状态。不会收集、存储、打印或发送任何真实密钥；正式 HTTP 页面不展示此入口。'}
          </p>
        </div>

        <div className="ai-preview-safety">
          <ShieldCheck size={14} aria-hidden="true" />
          <span>
            {isEn
              ? 'Placeholder credentials only — no editable key input and zero network requests.'
              : '仅展示样例凭据占位，不提供真实密钥输入框，不发起任何网络请求。'}
          </span>
        </div>

        {state === 'basic' && (
          <section className="ai-preview-card" data-testid="ai-preview-basic">
            <div className="ai-preview-card-head">
              <CheckCircle2 size={15} className="ai-preview-ok" aria-hidden="true" />
              <strong>
                {isEn ? 'Basic mode (No key required)' : '基础模式（无需 Key）'}
              </strong>
            </div>
            <p className="ai-preview-copy">
              {isEn
                ? 'Recommendations and filter controls work directly with no model credentials configured.'
                : '无需配置任何模型或密钥即可直接使用电影推荐、筛选和反馈功能。'}
            </p>
            <div className="ai-preview-actions">
              <button
                type="button"
                className="accent-btn"
                data-testid="ai-preview-open-providers"
                onClick={() => setState('providers')}
              >
                {isEn ? 'Preview optional model setup' : '预览可选模型入口'}
              </button>
            </div>
          </section>
        )}

        {state === 'providers' && (
          <section className="ai-preview-card" data-testid="ai-preview-providers">
            <div className="ai-preview-field-label">
              {isEn ? 'Sample provider (simulated)' : '示例提供方（模拟）'}
            </div>
            <div className="ai-preview-provider-row" role="group" aria-label={isEn ? 'Sample providers' : '示例提供方'}>
              <button
                type="button"
                className={`filter-chip ${provider === 'local_sample' ? 'is-selected' : ''}`}
                aria-pressed={provider === 'local_sample'}
                onClick={() => setProvider('local_sample')}
              >
                {isEn ? 'Sample local runtime (mock)' : '示例本地服务（模拟）'}
              </button>
              <button
                type="button"
                className={`filter-chip ${provider === 'cloud_sample' ? 'is-selected' : ''}`}
                aria-pressed={provider === 'cloud_sample'}
                onClick={() => setProvider('cloud_sample')}
              >
                {isEn ? 'Sample cloud endpoint (mock)' : '示例云端接口（模拟）'}
              </button>
            </div>

            <div className="ai-preview-field-label" style={{ marginTop: 10 }}>
              {isEn ? 'Credential placeholder (read-only)' : '凭据占位示例（只读）'}
            </div>
            <div className="ai-preview-placeholder mono-num" aria-label={isEn ? 'Sample credential placeholder' : '样例凭据占位'}>
              demo-key-placeholder-••••
            </div>
            <p className="ai-preview-note">
              {provider === 'local_sample'
                ? isEn
                  ? 'Note: A hosted server cannot access a visitor’s local machine model directly.'
                  : '说明：未来部署在服务端的 Prism 不能直接访问访客本机上的模型服务。'
                : isEn
                  ? 'Note: Real key handling awaits formal contract and security review.'
                  : '说明：真实凭据接入方案需等待契约评审与安全审查通过。'}
            </p>

            <div className="ai-preview-actions">
              <button
                type="button"
                className="accent-btn"
                data-testid="ai-preview-simulate-connect"
                onClick={() => startSimulatedConnect(true)}
              >
                {isEn ? 'Simulate connect (error path)' : '模拟连接测试'}
              </button>
              <button
                type="button"
                className="icon-btn"
                data-testid="ai-preview-back-basic"
                onClick={resetToBasic}
              >
                {isEn ? 'Back to basic mode' : '回到基础模式'}
              </button>
            </div>
          </section>
        )}

        {state === 'connecting' && (
          <section
            className="ai-preview-card"
            role="status"
            aria-live="polite"
            data-testid="ai-preview-connecting"
          >
            <div className="ai-preview-card-head">
              <Loader2 size={15} className="onboarding-spinner" aria-hidden="true" />
              <strong>{isEn ? 'Connecting (simulated)…' : '连接中（模拟）…'}</strong>
            </div>
            <p className="ai-preview-copy">
              {isEn
                ? 'No actual network request is being sent.'
                : '当前仅模拟连接状态，不会向任何外部地址发送请求。'}
            </p>
            <div className="ai-preview-actions">
              <button type="button" className="icon-btn" onClick={resetToBasic}>
                {isEn ? 'Cancel & use basic mode' : '取消并回到基础模式'}
              </button>
            </div>
          </section>
        )}

        {state === 'error' && (
          <section
            className="ai-preview-card ai-preview-card--error"
            role="alert"
            data-testid="ai-preview-error"
          >
            <div className="ai-preview-card-head">
              <AlertTriangle size={15} aria-hidden="true" />
              <strong>{isEn ? 'Connection failed (simulated)' : '连接失败（模拟）'}</strong>
            </div>
            <p className="ai-preview-copy">
              {isEn
                ? 'Simulated failure: you can retry this mock preview or return cleanly to basic mode.'
                : '这是模拟连接失败提示。你可以重新演练，或随时回到无需 Key 的基础模式。'}
            </p>
            <div className="ai-preview-actions">
              <button
                type="button"
                className="icon-btn"
                onClick={() => setState('providers')}
              >
                <RotateCcw size={13} aria-hidden="true" />
                <span>{isEn ? 'Back to options' : '重新选择'}</span>
              </button>
              <button
                type="button"
                className="accent-btn"
                data-testid="ai-preview-recover-basic"
                onClick={resetToBasic}
              >
                {isEn ? 'Return to basic mode' : '回到基础模式'}
              </button>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
