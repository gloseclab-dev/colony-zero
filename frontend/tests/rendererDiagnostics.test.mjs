import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createWithRendererDiagnostics, RendererInitializationError, rendererFailureDetail,
} from '../src/components/lab/rendererDiagnostics.js';

test('creates exactly one renderer without a separate probe', () => {
  let calls = 0;
  const renderer = {};
  assert.equal(createWithRendererDiagnostics(() => { calls++; return renderer; }), renderer);
  assert.equal(calls, 1);
});

test('preserves the native initialization exception and its diagnostic', () => {
  const cause = new Error('Error creating WebGL context.');
  assert.throws(() => createWithRendererDiagnostics(() => { throw cause; }), (error) => {
    assert.ok(error instanceof RendererInitializationError);
    assert.equal(error.cause, cause);
    assert.equal(rendererFailureDetail(error), 'Error: Error creating WebGL context.');
    return true;
  });
});

test('handles non-Error exceptions and bounds diagnostic messages', () => {
  assert.equal(rendererFailureDetail(new RendererInitializationError(null)),
    'The renderer did not provide an exception message.');
  assert.equal(rendererFailureDetail(new RendererInitializationError(new Error('x'.repeat(500)))).length, 240);
  assert.equal(new Error('scene failure') instanceof RendererInitializationError, false);
});
