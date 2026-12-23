import { useState } from 'react';
import { ChevronDown, ChevronUp, Clock, Layers, Tag, X } from 'lucide-react';
import type { Filters } from '../types/contract';
import { getProminentThemes, getSecondaryThemes } from '../constants/catalog';

interface FilterBarProps {
  filters: Filters;
  busy: boolean;
  onUpdateFilters: (next: Filters) => void;
}

const ANIME_EPISODE_LIMITS: Array<{ value: number | null; label: string }> = [
  { value: 12, label: '≤ 12 集' },
  { value: 24, label: '≤ 24 集' },
  { value: null, label: '不限集数' },
];

const MOVIE_MINUTE_LIMITS: Array<{ value: number | null; label: string }> = [
  { value: 90, label: '≤ 90 分钟' },
  { value: 120, label: '≤ 120 分钟' },
  { value: 150, label: '≤ 150 分钟' },
  { value: null, label: '不限片长' },
];

export function FilterBar({ filters, busy, onUpdateFilters }: FilterBarProps) {
  const [expanded, setExpanded] = useState(false);

  const isMovie = filters.domain === 'movie';
  const prominentThemes = getProminentThemes(filters.domain);
  const secondaryThemes = getSecondaryThemes(filters.domain);
  const knownThemes = new Set([...prominentThemes, ...secondaryThemes]);

  // Always show any selected secondary term even when collapsed so active filters stay visible.
  const visibleSecondary = expanded
    ? secondaryThemes
    : secondaryThemes.filter((theme) => filters.themes.includes(theme));
  // Safety net: if backend /chat or /session returned a theme outside the current
  // domain's standard chips, still render it as a removable chip (never hide active filters).
  const activeCustomThemes = filters.themes.filter((theme) => !knownThemes.has(theme));
  const hiddenCount = secondaryThemes.length - visibleSecondary.length;

  const toggleTheme = (theme: string) => {
    const exists = filters.themes.includes(theme);
    const nextThemes = exists
      ? filters.themes.filter((t) => t !== theme)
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
      aria-label={isMovie ? '电影筛选项' : '动漫筛选项'}
    >
      <div className="filter-row">
        <div className="filter-group" role="group" aria-label={isMovie ? '类型与主题筛选' : '主题筛选'}>
          <span className="filter-label">
            <Tag size={12} aria-hidden="true" />
            {isMovie ? '类型 / 主题' : '主题'}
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
                {theme}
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
                  <span>收起</span>
                </>
              ) : (
                <>
                  <ChevronDown size={12} aria-hidden="true" />
                  <span>更多{hiddenCount > 0 ? ` (${hiddenCount})` : ''}</span>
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
                集数上限
              </span>
              {ANIME_EPISODE_LIMITS.map((opt) => {
                const current = filters.max_episodes ?? null;
                const selected = current === opt.value;
                return (
                  <button
                    key={opt.label}
                    type="button"
                    disabled={busy}
                    className={`filter-chip ${selected ? 'is-selected' : ''}`}
                    aria-pressed={selected}
                    onClick={() => setMaxEpisodes(opt.value)}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </>
          ) : (
            <>
              <span className="filter-label" data-testid="minute-filter-label">
                <Clock size={12} aria-hidden="true" />
                片长上限
              </span>
              {MOVIE_MINUTE_LIMITS.map((opt) => {
                const current = filters.max_minutes ?? null;
                const selected = current === opt.value;
                return (
                  <button
                    key={opt.label}
                    type="button"
                    disabled={busy}
                    className={`filter-chip ${selected ? 'is-selected' : ''}`}
                    aria-pressed={selected}
                    onClick={() => setMaxMinutes(opt.value)}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </>
          )}
        </div>

        <div className="filter-row-right">
          <span className="filter-match-hint" data-testid="filter-match-hint">
            匹配任意已选主题即可
            {filters.themes.length > 0 ? `（已选 ${filters.themes.length} 项）` : ''}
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
              清空筛选
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
