import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';

test('living agents follow confirmed lifecycle and safe circulation routes', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom' });
  try {
    const nav = await server.ssrLoadModule('/src/components/lab/agentNavigation.ts');
    const { createLivingRig, createChairs } = await server.ssrLoadModule('/src/components/lab/livingRig.ts');
    const agent = { id: 'architect', lifecycle_state: 'IDLE' };
    const world = { agent_id: 'architect', state: 'IDLE', workstation: 'Command Nexus' };
    assert.equal(nav.intentFor(agent, world, false), null);
    assert.equal(nav.intentFor(agent, { ...world, state: 'RUNNING' }, true), null);
    assert.equal(nav.stationAt({ ...world, workstation: 'unknown' }), null);
    assert.equal(nav.intentFor({ ...agent, lifecycle_state: 'PAUSED' }, { ...world, state: 'PAUSED' }, true), null);
    const idle = nav.intentFor(agent, world, true);
    const running = nav.intentFor({ ...agent, lifecycle_state: 'RUNNING' }, { ...world, state: 'RUNNING' }, true);
    const walker = nav.createWalker(idle);
    const seen = new Set();
    for (let i = 0; i < 300; i++) { nav.advanceWalker(walker, running, 1 / 30, 0); seen.add(walker.animation); }
    assert.ok(seen.has('walking') && seen.has('sitting') && seen.has('working'));
    assert.equal(walker.sit, 1);
    for (let i = 0; i < 300; i++) nav.advanceWalker(walker, idle, 1 / 30, 0);
    assert.equal(walker.sit, 0);
    assert.equal(walker.work, 0);
    const before = { ...walker.position };
    nav.advanceWalker(walker, null, 1, 0);
    assert.deepEqual(walker.position, before);
    for (const from of nav.stationIds) for (const to of nav.stationIds) {
      const start = nav.stationPoint(from, 3.55);
      const path = nav.planPath(start, to, true, 4);
      let previous = start;
      for (const point of path) {
        for (let n = 0; n <= 20; n++) {
          const t = n / 20;
          assert.ok(Math.hypot(previous.x + (point.x - previous.x) * t,
            previous.z + (point.z - previous.z) * t) > 4.1, `${from} → ${to} crosses hub`);
        }
        previous = point;
      }
    }
    for (const id of nav.stationIds) {
      const rig = createLivingRig(id, '#12abcd');
      for (const mesh of rig.group.children) {
        const bones = mesh.geometry.getAttribute('labBone');
        assert.equal(bones.count, mesh.geometry.getAttribute('position').count);
        for (let i = 0; i < bones.count; i++) assert.ok(bones.getX(i) >= 0 && bones.getX(i) < 10);
      }
      rig.pose(walker, 1, true); rig.dispose();
    }
    createChairs().dispose();
  } finally { await server.close(); }
});
