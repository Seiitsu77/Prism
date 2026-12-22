import { useEffect, useRef, useState } from 'react';
import {
  RotateCcw,
  Send,
  Sparkles,
  Undo2,
  X,
} from 'lucide-react';
import type { ChatRequest, ChatTranscriptEntry, Domain, SessionState } from '../types/contract';

const STARTER_PROMPTS: Record<Domain, string[]> = {
  anime: ['想看心理博弈类动漫，最多12集', '推荐短篇悬疑动漫'],
  movie: ['换成电影，两小时以内', '推荐节奏紧凑的悬疑电影'],
};

const FOLLOWUP_PROMPTS: Record<Domain, string[]> = {
  anime: ['换成电影频道', '放宽集数限制'],
  movie: ['换成动漫频道', '放宽片长限制'],
};

interface AssistantPanelProps {
  session: SessionState;
  messages: ChatTranscriptEntry[];
  busy: boolean;
  activeEventIds: string[];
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

  const activeDomain = session.filters.domain;
  const hasUserMessages = messages.some((m) => m.role === 'user');
  const hasAssistantReply = messages.some((m) => m.role === 'assistant' && m.state_version != null);
  const suggestions = !hasUserMessages
    ? STARTER_PROMPTS[activeDomain]
    : hasAssistantReply
      ? FOLLOWUP_PROMPTS[activeDomain]
      : [];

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
              <div className="assistant-sub">跨频道推荐对话 · 仅基于当前会话</div>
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
          const hasEvent = msg.role === 'assistant' && Boolean(msg.event_id);
          const canUndo =
            hasEvent && activeEventIds.includes(msg.event_id as string);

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
                {hasEvent && !canUndo && msg.wasUndoable && (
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

      {suggestions.length > 0 && !busy && (
        <div
          className="assistant-suggestions"
          data-testid={hasUserMessages ? 'assistant-followups' : 'assistant-starters'}
        >
          <span className="assistant-suggestions-label">
            {hasUserMessages ? '继续追问' : '试试这样问'}
          </span>
          <div className="assistant-suggestion-row">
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
        <input
          type="text"
          className="composer-input"
          enterKeyHint="send"
          placeholder={
            activeDomain === 'anime'
              ? '说说你想看的动漫主题或集数上限…'
              : '说说你想看的电影主题或片长上限…'
          }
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
