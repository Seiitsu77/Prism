import type { Locale } from './bilingualTitles';
import type {
  ExplanationEvidenceField,
  ExplanationReason,
  ExplanationResponse,
} from '../types/contract';
import { formatEpisodes, formatMinutes, translateTheme } from '../i18n/messages';

export interface FormattedExplanationLine {
  id: string;
  kind: ExplanationReason['kind'] | 'none';
  label: string;
  text: string;
}

const MAX_CLOSE_YEAR_DIFF = 3;
const MAX_CLOSE_MINUTE_DIFF = 10;

function isValidClosePair(
  values: ReadonlyArray<string | number>,
  maxDiff: number,
): values is [number, number] {
  if (values.length !== 2) return false;
  const a = Number(values[0]);
  const b = Number(values[1]);
  return Number.isFinite(a) && Number.isFinite(b) && Math.abs(a - b) <= maxDiff;
}

function isSubstantivePreferenceField(field: string): boolean {
  return (
    field === 'genres' ||
    field === 'creators' ||
    field === 'studios' ||
    field === 'series' ||
    field === 'labels'
  );
}

function formatPreferenceClauses(
  evidence: readonly ExplanationEvidenceField[],
  locale: Locale,
): string[] {
  const isEn = locale === 'en';
  const sep = isEn ? ', ' : '、';
  const substantiveClauses: string[] = [];
  const proximityClauses: string[] = [];

  for (const ev of evidence) {
    if (ev.field === 'genres' && ev.values.length > 0) {
      const rendered = ev.values.map((v) => translateTheme(String(v), locale)).join(sep);
      substantiveClauses.push(
        isEn ? `shares genres (${rendered})` : `都有${rendered}元素`,
      );
    } else if (ev.field === 'labels' && ev.values.length > 0) {
      const rendered = ev.values.map((v) => translateTheme(String(v), locale)).join(sep);
      substantiveClauses.push(
        isEn ? `shares tags (${rendered})` : `共享标签（${rendered}）`,
      );
    } else if (ev.field === 'creators') {
      // Data carries no role field: NEVER claim "same director".
      substantiveClauses.push(isEn ? 'shares credited creators' : '有共同的主创');
    } else if (ev.field === 'studios') {
      substantiveClauses.push(isEn ? 'shares a studio' : '有共同的制作方');
    } else if (ev.field === 'series') {
      substantiveClauses.push(isEn ? 'part of the same series' : '同属一个系列');
    }
  }

  // Only show release_year (≤3 yrs) and minutes (≤10 min) when paired with substantive evidence.
  const hasSubstantive =
    substantiveClauses.length > 0 ||
    evidence.some((ev) => isSubstantivePreferenceField(ev.field));

  if (hasSubstantive) {
    for (const ev of evidence) {
      if (ev.field === 'release_year' && isValidClosePair(ev.values, MAX_CLOSE_YEAR_DIFF)) {
        proximityClauses.push(
          isEn
            ? `similar year (${ev.values[0]} vs ${ev.values[1]})`
            : `年代接近（${ev.values[0]} / ${ev.values[1]}）`,
        );
      } else if (ev.field === 'minutes' && isValidClosePair(ev.values, MAX_CLOSE_MINUTE_DIFF)) {
        proximityClauses.push(
          isEn
            ? `similar runtime (${ev.values[0]} vs ${ev.values[1]} min)`
            : `片长接近（${ev.values[0]} / ${ev.values[1]} 分钟）`,
        );
      }
    }
  }

  return [...substantiveClauses, ...proximityClauses];
}

function formatFilterClauses(
  evidence: readonly ExplanationEvidenceField[],
  locale: Locale,
): string[] {
  const isEn = locale === 'en';
  const sep = isEn ? ', ' : '、';
  const parts: string[] = [];

  for (const ev of evidence) {
    if (ev.field === 'themes' && ev.values.length > 0) {
      const rendered = ev.values.map((v) => translateTheme(String(v), locale)).join(sep);
      parts.push(isEn ? `Matches themes: ${rendered}` : `命中主题筛选：${rendered}`);
    } else if (ev.field === 'max_minutes' && ev.values.length > 0) {
      const limit = Number(ev.values[0]);
      if (Number.isFinite(limit)) {
        parts.push(
          isEn
            ? `Within ${formatMinutes(limit, locale)} limit`
            : `符合片长上限（≤ ${formatMinutes(limit, locale)}）`,
        );
      }
    } else if (ev.field === 'max_episodes' && ev.values.length > 0) {
      const limit = Number(ev.values[0]);
      if (Number.isFinite(limit)) {
        parts.push(
          isEn
            ? `Within ${formatEpisodes(limit, locale)} limit`
            : `符合集数上限（≤ ${formatEpisodes(limit, locale)}）`,
        );
      }
    } else if (ev.field === 'avoided' && ev.values.length > 0) {
      const rendered = ev.values.map((v) => translateTheme(String(v), locale)).join(sep);
      parts.push(isEn ? `Excludes avoided genres: ${rendered}` : `已避开类型：${rendered}`);
    }
  }
  return parts;
}

