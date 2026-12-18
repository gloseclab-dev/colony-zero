import test from 'node:test';
import assert from 'node:assert/strict';
import { missionDurationSeconds, missionInferenceTelemetry } from '../src/utils/inferenceTelemetry.js';

const event = (sequence, agent, status, payload = {}) => ({
  sequence, id: String(sequence), type: 'llm.inference', task_id: 'mission-1',
  agent_id: agent, occurred_at: new Date(sequence).toISOString(), payload: {
    provider: 'gemini', model: 'gemini-test', status, ...payload,
  },
});

test('mission inference telemetry aggregates logical calls, attempts, retry tokens, and per-agent status', () => {
  const events = [
    event(1, 'analyst', 'started'),
    event(2, 'analyst', 'success', {
      latency_ms: 1400, input_tokens: 120, output_tokens: 44, retry_count: 1, attempt_count: 2,
      attempts: [{ attempt: 1, status: 'malformed' }, { attempt: 2, status: 'success' }],
    }),
    event(3, 'mnemos', 'started'),
    event(4, 'mnemos', 'failed', {
      failure_type: 'InvalidProviderResponse', failure_stage: 'json_decoding', failure_reason: 'malformed_json',
      retry_count: 1, attempt_count: 2, attempt_usage: { input_tokens: 88, output_tokens: 20, complete: true },
    }),
  ];
  const result = missionInferenceTelemetry(events, 'mission-1');
  assert.equal(result.provider, 'gemini');
  assert.equal(result.model, 'gemini-test');
  assert.equal(result.logicalCalls, 2);
  assert.equal(result.physicalAttempts, 4);
  assert.equal(result.retries, 2);
  assert.equal(result.inputTokens, 208);
  assert.equal(result.outputTokens, 64);
  assert.equal(result.totalTokens, 272);
  assert.deepEqual(result.agents.map((agent) => agent.status), ['success', 'failed']);
  assert.equal(result.agents[1].failureStage, 'json_decoding');
});

test('failed mission telemetry falls back to sanitized per-attempt failure details', () => {
  const result = missionInferenceTelemetry([
    event(8, 'specter', 'failed', {
      failure_type: 'ProviderUnavailable', latency_ms: 41739,
      attempts: [{ attempt: 1, status: 'failed', latency_ms: 41725,
        failure_stage: 'provider_request', failure_reason: 'ProviderUnavailable' }],
    }),
  ], 'mission-1');
  assert.equal(result.agents[0].failureType, 'ProviderUnavailable');
  assert.equal(result.agents[0].failureStage, 'provider_request');
  assert.equal(result.agents[0].failureReason, 'ProviderUnavailable');
  assert.equal(result.agents[0].latencyMs, 41739);
});

test('mission inference telemetry ignores other mission events and reports active calls without fake metrics', () => {
  const result = missionInferenceTelemetry([
    event(1, 'analyst', 'started'),
    { ...event(2, 'specter', 'success'), task_id: 'mission-elsewhere' },
  ], 'mission-1');
  assert.equal(result.logicalCalls, 0);
  assert.equal(result.physicalAttempts, 0);
  assert.equal(result.totalTokens, 0);
  assert.equal(result.agents[0].status, 'started');
  assert.equal(result.agents[0].latencyMs, null);
});

test('mission duration uses live start time or persisted duration and never invents missing timestamps', () => {
  assert.equal(missionDurationSeconds({ status: 'RUNNING', started_at: '2026-01-01T00:00:00Z' },
    Date.parse('2026-01-01T00:00:03Z')), 3);
  assert.equal(missionDurationSeconds({ status: 'COMPLETED', execution_duration_seconds: 4.25 }), 4.25);
  assert.equal(missionDurationSeconds({ status: 'COMPLETED' }), null);
});
