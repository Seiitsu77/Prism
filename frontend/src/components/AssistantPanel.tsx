import { useEffect, useRef, useState } from 'react';
import {
  RotateCcw,
  Send,
  Sparkles,
  Undo2,
  X,
} from 'lucide-react';
import type { ChatRequest, ChatTranscriptEntry, SessionState } from '../types/contract';
import { useI18n } from '../i18n/I18nContext';
import { translateTheme } from '../i18n/messages';
import { VoiceInputControl, type VoiceInteractionState } from './VoiceInputControl';

interface AssistantPanelProps {
  session: SessionState;
  messages: ChatTranscriptEntry[];
  busy: boolean;
  activeEventIds: string[];
  mobileOpen?: boolean;
  /** Future voice UI scaffold. Disabled by default so unimplemented voice is never shown to users. */
  voiceEnabled?: boolean;
  voiceState?: VoiceInteractionState;
  voiceErrorMessage?: string | null;
  onVoiceStart?: () => void;
  onVoiceStop?: () => void;
  onVoiceCancel?: () => void;
  onVoiceRetry?: () => void;
  onSendMessage: (message: string) => void;
  onRetryChat: (request: ChatRequest) => void;
  onUndoEvent: (eventId: string) => void;
  onCloseMobile: () => void;
}

