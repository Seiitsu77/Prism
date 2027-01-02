import { StrictMode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Phase6cPreview } from '../dev/phase6c/Phase6cPreview';
import { lookupPhase6cFixture } from '../dev/phase6c/fixtures';
import type {
  Phase6cFilmCode,
  Phase6cLocale,
  Phase6cRenderTrialOutput,
  Phase6cTrialState,
  Phase6cVariant,
} from '../dev/phase6c/types';

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function readDisplayedOrder(): Phase6cFilmCode[] {
  if (screen.queryByTestId('p6c-empty-state')) return [];
  const codes: Phase6cFilmCode[] = [];
  const lead = screen.queryByTestId('p6c-lead-card');
  if (lead?.dataset.filmCode) codes.push(lead.dataset.filmCode as Phase6cFilmCode);
  const alt = screen.queryByTestId('p6c-alt-card');
  if (alt?.dataset.filmCode) codes.push(alt.dataset.filmCode as Phase6cFilmCode);
  const more = screen.queryByTestId('p6c-more-list');
  if (more) {
    for (const item of within(more).getAllByRole('listitem')) {
      const testid = item.getAttribute('data-testid') ?? '';
      if (testid.startsWith('p6c-more-')) {
        codes.push(testid.replace('p6c-more-', '') as Phase6cFilmCode);
      }
    }
  }
  return codes;
}

