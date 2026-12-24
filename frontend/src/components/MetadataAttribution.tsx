import { Info } from 'lucide-react';
import type { MediaPresentationMetadata } from '../types/presentation';
import { useI18n } from '../i18n/I18nContext';

interface MetadataAttributionProps {
  metadata: MediaPresentationMetadata | null;
  compact?: boolean;
}

/**
 * Reusable metadata source attribution badge/note.
 * Displays attribution ONLY when an explicit metadata provider supplies source metadata.
 * Never fabricates provider attribution in HTTP mode.
 */
export function MetadataAttribution({ metadata, compact = false }: MetadataAttributionProps) {
  const { locale, t } = useI18n();
  const source = metadata?.metadata_source?.trim();
  const detail = metadata?.metadata_attribution?.trim();

  if (!source && !detail) {
    return null;
  }

  const sep = locale === 'en' ? ': ' : '：';

  if (compact) {
    return (
      <span
        className="metadata-attribution-pill"
        title={detail || source || undefined}
        data-testid="metadata-attribution"
      >
        <Info size={10} aria-hidden="true" />
        <span>
          {t.detail.sourceLabel}
          {sep}
          {source || detail}
        </span>
      </span>
    );
  }

  return (
    <p className="metadata-attribution-note" data-testid="metadata-attribution">
      <Info size={12} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
      <span>
        {source && (
          <strong>
            {t.detail.sourceLabel}
            {sep}
            {source}
          </strong>
        )}
        {source && detail ? ' · ' : ''}
        {detail}
      </span>
    </p>
  );
}
