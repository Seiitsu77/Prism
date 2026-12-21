import { describe, expect, it, vi } from 'vitest';
import { PrismApiClient } from '../api/client';
import { PrismMockServer } from '../mocks/mockServer';
import { FLOW_STEPS } from '../mocks/flowData';
import type { ChatRequest } from '../types/contract';

describe('PrismApiClient', () => {
  it('flags responses older than the highest accepted state_version as staleIgnored', async () => {
    const mock = new PrismMockServer({ persist: false, delayMs: 0 });
    const client = new PrismApiClient({ mode: 'mock', mockServer: mock });

    await client.getSession();
    const r1 = await client.chat(FLOW_STEPS[0].request as ChatRequest);
    expect(r1.staleIgnored).toBe(false);
    expect(client.getLastAcceptedVersion()).toBe(1);

    // Replay q1 after advancing to v2
    const r2 = await client.chat(FLOW_STEPS[0].request as ChatRequest);
    // Still v1 vs floor v1 -> not older
    expect(r2.staleIgnored).toBe(false);

    const r3 = await client.chat(FLOW_STEPS[1].request as ChatRequest);
    expect(r3.data.state_version).toBe(2);

    // Replaying q1 (returns cached v1) when client floor is v2 must be marked staleIgnored
    const staleReplay = await client.chat(FLOW_STEPS[0].request as ChatRequest);
    expect(staleReplay.staleIgnored).toBe(true);
    expect(client.getLastAcceptedVersion()).toBe(2);
  });

  it('uses fetch against /api/v2 in http mode and parses contract errors', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({ error: { code: 'STALE_STATE', message: '请刷新当前列表' } }),
        { status: 409, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    await expect(client.getSession()).rejects.toMatchObject({
      status: 409,
      code: 'STALE_STATE',
      message: '请刷新当前列表',
    });

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/v2/session?include=feedback',
      expect.objectContaining({ method: 'GET' }),
    );
    fetchSpy.mockRestore();
  });

  it('appends ?include=feedback to all four endpoints in http mode', async () => {
    const calledUrls: string[] = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      calledUrls.push(String(input));
      return new Response(
        JSON.stringify({
          state_version: 1,
          snapshot_id: 's1',
          filters: { domain: 'anime', themes: [] },
          items: [],
          reply: 'ok',
          event_id: 'e1',
          feedback: {
            saved_item_keys: [],
            liked_item_keys: [],
            active_events: [],
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    });

    const client = new PrismApiClient({ mode: 'http', baseUrl: '/api/v2' });
    await client.getSession();
    await client.chat({
      request_id: 'r1',
      state_version: 1,
      domain: 'anime',
      message: 'hi',
      snapshot_id: 's1',
    });
    await client.recommend({
      request_id: 'r2',
      state_version: 1,
      filters: { domain: 'anime', themes: [] },
      limit: 10,
    });
    await client.feedback({
      event_id: 'e1',
      state_version: 1,
      action: 'like',
      item_key: 'anime:demo:2',
      snapshot_id: 's1',
    });

    expect(calledUrls).toEqual([
      '/api/v2/session?include=feedback',
      '/api/v2/chat?include=feedback',
      '/api/v2/recommend?include=feedback',
      '/api/v2/feedback?include=feedback',
    ]);
    fetchSpy.mockRestore();
  });
});
