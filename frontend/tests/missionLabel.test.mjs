import test from 'node:test';
import assert from 'node:assert/strict';
import { missionLabel } from '../src/utils/missionLabel.js';

test('mission labels distinguish same-title runs with stable short IDs and timestamps', () => {
  const first = { id: '12345678-aa', title: 'Synthetic review', created_at: '2026-12-13T10:00:00Z' };
  const second = { id: '87654321-bb', title: 'Synthetic review', created_at: '2026-12-13T10:01:00Z' };
  const firstLabel = missionLabel(first);
  const secondLabel = missionLabel(second);
  assert.notEqual(firstLabel, secondLabel);
  assert.match(firstLabel, /12345678/);
  assert.match(secondLabel, /87654321/);
  assert.match(firstLabel, /Synthetic review/);
});

test('mission label does not invent an unavailable timestamp', () => {
  assert.match(missionLabel({ id: '12345678-aa', title: 'Review', created_at: '' }), /time unavailable/);
});
