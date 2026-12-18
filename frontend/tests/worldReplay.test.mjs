import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';

test('replay preserves ordering, unknown states and recorded messages without mutating live identities', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom' });
  try {
    const { makeTrack, replayAt, loadReplay } = await server.ssrLoadModule('/src/components/lab/replay.ts');
    const event = (sequence, type, payload, agent_id = null) => ({ sequence, id: `e${sequence}`, type, payload,
      agent_id, task_id: 't', occurred_at: '2026-01-01T00:00:00Z' });
    const events = [event(3, 'message.created', { id: 'm', sender: 'a', recipient: 'b', type: 'task.progress', payload: {} }),
      event(2, 'agent.state', { state: 'RUNNING' }, 'a'), event(1, 'task.queued', {}), event(4, 'task.completed', {})];
    const track = makeTrack([...events, events[1]]);
    assert.deepEqual(track.events.map(e => e.sequence), [1, 2, 3, 4]);
    assert.deepEqual(track.offsets, [0, 1, 2, 3]);
    const agents = [{ id: 'a', lifecycle_state: 'IDLE' }, { id: 'b', lifecycle_state: 'IDLE' }];
    const task = { id: 't', title: 'Test' };
    const mid = replayAt(track, 2, agents, task);
    assert.equal(mid.agents[0].lifecycle_state, 'RUNNING');
    assert.equal(mid.agents[1].lifecycle_state, 'UNKNOWN');
    assert.equal(mid.messages[0].id, 'm');
    assert.equal(replayAt(track, 3, agents, task).status, 'COMPLETED');
    assert.equal(agents[0].lifecycle_state, 'IDLE');
    const calls = [], original = globalThis.fetch;
    try {
      globalThis.fetch = async (url, options) => {
        calls.push({ url, method: options?.method ?? 'GET' });
        return new Response(JSON.stringify(events), { headers: { 'content-type': 'application/json' } });
      };
      const loaded = await loadReplay('t');
      assert.equal(loaded.events.length, 4);
      assert.ok(calls.length && calls.every(c => c.method === 'GET' && c.url.startsWith('/api/v1/events?')));
    } finally { globalThis.fetch = original; }
  } finally { await server.close(); }
});