export function AssistantPanel({
  session,
  messages,
  busy,
  activeEventIds,
  mobileOpen = false,
  voiceEnabled = false,
  voiceState = 'idle',
  voiceErrorMessage = null,
  onVoiceStart,
  onVoiceStop,
  onVoiceCancel,
  onVoiceRetry,
  onSendMessage,
  onRetryChat,
  onUndoEvent,
  onCloseMobile,
}: AssistantPanelProps) {
  const { locale, t } = useI18n();
  const [draft, setDraft] = useState('');
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, busy]);

  const handleSubmit = (ev: React.FormEvent) => {
    ev.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed || busy) return;
    setDraft('');
    onSendMessage(trimmed);
  };

  const handleKeyDown = (ev: React.KeyboardEvent<HTMLElement>) => {
    if (ev.key === 'Escape' && mobileOpen) {
      ev.stopPropagation();
      onCloseMobile();
    }
  };

  const activeDomain = session.filters.domain;
  const hasUserMessages = messages.some((m) => m.role === 'user');
  const hasAssistantReply = messages.some((m) => m.role === 'assistant' && m.state_version != null);
  const suggestions = !hasUserMessages
    ? t.assistant.starters[activeDomain]
    : hasAssistantReply
      ? t.assistant.followups[activeDomain]
      : [];
  const itemCountLabel =
    session.items.length > 0
      ? t.assistant.resultCount(session.items.length)
      : t.assistant.noResults;

  return (
    <aside
      className="assistant-panel"
      aria-label={t.assistant.aria}
      data-testid="assistant-panel"
      onKeyDown={handleKeyDown}
    >
      <div className="assistant-head">
        <div className="assistant-head-row">
          <div className="assistant-identity">
            <div className="assistant-avatar">
              <Sparkles size={15} style={{ color: 'var(--accent-primary)' }} />
            </div>
            <div>
              <div className="assistant-name">{t.assistant.title}</div>
              <div className="assistant-sub">{t.assistant.subtitle}</div>
            </div>
          </div>

          <button
            type="button"
            className="icon-btn"
            style={{ padding: 6 }}
            aria-label={t.assistant.closeAria}
            onClick={onCloseMobile}
          >
            <X size={14} />
          </button>
        </div>

        {locale === 'en' && (
          <p className="assistant-locale-caveat" data-testid="assistant-en-caveat">
            {t.assistant.subtitleEnCaveat}
          </p>
        )}

        <div className="assistant-context-pills">
          <span className="ctx-chip ctx-chip--accent">
            {t.domain[activeDomain].label}
          </span>
          <span className="ctx-chip mono-num" data-testid="assistant-result-count">
            {itemCountLabel}
          </span>
          {activeDomain === 'anime' && session.filters.max_episodes != null && (
            <span className="ctx-chip">
              {locale === 'en'
                ? `≤ ${session.filters.max_episodes} eps`
                : `≤ ${session.filters.max_episodes} 集`}
            </span>
          )}
          {activeDomain === 'movie' && session.filters.max_minutes != null && (
            <span className="ctx-chip">
              {locale === 'en'
                ? `≤ ${session.filters.max_minutes} min`
                : `≤ ${session.filters.max_minutes} 分钟`}
            </span>
          )}
          {session.filters.themes.map((theme) => (
            <span key={theme} className="ctx-chip">
              #{translateTheme(theme, locale)}
            </span>
          ))}
        </div>
      </div>

      <div className="assistant-messages" role="log" aria-live="polite">
        {messages.map((msg) => {
          const hasEvent = msg.role === 'assistant' && Boolean(msg.event_id);
          const canUndo =
            hasEvent && activeEventIds.includes(msg.event_id as string);
          const syncedList = msg.role === 'assistant' && Boolean(msg.snapshot_id);
          // Only localize the synthetic initial greeting; NEVER rewrite user inputs or historical replies.
          const renderedText = msg.id === 'welcome' ? t.assistant.welcome : msg.text;

          return (
            <div key={msg.id} className={`msg-row msg-row--${msg.role}`}>
              <div className="msg-bubble">{renderedText}</div>
              <div className="msg-meta">
                <span className="mono-num">{msg.timestamp}</span>
                {syncedList && (
                  <span className="msg-sync-cue" data-testid="assistant-sync-cue">
                    {t.assistant.syncCue}
                  </span>
                )}
                {canUndo && msg.event_id && (
                  <button
                    type="button"
                    className="msg-inline-action"
                    disabled={busy}
                    onClick={() => onUndoEvent(msg.event_id as string)}
                  >
                    <Undo2 size={9} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                    {t.assistant.undo}
                  </button>
                )}
                {hasEvent && !canUndo && msg.wasUndoable && (
                  <span style={{ color: 'var(--ink-faint)' }}>{t.assistant.undone}</span>
                )}
                {msg.status === 'error' && msg.retryRequest && (
                  <button
                    type="button"
                    className="msg-inline-action msg-inline-action--error"
                    disabled={busy}
                    onClick={() => onRetryChat(msg.retryRequest as ChatRequest)}
                  >
                    <RotateCcw size={9} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                    {t.assistant.retry}
                  </button>
                )}
              </div>
            </div>
          );
        })}

        {busy && (
          <div className="msg-row msg-row--assistant" aria-label={t.assistant.thinkingAria}>
            <div className="typing-indicator">
              <span className="typing-dot" />
              <span className="typing-dot" />
              <span className="typing-dot" />
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {suggestions.length > 0 && !busy && (
        <div
          className="assistant-suggestions"
          data-testid={hasUserMessages ? 'assistant-followups' : 'assistant-starters'}
        >
          <span className="assistant-suggestions-label">
            {hasUserMessages ? t.assistant.followupsLabel : t.assistant.startersLabel}
          </span>
          <div className="assistant-suggestion-row" role="group" aria-label={t.assistant.shortcutsAria}>
            {suggestions.map((prompt) => (
              <button
                key={prompt}
                type="button"
                className="assistant-suggestion-chip"
                onClick={() => onSendMessage(prompt)}
              >
                {prompt}
              </button>
            ))}
          </div>
        </div>
      )}

      <form className="assistant-composer" onSubmit={handleSubmit}>
        <VoiceInputControl
          enabled={voiceEnabled}
          state={voiceState}
          errorMessage={voiceErrorMessage}
          disabled={busy}
          onStart={onVoiceStart}
          onStop={onVoiceStop}
          onCancel={onVoiceCancel}
          onRetry={onVoiceRetry}
        />
        <input
          type="text"
          className="composer-input"
          enterKeyHint="send"
          placeholder={
            activeDomain === 'anime'
              ? t.assistant.placeholderAnime
              : t.assistant.placeholderMovie
          }
          aria-label={t.assistant.inputAria}
          value={draft}
          onChange={(ev) => setDraft(ev.target.value)}
          disabled={busy}
        />
        <button
          type="submit"
          className="composer-send"
          disabled={busy || !draft.trim()}
          aria-label={t.assistant.sendAria}
        >
          <Send size={15} />
        </button>
      </form>
    </aside>
  );
}
