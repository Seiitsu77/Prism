import {
  AlertCircle,
  Loader2,
  Mic,
  MicOff,
  RotateCcw,
  Square,
  Volume2,
  X,
} from 'lucide-react';

export type VoiceInteractionState =
  | 'idle'
  | 'listening'
  | 'processing'
  | 'speaking'
  | 'error';

export interface VoiceInputControlProps {
  /**
   * Controls whether the voice scaffold is rendered.
   * Defaults to false so unimplemented voice capabilities are never exposed to end users.
   */
  enabled?: boolean;
  state: VoiceInteractionState;
  errorMessage?: string | null;
  transcriptPreview?: string | null;
  disabled?: boolean;
  onStart?: () => void;
  onStop?: () => void;
  onCancel?: () => void;
  onRetry?: () => void;
}

const STATE_LABEL: Record<VoiceInteractionState, string> = {
  idle: '语音输入待命',
  listening: '正在聆听…',
  processing: '正在处理语音…',
  speaking: '正在播报回复…',
  error: '语音交互暂不可用',
};

/**
 * Future voice interaction entry & state machine component.
 * Strictly renders null when `enabled` is false (default) so production users
 * never see an unimplemented control as active.
 */
export function VoiceInputControl({
  enabled = false,
  state,
  errorMessage,
  transcriptPreview,
  disabled = false,
  onStart,
  onStop,
  onCancel,
  onRetry,
}: VoiceInputControlProps) {
  if (!enabled) {
    return null;
  }

  const isListening = state === 'listening';
  const isProcessing = state === 'processing';
  const isSpeaking = state === 'speaking';
  const isError = state === 'error';

  const statusText = isError
    ? errorMessage?.trim() || STATE_LABEL.error
    : STATE_LABEL[state];

  return (
    <div
      className={`voice-control voice-control--${state}`}
      data-testid="voice-input-control"
      data-state={state}
    >
      <div className="voice-control-row">
        {state === 'idle' && (
          <button
            type="button"
            className="voice-trigger-btn"
            aria-label="开始语音输入"
            aria-pressed="false"
            disabled={disabled}
            onClick={onStart}
          >
            <Mic size={15} aria-hidden="true" />
          </button>
        )}

        {isListening && (
          <button
            type="button"
            className="voice-trigger-btn is-active"
            aria-label="停止语音输入"
            aria-pressed="true"
            disabled={disabled}
            onClick={onStop}
          >
            <Square size={12} aria-hidden="true" />
          </button>
        )}

        {isProcessing && (
          <button
            type="button"
            className="voice-trigger-btn is-busy"
            aria-label="正在识别语音"
            disabled
          >
            <Loader2 size={14} className="voice-spinner" aria-hidden="true" />
          </button>
        )}

        {isSpeaking && (
          <button
            type="button"
            className="voice-trigger-btn is-speaking"
            aria-label="停止语音播报"
            aria-pressed="true"
            disabled={disabled}
            onClick={onStop ?? onCancel}
          >
            <Volume2 size={15} aria-hidden="true" />
          </button>
        )}

        {isError && (
          <button
            type="button"
            className="voice-trigger-btn is-error"
            aria-label="语音输入不可用"
            disabled={disabled || !onRetry}
            onClick={onRetry}
          >
            <MicOff size={14} aria-hidden="true" />
          </button>
        )}

        {state !== 'idle' && (
          <div
            className="voice-status"
            role={isError ? 'alert' : 'status'}
            aria-live={isError ? 'assertive' : 'polite'}
          >
            {isError && <AlertCircle size={12} aria-hidden="true" />}
            <span>{statusText}</span>
            {isListening && transcriptPreview && (
              <span className="voice-transcript">{transcriptPreview}</span>
            )}
          </div>
        )}

        {isError && onRetry && (
          <button
            type="button"
            className="voice-mini-btn"
            aria-label="重试语音输入"
            disabled={disabled}
            onClick={onRetry}
          >
            <RotateCcw size={11} aria-hidden="true" />
            重试
          </button>
        )}

        {(isListening || isError || isSpeaking) && onCancel && (
          <button
            type="button"
            className="voice-mini-btn"
            aria-label="取消语音交互"
            disabled={disabled}
            onClick={onCancel}
          >
            <X size={11} aria-hidden="true" />
            取消
          </button>
        )}
      </div>
    </div>
  );
}
