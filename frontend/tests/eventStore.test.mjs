import test from 'node:test';
import assert from 'node:assert/strict';
import { createRuntimeStore, detectSequenceGap, mergeEvents } from '../src/state/eventStore.js';
import { replayEventsAfter } from '../src/state/eventReplay.js';
import { reconnectDelay } from '../src/state/connectionPolicy.js';

const event = (sequence, type = 'agent.state', payload = {}) => ({
  sequence, id: `event-${sequence}`, type, task_id: null, agent_id: 'architect', payload,
  occurred_at: `2026-12-13T10:00:${String(sequence).padStart(2, '0')}Z`,
});

test('event merging deduplicates by persistent sequence and keeps chronological bounded history', () => {
  const merged = mergeEvents([event(2), event(1)], [event(2, 'replacement'), event(3)], 2);
  assert.deepEqual(merged.map((item) => item.sequence), [2, 3]);
  assert.equal(merged[0].type, 'replacement');
});

test('sequence-gap detection ignores contiguous and duplicate sequences', () => {
  assert.equal(detectSequenceGap(4, 5), null);
  assert.equal(detectSequenceGap(4, 4), null);
  assert.deepEqual(detectSequenceGap(4, 8), { from: 5, to: 7 });
  assert.equal(detectSequenceGap(null, 8), null);
});

test('runtime store deduplicates live events and only records communication carried by actual events', () => {
  const store = createRuntimeStore();
  const messageEvent = event(10, 'message.created', {
    id: 'message-1', type: 'task.propose', sender: 'architect', recipient: 'sentinel',
    correlation_id: 'mission-1', created_at: '2026-12-13T10:00:10Z', payload: { evidence: 'SYN-EVT-001' },
  });
  const first = store.ingestEvent(messageEvent, { animate: true });
  const duplicate = store.ingestEvent(messageEvent, { animate: true });
  const state = store.getSnapshot();
  assert.equal(first.duplicate, false);
  assert.equal(duplicate.duplicate, true);
  assert.equal(state.messages.length, 1);
  assert.equal(state.messages[0].sender_id, 'architect');
  assert.equal(state.lastLiveMessageId, 'message-1');
  assert.equal(store.ingestEvent(event(11)).gap, null);
  assert.deepEqual(store.ingestEvent(event(14)).gap, { from: 12, to: 13 });
  assert.equal(store.getSnapshot().sequenceGaps.length, 1);
});

test('REST snapshots resynchronize resources while applying per-resource memory limits', () => {
  const store = createRuntimeStore();
  store.replaceSnapshot({
    mode: 'mock', agents: [{ id: 'architect' }], world: [], tasks: [], messages: [],
    memories: Array.from({ length: 205 }, (_, index) => ({ id: `m-${index}` })),
    events: [event(20), event(22)],
  });
  const state = store.getSnapshot();
  assert.equal(state.mode, 'mock');
  assert.equal(state.provider, 'mock');
  assert.equal(state.model, 'deterministic-mock-v1');
  assert.equal(state.agents.length, 1);
  assert.equal(state.memories.length, 200);
  assert.equal(state.events.length, 2);
  assert.deepEqual(state.sequenceGaps[0], { from: 21, to: 21 });
});

test('reconnect replay fills missing persistent sequences, deduplicates overlap, and clears the gap', async () => {
  const store = createRuntimeStore();
  store.ingestEvent(event(10));
  store.ingestEvent(event(14));
  assert.deepEqual(store.getSnapshot().sequenceGaps[0], { from: 11, to: 13 });
  const pages = { 10: [event(11), event(12), event(13), event(14)] };
  const result = await replayEventsAfter(store, async (after) => pages[after] ?? [], 10);
  assert.deepEqual(result, { cursor: 14, received: 4 });
  assert.deepEqual(store.getSnapshot().events.map((item) => item.sequence), [10, 11, 12, 13, 14]);
  assert.equal(store.getSnapshot().sequenceGaps.length, 0);
});

test('delayed and out-of-order events recover gaps without regressing the sequence cursor', () => {
  const store = createRuntimeStore();
  store.ingestEvent(event(40));
  store.ingestEvent(event(43));
  assert.deepEqual(store.getSnapshot().sequenceGaps, [{ from: 41, to: 42 }]);
  store.ingestEvent(event(41));
  assert.deepEqual(store.getSnapshot().sequenceGaps, [{ from: 42, to: 42 }]);
  store.ingestEvent(event(41));
  store.ingestEvent(event(42));
  assert.deepEqual(store.getSnapshot().sequenceGaps, []);
  assert.deepEqual(store.getSnapshot().events.map((item) => item.sequence), [40, 41, 42, 43]);
  assert.equal(store.getSnapshot().lastSequence, 43);
});

