import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';

test('character batch preserves geometry, motion indices, accents and disposal', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom' });
  try {
    const { createCharacterBatch } = await server.ssrLoadModule('/src/components/lab/characterBatch.ts');
    const ids = ['architect', 'sentinel', 'analyst', 'specter', 'mnemos'];
    const batch = createCharacterBatch(ids.map(id => ({ id, accent: '#12abcd' })));
    assert.equal(batch.group.children.length, 2);
    let triangles = 0, disposed = 0;
    const indices = new Set();
    for (const mesh of batch.group.children) {
      const geometry = mesh.geometry;
      triangles += (geometry.index?.count ?? geometry.attributes.position.count) / 3;
      const origins = geometry.getAttribute('labCharacterOrigin');
      assert.equal(origins.count, geometry.attributes.position.count);
      for (let i = 0; i < origins.count; i++) indices.add(origins.getW(i));
      geometry.addEventListener('dispose', () => disposed++);
      mesh.material.addEventListener('dispose', () => disposed++);
      const shader = { uniforms: {}, vertexShader: '#include <begin_vertex>' };
      mesh.material.onBeforeCompile(shader);
      assert.equal(shader.uniforms.labCharacterIdle, batch.uniforms.labCharacterIdle);
      assert.match(shader.vertexShader, /transformed.x/);
    }
    assert.equal(triangles, 3048);
    assert.deepEqual([...indices].sort(), [0, 1, 2, 3, 4]);
    batch.dispose();
    assert.equal(disposed, 4);
  } finally { await server.close(); }
});

test('frame timing reports focus loss and frame percentiles', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom' });
  try {
    const { FrameTiming } = await server.ssrLoadModule('/src/components/lab/renderTiming.ts');
    const timing = new FrameTiming(0);
    for (const t of [0, 20, 40, 1040]) timing.add(t, t !== 40, true);
    const result = timing.result();
    assert.equal(result.foreground, false);
    assert.equal(result.visible, true);
    assert.equal(result.medianMs, 20);
    assert.equal(result.durationMs, 1040);
    const interrupted = new FrameTiming(0);
    interrupted.add(0, true, true);
    interrupted.markUnfocused(); interrupted.markHidden();
    interrupted.add(20, true, true);
    assert.equal(interrupted.result().foreground, false);
    assert.equal(interrupted.result().visible, false);
  } finally { await server.close(); }
});
