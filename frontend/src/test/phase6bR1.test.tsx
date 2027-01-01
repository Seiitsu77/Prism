import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import r1CasesBundle from './fixtures/phase6bR1Cases.json';
import { Phase6bPreview } from '../dev/phase6b/Phase6bPreview';
import { selectTrialFixture } from '../dev/phase6b/fixtures';
import type {
  Phase6bFilmCode,
  Phase6bLocale,
  Phase6bRenderTrialOutput,
  Phase6bTrialState,
} from '../dev/phase6b/types';

interface R1Case {
  state: Phase6bTrialState;
  locale: Phase6bLocale;
  view: Phase6bRenderTrialOutput;
}

const R1_CASES = r1CasesBundle.cases as R1Case[];

function stateKey(state: Phase6bTrialState, locale: Phase6bLocale): string {
  return [
    locale,
    state.liked.join(','),
    String(state.max_minutes),
    String(state.taste),
    String(state.tonight),
    String(state.evidence),
  ].join('|');
}

const R1_MAP = new Map<string, R1Case>(
  R1_CASES.map((entry) => [stateKey(entry.state, entry.locale), entry]),
);

const injectedResolveTrial = (
  state: Phase6bTrialState,
  locale: Phase6bLocale,
): Phase6bRenderTrialOutput => {
  const match = R1_MAP.get(stateKey(state, locale));
  if (!match) {
    throw new Error(`Missing R1 ground-truth case for ${stateKey(state, locale)}`);
  }
  return match.view;
};

function readDisplayedOrder(): Phase6bFilmCode[] {
  if (screen.queryByTestId('p6b-empty-state')) return [];
  const codes: Phase6bFilmCode[] = [];
  const lead = screen.queryByTestId('p6b-lead-card');
  if (lead?.dataset.filmCode) codes.push(lead.dataset.filmCode as Phase6bFilmCode);
  const alt = screen.queryByTestId('p6b-alt-card');
  if (alt?.dataset.filmCode) codes.push(alt.dataset.filmCode as Phase6bFilmCode);
  const more = screen.queryByTestId('p6b-more-list');
  if (more) {
    for (const item of within(more).getAllByRole('listitem')) {
      const testid = item.getAttribute('data-testid') ?? '';
      if (testid.startsWith('p6b-more-')) {
        codes.push(testid.replace('p6b-more-', '') as Phase6bFilmCode);
      }
    }
  }
  return codes;
}

