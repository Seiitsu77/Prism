import { useEffect, useRef, useState } from 'react';
import {
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Undo2,
  X,
} from 'lucide-react';
import type { ChatRequest, ChatTranscriptEntry, Domain, Item, SessionState } from '../types/contract';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';
import { SafeMessageContent } from './SafeMessageContent';
import { VoiceInputControl, type VoiceInteractionState } from './VoiceInputControl';

export interface ContextChangeHighlight {
  domain: boolean;
  resultCount: boolean;
  maxEpisodes: boolean;
  maxMinutes: boolean;
  themes: string[];
}

export interface RestoreDraftRequest {
  seq: number;
  text: string;
}

const PROGRESS_SHORT_MS = 500;
const PROGRESS_LONG_MS = 4000;

interface AssistantPanelProps {
  session: SessionState;
  messages: ChatTranscriptEntry[];
  busy: boolean;
  /** True specifically while a chat request is in flight (drives delayed progress indicator). */
  chatPending?: boolean;
  /** Server-confirmed condition changes to briefly highlight in the context pills. */
  contextHighlight?: ContextChangeHighlight | null;
  /** Optional failed message restored into an empty composer draft (keeps retry available too). */
  restoreDraft?: RestoreDraftRequest | null;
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
  onStopChat?: () => void;
  onRetryChat: (request: ChatRequest) => void;
  onUndoEvent: (eventId: string) => void;
  onOpenItem?: (item: Item) => void;
  onTitleClick?: (title: string, domain?: Domain) => void;
  onCloseMobile: () => void;
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false;
  }
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export function AssistantPanel({
  session,
  messages,
  busy,
  chatPending = false,
  contextHighlight = null,
  restoreDraft = null,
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
  onStopChat,
  onRetryChat,
  onUndoEvent,
  onOpenItem,
  onTitleClick,
  onCloseMobile,
}: AssistantPanelProps) {
  const { locale, t } = useI18n();
  const [draft, setDraft] = useState('');
  const [waitPhase, setWaitPhase] = useState<0 | 1 | 2>(0);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const lastRestoredSeqRef = useRef<number>(0);

  // Delayed progress cues: silent under 500ms (no flicker), brief notice after 500ms,
  // patient reassurance after 4s. Never claims a specific model is running.
  useEffect(() => {
    if (!chatPending) {
      setWaitPhase(0);
      return;
    }
    const shortTimer = window.setTimeout(() => {
      setWaitPhase(1);
    }, PROGRESS_SHORT_MS);
    const longTimer = window.setTimeout(() => {
      setWaitPhase(2);
    }, PROGRESS_LONG_MS);
    return () => {
      window.clearTimeout(shortTimer);
      window.clearTimeout(longTimer);
    };
  }, [chatPending]);

  // Restore failed message text only if the user has not typed a newer draft.
  useEffect(() => {
    if (!restoreDraft || restoreDraft.seq === lastRestoredSeqRef.current) {
      return;
    }
    lastRestoredSeqRef.current = restoreDraft.seq;
    setDraft((prev) => (prev.trim().length === 0 ? restoreDraft.text : prev));
    inputRef.current?.focus();
  }, [restoreDraft]);

  useEffect(() => {
    if (typeof bottomRef.current?.scrollIntoView === 'function') {
      bottomRef.current.scrollIntoView({
        behavior: prefersReducedMotion() ? 'auto' : 'smooth',
        block: 'end',
      });
    }
  }, [messages.length, waitPhase]);

  const handleSubmit = (ev: React.FormEvent) => {
    ev.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed || busy || chatPending) return;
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

  const isDisabled = busy || chatPending;
  const highlightedThemes = new Set(contextHighlight?.themes ?? []);

  return (
    <aside
      className={`assistant-panel ${chatPending ? 'is-thinking' : ''}`}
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

        <div className="assistant-context-pills" data-testid="assistant-context-pills">
          <span
            className={`ctx-chip ctx-chip--accent ${contextHighlight?.domain ? 'is-updated' : ''}`}
            data-testid="ctx-pill-domain"
            data-changed={contextHighlight?.domain ? 'true' : undefined}
          >
            {t.domain[activeDomain].label}
          </span>
          <span
            className={`ctx-chip mono-num ${contextHighlight?.resultCount ? 'is-updated' : ''}`}
            data-testid="assistant-result-count"
            data-changed={contextHighlight?.resultCount ? 'true' : undefined}
          >
            {itemCountLabel}
          </span>
          {activeDomain === 'anime' && session.filters.max_episodes != null && (
            <span
              className={`ctx-chip ${contextHighlight?.maxEpisodes ? 'is-updated' : ''}`}
              data-testid="ctx-pill-episodes"
              data-changed={contextHighlight?.maxEpisodes ? 'true' : undefined}
            >
              {locale === 'en'
                ? `≤ ${session.filters.max_episodes} eps`
                : `≤ ${session.filters.max_episodes} 集`}
            </span>
          )}
          {activeDomain === 'movie' && session.filters.max_minutes != null && (
            <span
              className={`ctx-chip ${contextHighlight?.maxMinutes ? 'is-updated' : ''}`}
              data-testid="ctx-pill-minutes"
              data-changed={contextHighlight?.maxMinutes ? 'true' : undefined}
            >
              {locale === 'en'
                ? `≤ ${session.filters.max_minutes} min`
                : `≤ ${session.filters.max_minutes} 分钟`}
            </span>
          )}
          {session.filters.themes.map((theme) => {
            const changed = highlightedThemes.has(theme);
            return (
              <span
                key={theme}
                className={`ctx-chip ${changed ? 'is-updated' : ''}`}
                data-testid={`ctx-pill-theme-${theme}`}
                data-changed={changed ? 'true' : undefined}
              >
                #{translateTheme(theme, locale)}
              </span>
            );
          })}
        </div>
      </div>

      <div className="assistant-messages" role="log" aria-live="polite">
        {messages.map((msg) => {
          const hasEvent = msg.role === 'assistant' && Boolean(msg.event_id);
          const canUndo =
            hasEvent && activeEventIds.includes(msg.event_id as string);
          const isRedacted = msg.role === 'assistant' && msg.redacted === true;
          const isHeld = !isRedacted && msg.role === 'assistant' && msg.visibilityHeld === true;
          const isHidden = isRedacted || isHeld;
          const syncedList =
            !isHidden &&
            msg.role === 'assistant' &&
            (msg.listChanged === true ||
              (msg.listChanged === undefined && Boolean(msg.snapshot_id)));
          // Only localize the synthetic initial greeting; NEVER rewrite user inputs or historical replies.
          const renderedText = msg.id === 'welcome' ? t.assistant.welcome : msg.text;

          return (
            <div key={msg.id} className={`msg-row msg-row--${msg.role}`}>
              <div className="msg-bubble">
                {isHidden ? (
                  <span
                    className="msg-redacted-note"
                    data-testid={isRedacted ? 'assistant-redacted-msg' : 'assistant-held-msg'}
                  >
                    {isRedacted ? t.assistant.redactedMessage : t.assistant.visibilityHeldMessage}
                  </span>
                ) : (
                  <SafeMessageContent
                    text={renderedText}
                    onTitleClick={
                      onTitleClick
                        ? (clickedTitle) =>
                            onTitleClick(
                              clickedTitle,
                              msg.catalog_search?.domain ?? msg.domain,
                            )
                        : undefined
                    }
                  />
                )}
              </div>
              {!isHidden && msg.role === 'assistant' && msg.items && msg.items.length > 0 && (
                <div className="msg-inline-cards" data-testid="assistant-inline-cards">
                  {msg.items.slice(0, 3).map((recItem) => {
                    const isRecAnime = recItem.item_key.startsWith('anime:');
                    return (
                      <button
                        key={recItem.item_key}
                        type="button"
                        className="msg-rec-card"
                        data-testid={`assistant-card-${recItem.item_key}`}
                        onClick={() =>
                          onOpenItem
                            ? onOpenItem(recItem)
                            : onTitleClick?.(recItem.title)
                        }
                      >
                        <span className="msg-rec-card-title">{recItem.title}</span>
                        <span className="msg-rec-card-meta mono-num">
                          {isRecAnime && recItem.episodes != null
                            ? formatEpisodes(recItem.episodes, locale)
                            : !isRecAnime && recItem.minutes != null
                              ? formatMinutes(recItem.minutes, locale)
                              : ''}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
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
                    disabled={isDisabled}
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
                    disabled={isDisabled}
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

        {chatPending && waitPhase > 0 && (
          <div
            className="msg-row msg-row--assistant"
            role="status"
            aria-live="polite"
            data-testid="assistant-progress"
            data-wait-phase={waitPhase}
          >
            <div className="assistant-progress-pill" data-testid="assistant-thinking-glow">
              <span className="prism-equalizer" aria-hidden="true">
                <i />
                <i />
                <i />
                <i />
                <i />
              </span>
              <span className="assistant-progress-text">
                {waitPhase === 2 ? t.assistant.progressLong : t.assistant.progressShort}
              </span>
              {onStopChat && (
                <button
                  type="button"
                  className="assistant-stop-btn"
                  data-testid="assistant-stop-btn"
                  onClick={onStopChat}
                >
                  <Square size={9} fill="currentColor" aria-hidden="true" />
                  <span>{locale === 'en' ? 'Stop' : '停止'}</span>
                </button>
              )}
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {suggestions.length > 0 && !isDisabled && (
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
          disabled={isDisabled}
          onStart={onVoiceStart}
          onStop={onVoiceStop}
          onCancel={onVoiceCancel}
          onRetry={onVoiceRetry}
        />
        <input
          ref={inputRef}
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
          disabled={isDisabled}
        />
        <button
          type="submit"
          className="composer-send"
          disabled={isDisabled || !draft.trim()}
          aria-label={t.assistant.sendAria}
        >
          <Send size={15} />
        </button>
      </form>
    </aside>
  );
}
