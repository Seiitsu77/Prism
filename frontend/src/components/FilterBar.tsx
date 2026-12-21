import { Clock, Layers, SlidersHorizontal, Tag, X } from 'lucide-react';
import type { Filters } from '../types/contract';
import { AVAILABLE_THEMES } from '../mocks/flowData';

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
      className="filter-studio"
      aria-label={filters.domain === 'anime' ? '动漫筛选项' : '电影筛选项'}
    >
      <div className="filter-group">
        <span className="filter-label">
          <Tag size={12} />
          共享主题
        </span>
        {AVAILABLE_THEMES.map((theme) => {
          const selected = filters.themes.includes(theme);
          return (
            <button
              key={theme}
              type="button"
              disabled={busy}
              className={`filter-chip ${selected ? 'is-selected' : ''}`}
              aria-pressed={selected}
              onClick={() => toggleTheme(theme)}
            >
              {theme}
            </button>
          );
        })}

        <span className="filter-divider" aria-hidden="true" />

        {filters.domain === 'anime' ? (
          <>
            <span className="filter-label" data-testid="episode-filter-label">
              <Layers size={12} />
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
              <Clock size={12} />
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

      <div className="filter-group">
        <span className="filter-label" style={{ opacity: 0.85 }}>
          <SlidersHorizontal size={12} />
          手动切换仅调用 /recommend
        </span>
        {hasActiveFilters && (
          <button
            type="button"
            disabled={busy}
            className="icon-btn"
            onClick={() => onUpdateFilters({ domain: filters.domain, themes: [] })}
          >
            <X size={12} />
            清空
          </button>
        )}
      </div>
    </section>
  );
}
