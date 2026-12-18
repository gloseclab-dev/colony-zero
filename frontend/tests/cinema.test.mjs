import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';

test('cinematic presets and camera poses remain bounded for every station', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom' });
  try {
    const { graphicsPresets, shotPose } = await server.ssrLoadModule('/src/components/lab/cinema.ts');
    assert.ok(graphicsPresets.low.dpr < graphicsPresets.balanced.dpr);
    assert.ok(graphicsPresets.balanced.dpr < graphicsPresets.cinematic.dpr);
    assert.equal(graphicsPresets.low.detail, false);
    assert.equal(graphicsPresets.cinematic.detail, true);
    for (const shot of ['overview', 'command', 'portrait', 'workstation', 'hub', 'showcase']) {
      for (const id of ['architect', 'sentinel', 'analyst', 'specter', 'mnemos']) {
        const { eye, target } = shotPose(shot, id);
        assert.ok([...eye, ...target].every(Number.isFinite));
        assert.ok(Math.hypot(...eye.map((v, i) => v - target[i])) > 1);
      }
    }
  } finally { await server.close(); }
});
