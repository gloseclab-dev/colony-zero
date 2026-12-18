import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';
import { createRuntimeStore } from '../src/state/eventStore.js';

test('live messages are deduplicated, bounded and never replayed as live', () => {
  const store = createRuntimeStore();
  const event = (n, id = `m${n}`) => ({ sequence: n, id: `e${n}`, type: 'message.created', agent_id: 'architect',
    occurred_at: '2026-01-01T00:00:00Z', payload: { id, type: 'task.progress', sender: 'architect',
      recipient: 'sentinel', correlation_id: 'mission', payload: {} } });
  store.ingestEvent(event(1));
  assert.deepEqual(store.getSnapshot().liveMessages, []);
  for (let i = 2; i <= 20; i++) store.ingestEvent(event(i), { animate: true });
  assert.equal(store.getSnapshot().liveMessages.length, 12);
  store.ingestEvent(event(21, 'm20'), { animate: true });
  assert.equal(store.getSnapshot().liveMessages.at(-1).id, 'm20');
  store.ingestEvent(event(25), { animate: true });
  store.ingestEvent(event(23), { animate: true });
  assert.equal(store.getSnapshot().liveMessages.at(-1).id, 'm25');
  store.setStatus('reconnecting');
  assert.deepEqual(store.getSnapshot().liveMessages, []);
});

test('hub data distinguishes live signals, historical results and explicit assignments', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom' });
  try {
    const hub = await server.ssrLoadModule('/src/components/lab/hubData.ts');
    const nav = await server.ssrLoadModule('/src/components/lab/agentNavigation.ts');
    const message = { id: 'm', type: 'task.progress', sender_id: 'architect', recipient_id: 'sentinel',
      payload: { findings: [{ code: 'observed' }], evidence_ids: ['SYN-1'] } };
    assert.equal(hub.messageExcerpt(message), 'observed · SYN-1');
    assert.equal(hub.liveSignals([message], [{ id: 'm', receivedAt: 100 }], 101).length, 1);
    assert.equal(hub.liveSignals([message], [{ id: 'm', receivedAt: 100 }], 6100).length, 0);
    const agent = { id: 'architect', lifecycle_state: 'RUNNING' };
    const world = { agent_id: 'architect', state: 'RUNNING', workstation: 'Collective Intelligence Hub' };
    const intent = nav.intentFor(agent, world, true);
    assert.equal(intent.meeting, true);
    assert.equal(nav.intentFor(agent, { ...world, agent_id: 'sentinel' }, true), null);
    assert.equal(nav.intentFor(agent, world, false), null);
    const walker = nav.createWalker({ station: 'architect', working: false, active: false });
    for (let i = 0; i < 1200; i++) nav.advanceWalker(walker, intent, 1 / 30, 0);
    const point = nav.meetingPoint('architect');
    assert.ok(Math.hypot(walker.position.x - point.x, walker.position.z - point.z) < .05);
    assert.equal(walker.sit, 0);
    const result = hub.hubMission([{ status: 'COMPLETED', updated_at: '2026-01-01', result: {
      summaries: { analyst: { findings: [{ code: 'observed' }] } }, mission_synthesis: { summary: 'Summary' },
      source_ids: ['SYN-1'], memory_id: 'mem' } }], [{ id: 'mem' }]);
    assert.equal(result.synthesis, 'Summary');
    assert.equal(result.memoryPersisted, true);
    assert.deepEqual(result.sources, ['SYN-1']);
  } finally { await server.close(); }
});
