import { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  RotateCcw,
  Send,
  Sparkles,
  Undo2,
  X,
} from 'lucide-react';
import type { ChatRequest, ChatTranscriptEntry, SessionState } from '../types/contract';
import { GUIDED_FLOW_PROMPTS } from '../mocks/flowData';

interface AssistantPanelProps {
  session: SessionState;
  messages: ChatTranscriptEntry[];
  busy: boolean;
  undoneEventIds: string[];
  mode: 'mock' | 'http';
  onSendMessage: (message: string, presetRequestId?: string) => void;
  onRetryChat: (request: ChatRequest) => void;
  onUndoEvent: (eventId: string) => void;
  onCloseMobile: () => void;
}

export function AssistantPanel({
  session,
  messages,
  busy,
  undoneEventIds,
  mode,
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

  // Highlight next logical step in contracts/flow.json
  const suggestedStepIndex =
    session.state_version === 0 ? 0 : session.state_version === 1 ? 1 : session.state_version === 2 ? 2 : -1;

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
              <div className="assistant-sub">
                {mode === 'mock' ? '模拟回放 · 不做本地 NLP' : '同源 /api/v2 意图协调'}
              </div>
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
            {session.filters.domain === 'anime' ? '动漫' : '电影'}
          </span>
          <span className="ctx-chip mono-num">v{session.state_version}</span>
          <span className="ctx-chip mono-num">
            {session.snapshot_id ? `快照 ${session.snapshot_id}` : '无快照'}
          </span>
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
                {msg.state_version != null && (
                  <span className="mono-num">v{msg.state_version}</span>
                )}
                {msg.event_id && (
                  <span className="mono-num" style={{ color: 'var(--accent-primary)' }}>
                    {msg.event_id}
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
                    撤销
                  </button>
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

      <div className="assistant-prompts">
        <div className="prompts-label">
          <span>FLOW.JSON 快捷指令</span>
          <span className="mono-num">q1 → q3</span>
        </div>
        <div className="prompt-chip-list">
          {GUIDED_FLOW_PROMPTS.map((item, idx) => (
            <button
              key={item.id}
              type="button"
              disabled={busy}
              className={`prompt-chip ${idx === suggestedStepIndex ? 'is-suggested' : ''}`}
              onClick={() => onSendMessage(item.message, item.request_id)}
            >
              <span style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
                <span className="prompt-step-num">0{item.step}</span>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {item.message}
                </span>
              </span>
              <ArrowRight size={12} style={{ flexShrink: 0, opacity: 0.7 }} />
            </button>
          ))}
        </div>
      </div>

      <form className="assistant-composer" onSubmit={handleSubmit}>
        <input
          type="text"
          className="composer-input"
          placeholder="输入消息（通过 /api/v2/chat 提交）…"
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
