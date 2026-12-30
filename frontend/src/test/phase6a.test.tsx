import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import fs from 'node:fs';
import path from 'node:path';
import { Phase6aPreview } from '../dev/phase6a/Phase6aPreview';
import {
  AUDIENCE_DELIVERIES,
  R10_PLOT_MATERIAL,
  R9_RECORD,
  aggregateAudienceSamples,
} from '../dev/phase6a/fixtures';

describe('Phase 6A standalone synthetic preview (prism-6a-synth-v1)', () => {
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

  it('enforces zero network, zero storage writes, zero free-text/upload/OAuth controls', async () => {
    const fetchSpy = vi.fn(() => Promise.reject(new Error('No network allowed')));
    globalThis.fetch = fetchSpy as unknown as typeof fetch;

    const lsSetSpy = vi.spyOn(Storage.prototype, 'setItem');
    const xhrOpenSpy = vi.spyOn(XMLHttpRequest.prototype, 'open');
    const sendBeaconMock = vi.fn(() => true);
    Object.defineProperty(navigator, 'sendBeacon', {
      configurable: true,
      value: sendBeaconMock,
    });

    const user = userEvent.setup();
    render(<Phase6aPreview />);

    expect(screen.getByTestId('p6a-demo-banner')).toHaveTextContent(
      '演示数据，仅本次预览有效',
    );
    expect(document.querySelectorAll('textarea')).toHaveLength(0);
    expect(document.querySelectorAll('input[type="file"]')).toHaveLength(0);
    expect(document.querySelectorAll('input[type="text"]')).toHaveLength(0);
    expect(document.querySelectorAll('input[type="search"]')).toHaveLength(0);
    expect(screen.queryByRole('button', { name: /OAuth|授权登录|Authorize/i })).toBeNull();

    // Three clearly separated source labels exist simultaneously.
    expect(screen.getByTestId('p6a-source-said')).toHaveTextContent('你刚刚说过');
    expect(screen.getByTestId('p6a-source-audience')).toHaveTextContent('观众反馈');
    expect(screen.getByTestId('p6a-source-plot')).toHaveTextContent('剧情资料');

    // Exercise interactive controls (palette, theme, locale, confirm, undo, spoiler, revoke).
    await user.click(screen.getByTestId('p6a-domain-anime'));
    expect(screen.getByTestId('phase6a-preview')).toHaveAttribute('data-domain', 'anime');
    await user.click(screen.getByTestId('p6a-theme-toggle'));
    expect(screen.getByTestId('phase6a-preview')).toHaveAttribute('data-theme', 'light');
    await user.click(screen.getByTestId('p6a-locale-toggle'));
    expect(screen.getByTestId('p6a-demo-banner')).toHaveTextContent(
      'Demo data — valid only for this preview',
    );
    await user.click(screen.getByTestId('p6a-r9-confirm-btn'));
    await user.click(screen.getByTestId('p6a-r9-undo-btn'));
    await user.click(screen.getByTestId('p6a-r10-toggle-btn'));
    await user.click(screen.getByTestId('p6a-r10-revoke-btn'));

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(xhrOpenSpy).not.toHaveBeenCalled();
    expect(sendBeaconMock).not.toHaveBeenCalled();
    expect(lsSetSpy).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it('deduplicates R1/R2 to 1 audience sample and never renders raw R1 quote', () => {
    const summary = aggregateAudienceSamples(AUDIENCE_DELIVERIES);
    expect(summary.receivedDeliveries).toBe(2);
    expect(summary.uniqueSampleCount).toBe(1);
    expect(summary.duplicateDroppedCount).toBe(1);
    expect(summary.allowRawTextDisplay).toBe(false);
    expect(summary.isConsensus).toBe(false);
    expect(summary.representsCurrentUser).toBe(false);

    render(<Phase6aPreview />);
    expect(screen.getByTestId('p6a-r1r2-received')).toHaveTextContent('2');
    expect(screen.getByTestId('p6a-r1r2-unique')).toHaveTextContent('1');
    expect(screen.getByTestId('p6a-r1r2-dropped')).toHaveTextContent('1');

    // Raw R1 review text must NEVER appear in the rendered DOM.
    expect(document.body.textContent).not.toContain('前半段很慢，但伏笔回收真过瘾');
  });

  it('handles R3 & R4 disambiguation (92 vs 109 min), back/cancel/skip/Escape, focus restore, and never auto-likes', async () => {
    const user = userEvent.setup();
    render(<Phase6aPreview />);

    const openR3 = screen.getByTestId('p6a-open-R3');
    const openR4 = screen.getByTestId('p6a-open-R4');

    // R3 -> Back -> focus restored
    await user.click(openR3);
    const r3Dialog = screen.getByTestId('p6a-disambig-dialog');
    expect(within(r3Dialog).getByTestId('p6a-candidate-F1')).toHaveTextContent('2001');
    expect(within(r3Dialog).getByTestId('p6a-candidate-F2')).toHaveTextContent('2019');
    await user.click(within(r3Dialog).getByTestId('p6a-dialog-back-btn'));
    expect(screen.queryByTestId('p6a-disambig-dialog')).toBeNull();
    await waitFor(() => expect(openR3).toHaveFocus());

    // R3 -> Cancel
    await user.click(openR3);
    await user.click(screen.getByTestId('p6a-dialog-cancel-btn'));
    expect(screen.getByTestId('p6a-case-status-R3')).toHaveTextContent('已取消');
    await waitFor(() => expect(openR3).toHaveFocus());

    // R3 -> Skip
    await user.click(openR3);
    await user.click(screen.getByTestId('p6a-dialog-skip-btn'));
    expect(screen.getByTestId('p6a-case-status-R3')).toHaveTextContent('已跳过');

    // R4 -> Escape closes and restores focus
    await user.click(openR4);
    const r4Dialog = screen.getByTestId('p6a-disambig-dialog');
    expect(within(r4Dialog).getByTestId('p6a-candidate-meta-F3')).toHaveTextContent('92 分钟');
    expect(within(r4Dialog).getByTestId('p6a-candidate-meta-F4')).toHaveTextContent('109 分钟');
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByTestId('p6a-disambig-dialog')).toBeNull();
    await waitFor(() => expect(openR4).toHaveFocus());

    // R4 -> Select F4 (109 min): confirms identity ONLY; must NOT auto-like F4!
    await user.click(openR4);
    await user.click(screen.getByTestId('p6a-select-F4'));
    expect(screen.getByTestId('p6a-case-status-R4')).toHaveTextContent('F4');
    expect(screen.getByTestId('p6a-case-status-R4')).toHaveTextContent('109 分钟');
    expect(screen.getByTestId('p6a-liked-count')).toHaveTextContent('已喜欢：F1');
    expect(screen.getByTestId('p6a-liked-count')).not.toHaveTextContent('F4');
    await waitFor(() => expect(openR4).toHaveFocus());
  });

  it('isolates R5/R6/R7 and omits R8 unpermitted review content from DOM', () => {
    render(<Phase6aPreview />);
    expect(screen.getByTestId('p6a-excluded-R5')).toHaveTextContent('冲突隔离');
    expect(screen.getByTestId('p6a-excluded-R5')).toHaveTextContent('不得自行改为 F2');
    expect(screen.getByTestId('p6a-excluded-R6')).toHaveTextContent('商品评价');
    expect(screen.getByTestId('p6a-excluded-R7')).toHaveTextContent('未匹配');
    expect(screen.getByTestId('p6a-excluded-R8')).toHaveTextContent('身份可匹配');
    expect(screen.getByTestId('p6a-excluded-R8')).toHaveTextContent('正文禁止使用与渲染');
  });

  it('gates R9 advisor wording strictly on both items, applies only after confirm, and preserves Likes/filters on Undo/Clear', async () => {
    const user = userEvent.setup();
    render(<Phase6aPreview />);

    // Both checked initially, but NOT active before confirmation.
    expect(screen.getByTestId('p6a-r9-advisor-text')).toHaveTextContent(R9_RECORD.replyBothZh);
    expect(screen.getByTestId('p6a-r9-effect-detail')).toHaveTextContent('未生效');
    expect(screen.getByTestId('p6a-r9-effect-tonight')).toHaveTextContent('未生效');
    expect(screen.getByTestId('p6a-r9-undo-btn')).toBeDisabled();

    // Uncheck tonight -> combined reply MUST disappear!
    await user.click(screen.getByTestId('p6a-r9-tonight-toggle'));
    expect(screen.getByTestId('p6a-r9-advisor-text')).not.toHaveTextContent(R9_RECORD.replyBothZh);
    expect(screen.getByTestId('p6a-r9-advisor-text')).toHaveTextContent(R9_RECORD.replyDetailOnlyZh);

    // Uncheck detail too -> neutral reply
    await user.click(screen.getByTestId('p6a-r9-detail-toggle'));
    expect(screen.getByTestId('p6a-r9-advisor-text')).toHaveTextContent(R9_RECORD.replyNoneZh);

    // Re-check both -> combined reply returns
    await user.click(screen.getByTestId('p6a-r9-detail-toggle'));
    await user.click(screen.getByTestId('p6a-r9-tonight-toggle'));
    expect(screen.getByTestId('p6a-r9-advisor-text')).toHaveTextContent(R9_RECORD.replyBothZh);

    // Independent user Like on F2 + manual filter <= 110 min
    await user.click(screen.getByTestId('p6a-like-F2'));
    await user.click(screen.getByTestId('p6a-manual-filter-btn'));
    expect(screen.getByTestId('p6a-liked-count')).toHaveTextContent('F1、F2');
    expect(screen.getByTestId('p6a-manual-filter-btn')).toHaveTextContent('≤ 110 分钟');

    // Confirm R9 -> both effects active
    await user.click(screen.getByTestId('p6a-r9-confirm-btn'));
    expect(screen.getByTestId('p6a-r9-effect-detail')).toHaveTextContent(R9_RECORD.detailValueZh);
    expect(screen.getByTestId('p6a-r9-effect-tonight')).toHaveTextContent(R9_RECORD.tonightValueZh);
    expect(screen.getByTestId('p6a-r9-undo-btn')).toBeEnabled();

    // Undo R9 -> removes ONLY R9 derived state; existing Likes & manual filter preserved!
    await user.click(screen.getByTestId('p6a-r9-undo-btn'));
    expect(screen.getByTestId('p6a-r9-effect-detail')).toHaveTextContent('未生效');
    expect(screen.getByTestId('p6a-r9-effect-tonight')).toHaveTextContent('未生效');
    expect(screen.getByTestId('p6a-liked-count')).toHaveTextContent('F1、F2');
    expect(screen.getByTestId('p6a-manual-filter-btn')).toHaveTextContent('≤ 110 分钟');

    // Confirm again then Clear -> clears checkboxes & derived state; keeps Likes & manual filter!
    await user.click(screen.getByTestId('p6a-r9-confirm-btn'));
    await user.click(screen.getByTestId('p6a-r9-clear-btn'));
    expect(screen.getByTestId('p6a-r9-detail-toggle')).not.toBeChecked();
    expect(screen.getByTestId('p6a-r9-tonight-toggle')).not.toBeChecked();
    expect(screen.getByTestId('p6a-r9-effect-detail')).toHaveTextContent('未生效');
    expect(screen.getByTestId('p6a-liked-count')).toHaveTextContent('F1、F2');
    expect(screen.getByTestId('p6a-manual-filter-btn')).toHaveTextContent('≤ 110 分钟');

    // Reset preview restores baseline
    await user.click(screen.getByTestId('p6a-reset-btn'));
    expect(screen.getByTestId('p6a-r9-detail-toggle')).toBeChecked();
    expect(screen.getByTestId('p6a-r9-tonight-toggle')).toBeChecked();
    expect(screen.getByTestId('p6a-liked-count')).toHaveTextContent('已喜欢：F1');
    expect(screen.getByTestId('p6a-manual-filter-btn')).toHaveTextContent('≤ 120 分钟');
  });

  it('collapses R10 spoiler by default and removes attribution, spoiler text, and derived notes on revoke', async () => {
    const user = userEvent.setup();
    render(<Phase6aPreview />);

    expect(screen.getByTestId('p6a-r10-attribution')).toHaveTextContent(
      R10_PLOT_MATERIAL.attributionZh,
    );
    expect(screen.queryByTestId('p6a-r10-spoiler')).toBeNull();
    expect(document.body.textContent).not.toContain(R10_PLOT_MATERIAL.spoilerTextZh);

    // Expand spoiler
    await user.click(screen.getByTestId('p6a-r10-toggle-btn'));
    expect(screen.getByTestId('p6a-r10-spoiler')).toHaveTextContent(
      R10_PLOT_MATERIAL.spoilerTextZh,
    );
    expect(screen.getByTestId('p6a-r10-derived')).toBeInTheDocument();

    // Simulate revoke -> completely unmounted from DOM (not CSS hidden!)
    await user.click(screen.getByTestId('p6a-r10-revoke-btn'));
    expect(screen.getByTestId('p6a-r10-revoked')).toBeInTheDocument();
    expect(screen.queryByTestId('p6a-r10-attribution')).toBeNull();
    expect(screen.queryByTestId('p6a-r10-spoiler')).toBeNull();
    expect(screen.queryByTestId('p6a-r10-derived')).toBeNull();
    expect(document.body.textContent).not.toContain(R10_PLOT_MATERIAL.attributionZh);
    expect(document.body.textContent).not.toContain(R10_PLOT_MATERIAL.spoilerTextZh);
  });

  it('isolates Phase 6A entry strictly behind import.meta.env.DEV in main.tsx', () => {
    const mainSource = fs.readFileSync(path.resolve(__dirname, '../main.tsx'), 'utf8');
    expect(mainSource).toContain('import.meta.env.DEV');
    expect(mainSource).toContain("import('./dev/phase6a/Phase6aPreview')");
    expect(mainSource).not.toMatch(/^import .*phase6a/m);

    const appSource = fs.readFileSync(path.resolve(__dirname, '../App.tsx'), 'utf8');
    expect(appSource).not.toContain('phase6a');
    expect(appSource).not.toContain('Phase6aPreview');
  });
});