function assertMatchesStateSemantics(
  entry: R1Case,
  output: Phase6bRenderTrialOutput,
  mode: 'built-in' | 'injected',
) {
  const { state, locale, view } = entry;
  const hasLike = state.liked.includes('f2');
  expect(output.order, `${mode} order mismatch for ${stateKey(state, locale)}`).toEqual(view.order);
  expect(output.lead, `${mode} lead mismatch for ${stateKey(state, locale)}`).toBe(view.lead);
  expect(output.order).not.toContain('b4');
  expect(output.order).not.toContain('f2');

  if (state.tonight && !state.evidence) {
    expect(output.order).toEqual([]);
    expect(output.lead).toBeNull();
    expect(output.alternative).toBeNull();
    expect(output.basis).toEqual([]);
    return;
  }

  expect(output.alternative).not.toBeNull();
  const combinedBasis = output.basis.map((b) => b.text).join(' ');
  const combinedAll = [output.reply, output.alternative ?? '', combinedBasis].join(' ');

  if (!hasLike) {
    expect(combinedAll).not.toMatch(/独立喜欢仍保留|独立喜欢记录保留|独立喜欢已保留|Like stays saved|Like remains saved|liked.*Tide Archive/i);
    expect(combinedAll).not.toMatch(/更匹配|more closely matched/i);
    if (!state.tonight) {
      expect(output.order).toEqual(['b5', 'b2', 'b3', 'b1']);
      expect(output.lead).toBe('b5');
      // Must not guess Fog Station's plot or pacing.
      expect(combinedAll).not.toMatch(/雾站.{0,12}(开场|节奏偏快|节奏偏慢|伏笔回收)/);
      expect(combinedAll).not.toMatch(/Fog Station.{0,24}(fast opening|slow opening|payoff)/i);
      // Must state order does not indicate preference strength.
      expect(combinedAll).toMatch(/不代表高下|不代表偏好强弱|order does not say|doesn’t say which|doesn't say which|neither is ahead|order doesn’t indicate/i);
    }
  }

  if (!state.evidence) {
    expect(combinedAll).not.toMatch(/两声杂音|送错的邮车|错位的页码|two faint noises|misrouted mail truck|misplaced page numbers/i);
    // Must not falsely assert the user actively relaxed tonight's rule inside generic state view.
    expect(combinedAll).not.toMatch(/你已亲自取消|你已主动取消|主动取消|You relaxed tonight|relaxed by you/i);
  }
}

describe('Prism Phase 6B · R1 — Separate Like, taste confirmation, and ranking usage', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('matches all 32 states (16 × 2 locales) in order, lead, and state semantics for built-in and injected modes', () => {
    expect(R1_CASES).toHaveLength(32);

    for (const entry of R1_CASES) {
      const builtIn = selectTrialFixture(entry.state, entry.locale);
      assertMatchesStateSemantics(entry, builtIn.output, 'built-in');
      assertMatchesStateSemantics(entry, entry.view, 'injected');
    }
  });

  for (const mode of ['built-in', 'injected'] as const) {
    for (const locale of ['zh-CN', 'en'] as const) {
      it(`[${mode} · ${locale}] separates Like removal, confirmed taste, and ranking usage across the full action chain`, async () => {
        const isEn = locale === 'en';
        const user = userEvent.setup();
        render(
          <Phase6bPreview
            resolveTrial={mode === 'injected' ? injectedResolveTrial : undefined}
          />,
        );

        if (isEn) {
          await user.click(screen.getByTestId('p6b-locale-toggle'));
        }

        const root = screen.getByTestId('phase6b-preview');

        // 1. S0 -> confirm tonight -> confirm taste -> lead is A Beat Missing (b3)
        await user.click(screen.getByTestId('p6b-toggle-tonight'));
        await user.click(screen.getByTestId('p6b-toggle-taste'));
        expect(screen.getByTestId('p6b-toggle-tonight')).toHaveAttribute('aria-pressed', 'true');
        expect(screen.getByTestId('p6b-toggle-taste')).toHaveAttribute('aria-pressed', 'true');
        expect(screen.getByTestId('p6b-like-f2-btn')).toHaveAttribute('aria-pressed', 'true');
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent(
          isEn ? 'A Beat Missing' : '失拍一秒',
        );

        // 2. Unlike Tide Archive (f2) ONLY: taste aria-pressed MUST stay true, transition MUST NOT claim taste was withdrawn!
        await user.click(screen.getByTestId('p6b-like-f2-btn'));
        expect(screen.getByTestId('p6b-like-f2-btn')).toHaveAttribute('aria-pressed', 'false');
        expect(screen.getByTestId('p6b-toggle-taste')).toHaveAttribute('aria-pressed', 'true');
        expect(screen.getByTestId('p6b-toggle-tonight')).toHaveAttribute('aria-pressed', 'true');
        expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
        expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent(
          isEn ? 'Midnight Dispatch' : '零点急件',
        );

        const afterUnlikeNotice = screen.getByTestId('p6b-transition-reason').textContent ?? '';
        expect(afterUnlikeNotice).not.toMatch(/已撤回|Withdrew/i);
        expect(afterUnlikeNotice).toMatch(/仍保持确认|remains confirmed/i);
        expect(afterUnlikeNotice).toMatch(/没有使用|没有用它|isn’t used|not used/i);

        // Explicit 3-state status pills must distinguish confirmed vs active Like vs used in ranking.
        expect(root).toHaveAttribute('data-like-active', 'false');
        expect(root).toHaveAttribute('data-taste-confirmed', 'true');
        expect(root).toHaveAttribute('data-taste-used', 'false');
        expect(screen.getByTestId('p6b-state-like')).toHaveTextContent(
          isEn ? 'Like: Removed' : '独立喜欢：已取消',
        );
        expect(screen.getByTestId('p6b-state-taste')).toHaveTextContent(
          isEn ? 'Note pref: Confirmed' : '短评偏好：已确认',
        );
        expect(screen.getByTestId('p6b-state-taste-used')).toHaveTextContent(
          isEn ? 'Unused (no active Like)' : '未使用（无有效喜欢）',
        );

        // Open Basis while unliked & tonight active: must reflect no Like and unused taste.
        await user.click(screen.getByTestId('p6b-basis-toggle'));
        const tonightUnlikedBasis = screen.getByTestId('p6b-basis-panel').textContent ?? '';
        expect(tonightUnlikedBasis).not.toMatch(/独立喜欢仍保留|Like stays saved|Like remains saved/i);
        expect(tonightUnlikedBasis).toMatch(/没有可以参考的喜欢|No active Like|not placed here because of a like\.\s*There is none/i);
        await user.click(screen.getByTestId('p6b-basis-toggle'));

        // Switch locale temporarily to confirm transition reason re-localizes cleanly (zero stale language).
        await user.click(screen.getByTestId('p6b-locale-toggle'));
        expect(screen.getByTestId('p6b-transition-reason').textContent ?? '').toMatch(
          isEn ? /仍保持确认/ : /remains confirmed/i,
        );
        await user.click(screen.getByTestId('p6b-locale-toggle'));

        // 3. Relax tonight (no Like, no tonight, taste confirmed, evidence true) -> MUST be ['b5', 'b2', 'b3', 'b1']!
        await user.click(screen.getByTestId('p6b-toggle-tonight'));
        expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);
        expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent(
          isEn ? 'Fog Station' : '雾站',
        );
        expect(screen.getByTestId('p6b-alt-title')).toHaveTextContent(
          isEn ? 'Midnight Dispatch' : '零点急件',
        );
        expect(screen.queryByTestId('p6b-lead-premise')).toBeNull();
        expect(screen.queryByTestId('p6b-pacing-b5')).toBeNull();
        expect(screen.queryByTestId('p6b-narrative-b5')).toBeNull();
        expect(screen.getByTestId('p6b-advisor-current-reply').textContent ?? '').not.toMatch(
          /独立喜欢仍保留|Like remains saved|Like stays saved/i,
        );

        // 4. Revoke evidence while unliked & !tonight -> open Basis -> MUST NOT say Like remains saved, MUST NOT say user actively relaxed!
        await user.click(screen.getByTestId('p6b-sim-revoke-btn'));
        expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);
        const revokeNotice = screen.getByTestId('p6b-transition-reason').textContent ?? '';
        expect(revokeNotice).not.toMatch(/你已主动取消|你已亲自取消|You relaxed tonight/i);

        await user.click(screen.getByTestId('p6b-basis-toggle'));
        const basisText = screen.getByTestId('p6b-basis-panel').textContent ?? '';
        expect(basisText).not.toMatch(/独立喜欢仍保留|Like remains saved|Like stays saved/i);
        expect(basisText).not.toMatch(/你已主动取消|你已亲自取消|relaxed by you/i);
        expect(screen.queryByTestId('p6b-basis-content')).toBeNull();
        expect(document.body.textContent).not.toMatch(/两声杂音|送错的邮车|错位的页码|two faint noises|misrouted mail truck|misplaced page numbers/i);

        // 5. Restore evidence, re-confirm tonight, re-like f2 -> MUST NOT claim user re-confirmed taste!
        await user.click(screen.getByTestId('p6b-sim-restore-btn'));
        await user.click(screen.getByTestId('p6b-toggle-tonight'));
        expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
        await user.click(screen.getByTestId('p6b-like-f2-btn'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        expect(root).toHaveAttribute('data-like-active', 'true');
        expect(root).toHaveAttribute('data-taste-confirmed', 'true');
        expect(root).toHaveAttribute('data-taste-used', 'true');
        const reLikeNotice = screen.getByTestId('p6b-transition-reason').textContent ?? '';
        expect(reLikeNotice).not.toMatch(/因为你确认了“喜欢伏笔回收”|because you confirmed “Enjoys/i);
        expect(reLikeNotice).toMatch(/重新喜欢|Re-liked/i);

        // 6. Now truly withdraw taste -> notice MUST say withdrew taste!
        await user.click(screen.getByTestId('p6b-toggle-taste'));
        expect(screen.getByTestId('p6b-toggle-taste')).toHaveAttribute('aria-pressed', 'false');
        expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
        const withdrawNotice = screen.getByTestId('p6b-transition-reason').textContent ?? '';
        expect(withdrawNotice).toMatch(/已撤回|Withdrew/i);

        // 7. Re-confirm taste, clear derived preferences, simulate expiry
        await user.click(screen.getByTestId('p6b-toggle-taste'));
        await user.click(screen.getByTestId('p6b-clear-derived-btn'));
        expect(screen.getByTestId('p6b-toggle-taste')).toHaveAttribute('aria-pressed', 'false');
        expect(screen.getByTestId('p6b-toggle-tonight')).toHaveAttribute('aria-pressed', 'false');
        expect(screen.getByTestId('p6b-like-f2-btn')).toHaveAttribute('aria-pressed', 'true');
        expect(readDisplayedOrder()).toEqual(['b1', 'b2', 'b3', 'b5']);

        await user.click(screen.getByTestId('p6b-toggle-taste'));
        await user.click(screen.getByTestId('p6b-sim-expiry-btn'));
        expect(screen.getByTestId('p6b-toggle-taste')).toHaveAttribute('aria-pressed', 'false');
        expect(screen.getByTestId('p6b-like-f2-btn')).toHaveAttribute('aria-pressed', 'true');
        expect(readDisplayedOrder()).toEqual(['b1', 'b2', 'b3', 'b5']);
      });

      it(`[${mode} · ${locale}] unliking f2 directly from S0 switches cleanly to Fog Station first without claiming Like is active`, async () => {
        const isEn = locale === 'en';
        const user = userEvent.setup();
        render(
          <Phase6bPreview
            resolveTrial={mode === 'injected' ? injectedResolveTrial : undefined}
          />,
        );

        if (isEn) {
          await user.click(screen.getByTestId('p6b-locale-toggle'));
        }

        expect(readDisplayedOrder()).toEqual(['b1', 'b2', 'b3', 'b5']);
        await user.click(screen.getByTestId('p6b-like-f2-btn'));
        expect(screen.getByTestId('p6b-like-f2-btn')).toHaveAttribute('aria-pressed', 'false');
        expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);
        expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent(
          isEn ? 'Fog Station' : '雾站',
        );
        expect(screen.getByTestId('p6b-alt-title')).toHaveTextContent(
          isEn ? 'Midnight Dispatch' : '零点急件',
        );
        await user.click(screen.getByTestId('p6b-basis-toggle'));
        const allText = [
          screen.getByTestId('p6b-advisor-current-reply').textContent ?? '',
          screen.getByTestId('p6b-basis-panel').textContent ?? '',
          screen.getByTestId('p6b-transition-reason').textContent ?? '',
        ].join(' ');
        expect(allText).not.toMatch(/独立喜欢仍保留|独立喜欢记录保留|Like stays saved|Like remains saved/i);
        expect(allText).not.toMatch(/依据[^。；\n]*《潮汐档案》[^。；\n]*排序|placed here because of[^.\n]*Tide Archive|ranked using[^.\n]*Tide Archive/i);
      });
    }
  }

  it('never claims the user actively relaxed tonight when jumping S4 -> S5 or revoking evidence directly in S3', async () => {
    const user = userEvent.setup();
    render(<Phase6bPreview />);

    await user.click(screen.getByTestId('p6b-jump-S3'));
    await user.click(screen.getByTestId('p6b-sim-revoke-btn'));
    expect(screen.getByTestId('p6b-empty-state')).toBeInTheDocument();
    expect(screen.getByTestId('p6b-transition-reason').textContent ?? '').toMatch(/未自动放宽/);
    expect(screen.getByTestId('p6b-transition-reason').textContent ?? '').toMatch(/仍保持确认/);

    await user.click(screen.getByTestId('p6b-jump-S5'));
    expect(screen.queryByTestId('p6b-transition-reason')).toBeNull();
    expect(screen.getByTestId('p6b-advisor-current-reply').textContent ?? '').not.toMatch(
      /你已亲自取消|你已主动取消/,
    );
    expect(screen.getByTestId('p6b-state-like')).toHaveTextContent('独立喜欢：保留');
    expect(screen.getByTestId('p6b-state-taste')).toHaveTextContent('短评偏好：已确认');
    expect(screen.getByTestId('p6b-state-taste-used')).toHaveTextContent('未使用（已撤权）');
  });
});
