import { useId, useRef } from 'react';
import { Calendar, CheckCircle2, Clock, Layers, Play, Sparkles, X } from 'lucide-react';
import type { Domain, Item } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import { getDomainLabel } from '../presentation/domainRegistry';
import {
  resolveDisplayTitles,
  resolveRuntimeMinutes,
  uniqueTags,
} from '../presentation/mediaMetadata';
import { useDialogA11y } from '../hooks/useDialogA11y';
import { ItemArtwork } from './ItemArtwork';
import { MetadataAttribution } from './MetadataAttribution';

interface ChooseThisDialogProps {
  item: Item | null;
  domain: Domain;
  metadata: MediaPresentationMetadata | null;
  isAlreadyChosen: boolean;
  onConfirm: (item: Item, domain: Domain) => void;
  onClearSelection: () => void;
  onClose: () => void;
}

/**
 * Lightweight, local-only final selection confirmation dialog ("就看这个" / "Choose this").
 * Reduces decision fatigue without creating unsupported backend events or claiming persistence.
 */
export function ChooseThisDialog({
  item,
  domain,
  metadata,
  isAlreadyChosen,
  onConfirm,
  onClearSelection,
  onClose,
}: ChooseThisDialogProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const confirmBtnRef = useRef<HTMLButtonElement>(null);

  useDialogA11y(
    item !== null,
    onClose,
    dialogRef,
    confirmBtnRef,
    item ? `[data-testid="choose-btn-${item.item_key}"]` : undefined,
  );

  if (!item) return null;

  const isAnime = domain === 'anime';
  const { primaryTitle, originalTitle } = resolveDisplayTitles(item, metadata);
  const runtimeMinutes = resolveRuntimeMinutes(item, metadata);
  const genres = uniqueTags(metadata?.genres);
  const evidence = uniqueTags(item.evidence);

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
        className="choose-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        data-domain={domain}
        data-testid="choose-this-dialog"
      >
        <div className="choose-dialog-head">
          <span className="choose-eyebrow">
            <Play size={11} fill="currentColor" aria-hidden="true" />
            <span>就看这个 · 本次决定确认</span>
          </span>
          <button
            type="button"
            className="icon-btn"
            aria-label="返回继续浏览"
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>

        <div className="choose-preview">
          <div className="choose-artwork">
            <ItemArtwork
              posterUrl={metadata?.poster_url}
              posterAlt={metadata?.poster_alt}
              posterKind={metadata?.poster_kind}
              domain={domain}
              title={primaryTitle}
              tags={uniqueTags(genres, evidence)}
              releaseYear={metadata?.release_year ?? null}
              runtimeMinutes={!isAnime ? runtimeMinutes : null}
              compact
            />
          </div>

          <div className="choose-copy">
            <div className="choose-domain-pill">{getDomainLabel(domain)}</div>
            <h2 id={titleId} className="choose-title">
              {primaryTitle}
            </h2>
            {originalTitle && <p className="choose-original-title">{originalTitle}</p>}

            <div className="choose-facts">
              {metadata?.release_year && (
                <span className="mono-num">
                  <Calendar size={12} aria-hidden="true" />
                  {metadata.release_year}
                </span>
              )}
              {isAnime && item.episodes != null && (
                <span className="mono-num">
                  <Layers size={12} aria-hidden="true" />
                  全 {item.episodes} 集
                </span>
              )}
              {!isAnime && runtimeMinutes != null && (
                <span className="mono-num">
                  <Clock size={12} aria-hidden="true" />
                  {runtimeMinutes} 分钟
                </span>
              )}
            </div>

            {genres.length > 0 && (
              <div className="choose-tags" aria-label="类型">
                {genres.slice(0, 4).map((g) => (
                  <span key={g} className="meta-tag">
                    {g}
                  </span>
                ))}
              </div>
            )}

            {evidence.length > 0 && (
              <div className="choose-evidence">
                <Sparkles size={11} aria-hidden="true" />
                <span>依据：{evidence.join('、')}</span>
              </div>
            )}
          </div>
        </div>

        <p className="choose-local-note" data-testid="choose-local-note">
          本次选择仅保存在<strong>当前页面内存</strong>中，不会写入服务端记录或上传任何统计数据。
          与「喜欢」「收藏」「看过」相互独立。
        </p>

        <MetadataAttribution metadata={metadata} compact />

        <div className="choose-actions">
          <button
            ref={confirmBtnRef}
            type="button"
            className="choose-confirm-btn"
            data-testid="choose-confirm-btn"
            onClick={() => onConfirm(item, domain)}
          >
            <CheckCircle2 size={15} aria-hidden="true" />
            <span>{isAlreadyChosen ? '保持这个选择' : '确定就看这部'}</span>
          </button>

          {isAlreadyChosen && (
            <button
              type="button"
              className="icon-btn"
              data-testid="choose-clear-btn"
              onClick={onClearSelection}
            >
              取消本次选择
            </button>
          )}

          <button
            type="button"
            className="icon-btn"
            data-testid="choose-back-btn"
            onClick={onClose}
          >
            返回继续浏览
          </button>
        </div>
      </div>
    </div>
  );
}
