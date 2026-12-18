import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { colonyProxy } from '../vite.proxy.mjs';

test('health and existing API paths proxy to the loopback backend, while WebSocket remains local', () => {
  assert.equal(colonyProxy['/health'], 'http://127.0.0.1:8000');
  assert.equal(colonyProxy['/api'], 'http://127.0.0.1:8000');
  assert.deepEqual(colonyProxy['/ws'], { target: 'ws://127.0.0.1:8000', ws: true });
  assert.ok(Object.keys(colonyProxy).every((route) => route.startsWith('/')));
});

test('explicit backend port remains loopback-only for HTTP and WebSocket', () => {
  const output = execFileSync(process.execPath, ['--input-type=module', '-e',
    "import { colonyProxy } from './vite.proxy.mjs'; console.log(JSON.stringify(colonyProxy))"], {
    cwd: new URL('..', import.meta.url),
    env: { ...process.env, COLONY_PORT: '18001' }, encoding: 'utf8',
  });
  assert.deepEqual(JSON.parse(output), {
    '/health': 'http://127.0.0.1:18001', '/api': 'http://127.0.0.1:18001',
    '/ws': { target: 'ws://127.0.0.1:18001', ws: true },
  });
});
