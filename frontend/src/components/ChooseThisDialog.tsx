import { useId, useRef } from 'react';
import { Calendar, CheckCircle2, Clock, Layers, Play, X } from 'lucide-react';
import type { Domain, Item } from '../types/contract';
import type { MediaPresentationMetadata } from '../types/presentation';
import {
  displaySecondaryTitle,
  displayTitle,
  type DisplayItem,
} from '../presentation/bilingualTitles';
import { getDomainLabel } from '../presentation/domainRegistry';
import {
  resolveDisplayTitles,
  resolveRuntimeMinutes,
  uniqueTags,
} from '../presentation/mediaMetadata';
import { useI18n } from '../i18n/I18nContext';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';
import { useDialogA11y } from '../hooks/useDialogA11y';
import { ItemArtwork } from './ItemArtwork';
import { MetadataAttribution } from './MetadataAttribution';

interface ChooseThisDialogProps {
  item: Item | null;
  domain: Domain;
  metadata: MediaPresentationMetadata | null;
  displayEntry?: DisplayItem;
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
  displayEntry,
  isAlreadyChosen,
  onConfirm,
  onClearSelection,
  onClose,
}: ChooseThisDialogProps) {
  const { locale, t } = useI18n();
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
  const fallbackTitles = resolveDisplayTitles(item, metadata);
  const hasMatchingDisplayEntry = displayEntry && displayEntry.item_key === item.item_key;
  const isMissingTitle = Boolean(
    hasMatchingDisplayEntry &&
      !displayEntry.title_zh_cn?.trim() &&
      !displayEntry.title_en?.trim(),
  );
  const primaryTitle = hasMatchingDisplayEntry
    ? displayTitle(item, locale, displayEntry)
    : fallbackTitles.primaryTitle;
  const originalTitle = hasMatchingDisplayEntry
    ? displaySecondaryTitle(item, locale, displayEntry)
    : fallbackTitles.originalTitle;
  const effectivePosterUrl =
    (hasMatchingDisplayEntry ? displayEntry.poster_url : null) ?? metadata?.poster_url ?? null;

  const runtimeMinutes = resolveRuntimeMinutes(item, metadata);
  const genres = uniqueTags(metadata?.genres);
  const evidence = uniqueTags(item.evidence);
  const sep = locale === 'en' ? ', ' : '、';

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
            <span>{t.choose.eyebrow}</span>
          </span>
          <button
            type="button"
            className="icon-btn"
            aria-label={t.choose.backAria}
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>

        <div className="choose-preview">
          <div className="choose-artwork">
            <ItemArtwork
              itemKey={item.item_key}
              isMissingTitle={isMissingTitle}
              posterUrl={effectivePosterUrl}
              posterAlt={metadata?.poster_alt}
              posterKind={effectivePosterUrl ? undefined : metadata?.poster_kind}
              domain={domain}
              title={primaryTitle}
              tags={uniqueTags(genres, evidence)}
              releaseYear={metadata?.release_year ?? null}
              runtimeMinutes={!isAnime ? runtimeMinutes : null}
              compact
            />
          </div>

          <div className="choose-copy">
            <div className="choose-domain-pill">{getDomainLabel(domain, locale)}</div>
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
                  {formatEpisodes(item.episodes, locale, true)}
                </span>
              )}
              {!isAnime && runtimeMinutes != null && (
                <span className="mono-num">
                  <Clock size={12} aria-hidden="true" />
                  {formatMinutes(runtimeMinutes, locale)}
                </span>
              )}
            </div>

            {genres.length > 0 && (
              <div className="choose-tags" aria-label={t.filters.movieThemeLabel}>
                {genres.slice(0, 4).map((g) => (
                  <span key={g} className="meta-tag">
                    {translateTheme(g, locale)}
                  </span>
                ))}
              </div>
            )}

            {evidence.length > 0 && (
              <div className="choose-evidence">
                <span>
                  {t.choose.evidencePrefix(
                    evidence.map((e) => translateTheme(e, locale)).join(sep),
                  )}
                </span>
              </div>
            )}
          </div>
        </div>

        <p className="choose-local-note" data-testid="choose-local-note">
          {t.choose.localNote}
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
            <span>{isAlreadyChosen ? t.choose.confirmKeep : t.choose.confirmPick}</span>
          </button>

          {isAlreadyChosen && (
            <button
              type="button"
              className="icon-btn"
              data-testid="choose-clear-btn"
              onClick={onClearSelection}
            >
              {t.choose.clear}
            </button>
          )}

          <button
            type="button"
            className="icon-btn"
            data-testid="choose-back-btn"
            onClick={onClose}
          >
            {t.choose.back}
          </button>
        </div>
      </div>
    </div>
  );
}
