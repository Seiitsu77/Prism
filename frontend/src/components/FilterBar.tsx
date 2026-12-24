import { useState } from 'react';
import { ChevronDown, ChevronUp, Clock, Layers, Tag, X } from 'lucide-react';
import type { Filters } from '../types/contract';
import { getProminentThemes, getSecondaryThemes } from '../constants/catalog';
import { useI18n } from '../i18n/I18nContext';
import { translateTheme } from '../i18n/messages';

interface FilterBarProps {
  filters: Filters;
  busy: boolean;
  onUpdateFilters: (next: Filters) => void;
}

const ANIME_EPISODE_LIMITS: Array<{ value: number | null }> = [
  { value: 12 },
  { value: 24 },
  { value: null },
];

const MOVIE_MINUTE_LIMITS: Array<{ value: number | null }> = [
  { value: 90 },
  { value: 120 },
  { value: 150 },
  { value: null },
];

export function FilterBar({ filters, busy, onUpdateFilters }: FilterBarProps) {
  const { locale, t } = useI18n();
  const [expanded, setExpanded] = useState(false);

  const isMovie = filters.domain === 'movie';
  const prominentThemes = getProminentThemes(filters.domain);
  const secondaryThemes = getSecondaryThemes(filters.domain);
  const knownThemes = new Set([...prominentThemes, ...secondaryThemes]);

  const visibleSecondary = expanded
    ? secondaryThemes
    : secondaryThemes.filter((theme) => filters.themes.includes(theme));
  const activeCustomThemes = filters.themes.filter((theme) => !knownThemes.has(theme));
  const hiddenCount = secondaryThemes.length - visibleSecondary.length;

  // Toggle using original backend Chinese key; translate ONLY the visible label.
  const toggleTheme = (theme: string) => {
    const exists = filters.themes.includes(theme);
    const nextThemes = exists
      ? filters.themes.filter((tItem) => tItem !== theme)
      : [...filters.themes, theme];
    onUpdateFilters({
      ...filters,
      themes: nextThemes,
    });
  };

  const setMaxEpisodes = (value: number | null) => {
    const next: Filters = {
      domain: 'anime',
      themes: [...filters.themes],
    };
    if (value !== null) {
      next.max_episodes = value;
    }
    onUpdateFilters(next);
  };

  const setMaxMinutes = (value: number | null) => {
    const next: Filters = {
      domain: 'movie',
      themes: [...filters.themes],
    };
    if (value !== null) {
      next.max_minutes = value;
    }
    onUpdateFilters(next);
  };

  const hasActiveFilters =
    filters.themes.length > 0 ||
    (filters.domain === 'anime' && filters.max_episodes != null) ||
    (filters.domain === 'movie' && filters.max_minutes != null);

  return (
    <section
      className="filter-studio filter-studio--stack"
      aria-label={isMovie ? t.filters.movieAria : t.filters.animeAria}
    >
      <div className="filter-row">
        <div
          className="filter-group"
          role="group"
          aria-label={isMovie ? t.filters.movieGenresAria : t.filters.animeThemesAria}
        >
          <span className="filter-label">
            <Tag size={12} aria-hidden="true" />
            {isMovie ? t.filters.movieThemeLabel : t.filters.animeThemeLabel}
          </span>

          {[...prominentThemes, ...visibleSecondary, ...activeCustomThemes].map((theme) => {
            const selected = filters.themes.includes(theme);
            return (
              <button
                key={theme}
                type="button"
                disabled={busy}
                className={`filter-chip ${selected ? 'is-selected' : ''}`}
                aria-pressed={selected}
                data-testid={`filter-chip-${theme}`}
                onClick={() => toggleTheme(theme)}
              >
                {translateTheme(theme, locale)}
              </button>
            );
          })}

          {secondaryThemes.length > 0 && (
            <button
              type="button"
              className="filter-expand-btn"
              aria-expanded={expanded}
              data-testid="filter-expand-themes"
              onClick={() => setExpanded((prev) => !prev)}
            >
              {expanded ? (
                <>
                  <ChevronUp size={12} aria-hidden="true" />
                  <span>{t.filters.collapse}</span>
                </>
              ) : (
                <>
                  <ChevronDown size={12} aria-hidden="true" />
                  <span>
                    {t.filters.more}
                    {hiddenCount > 0 ? ` (${hiddenCount})` : ''}
                  </span>
                </>
              )}
            </button>
          )}
        </div>
      </div>

      <div className="filter-row filter-row--bottom">
        <div className="filter-group">
          {filters.domain === 'anime' ? (
            <>
              <span className="filter-label" data-testid="episode-filter-label">
                <Layers size={12} aria-hidden="true" />
                {t.filters.episodeLimit}
              </span>
              {ANIME_EPISODE_LIMITS.map((opt) => {
                const current = filters.max_episodes ?? null;
                const selected = current === opt.value;
                const label =
                  opt.value === null
                    ? t.filters.anyEpisodes
                    : locale === 'en'
                      ? `≤ ${opt.value} eps`
                      : `≤ ${opt.value} 集`;
                return (
                  <button
                    key={String(opt.value)}
                    type="button"
                    disabled={busy}
                    className={`filter-chip ${selected ? 'is-selected' : ''}`}
                    aria-pressed={selected}
                    onClick={() => setMaxEpisodes(opt.value)}
                  >
                    {label}
                  </button>
                );
              })}
            </>
          ) : (
            <>
              <span className="filter-label" data-testid="minute-filter-label">
                <Clock size={12} aria-hidden="true" />
                {t.filters.minuteLimit}
              </span>
              {MOVIE_MINUTE_LIMITS.map((opt) => {
                const current = filters.max_minutes ?? null;
                const selected = current === opt.value;
                const label =
                  opt.value === null
                    ? t.filters.anyMinutes
                    : locale === 'en'
                      ? `≤ ${opt.value} min`
                      : `≤ ${opt.value} 分钟`;
                return (
                  <button
                    key={String(opt.value)}
                    type="button"
                    disabled={busy}
                    className={`filter-chip ${selected ? 'is-selected' : ''}`}
                    aria-pressed={selected}
                    onClick={() => setMaxMinutes(opt.value)}
                  >
                    {label}
                  </button>
                );
              })}
            </>
          )}
        </div>

        <div className="filter-row-right">
          <span className="filter-match-hint" data-testid="filter-match-hint">
            {t.filters.matchAnyHint}
            {filters.themes.length > 0
              ? locale === 'en'
                ? ` (${filters.themes.length} selected)`
                : `（已选 ${filters.themes.length} 项）`
              : ''}
          </span>

          {hasActiveFilters && (
            <button
              type="button"
              disabled={busy}
              className="icon-btn"
              data-testid="filter-clear-all"
              onClick={() => onUpdateFilters({ domain: filters.domain, themes: [] })}
            >
              <X size={12} aria-hidden="true" />
              {t.filters.clearAll}
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
