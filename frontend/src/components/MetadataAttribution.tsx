import { Info } from 'lucide-react';
import type { MediaPresentationMetadata } from '../types/presentation';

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
  const source = metadata?.metadata_source?.trim();
  const detail = metadata?.metadata_attribution?.trim();

  if (!source && !detail) {
    return null;
  }

  if (compact) {
    return (
      <span
        className="metadata-attribution-pill"
        title={detail || source || undefined}
        data-testid="metadata-attribution"
      >
        <Info size={10} aria-hidden="true" />
        <span>信息来源：{source || detail}</span>
      </span>
    );
  }

  return (
    <p className="metadata-attribution-note" data-testid="metadata-attribution">
      <Info size={12} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
      <span>
        {source && <strong>信息来源：{source}</strong>}
        {source && detail ? ' · ' : ''}
        {detail}
      </span>
    </p>
  );
}
