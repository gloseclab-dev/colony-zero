import test from 'node:test';
import assert from 'node:assert/strict';
import { readJsonResponse } from '../src/api/response.js';

test('health endpoint HTML fallback produces a proxy-specific error instead of a JSON parse exception', async () => {
  const response = new Response('<!doctype html><html></html>', {
    status: 200,
    headers: { 'content-type': 'text/html' },
  });
  await assert.rejects(
    readJsonResponse(response, '/health'),
    /Expected JSON from \/health, but the server returned text\/html.*proxy/i,
  );
});

test('JSON success response is decoded', async () => {
  const response = Response.json({ status: 'ok', mode: 'mock' });
  assert.deepEqual(await readJsonResponse(response, '/health'), { status: 'ok', mode: 'mock' });
});

test('JSON API errors preserve backend detail', async () => {
  const response = Response.json({ detail: 'Task not found' }, { status: 404 });
  await assert.rejects(readJsonResponse(response, '/api/v1/tasks/missing'), /Task not found/);
});

test('malformed JSON returns a path-specific error', async () => {
  const response = new Response('{', { headers: { 'content-type': 'application/json' } });
  await assert.rejects(readJsonResponse(response, '/health'), /invalid JSON for \/health/i);
});
