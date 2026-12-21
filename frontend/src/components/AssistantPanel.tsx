import { useEffect, useRef, useState } from 'react';
import {
  RotateCcw,
  Send,
  Sparkles,
  Undo2,
  X,
} from 'lucide-react';
import type { ChatRequest, ChatTranscriptEntry, SessionState } from '../types/contract';

interface AssistantPanelProps {
  session: SessionState;
  messages: ChatTranscriptEntry[];
  busy: boolean;
  undoneEventIds: string[];
  onSendMessage: (message: string) => void;
  onRetryChat: (request: ChatRequest) => void;
  onUndoEvent: (eventId: string) => void;
  onCloseMobile: () => void;
}

export function AssistantPanel({
  session,
  messages,
  busy,
  undoneEventIds,
  onSendMessage,
  onRetryChat,
  onUndoEvent,
  onCloseMobile,
}: AssistantPanelProps) {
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

  return (
    <aside className="assistant-panel" aria-label="Prism 常驻对话助手" data-testid="assistant-panel">
      <div className="assistant-head">
        <div className="assistant-head-row">
          <div className="assistant-identity">
            <div className="assistant-avatar">
              <Sparkles size={15} style={{ color: 'var(--accent-primary)' }} />
            </div>
            <div>
              <div className="assistant-name">Prism 助手</div>
              <div className="assistant-sub">跨频道推荐对话</div>
            </div>
          </div>

          <button
            type="button"
            className="icon-btn"
            style={{ padding: 6 }}
            aria-label="关闭助手面板"
            onClick={onCloseMobile}
          >
            <X size={14} />
          </button>
        </div>

        <div className="assistant-context-pills">
          <span className="ctx-chip ctx-chip--accent">
            {session.filters.domain === 'anime' ? '动漫频道' : '电影频道'}
          </span>
          {session.filters.domain === 'anime' && session.filters.max_episodes != null && (
            <span className="ctx-chip">≤ {session.filters.max_episodes} 集</span>
          )}
          {session.filters.domain === 'movie' && session.filters.max_minutes != null && (
            <span className="ctx-chip">≤ {session.filters.max_minutes} 分钟</span>
          )}
          {session.filters.themes.map((theme) => (
            <span key={theme} className="ctx-chip">
              #{theme}
            </span>
          ))}
        </div>
      </div>

      <div className="assistant-messages" role="log" aria-live="polite">
        {messages.map((msg) => {
          const canUndo =
            msg.role === 'assistant' &&
            Boolean(msg.event_id) &&
            !undoneEventIds.includes(msg.event_id as string);

          return (
            <div key={msg.id} className={`msg-row msg-row--${msg.role}`}>
              <div className="msg-bubble">{msg.text}</div>
              <div className="msg-meta">
                <span className="mono-num">{msg.timestamp}</span>
                {canUndo && msg.event_id && (
                  <button
                    type="button"
                    className="msg-inline-action"
                    disabled={busy}
                    onClick={() => onUndoEvent(msg.event_id as string)}
                  >
                    <Undo2 size={9} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                    撤销
                  </button>
                )}
                {msg.role === 'assistant' &&
                  Boolean(msg.event_id) &&
                  undoneEventIds.includes(msg.event_id as string) && (
                    <span style={{ color: 'var(--ink-faint)' }}>已撤销</span>
                  )}
                {msg.status === 'error' && msg.retryRequest && (
                  <button
                    type="button"
                    className="msg-inline-action msg-inline-action--error"
                    disabled={busy}
                    onClick={() => onRetryChat(msg.retryRequest as ChatRequest)}
                  >
                    <RotateCcw size={9} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                    重试
                  </button>
                )}
              </div>
            </div>
          );
        })}

        {busy && (
          <div className="msg-row msg-row--assistant" aria-label="助手思考中">
            <div className="typing-indicator">
              <span className="typing-dot" />
              <span className="typing-dot" />
              <span className="typing-dot" />
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form className="assistant-composer" onSubmit={handleSubmit}>
        <input
          type="text"
          className="composer-input"
          placeholder="说说你想看的主题、集数或片长…"
          aria-label="发送给 Prism 助手的消息"
          value={draft}
          onChange={(ev) => setDraft(ev.target.value)}
          disabled={busy}
        />
        <button
          type="submit"
          className="composer-send"
          disabled={busy || !draft.trim()}
          aria-label="发送消息"
        >
          <Send size={15} />
        </button>
      </form>
    </aside>
  );
}