function formatExplorationClauses(
  evidence: readonly ExplanationEvidenceField[],
  locale: Locale,
): string[] {
  const isEn = locale === 'en';
  const sep = isEn ? ', ' : '、';
  const parts: string[] = [];

  for (const ev of evidence) {
    if (ev.field === 'genres' && ev.values.length > 0) {
      const rendered = ev.values.map((v) => translateTheme(String(v), locale)).join(sep);
      parts.push(isEn ? `Genres: ${rendered}` : `类型：${rendered}`);
    } else if (ev.field === 'decade' && ev.values.length > 0) {
      const decade = Number(ev.values[0]);
      if (Number.isFinite(decade)) {
        parts.push(isEn ? `${decade}s` : `${decade} 年代`);
      }
    }
  }
  return parts;
}

/**
 * Pure formatter for backend POST /api/v2/explanations responses.
 * Strictly renders verifiable evidence fields without guessing roles or inventing claims.
 */
export function formatExplanationResponse(
  response: ExplanationResponse,
  locale: Locale,
): { personalized: boolean; lines: FormattedExplanationLine[] } {
  const isEn = locale === 'en';
  const lines: FormattedExplanationLine[] = [];
  let hasPersonalizedLine = false;

  if (response.category !== 'none') {
    response.reasons.forEach((reason, idx) => {
      if (reason.kind === 'preference') {
        const clauses = formatPreferenceClauses(reason.evidence, locale);
        if (clauses.length === 0) return;
        const joiner = isEn ? '; ' : '；';
        const refTitle = reason.reference?.title?.trim() || null;
        const text = refTitle
          ? isEn
            ? `Similar to “${refTitle}” you liked: ${clauses.join(joiner)}.`
            : `参考你喜欢的《${refTitle}》：${clauses.join(joiner)}。`
          : isEn
            ? `Related to a title you liked: ${clauses.join(joiner)}.`
            : `参考你明确喜欢的作品：${clauses.join(joiner)}。`;
        lines.push({
          id: `preference-${idx}`,
          kind: 'preference',
          label: isEn ? 'From your like' : '偏好相似',
          text,
        });
        hasPersonalizedLine = true;
      } else if (reason.kind === 'filters') {
        const clauses = formatFilterClauses(reason.evidence, locale);
        if (clauses.length === 0) return;
        lines.push({
          id: `filters-${idx}`,
          kind: 'filters',
          label: isEn ? 'Active filters' : '筛选命中',
          text: clauses.join(isEn ? '; ' : '；') + (isEn ? '.' : '。'),
        });
      } else if (reason.kind === 'exploration') {
        const clauses = formatExplorationClauses(reason.evidence, locale);
        lines.push({
          id: `exploration-${idx}`,
          kind: 'exploration',
          label: isEn ? 'Exploration' : '探索推荐',
          text:
            clauses.length > 0
              ? isEn
                ? `No liked reference yet. Showing catalog pick (${clauses.join(', ')}).`
                : `暂无可参考的喜欢记录，按目录探索展示（${clauses.join(' · ')}）。`
              : isEn
                ? 'No liked reference yet. Showing catalog order without assuming taste.'
                : '暂无可参考的喜欢记录，仅按目录顺序展示，不推断个人偏好。',
        });
      } else if (reason.kind === 'diversity') {
        lines.push({
          id: `diversity-${idx}`,
          kind: 'diversity',
          label: isEn ? 'Diversity' : '多样重排',
          text: isEn
            ? 'Brought forward to add variety across this list.'
            : '为增加片单多样性而排在前面。',
        });
      }
    });
  }

  if (lines.length === 0) {
    lines.push({
      id: 'none',
      kind: 'none',
      label: isEn ? 'Note' : '说明',
      text: isEn
        ? 'Insufficient verifiable evidence for a personalized explanation.'
        : '依据不足，暂不提供个人化理由。',
    });
  }

  return { personalized: hasPersonalizedLine, lines };
}
