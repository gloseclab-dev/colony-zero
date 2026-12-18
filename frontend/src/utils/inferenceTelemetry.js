export function missionInferenceTelemetry(events, taskId) {
  const rows = events.filter((event) => event.task_id === taskId && event.type === 'llm.inference')
    .sort((a, b) => a.sequence - b.sequence);
  const terminal = rows.filter((event) => ['success', 'failed', 'rejected', 'cancelled']
    .includes(event.payload?.status));
  const byAgent = new Map();
  for (const event of rows) {
    if (event.agent_id) byAgent.set(event.agent_id, event);
  }
  const finalByAgent = new Map();
  for (const event of terminal) if (event.agent_id) finalByAgent.set(event.agent_id, event);

  const tokenTotal = (key) => terminal.reduce((sum, event) => {
    const payload = event.payload ?? {};
    const direct = payload[key];
    const fallback = payload.attempt_usage?.[key];
    return sum + (Number.isSafeInteger(direct) && direct >= 0 ? direct
      : Number.isSafeInteger(fallback) && fallback >= 0 ? fallback : 0);
  }, 0);
  const providers = rows.filter((event) => typeof event.payload?.provider === 'string');
  const models = rows.filter((event) => typeof event.payload?.model === 'string');

  return {
    events: rows,
    agents: [...byAgent.entries()].map(([agentId, latest]) => {
      const completion = finalByAgent.get(agentId);
      const payload = completion?.payload ?? latest.payload ?? {};
      const attempts = Array.isArray(payload.attempts) ? payload.attempts : [];
      const lastAttempt = attempts.at(-1) ?? {};
      return {
        agentId,
        status: completion?.payload?.status ?? latest.payload?.status ?? 'unknown',
        provider: payload.provider ?? latest.payload?.provider ?? null,
        model: payload.model ?? latest.payload?.model ?? null,
        latencyMs: payload.latency_ms ?? lastAttempt.latency_ms ?? null,
        inputTokens: payload.input_tokens ?? payload.attempt_usage?.input_tokens ?? null,
        outputTokens: payload.output_tokens ?? payload.attempt_usage?.output_tokens ?? null,
        retryCount: Number.isSafeInteger(payload.retry_count) ? payload.retry_count : 0,
        failureType: payload.failure_type ?? null,
        failureStage: payload.failure_stage ?? lastAttempt.failure_stage ?? null,
        failureReason: payload.failure_reason ?? lastAttempt.failure_reason ?? null,
        attempts,
      };
    }),
    provider: providers.at(-1)?.payload.provider ?? null,
    model: models.at(-1)?.payload.model ?? null,
    logicalCalls: terminal.length,
    retries: terminal.reduce((sum, event) => sum + (Number.isSafeInteger(event.payload?.retry_count)
      ? event.payload.retry_count : 0), 0),
    physicalAttempts: terminal.reduce((sum, event) => sum + (Number.isSafeInteger(event.payload?.attempt_count)
      ? event.payload.attempt_count : event.payload?.status === 'success' ? 1 : 0), 0),
    inputTokens: tokenTotal('input_tokens'),
    outputTokens: tokenTotal('output_tokens'),
    totalTokens: tokenTotal('input_tokens') + tokenTotal('output_tokens'),
  };
}

export function missionDurationSeconds(mission, now = Date.now()) {
  if (!mission) return null;
  if (mission.status === 'RUNNING' && mission.started_at) {
    const started = Date.parse(mission.started_at);
    return Number.isFinite(started) ? Math.max(0, (now - started) / 1000) : null;
  }
  if (Number.isFinite(mission.execution_duration_seconds)) {
    return Math.max(0, mission.execution_duration_seconds);
  }
  if (mission.started_at && mission.completed_at) {
    const started = Date.parse(mission.started_at);
    const finished = Date.parse(mission.completed_at);
    if (Number.isFinite(started) && Number.isFinite(finished) && finished >= started) {
      return (finished - started) / 1000;
    }
  }
  return null;
}