test('agent lifecycle events update the live roster and ignore delayed older state', () => {
  const store = createRuntimeStore();
  store.replaceSnapshot({
    agents: [{ id: 'architect', lifecycle_state: 'RUNNING', current_task: { id: 'task-1', title: 'Review' } }],
    world: [{ agent_id: 'architect', state: 'RUNNING', activity: 'Synthesizing', updated_at: 'old' }],
    events: [],
  });
  store.ingestEvent({ ...event(10, 'agent.state', { state: 'IDLE', activity: 'At workstation' }),
    occurred_at: '2026-12-13T10:00:10Z' });
  store.ingestEvent({ ...event(9, 'agent.state', { state: 'RUNNING', activity: 'Late old event' }),
    occurred_at: '2026-12-13T10:00:09Z' });
  const state = store.getSnapshot();
  assert.equal(state.agents[0].lifecycle_state, 'IDLE');
  assert.equal(state.agents[0].current_task, null);
  assert.equal(state.world[0].state, 'IDLE');
  assert.equal(state.world[0].activity, 'At workstation');
  assert.equal(state.agentStateCursors.architect, 10);
});

test('snapshot reconciliation reapplies newest lifecycle event over an older REST roster', () => {
  const store = createRuntimeStore();
  const idle = { ...event(15, 'agent.state', { state: 'IDLE', activity: 'Recovered idle' }),
    occurred_at: '2026-12-13T10:00:15Z' };
  store.ingestEvent(idle);
  store.replaceSnapshot({
    agents: [{ id: 'architect', lifecycle_state: 'RUNNING' }],
    world: [{ agent_id: 'architect', state: 'RUNNING', activity: 'Stale', updated_at: 'old' }],
    events: [idle],
  });
  assert.equal(store.getSnapshot().agents[0].lifecycle_state, 'IDLE');
  assert.equal(store.getSnapshot().world[0].state, 'IDLE');
  assert.equal(store.getSnapshot().world[0].activity, 'Recovered idle');
});

test('persisted REST world state wins over a newer-sequence but older lifecycle event', () => {
  const store = createRuntimeStore();
  const staleRunning = { ...event(30, 'agent.state', { state: 'RUNNING', activity: 'Old task' }),
    occurred_at: '2026-12-13T10:00:15Z' };
  store.replaceSnapshot({
    agents: [{ id: 'architect', lifecycle_state: 'IDLE', current_task: null }],
    world: [{ agent_id: 'architect', state: 'IDLE', activity: 'Task failed reset',
      updated_at: '2026-12-13T10:00:20Z' }],
    events: [staleRunning],
  });
  assert.equal(store.getSnapshot().agents[0].lifecycle_state, 'IDLE');
  assert.equal(store.getSnapshot().world[0].state, 'IDLE');
  assert.equal(store.getSnapshot().agentStateCursors.architect, undefined);
  store.ingestEvent(staleRunning);
  assert.equal(store.getSnapshot().agents[0].lifecycle_state, 'IDLE');
  assert.equal(store.getSnapshot().world[0].activity, 'Task failed reset');
});

test('a successful REST snapshot removes only gaps whose missing sequences are now present', () => {
  const store = createRuntimeStore();
  store.ingestEvent(event(90));
  store.ingestEvent(event(92));
  store.replaceSnapshot({ events: [event(90), event(91), event(92)] });
  assert.deepEqual(store.getSnapshot().sequenceGaps, []);
  store.ingestEvent(event(95));
  store.replaceSnapshot({ events: [event(95)] });
  assert.deepEqual(store.getSnapshot().sequenceGaps, [{ from: 93, to: 94 }]);
  assert.equal(store.getSnapshot().lastSequence, 95);
});

test('partial snapshot recovery reports each remaining missing sequence range once', () => {
  const store = createRuntimeStore();
  store.ingestEvent(event(90));
  store.ingestEvent(event(93));
  store.replaceSnapshot({ events: [event(90), event(91), event(93)] });
  assert.deepEqual(store.getSnapshot().sequenceGaps, [{ from: 92, to: 92 }]);
});

test('REST replay sorts delayed pages, deduplicates repeated sequences, and remains bounded', async () => {
  const store = createRuntimeStore();
  store.ingestEvent(event(10));
  store.ingestEvent(event(13));
  const result = await replayEventsAfter(store, async () => [event(13), event(11), event(12), event(13)], 10);
  assert.deepEqual(result, { cursor: 13, received: 4 });
  assert.deepEqual(store.getSnapshot().events.map((item) => item.sequence), [10, 11, 12, 13]);
  assert.deepEqual(store.getSnapshot().sequenceGaps, []);
  for (let sequence = 14; sequence < 620; sequence += 1) store.ingestEvent(event(sequence));
  assert.equal(store.getSnapshot().events.length, 500);
  assert.equal(store.getSnapshot().lastSequence, 619);
});

test('reconnection delay increases and stays bounded', () => {
  assert.equal(reconnectDelay(1), 500);
  assert.equal(reconnectDelay(2), 1000);
  assert.equal(reconnectDelay(5), 8000);
  assert.equal(reconnectDelay(20), 8000);
});
