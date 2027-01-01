import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import fs from 'node:fs';
import path from 'node:path';
import { Phase6bPreview } from '../dev/phase6b/Phase6bPreview';
import { Phase6bDisplayView } from '../dev/phase6b/Phase6bDisplayView';
import {
  PHASE6B_SCENARIO_FIXTURES,
  PHASE6B_SCENARIO_STATES,
  selectTrialFixture,
} from '../dev/phase6b/fixtures';
import type { Phase6bRenderTrialOutput } from '../dev/phase6b/types';

describe('Prism Phase 6B — Standalone synthetic movie-pick preview (/?preview=phase6b)', () => {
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

  it('aligns S0–S5 candidate orders, excludes b4 (124 min), and never treats b5 unknown pacing as fast or slow', () => {
    const expected: Record<string, { order: string[]; lead: string | null }> = {
      S0: { order: ['b1', 'b2', 'b3', 'b5'], lead: 'b1' },
      S1: { order: ['b2', 'b3'], lead: 'b2' },
      S2: { order: ['b1', 'b3', 'b2', 'b5'], lead: 'b1' },
      S3: { order: ['b3', 'b2'], lead: 'b3' },
      S4: { order: [], lead: null },
      S5: { order: ['b1', 'b2', 'b3', 'b5'], lead: 'b1' },
    };

    for (const [id, spec] of Object.entries(expected)) {
      const state = PHASE6B_SCENARIO_STATES[id as keyof typeof PHASE6B_SCENARIO_STATES];
      for (const locale of ['zh-CN', 'en'] as const) {
        const res = selectTrialFixture(state, locale);
        expect(res.scenarioId).toBe(id);
        expect(res.output.order).toEqual(spec.order);
        expect(res.output.lead).toBe(spec.lead);
        expect(res.output.order).not.toContain('b4');
        expect(res.output.order).not.toContain('f2');
      }
    }

    // S4 must have null lead/alternative and empty basis.
    expect(PHASE6B_SCENARIO_FIXTURES.S4['zh-CN'].alternative).toBeNull();
    expect(PHASE6B_SCENARIO_FIXTURES.S4['zh-CN'].basis).toEqual([]);
    expect(PHASE6B_SCENARIO_FIXTURES.S4.en.alternative).toBeNull();
    expect(PHASE6B_SCENARIO_FIXTURES.S4.en.basis).toEqual([]);
  });

  it('walks S0 -> S1 -> S3 -> S1 -> S2 -> S0 -> S4 -> S5 with clear lead shift, independent undo, zero network/storage, and no refs/scores leaked', async () => {
    const fetchSpy = vi.fn(() => Promise.reject(new Error('No network allowed')));
    globalThis.fetch = fetchSpy as unknown as typeof fetch;
    const lsSetSpy = vi.spyOn(Storage.prototype, 'setItem');

    const user = userEvent.setup();
    render(<Phase6bPreview />);

    // Initial state is S0: both R9 toggles OFF, no free-text/upload controls, no leaked refs/keys.
    const root = screen.getByTestId('phase6b-preview');
    expect(root).toHaveAttribute('data-scenario', 'S0');
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('静水索引');
    expect(document.querySelectorAll('textarea, input[type="text"], input[type="file"]')).toHaveLength(0);
    expect(document.body.textContent).not.toContain('movie:synthetic:');
    expect(document.body.textContent).not.toContain('v3.b1.ranking');
    expect(document.body.textContent).not.toContain('manual.max_minutes');
    expect(document.body.textContent).not.toMatch(/\d+%/);

    // S0 -> S1 (confirm tonight only)
    await user.click(screen.getByTestId('p6b-toggle-tonight'));
    expect(root).toHaveAttribute('data-scenario', 'S1');
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('零点急件');
    expect(screen.getByTestId('p6b-alt-title')).toHaveTextContent('失拍一秒');

    // S1 -> S3 (confirm taste too) -> lead shifts from 零点急件 to 失拍一秒 with clear explanation!
    await user.click(screen.getByTestId('p6b-toggle-taste'));
    expect(root).toHaveAttribute('data-scenario', 'S3');
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('失拍一秒');
    expect(screen.getByTestId('p6b-alt-title')).toHaveTextContent('零点急件');
    expect(screen.getByTestId('p6b-transition-reason')).toHaveTextContent('零点急件');
    expect(screen.getByTestId('p6b-transition-reason')).toHaveTextContent('失拍一秒');
    expect(screen.getByTestId('p6b-advisor-current-reply')).toHaveTextContent('两声杂音');
    expect(screen.getByTestId('p6b-advisor-current-reply')).toHaveTextContent('98 分钟');

    // Quick prompt: "另一部呢" -> mentions 追车 AND explicitly notes no evidence it lacks foreshadowing
    await user.click(screen.getByTestId('p6b-prompt-alternative'));
    expect(screen.getByTestId('p6b-advisor-log')).toHaveTextContent('没有证据断定它没有伏笔');

    // Quick prompt: "为什么推荐" -> opens readable Basis, strictly hiding refs & numeric scores
    await user.click(screen.getByTestId('p6b-prompt-why'));
    const basis = screen.getByTestId('p6b-basis-panel');
    expect(within(basis).getByTestId('p6b-basis-filter')).toBeInTheDocument();
    expect(within(basis).getByTestId('p6b-basis-ranking')).toBeInTheDocument();
    expect(within(basis).getByTestId('p6b-basis-content')).toBeInTheDocument();
    expect(basis.textContent).not.toContain('v3.b3.ranking');
    expect(basis.textContent).not.toContain('r9.taste');
    expect(basis.textContent).not.toContain('b3.premise');
    expect(basis.textContent).not.toContain('f2.narrative');

    // S3 -> S1 (withdraw taste only)
    await user.click(screen.getByTestId('p6b-toggle-taste'));
    expect(root).toHaveAttribute('data-scenario', 'S1');
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('零点急件');

    // Back to S3 -> "今晚可以慢一点" withdraws tonight ONLY -> S2
    await user.click(screen.getByTestId('p6b-toggle-taste'));
    expect(root).toHaveAttribute('data-scenario', 'S3');
    await user.click(screen.getByTestId('p6b-prompt-relax-tonight'));
    expect(root).toHaveAttribute('data-scenario', 'S2');
    expect(screen.getByTestId('p6b-toggle-taste')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('p6b-toggle-tonight')).toHaveAttribute('aria-pressed', 'false');

    // Return to S3 -> Undo this confirmation -> S0 (Like f2 & manual 110 min preserved!)
    await user.click(screen.getByTestId('p6b-toggle-tonight'));
    expect(root).toHaveAttribute('data-scenario', 'S3');
    await user.click(screen.getByTestId('p6b-undo-note-btn'));
    expect(root).toHaveAttribute('data-scenario', 'S0');
    expect(screen.getByTestId('p6b-like-f2-btn')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('p6b-manual-cap')).toHaveTextContent('110 分钟');

    // S3 -> simulate evidence revoke -> S4 empty state, history scrubbed, zero plot text in DOM!
    await user.click(screen.getByTestId('p6b-toggle-taste'));
    await user.click(screen.getByTestId('p6b-toggle-tonight'));
    expect(root).toHaveAttribute('data-scenario', 'S3');
    await user.click(screen.getByTestId('p6b-prompt-alternative'));
    await user.click(screen.getByTestId('p6b-sim-revoke-btn'));
    expect(root).toHaveAttribute('data-scenario', 'S4');
    expect(screen.getByTestId('p6b-empty-state')).toBeInTheDocument();
    expect(screen.queryByTestId('p6b-lead-card')).toBeNull();
    expect(screen.queryByTestId('p6b-basis-panel')).toBeNull();
    expect(screen.getAllByTestId('p6b-history-redacted').length).toBeGreaterThanOrEqual(1);
    expect(document.body.textContent).not.toContain('两声杂音');
    expect(document.body.textContent).not.toContain('追赶送错的邮车');

    // Explicit relax in S4 empty state -> S5 (structural order ONLY, zero plot/pacing prose!)
    await user.click(screen.getByTestId('p6b-empty-relax-btn'));
    expect(root).toHaveAttribute('data-scenario', 'S5');
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('静水索引');
    expect(screen.queryByTestId('p6b-lead-premise')).toBeNull();
    expect(screen.queryByTestId('p6b-pacing-b1')).toBeNull();
    expect(screen.queryByTestId('p6b-narrative-b1')).toBeNull();
    expect(document.body.textContent).not.toContain('错位的页码');

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(lsSetSpy).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it('handles unliking f2, clear derived preferences, expiry, late stale discard, EN & light theme switches', async () => {
    const user = userEvent.setup();
    render(<Phase6bPreview />);

    const root = screen.getByTestId('phase6b-preview');
    await user.click(screen.getByTestId('p6b-jump-S3'));
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('失拍一秒');

    // Unliking f2 pauses taste boost -> falls back to S1 order (零点急件 first) without claiming Like!
    await user.click(screen.getByTestId('p6b-like-f2-btn'));
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('零点急件');
    expect(screen.getByTestId('p6b-transition-reason')).toHaveTextContent('已取消《潮汐档案》的独立喜欢');
    expect(screen.getByTestId('p6b-transition-reason')).toHaveTextContent('仍保持确认');
    expect(screen.getByTestId('p6b-advisor-current-reply')).toHaveTextContent('没有可以参考的喜欢');

    // Re-like f2 -> back to S3, test stale discard, expiry, EN, and light theme
    await user.click(screen.getByTestId('p6b-like-f2-btn'));
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('失拍一秒');
    await user.click(screen.getByTestId('p6b-sim-stale-btn'));
    expect(screen.getByTestId('p6b-status-notice')).toHaveTextContent('过期迟到响应');
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('失拍一秒');

    await user.click(screen.getByTestId('p6b-sim-expiry-btn'));
    expect(root).toHaveAttribute('data-scenario', 'S0');
    expect(screen.getByTestId('p6b-like-f2-btn')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('p6b-manual-cap')).toHaveTextContent('110 分钟');

    await user.click(screen.getByTestId('p6b-locale-toggle'));
    await user.click(screen.getByTestId('p6b-theme-toggle'));
    expect(root).toHaveAttribute('data-theme', 'light');
    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('Stillwater Index');
    expect(screen.getByTestId('p6b-trial-badge')).toHaveTextContent('Synthetic Trial');
  });

  it('renders external render_trial output directly via read-only Phase6bDisplayView while hiding refs and stripping content when evidence is false', async () => {
    const externalTrial: Phase6bRenderTrialOutput = {
      snapshot: 'synthetic-prism-6b-v1',
      order: ['b3', 'b2'],
      lead: 'b3',
      reply: 'Custom advisor output from integration harness.',
      alternative: 'Custom alt output.',
      basis: [
        { kind: 'filter', text: 'External filter note.', refs: ['manual.max_minutes'] },
        { kind: 'ranking', text: 'External ranking note.', refs: ['v3.b3.ranking'] },
        { kind: 'content', text: 'External plot note.', refs: ['b3.premise'] },
      ],
    };

    const user = userEvent.setup();
    const { rerender } = render(
      <Phase6bDisplayView trial={externalTrial} locale="en" evidenceActive />,
    );

    expect(screen.getByTestId('p6b-lead-title')).toHaveTextContent('A Beat Missing');
    await user.click(screen.getByTestId('p6b-basis-toggle'));
    expect(screen.getByTestId('p6b-basis-content')).toHaveTextContent('External plot note.');
    expect(document.body.textContent).not.toContain('v3.b3.ranking');
    expect(document.body.textContent).not.toContain('manual.max_minutes');
    expect(document.body.textContent).not.toContain('b3.premise');

    // Revoking evidenceActive unmounts content basis, premise, and pacing/narrative badges immediately.
    rerender(<Phase6bDisplayView trial={externalTrial} locale="en" evidenceActive={false} />);
    expect(screen.queryByTestId('p6b-lead-premise')).toBeNull();
    expect(screen.queryByTestId('p6b-pacing-b3')).toBeNull();
    expect(screen.queryByTestId('p6b-basis-content')).toBeNull();
    expect(document.body.textContent).not.toContain('External plot note.');
  });

  it('isolates Phase 6B entry strictly behind import.meta.env.DEV in main.tsx and never touches App.tsx', () => {
    const mainSource = fs.readFileSync(path.resolve(__dirname, '../main.tsx'), 'utf8');
    expect(mainSource).toContain("previewParam === 'phase6b'");
    expect(mainSource).toContain("import('./dev/phase6b/Phase6bPreview')");
    expect(mainSource).not.toMatch(/^import .*phase6b/m);

    const appSource = fs.readFileSync(path.resolve(__dirname, '../App.tsx'), 'utf8');
    expect(appSource).not.toContain('phase6b');
    expect(appSource).not.toContain('Phase6bPreview');
  });
});
