import test from 'node:test';
import assert from 'node:assert/strict';
import { setOperatorToken, operatorHeaders, operatorProtocols, verifyOperator } from '../src/api/operatorSession.js';

test('operator credentials are explicit, in-memory and cleared on lock', () => {
  const token = 'test_'.repeat(10);
  setOperatorToken('');
  assert.deepEqual(operatorHeaders(), {});
  assert.deepEqual(operatorProtocols(), ['colony.v1']);
  setOperatorToken(token);
  assert.equal(operatorHeaders()['X-Colony-Operator-Token'], token);
  assert.deepEqual(operatorProtocols(), ['colony.v1', 'colony.auth.' + token]);
  setOperatorToken('invalid');
  assert.deepEqual(operatorHeaders(), {});
});

test('verification sends credentials only to the local session endpoint', async () => {
  const original = globalThis.fetch;
  const token = 'test_'.repeat(10);
  let calls = 0;
  globalThis.fetch = async (path, options) => {
    calls++;
    assert.equal(path, '/api/v1/session');
    assert.equal(options.redirect, 'error');
    assert.equal(options.headers['X-Colony-Operator-Token'], token);
    return { ok: true, headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ status: 'authorized' }) };
  };
  try {
    assert.equal(await verifyOperator('invalid'), false);
    assert.equal(await verifyOperator(token), true);
    assert.equal(calls, 1);
  } finally { globalThis.fetch = original; setOperatorToken(''); }
});
