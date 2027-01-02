import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import fs from 'node:fs';
import path from 'node:path';
import { Phase6cPreview } from '../dev/phase6c/Phase6cPreview';
import {
  PHASE6C_FIXTURE_TABLE,
  buildPhase6cKey,
  lookupPhase6cFixture,
} from '../dev/phase6c/fixtures';
import type {
  Phase6cFilmCode,
  Phase6cLocale,
  Phase6cPreferenceMode,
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

describe('Prism Phase 6C — Direct confirmed preference preview (/?preview=phase6c)', () => {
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

  it('covers all 64 state × variant × locale combinations with exact orders, modes, JSON round-trip, and zero leaks', () => {
    expect(Object.keys(PHASE6C_FIXTURE_TABLE)).toHaveLength(64);

    const expected: Array<{
      code: string;
      state: Phase6cTrialState;
      control: Phase6cFilmCode[];
      direct: Phase6cFilmCode[];
      controlMode: Phase6cPreferenceMode;
      directMode: Phase6cPreferenceMode;
    }> = [
      {
        code: '0111',
        state: { liked: [], max_minutes: 110, taste: true, tonight: true, evidence: true },
        control: ['b2', 'b3'],
        direct: ['b3', 'b2'],
        controlMode: 'none',
        directMode: 'direct',
      },
      {
        code: '0101',
        state: { liked: [], max_minutes: 110, taste: true, tonight: false, evidence: true },
        control: ['b5', 'b2', 'b3', 'b1'],
        direct: ['b3', 'b1', 'b5', 'b2'],
        controlMode: 'none',
        directMode: 'direct',
      },
      {
        code: '0011',
        state: { liked: [], max_minutes: 110, taste: false, tonight: true, evidence: true },
        control: ['b2', 'b3'],
        direct: ['b2', 'b3'],
        controlMode: 'none',
        directMode: 'none',
      },
      {
        code: '0001',
        state: { liked: [], max_minutes: 110, taste: false, tonight: false, evidence: true },
        control: ['b5', 'b2', 'b3', 'b1'],
        direct: ['b5', 'b2', 'b3', 'b1'],
        controlMode: 'none',
        directMode: 'none',
      },
      {
        code: '0110',
        state: { liked: [], max_minutes: 110, taste: true, tonight: true, evidence: false },
        control: [],
        direct: [],
        controlMode: 'none',
        directMode: 'none',
      },
      {
        code: '0100',
        state: { liked: [], max_minutes: 110, taste: true, tonight: false, evidence: false },
        control: ['b5', 'b2', 'b3', 'b1'],
        direct: ['b5', 'b2', 'b3', 'b1'],
        controlMode: 'none',
        directMode: 'none',
      },
      {
        code: '1111',
        state: { liked: ['f2'], max_minutes: 110, taste: true, tonight: true, evidence: true },
        control: ['b3', 'b2'],
        direct: ['b3', 'b2'],
        controlMode: 'reference',
        directMode: 'reference',
      },
      {
        code: '1101',
        state: { liked: ['f2'], max_minutes: 110, taste: true, tonight: false, evidence: true },
        control: ['b1', 'b3', 'b2', 'b5'],
        direct: ['b1', 'b3', 'b2', 'b5'],
        controlMode: 'reference',
        directMode: 'reference',
      },
    ];

    for (const row of expected) {
      for (const locale of ['zh-CN', 'en'] as const) {
        const ctrl = lookupPhase6cFixture(row.state, locale, 'control');
        const dir = lookupPhase6cFixture(row.state, locale, 'direct');
        expect(ctrl.order, `${row.code} control ${locale}`).toEqual(row.control);
        expect(dir.order, `${row.code} direct ${locale}`).toEqual(row.direct);
        expect(ctrl.preference_mode).toBe(row.controlMode);
        expect(dir.preference_mode).toBe(row.directMode);
      }
    }

    // Verify all 64 entries: JSON-round-trippable, never include b4/f2, only 0111 & 0101 differ between variants, zero leaks.
    let diffCount = 0;
    for (const hasLike of [false, true]) {
      for (const taste of [false, true]) {
        for (const tonight of [false, true]) {
          for (const evidence of [false, true]) {
            const state: Phase6cTrialState = {
              liked: hasLike ? ['f2'] : [],
              max_minutes: 110,
              taste,
              tonight,
              evidence,
            };
            for (const locale of ['zh-CN', 'en'] as const) {
              const ctrl = lookupPhase6cFixture(state, locale, 'control');
              const dir = lookupPhase6cFixture(state, locale, 'direct');
              expect(JSON.parse(JSON.stringify(ctrl))).toEqual(ctrl);
              expect(JSON.parse(JSON.stringify(dir))).toEqual(dir);
              expect(PHASE6C_FIXTURE_TABLE[buildPhase6cKey(state, 'direct', locale)]).toBeDefined();

              if (JSON.stringify(ctrl.order) !== JSON.stringify(dir.order)) {
                diffCount += 1;
                expect(hasLike).toBe(false);
                expect(taste).toBe(true);
                expect(evidence).toBe(true);
              }

              for (const out of [ctrl, dir]) {
                expect(out.order).not.toContain('b4');
                expect(out.order).not.toContain('f2');
                if (out.order.length === 0) {
                  expect(out.lead).toBeNull();
                  expect(out.alternative).toBeNull();
                  expect(out.basis).toEqual([]);
                  expect(out.preference_mode).toBe('none');
                }
                const visible = [out.reply, out.alternative ?? '', ...out.basis.map((b) => b.text)].join(' ');
                expect(visible).not.toMatch(/v3\.|r9\.|manual\.max_minutes|wikipedia|https?:\/\//i);
                expect(visible).not.toMatch(/\d+%/);
              }
            }
          }
        }
      }
    }
    // 2 differing states (0111, 0101) × 2 locales = 4 differing pairs.
    expect(diffCount).toBe(4);
  });

  for (const mode of ['built-in', 'injected'] as const) {
    for (const locale of ['zh-CN', 'en'] as const) {
      it(`[${mode} · ${locale}] runs full chain: 0001 -> 0011 -> 0111 -> control/direct -> 1111 -> 0111 -> withdraw -> revoke -> relax`, async () => {
        const isEn = locale === 'en';
        const fetchSpy = vi.fn(() => Promise.reject(new Error('No network allowed')));
        globalThis.fetch = fetchSpy as unknown as typeof fetch;
        const lsSetSpy = vi.spyOn(Storage.prototype, 'setItem');

        const injectedResolver = (
          state: Phase6cTrialState,
          loc: Phase6cLocale,
          variant: Phase6cVariant,
        ): Phase6cRenderTrialOutput => lookupPhase6cFixture(state, loc, variant);

        const user = userEvent.setup();
        render(
          <Phase6cPreview
            resolveTrial={mode === 'injected' ? injectedResolver : undefined}
          />,
        );

        if (isEn) await user.click(screen.getByTestId('p6c-locale-toggle'));

        const root = screen.getByTestId('phase6c-preview');
        // Initial state: 0001, direct selected, no Like, no confirmations, Compare 6B link present.
        expect(root).toHaveAttribute('data-variant', 'direct');
        expect(root).toHaveAttribute('data-like-active', 'false');
        expect(root).toHaveAttribute('data-taste-confirmed', 'false');
        expect(root).toHaveAttribute('data-tonight-active', 'false');
        expect(root).toHaveAttribute('data-evidence-active', 'true');
        expect(root).toHaveAttribute('data-preference-mode', 'none');
        expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);
        expect(screen.getByTestId('p6c-open-6b-link')).toHaveAttribute('href', '/?preview=phase6b');
        expect(document.querySelectorAll('textarea, input[type="text"], input[type="file"]')).toHaveLength(0);

        // Step 1: 0001 -> 0011 (confirm tonight)
        await user.click(screen.getByTestId('p6c-toggle-tonight'));
        expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
        expect(screen.getByTestId('p6c-lead-title')).toHaveTextContent(
          isEn ? 'Midnight Dispatch' : '零点急件',
        );

        // Step 2: 0011 -> 0111 (confirm taste) -> direct pushes A Beat Missing first!
        await user.click(screen.getByTestId('p6c-toggle-taste'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        expect(root).toHaveAttribute('data-preference-mode', 'direct');
        expect(screen.getByTestId('p6c-lead-title')).toHaveTextContent(
          isEn ? 'A Beat Missing' : '失拍一秒',
        );
        expect(screen.getByTestId('p6c-transition-reason').textContent ?? '').toMatch(
          isEn ? /First pick changed/ : /首位从《零点急件》变为《失拍一秒》/,
        );

        // Step 3: Switch to control (same candidates, order flips to b2, b3, state unchanged!)
        await user.click(screen.getByTestId('p6c-variant-control'));
        expect(root).toHaveAttribute('data-variant', 'control');
        expect(root).toHaveAttribute('data-preference-mode', 'none');
        expect(root).toHaveAttribute('data-taste-confirmed', 'true');
        expect(root).toHaveAttribute('data-tonight-active', 'true');
        expect(root).toHaveAttribute('data-like-active', 'false');
        expect(readDisplayedOrder()).toEqual(['b2', 'b3']);

        // Switch back to direct -> b3, b2 again
        await user.click(screen.getByTestId('p6c-variant-direct'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        expect(root).toHaveAttribute('data-preference-mode', 'direct');

        // Step 4: Like f2 (0111 -> 1111) -> lead stays b3, reason switches to reference film!
        await user.click(screen.getByTestId('p6c-like-f2-btn'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        expect(root).toHaveAttribute('data-preference-mode', 'reference');
        expect(screen.getByTestId('p6c-transition-reason').textContent ?? '').toMatch(
          isEn ? /reference-film channel/i : /参考片通道/,
        );

        // Step 5: Unlike f2 (1111 -> 0111) -> lead stays b3, reason updates from reference to short note!
        await user.click(screen.getByTestId('p6c-like-f2-btn'));
        expect(readDisplayedOrder()).toEqual(['b3', 'b2']);
        expect(root).toHaveAttribute('data-preference-mode', 'direct');
        expect(screen.getByTestId('p6c-transition-reason').textContent ?? '').toMatch(
          isEn ? /from the reference film to your confirmed short-note/i : /由参考片改为你确认过的短评偏好/,
        );

        // Quick prompts: Why (opens basis, no refs leaked) & Another option
        await user.click(screen.getByTestId('p6c-prompt-why'));
        const basis = screen.getByTestId('p6c-basis-panel');
        expect(basis.textContent ?? '').not.toMatch(/v3\.|r9\.|b3\.premise|manual\.max_minutes/);
        expect(basis.textContent ?? '').toMatch(isEn ? /without a Like|no Like/i : /没有使用点赞/);
        await user.click(screen.getByTestId('p6c-prompt-alternative'));

        // Spoiler collapsed by default -> expand -> verify source attribution/revision/license/edit note
        expect(screen.queryByTestId('p6c-spoiler-panel')).toBeNull();
        await user.click(screen.getByTestId('p6c-spoiler-toggle'));
        expect(screen.getByTestId('p6c-spoiler-panel')).toBeInTheDocument();
        expect(screen.getByTestId('p6c-lead-source-details')).toBeInTheDocument();

        // Step 6: Withdraw taste ONLY (0111 -> 0011) -> back to Midnight Dispatch, tonight still ON
        await user.click(screen.getByTestId('p6c-prompt-withdraw-taste'));
        expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
        expect(root).toHaveAttribute('data-taste-confirmed', 'false');
        expect(root).toHaveAttribute('data-tonight-active', 'true');
        expect(root).toHaveAttribute('data-preference-mode', 'none');

        // Step 7: Re-confirm taste (0111) -> pause story notes (0110) -> all excerpts/spoilers/attribution/story replies removed; user messages preserved!
        await user.click(screen.getByTestId('p6c-toggle-taste'));
        await user.click(screen.getByTestId('p6c-prompt-alternative'));
        await user.click(screen.getByTestId('p6c-toggle-evidence-btn'));
        expect(root).toHaveAttribute('data-evidence-active', 'false');
        expect(screen.getByTestId('p6c-empty-state')).toBeInTheDocument();
        expect(screen.queryByTestId('p6c-lead-source-details')).toBeNull();
        expect(screen.queryByTestId('p6c-spoiler-toggle')).toBeNull();
        expect(screen.queryByTestId('p6c-spoiler-panel')).toBeNull();
        expect(screen.queryByTestId('p6c-basis-panel')).toBeNull();
        expect(screen.getAllByTestId('p6c-history-redacted').length).toBeGreaterThanOrEqual(1);
        expect(screen.getAllByTestId('p6c-history-user').length).toBeGreaterThanOrEqual(2);
        expect(document.body.textContent ?? '').not.toMatch(/两声杂音|备用音轨|two faint noises|pre-recorded backup/i);

        // Step 8: Explicit relax tonight (0110 -> 0100) -> baseline list, NO plot/attribution/spoiler, Like NOT auto-restored
        await user.click(screen.getByTestId('p6c-prompt-relax-tonight'));
        expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);
        expect(root).toHaveAttribute('data-like-active', 'false');
        expect(root).toHaveAttribute('data-taste-confirmed', 'true');
        expect(screen.queryByTestId('p6c-lead-premise')).toBeNull();
        expect(screen.queryByTestId('p6c-lead-source-details')).toBeNull();

        expect(fetchSpy).not.toHaveBeenCalled();
        expect(lsSetSpy).not.toHaveBeenCalled();
        expect(window.localStorage.length).toBe(0);
        expect(window.sessionStorage.length).toBe(0);
      });
    }
  }

  it('prevents delayed stale async results from resurrecting after switching variant, withdrawing taste, or pausing story notes', async () => {
    const queue: Array<{
      state: Phase6cTrialState;
      locale: Phase6cLocale;
      variant: Phase6cVariant;
      deferred: ReturnType<typeof createDeferred<Phase6cRenderTrialOutput>>;
    }> = [];

    const resolveTrialAsync = (
      state: Phase6cTrialState,
      locale: Phase6cLocale,
      variant: Phase6cVariant,
    ) => {
      const deferred = createDeferred<Phase6cRenderTrialOutput>();
      queue.push({ state, locale, variant, deferred });
      return deferred.promise;
    };

    const user = userEvent.setup();
    render(<Phase6cPreview resolveTrialAsync={resolveTrialAsync} />);

    // Resolve initial mount (0001, direct)
    await act(async () => {
      queue[0].deferred.resolve(lookupPhase6cFixture(queue[0].state, queue[0].locale, queue[0].variant));
      await queue[0].deferred.promise;
    });
    expect(readDisplayedOrder()).toEqual(['b5', 'b2', 'b3', 'b1']);

    // Race 1: confirm tonight -> confirm taste (0111 direct, DELAYED!) -> switch to control (0111 control, resolves FIRST!)
    await user.click(screen.getByTestId('p6c-toggle-tonight'));
    await act(async () => {
      const last = queue[queue.length - 1];
      last.deferred.resolve(lookupPhase6cFixture(last.state, last.locale, last.variant));
      await last.deferred.promise;
    });

    await user.click(screen.getByTestId('p6c-toggle-taste'));
    const delayedDirect = queue[queue.length - 1];
    expect(delayedDirect.variant).toBe('direct');
    expect(delayedDirect.state.taste).toBe(true);

    await user.click(screen.getByTestId('p6c-variant-control'));
    const fastControl = queue[queue.length - 1];
    expect(fastControl.variant).toBe('control');

    await act(async () => {
      fastControl.deferred.resolve(lookupPhase6cFixture(fastControl.state, fastControl.locale, fastControl.variant));
      await fastControl.deferred.promise;
    });
    expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'none');

    // Late direct promise resolves AFTER control -> MUST be ignored!
    await act(async () => {
      delayedDirect.deferred.resolve(lookupPhase6cFixture(delayedDirect.state, delayedDirect.locale, delayedDirect.variant));
      await delayedDirect.deferred.promise;
    });
    expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'none');

    // Race 2: switch back to direct (DELAYED) -> withdraw taste (0011, resolves FIRST) -> late direct ignored!
    await user.click(screen.getByTestId('p6c-variant-direct'));
    const delayedDirectAgain = queue[queue.length - 1];
    await user.click(screen.getByTestId('p6c-toggle-taste'));
    const withdrawnReq = queue[queue.length - 1];
    await act(async () => {
      withdrawnReq.deferred.resolve(lookupPhase6cFixture(withdrawnReq.state, withdrawnReq.locale, withdrawnReq.variant));
      await withdrawnReq.deferred.promise;
    });
    expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-taste-confirmed', 'false');

    await act(async () => {
      delayedDirectAgain.deferred.resolve(lookupPhase6cFixture(delayedDirectAgain.state, delayedDirectAgain.locale, delayedDirectAgain.variant));
      await delayedDirectAgain.deferred.promise;
    });
    expect(readDisplayedOrder()).toEqual(['b2', 'b3']);
    expect(screen.getByTestId('phase6c-preview')).toHaveAttribute('data-preference-mode', 'none');

    // Race 3: re-confirm taste (0111 direct, DELAYED with plot text) -> pause story notes (0110) -> late 0111 ignored, zero plot leak!
    await user.click(screen.getByTestId('p6c-toggle-taste'));
    const delayedPlotReq = queue[queue.length - 1];
    await user.click(screen.getByTestId('p6c-toggle-evidence-btn'));
    const revokedReq = queue[queue.length - 1];
    await act(async () => {
      revokedReq.deferred.resolve(lookupPhase6cFixture(revokedReq.state, revokedReq.locale, revokedReq.variant));
      await revokedReq.deferred.promise;
    });
    expect(screen.getByTestId('p6c-empty-state')).toBeInTheDocument();

    await act(async () => {
      delayedPlotReq.deferred.resolve(lookupPhase6cFixture(delayedPlotReq.state, delayedPlotReq.locale, delayedPlotReq.variant));
      await delayedPlotReq.deferred.promise;
    });
    expect(screen.getByTestId('p6c-empty-state')).toBeInTheDocument();
    expect(document.body.textContent ?? '').not.toMatch(/两声杂音|送错的邮车|two faint noises/i);
  });

  it('isolates Phase 6C behind import.meta.env.DEV in main.tsx and never imports from src/test/', () => {
    const mainSource = fs.readFileSync(path.resolve(__dirname, '../main.tsx'), 'utf8');
    expect(mainSource).toContain("previewParam === 'phase6c'");
    expect(mainSource).toContain("import('./dev/phase6c/Phase6cPreview')");
    expect(mainSource).not.toMatch(/^import .*phase6c/m);

    const appSource = fs.readFileSync(path.resolve(__dirname, '../App.tsx'), 'utf8');
    expect(appSource).not.toContain('phase6c');
    expect(appSource).not.toContain('Phase6cPreview');

    for (const file of ['types.ts', 'fixtures.ts', 'Phase6cDisplayView.tsx', 'Phase6cPreview.tsx']) {
      const src = fs.readFileSync(path.resolve(__dirname, `../dev/phase6c/${file}`), 'utf8');
      expect(src).not.toMatch(/from\s+['"].*test/);
      expect(src).not.toMatch(/https?:\/\//);
    }
  });
});