describe('Prism Phase 6C · R1 — No stale output on failed refresh & truthful lead-change copy', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  for (const locale of ['zh-CN', 'en'] as const) {
    it(`[async ${locale}] hides stale 0111 output while 0011 is pending or rejected, disables stale follow-ups, and recovers on retry (StrictMode)`, async () => {
      const isEn = locale === 'en';
      const queue: Array<{
        state: Phase6cTrialState;
        locale: Phase6cLocale;
        variant: Phase6cVariant;
        deferred: ReturnType<typeof createDeferred<Phase6cRenderTrialOutput>>;
      }> = [];

      const resolveTrialAsync = (
        state: Phase6cTrialState,
        loc: Phase6cLocale,
        variant: Phase6cVariant,
      ) => {
        const deferred = createDeferred<Phase6cRenderTrialOutput>();
        queue.push({ state, locale: loc, variant, deferred });
        return deferred.promise;
      };

      const resolveAllPending = async () => {
        while (queue.length > 0) {
          const item = queue.shift()!;
          await act(async () => {
            item.deferred.resolve(lookupPhase6cFixture(item.state, item.locale, item.variant));
            await item.deferred.promise;
          });
        }
      };

      const user = userEvent.setup();
      render(
        <StrictMode>
          <Phase6cPreview resolveTrialAsync={resolveTrialAsync} />
        </StrictMode>,
      );

      // Resolve all StrictMode initialization requests
      await resolveAllPending();
      if (isEn) {
        await user.click(screen.getByTestId('p6c-locale-toggle'));
        await resolveAllPending();
      }

      // Move to 0111 (direct -> A Beat Missing first)
      await user.click(screen.getByTestId('p6c-toggle-tonight'));
      await resolveAllPending();
      await user.click(screen.getByTestId('p6c-toggle-taste'));
      await resolveAllPending();
      expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'direct');
      expect(screen.getByTestId('p6c-lead-title')).toHaveTextContent(
        isEn ? 'A Beat Missing' : '失拍一秒',
      );
      await user.click(screen.getByTestId('p6c-prompt-why'));
      expect(screen.getByTestId('p6c-basis-panel')).toBeInTheDocument();

      // Withdraw taste (0111 -> 0011): leave request pending!
      await user.click(screen.getByTestId('p6c-toggle-taste'));
      const pending0011 = queue.shift()!;
      expect(pending0011.state.taste).toBe(false);
      expect(pending0011.state.tonight).toBe(true);

      // While pending: MUST NOT show stale A Beat Missing, direct mode, stale basis, or allow stale "Why this?"
      expect(screen.queryByTestId('p6c-lead-card')).toBeNull();
      expect(screen.queryByTestId('p6c-basis-panel')).toBeNull();
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-taste-confirmed', 'false');
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'none');
      expect(screen.getByTestId('p6c-prompt-why')).toBeDisabled();
      expect(screen.getByTestId('p6c-prompt-alternative')).toBeDisabled();
      expect(screen.getByTestId('p6c-advisor-current-reply').textContent ?? '').not.toMatch(
        /失拍一秒|A Beat Missing/,
      );

      // Reject 0011!
      await act(async () => {
        pending0011.deferred.reject(new Error('Simulated refresh failure'));
        await pending0011.deferred.promise.catch(() => {});
      });

      // On error: MUST show error + Retry (NOT empty-no-match, NOT stale 0111, user state NOT rolled back!)
      expect(screen.getByTestId('p6c-error-state')).toBeInTheDocument();
      expect(screen.getByTestId('p6c-retry-btn')).toBeInTheDocument();
      expect(screen.queryByTestId('p6c-empty-state')).toBeNull();
      expect(screen.queryByTestId('p6c-lead-card')).toBeNull();
      expect(screen.queryByTestId('p6c-basis-panel')).toBeNull();
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-taste-confirmed', 'false');
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-tonight-active', 'true');
      expect(screen.getByTestId('p6c-prompt-why')).toBeDisabled();
      expect(screen.getByTestId('p6c-advisor-current-reply').textContent ?? '').not.toMatch(
        /失拍一秒|A Beat Missing/,
      );

      // Retry -> resolve 0011 cleanly!
      await user.click(screen.getByTestId('p6c-retry-btn'));
      const retry0011 = queue.shift()!;
      expect(retry0011.state).toEqual({
        liked: [],
        max_minutes: 110,
        taste: false,
        tonight: true,
        evidence: true,
      });
      await act(async () => {
        retry0011.deferred.resolve(lookupPhase6cFixture(retry0011.state, retry0011.locale, retry0011.variant));
        await retry0011.deferred.promise;
      });
      expect(screen.queryByTestId('p6c-error-state')).toBeNull();
      expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'none');
      expect(screen.getByTestId('p6c-lead-title')).toHaveTextContent(
        isEn ? 'Midnight Dispatch' : '零点急件',
      );
      expect(screen.getByTestId('p6c-toggle-tonight')).toHaveAttribute('aria-pressed', 'true');
      expect(screen.getByTestId('p6c-prompt-why')).not.toBeDisabled();
      // Transition notice after retry MUST NOT falsely claim "First pick stayed ..."
      expect(screen.queryByTestId('p6c-transition-reason')?.textContent ?? '').not.toMatch(
        /首位仍是|stayed/,
      );
    });

    it(`[async ${locale}] hides stale 1111 reference output while 0111 is pending or rejected, then recovers cleanly on retry`, async () => {
      const isEn = locale === 'en';
      const queue: Array<{
        state: Phase6cTrialState;
        locale: Phase6cLocale;
        variant: Phase6cVariant;
        deferred: ReturnType<typeof createDeferred<Phase6cRenderTrialOutput>>;
      }> = [];

      const resolveTrialAsync = (
        state: Phase6cTrialState,
        loc: Phase6cLocale,
        variant: Phase6cVariant,
      ) => {
        const deferred = createDeferred<Phase6cRenderTrialOutput>();
        queue.push({ state, locale: loc, variant, deferred });
        return deferred.promise;
      };

      const resolveAllPending = async () => {
        while (queue.length > 0) {
          const item = queue.shift()!;
          await act(async () => {
            item.deferred.resolve(lookupPhase6cFixture(item.state, item.locale, item.variant));
            await item.deferred.promise;
          });
        }
      };

      const user = userEvent.setup();
      render(
        <StrictMode>
          <Phase6cPreview resolveTrialAsync={resolveTrialAsync} />
        </StrictMode>,
      );

      await resolveAllPending();
      if (isEn) {
        await user.click(screen.getByTestId('p6c-locale-toggle'));
        await resolveAllPending();
      }

      // Move to 1111 (reference)
      await user.click(screen.getByTestId('p6c-like-f2-btn'));
      await resolveAllPending();
      await user.click(screen.getByTestId('p6c-toggle-tonight'));
      await resolveAllPending();
      await user.click(screen.getByTestId('p6c-toggle-taste'));
      await resolveAllPending();
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'reference');
      await user.click(screen.getByTestId('p6c-basis-toggle'));
      expect(screen.getByTestId('p6c-basis-panel').textContent ?? '').toMatch(
        isEn ? /Tide Archive/ : /潮汐档案/,
      );

      // Unlike f2 (1111 -> 0111): reject latest!
      await user.click(screen.getByTestId('p6c-like-f2-btn'));
      const pending0111 = queue.shift()!;
      expect(screen.queryByTestId('p6c-lead-card')).toBeNull();
      expect(screen.queryByTestId('p6c-basis-panel')).toBeNull();
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'none');

      await act(async () => {
        pending0111.deferred.reject(new Error('Network fail'));
        await pending0111.deferred.promise.catch(() => {});
      });

      expect(screen.getByTestId('p6c-error-state')).toBeInTheDocument();
      expect(screen.queryByTestId('p6c-basis-panel')).toBeNull();
      expect(screen.queryByTestId('p6c-lead-card')).toBeNull();
      expect(screen.getByTestId('p6c-advisor-current-reply').textContent ?? '').not.toMatch(
        /潮汐档案|Tide Archive/,
      );

      // Retry -> recovers 0111 (direct, A Beat Missing, basis does NOT cite Tide Archive!)
      await user.click(screen.getByTestId('p6c-retry-btn'));
      await resolveAllPending();
      expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'direct');
      await user.click(screen.getByTestId('p6c-basis-toggle'));
      expect(screen.getByTestId('p6c-basis-panel').textContent ?? '').not.toMatch(
        /潮汐档案|Tide Archive/,
      );
      expect(screen.getByTestId('p6c-basis-panel').textContent ?? '').toMatch(
        isEn ? /without a Like|no Like/i : /没有使用点赞/,
      );
    });

    it(`[async ${locale}] handles sync throw, A->B->A out-of-order late resolve & reject, and initial load failure`, async () => {
      const queue: Array<{
        seq: number;
        state: Phase6cTrialState;
        locale: Phase6cLocale;
        variant: Phase6cVariant;
        deferred: ReturnType<typeof createDeferred<Phase6cRenderTrialOutput>>;
      }> = [];
      let callCount = 0;
      let throwNext = true;

      const resolveTrialAsync = (
        state: Phase6cTrialState,
        loc: Phase6cLocale,
        variant: Phase6cVariant,
      ) => {
        if (throwNext) {
          throw new Error('Sync throw on initial load');
        }
        const deferred = createDeferred<Phase6cRenderTrialOutput>();
        queue.push({ seq: ++callCount, state, locale: loc, variant, deferred });
        return deferred.promise;
      };

      const user = userEvent.setup();
      render(
        <StrictMode>
          <Phase6cPreview resolveTrialAsync={resolveTrialAsync} />
        </StrictMode>,
      );

      // Initial sync throw shows error + Retry (NOT empty-no-match)
      expect(screen.getByTestId('p6c-error-state')).toBeInTheDocument();
      expect(screen.queryByTestId('p6c-empty-state')).toBeNull();

      // Retry succeeds
      throwNext = false;
      await user.click(screen.getByTestId('p6c-retry-btn'));
      const initReq = queue.shift()!;
      await act(async () => {
        initReq.deferred.resolve(lookupPhase6cFixture(initReq.state, initReq.locale, initReq.variant));
        await initReq.deferred.promise;
      });
      expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);

      // A -> B -> A race: confirm taste (A1), withdraw taste (B), re-confirm taste (A2)
      await user.click(screen.getByTestId('p6c-toggle-taste'));
      const reqA1 = queue.shift()!;
      await user.click(screen.getByTestId('p6c-toggle-taste'));
      const reqB = queue.shift()!;
      await user.click(screen.getByTestId('p6c-toggle-taste'));
      const reqA2 = queue.shift()!;

      // A2 resolves first -> displays 0101 direct ['b3', 'b1', 'b5', 'b2']
      await act(async () => {
        reqA2.deferred.resolve(lookupPhase6cFixture(reqA2.state, reqA2.locale, reqA2.variant));
        await reqA2.deferred.promise;
      });
      expect(readDisplayedOrder()).toEqual(['b3', 'b1', 'b5', 'b2']);
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'direct');

      // Late A1 rejects AND late B resolves -> NEITHER may overwrite A2 or show error!
      await act(async () => {
        reqA1.deferred.reject(new Error('Late A1 failure'));
        await reqA1.deferred.promise.catch(() => {});
        reqB.deferred.resolve(lookupPhase6cFixture(reqB.state, reqB.locale, reqB.variant));
        await reqB.deferred.promise;
      });
      expect(screen.queryByTestId('p6c-error-state')).toBeNull();
      expect(readDisplayedOrder()).toEqual(['b3', 'b1', 'b5', 'b2']);
      expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'direct');

      if (locale === 'en') {
        await user.click(screen.getByTestId('p6c-locale-toggle'));
        const locReq = queue.shift()!;
        await act(async () => {
          locReq.deferred.resolve(lookupPhase6cFixture(locReq.state, locReq.locale, locReq.variant));
          await locReq.deferred.promise;
        });
        expect(screen.getByTestId('p6c-lead-title')).toHaveTextContent('A Beat Missing');
      }
    });
  }

  for (const mode of ['built-in', 'injected'] as const) {
    for (const locale of ['zh-CN', 'en'] as const) {
      it(`[${mode} · ${locale}] reports lead change accurately for 0101 <-> 1101 and unchanged lead only for 0111 <-> 1111`, async () => {
        const isEn = locale === 'en';
        const user = userEvent.setup();
        render(
          <Phase6cPreview
            resolveTrial={
              mode === 'injected'
                ? (s, l, v) => lookupPhase6cFixture(s, l, v)
                : undefined
            }
          />,
        );

        if (isEn) await user.click(screen.getByTestId('p6c-locale-toggle'));

        // 0101 (no tonight limit, taste confirmed) -> b3, b1, b5, b2 (A Beat Missing first)
        await user.click(screen.getByTestId('p6c-toggle-taste'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b1', 'b5', 'b2']);
        expect(screen.getByTestId('p6c-lead-title')).toHaveTextContent(
          isEn ? 'A Beat Missing' : '失拍一秒',
        );

        // 0101 -> 1101: lead CHANGES from A Beat Missing -> Stillwater Index!
        await user.click(screen.getByTestId('p6c-like-f2-btn'));
        expect(readDisplayedOrder()).toEqual(['b1', 'b3', 'b2', 'b5']);
        expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'reference');
        const msg0101To1101 = screen.getByTestId('p6c-transition-reason').textContent ?? '';
        expect(msg0101To1101).not.toMatch(/首位片名未变|首位没变|stayed the same/i);
        expect(msg0101To1101).toMatch(
          isEn
            ? /changed from “A Beat Missing” to “Stillwater Index”/
            : /首位从《失拍一秒》变为《静水索引》/,
        );
        expect(msg0101To1101).not.toMatch(/参考片通道|reference-film channel/i);

        // 1101 -> 0101: lead CHANGES from Stillwater Index -> A Beat Missing!
        await user.click(screen.getByTestId('p6c-like-f2-btn'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b1', 'b5', 'b2']);
        expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'direct');
        const msg1101To0101 = screen.getByTestId('p6c-transition-reason').textContent ?? '';
        expect(msg1101To0101).not.toMatch(/首位片名没变|首位没变|stayed the same/i);
        expect(msg1101To0101).toMatch(
          isEn
            ? /changed from “Stillwater Index” to “A Beat Missing”/
            : /首位从《静水索引》变为《失拍一秒》/,
        );

        // 0111 <-> 1111: lead REALLY stays A Beat Missing both ways!
        await user.click(screen.getByTestId('p6c-toggle-tonight'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        await user.click(screen.getByTestId('p6c-like-f2-btn'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        const msg0111To1111 = screen.getByTestId('p6c-transition-reason').textContent ?? '';
        expect(msg0111To1111).toMatch(
          isEn ? /stayed “A Beat Missing”/ : /首位仍是《失拍一秒》/,
        );

        await user.click(screen.getByTestId('p6c-like-f2-btn'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        const msg1111To0111 = screen.getByTestId('p6c-transition-reason').textContent ?? '';
        expect(msg1111To0111).toMatch(
          isEn ? /stayed “A Beat Missing”/ : /首位仍是《失拍一秒》/,
        );
      });
    }
  }

  it('[async] handles variant switch failure, revoke during error, reset clearing stale error/late resolve, and empty-to-list never claiming unchanged lead', async () => {
    const queue: Array<{
      state: Phase6cTrialState;
      locale: Phase6cLocale;
      variant: Phase6cVariant;
      deferred: ReturnType<typeof createDeferred<Phase6cRenderTrialOutput>>;
    }> = [];

    const resolveTrialAsync = (
      state: Phase6cTrialState,
      loc: Phase6cLocale,
      variant: Phase6cVariant,
    ) => {
      const deferred = createDeferred<Phase6cRenderTrialOutput>();
      queue.push({ state, locale: loc, variant, deferred });
      return deferred.promise;
    };

    const resolveAll = async () => {
      while (queue.length > 0) {
        const item = queue.shift()!;
        await act(async () => {
          item.deferred.resolve(lookupPhase6cFixture(item.state, item.locale, item.variant));
          await item.deferred.promise;
        });
      }
    };

    const user = userEvent.setup();
    render(
      <StrictMode>
        <Phase6cPreview resolveTrialAsync={resolveTrialAsync} />
      </StrictMode>,
    );
    await resolveAll();

    // Go to 0111 direct and record a story-dependent reply + user message
    await user.click(screen.getByTestId('p6c-toggle-tonight'));
    await resolveAll();
    await user.click(screen.getByTestId('p6c-toggle-taste'));
    await resolveAll();
    await user.click(screen.getByTestId('p6c-prompt-why'));
    expect(screen.getByTestId('p6c-history-assistant').textContent ?? '').toMatch(/失拍一秒/);

    // Switch to control -> reject -> error shown, stale direct hidden
    await user.click(screen.getByTestId('p6c-variant-control'));
    const failedControl = queue.shift()!;
    await act(async () => {
      failedControl.deferred.reject(new Error('Variant switch failed'));
      await failedControl.deferred.promise.catch(() => {});
    });
    expect(screen.getByTestId('p6c-error-state')).toBeInTheDocument();
    expect(screen.queryByTestId('p6c-lead-card')).toBeNull();
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-variant', 'control');

    // Revoke story notes while in error state -> scrubs old story assistant message immediately, preserves user message!
    await user.click(screen.getByTestId('p6c-toggle-evidence-btn'));
    const pendingRevoked = queue.shift()!;
    expect(screen.getAllByTestId('p6c-history-redacted')).toHaveLength(1);
    expect(screen.getAllByTestId('p6c-history-user')).toHaveLength(1);
    expect(screen.getByTestId('p6c-transition-reason').textContent ?? '').toMatch(/已撤下剧情与节奏资料/);
    await act(async () => {
      pendingRevoked.deferred.resolve(lookupPhase6cFixture(pendingRevoked.state, pendingRevoked.locale, pendingRevoked.variant));
      await pendingRevoked.deferred.promise;
    });
    expect(screen.getByTestId('p6c-empty-state')).toBeInTheDocument();

    // Relax tonight from empty 0110 -> 0100: MUST NOT claim "首位仍是"
    await user.click(screen.getByTestId('p6c-prompt-relax-tonight'));
    await resolveAll();
    expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);
    expect(screen.getByTestId('p6c-transition-reason').textContent ?? '').not.toMatch(/首位仍是/);

    // Trigger pending request -> reset -> late pre-reset response MUST NOT overwrite reset state!
    await user.click(screen.getByTestId('p6c-toggle-evidence-btn'));
    const preReset = queue.shift()!;
    await user.click(screen.getByTestId('p6c-reset-btn'));
    const postReset = queue.shift()!;
    await act(async () => {
      postReset.deferred.resolve(lookupPhase6cFixture(postReset.state, postReset.locale, postReset.variant));
      await postReset.deferred.promise;
    });
    expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-variant', 'direct');
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-taste-confirmed', 'false');

    await act(async () => {
      preReset.deferred.resolve(lookupPhase6cFixture(preReset.state, preReset.locale, preReset.variant));
      await preReset.deferred.promise;
    });
    expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-taste-confirmed', 'false');
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-variant', 'direct');
  });
});
