import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';

test('distinct batched characters stay within the triangle budget and dispose resources', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom' });
  try {
    const { createCharacter } = await server.ssrLoadModule('/src/components/lab/agentCharacters.ts');
    const signatures = new Set();
    for (const id of ['architect', 'sentinel', 'analyst', 'specter', 'mnemos']) {
      const model = createCharacter(id, '#12abcd');
      let triangles = 0, meshes = 0, disposed = 0;
      const positions = [];
      model.group.traverse((object) => {
        if (!object.isMesh) return;
        meshes++;
        const geometry = object.geometry;
        triangles += (geometry.index?.count ?? geometry.attributes.position.count) / 3;
        positions.push(Array.from(geometry.attributes.position.array).join(','));
        geometry.addEventListener('dispose', () => disposed++);
      });
      assert.equal(meshes, 3);
      assert.ok(triangles <= 1100, `${id}: ${triangles} triangles`);
      assert.equal(model.group.children[2].material.color.getHexString(), '12abcd');
      signatures.add(positions.join('|'));
      model.dispose();
      assert.equal(disposed, meshes);
    }
    assert.equal(signatures.size, 5);
  } finally { await server.close(); }
});
