import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';

test('laboratory geometry is bounded, batched and disposable', async () => {
  const server = await createServer({
    configFile: false,
    server: { middlewareMode: true },
    appType: 'custom',
  });
  try {
    const { createLabGeometry, disposeLabGeometry } =
      await server.ssrLoadModule('/src/components/lab/labGeometry.ts');
    const group = createLabGeometry({});
    let meshes = 0;
    let triangles = 0;
    let disposed = 0;
    group.traverse((object) => {
      if (!object.isMesh) return;
      meshes++;
      const geometry = object.geometry;
      triangles += (geometry.index?.count ?? geometry.attributes.position.count) / 3;
      geometry.computeBoundingSphere();
      assert.ok(Number.isFinite(geometry.boundingSphere.radius));
      geometry.addEventListener('dispose', () => disposed++);
    });
    assert.ok(meshes > 0 && meshes < 50);
    assert.ok(triangles < 22000);
    disposeLabGeometry(group);
    assert.equal(disposed, meshes);
  } finally {
    await server.close();
  }
});
