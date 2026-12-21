import { describe, expect, it } from 'vitest';
import { FLOW_STEPS } from '../mocks/flowData';
import { PrismMockServer } from '../mocks/mockServer';
import type { ChatRequest, FeedbackRequest, RecommendRequest } from '../types/contract';
import { PrismApiError } from '../types/contract';

describe('PrismMockServer contract compliance', () => {
  it('replays the exact contracts/flow.json sequence verbatim', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });

    const initial = await server.getSession();
    expect(initial).toEqual({
      state_version: 0,
      snapshot_id: null,
      filters: { domain: 'anime', themes: [] },
      items: [],
    });

    // Step 1: q1
    const r1 = await server.postChat(FLOW_STEPS[0].request as ChatRequest);
    expect(r1).toEqual(FLOW_STEPS[0].response);

    // Step 2: q2
    const r2 = await server.postChat(FLOW_STEPS[1].request as ChatRequest);
    expect(r2).toEqual(FLOW_STEPS[1].response);

    // Step 3: q3 ("第二个看过了")
    const r3 = await server.postChat(FLOW_STEPS[2].request as ChatRequest);
    expect(r3).toEqual(FLOW_STEPS[2].response);

    // Step 4: GET /session
    const r4 = await server.getSession();
    expect(r4).toEqual(FLOW_STEPS[3].response);

    // Step 5: feedback undo e1 via e2
    const r5 = await server.postFeedback(FLOW_STEPS[4].request as FeedbackRequest);
    expect(r5).toEqual(FLOW_STEPS[4].response);

    // Step 6: recommend q4 back to anime
    const r6 = await server.postRecommend(FLOW_STEPS[5].request as RecommendRequest);
    expect(r6).toEqual(FLOW_STEPS[5].response);
  });

  it('isolates same-ID items across anime and movie domains', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });

    await server.postChat(FLOW_STEPS[0].request as ChatRequest);
    await server.postChat(FLOW_STEPS[1].request as ChatRequest);
    // Marks movie:demo:2 watched
    const afterWatched = await server.postChat(FLOW_STEPS[2].request as ChatRequest);
    expect(afterWatched.items.map((i) => i.item_key)).toEqual(['movie:demo:1']);

    // Switch manually back to anime: anime:demo:2 must STILL be visible
    const animeRes = await server.postRecommend({
      request_id: 'q-anime-check',
      state_version: afterWatched.state_version,
      filters: { domain: 'anime', themes: ['心理博弈'], max_episodes: 12 },
      limit: 10,
    });
    expect(animeRes.items.map((i) => i.item_key)).toEqual(['anime:demo:2']);
  });

  it('replays duplicate feedback idempotently without deleting the next card', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });
    await server.postChat(FLOW_STEPS[0].request as ChatRequest);
    const s2 = await server.postChat(FLOW_STEPS[1].request as ChatRequest);

    const req: FeedbackRequest = {
      event_id: 'dup-e1',
      state_version: s2.state_version,
      action: 'watched',
      item_key: 'movie:demo:2',
      snapshot_id: s2.snapshot_id as string,
    };

    const first = await server.postFeedback(req);
    expect(first.items.map((i) => i.item_key)).toEqual(['movie:demo:1']);

    // Duplicate send (same event_id, same payload) even though state_version advanced
    const second = await server.postFeedback(req);
    expect(second).toEqual(first);

    // Current state still contains movie:demo:1
    const current = await server.getSession();
    expect(current.items.map((i) => i.item_key)).toEqual(['movie:demo:1']);
  });

  it('rejects same event_id with different payload as 409 IDEMPOTENCY_CONFLICT', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });
    await server.postChat(FLOW_STEPS[0].request as ChatRequest);
    const s2 = await server.postChat(FLOW_STEPS[1].request as ChatRequest);

    await server.postFeedback({
      event_id: 'conflict-e1',
      state_version: s2.state_version,
      action: 'watched',
      item_key: 'movie:demo:2',
      snapshot_id: s2.snapshot_id as string,
    });

    await expect(
      server.postFeedback({
        event_id: 'conflict-e1',
        state_version: s2.state_version,
        action: 'skip',
        item_key: 'movie:demo:1',
        snapshot_id: s2.snapshot_id as string,
      }),
    ).rejects.toMatchObject({ status: 409, code: 'IDEMPOTENCY_CONFLICT' });
  });

  it('enforces STALE_STATE 409, SNAPSHOT_NOT_FOUND 404, and INVALID_PARAMS 422', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });

    await expect(
      server.postRecommend({
        request_id: 'bad-limit',
        state_version: 0,
        filters: { domain: 'anime', themes: [] },
        limit: 99,
      }),
    ).rejects.toMatchObject({ status: 422, code: 'INVALID_PARAMS' });

    await server.postChat(FLOW_STEPS[0].request as ChatRequest);

    await expect(
      server.postRecommend({
        request_id: 'stale-req',
        state_version: 0,
        filters: { domain: 'movie', themes: [] },
        limit: 10,
      }),
    ).rejects.toMatchObject({ status: 409, code: 'STALE_STATE' });

    await expect(
      server.postFeedback({
        event_id: 'missing-snap',
        state_version: 1,
        action: 'like',
        item_key: 'anime:demo:2',
        snapshot_id: 's999',
      }),
    ).rejects.toMatchObject({ status: 404, code: 'SNAPSHOT_NOT_FOUND' });
  });

  it('does not increment state_version on clarification fallback', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });
    const res = await server.postChat({
      request_id: 'free-1',
      state_version: 0,
      domain: 'anime',
      message: '随便聊聊',
      snapshot_id: null,
    });
    expect(res.state_version).toBe(0);
    expect(res.snapshot_id).toBeNull();
  });

  it('injects one-shot 503 fault and recovers on subsequent retry', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });
    server.setFaultMode('unavailable_503');

    await expect(server.postChat(FLOW_STEPS[0].request as ChatRequest)).rejects.toBeInstanceOf(
      PrismApiError,
    );

    const retry = await server.postChat(FLOW_STEPS[0].request as ChatRequest);
    expect(retry).toEqual(FLOW_STEPS[0].response);
  });

  it('filters strictly by domain duration/episode limit', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });
    const movieShort = await server.postRecommend({
      request_id: 'short-movie',
      state_version: 0,
      filters: { domain: 'movie', themes: ['心理博弈'], max_minutes: 90 },
      limit: 10,
    });
    expect(movieShort.items).toEqual([]);

    const animeShort = await server.postRecommend({
      request_id: 'short-anime',
      state_version: movieShort.state_version,
      filters: { domain: 'anime', themes: ['心理博弈'], max_episodes: 6 },
      limit: 10,
    });
    expect(animeShort.items).toEqual([]);
  });

  it('emits authoritative feedback when includeFeedback is requested and excludes undo events', async () => {
    const server = new PrismMockServer({ persist: false, delayMs: 0 });
    const opts = { includeFeedback: true };

    const init = await server.getSession(opts);
    expect(init.feedback).toEqual({
      saved_item_keys: [],
      liked_item_keys: [],
      active_events: [],
    });

    await server.postChat(FLOW_STEPS[0].request as ChatRequest, opts);
    const s2 = await server.postChat(FLOW_STEPS[1].request as ChatRequest, opts);

    const saved = await server.postFeedback(
      {
        event_id: 'fb-save-1',
        state_version: s2.state_version,
        action: 'save',
        item_key: 'movie:demo:1',
        snapshot_id: s2.snapshot_id as string,
      },
      opts,
    );
    expect(saved.feedback?.saved_item_keys).toEqual(['movie:demo:1']);
    expect(saved.feedback?.liked_item_keys).toEqual([]);
    expect(saved.feedback?.active_events).toEqual([
      {
        event_id: 'fb-save-1',
        action: 'save',
        item_key: 'movie:demo:1',
        title: '倒数第七步',
        state_version: saved.state_version,
      },
    ]);

    const liked = await server.postFeedback(
      {
        event_id: 'fb-like-1',
        state_version: saved.state_version,
        action: 'like',
        item_key: 'movie:demo:2',
        snapshot_id: saved.snapshot_id as string,
      },
      opts,
    );
    expect(liked.feedback?.liked_item_keys).toEqual(['movie:demo:2']);
    expect(liked.feedback?.active_events).toHaveLength(2);

    const undone = await server.postFeedback(
      {
        event_id: 'fb-undo-1',
        state_version: liked.state_version,
        action: 'undo',
        target_event_id: 'fb-save-1',
      },
      opts,
    );
    expect(undone.feedback?.saved_item_keys).toEqual([]);
    expect(undone.feedback?.liked_item_keys).toEqual(['movie:demo:2']);
    expect(undone.feedback?.active_events.map((e) => e.event_id)).toEqual(['fb-like-1']);
    expect(undone.feedback?.active_events.some((e) => e.event_id === 'fb-undo-1')).toBe(false);

    // Without includeFeedback, field is omitted for baseline compatibility
    const withoutFb = await server.getSession({ includeFeedback: false });
    expect(withoutFb.feedback).toBeUndefined();
  });
});
