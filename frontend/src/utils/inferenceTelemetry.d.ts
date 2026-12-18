import type { RuntimeEvent } from '../types';
export interface AgentInferenceTelemetry {
  agentId: string; status: string; provider: string | null; model: string | null;
  latencyMs: number | null; inputTokens: number | null; outputTokens: number | null;
  retryCount: number; failureType: string | null; failureStage: string | null;
  failureReason: string | null; attempts: Record<string, unknown>[];
}
export interface MissionInferenceTelemetry {
  events: RuntimeEvent[]; agents: AgentInferenceTelemetry[]; provider: string | null;
  model: string | null; logicalCalls: number; retries: number; physicalAttempts: number;
  inputTokens: number; outputTokens: number; totalTokens: number;
}
export function missionInferenceTelemetry(events: RuntimeEvent[], taskId: string): MissionInferenceTelemetry;
import type { Mission } from '../types';
export function missionDurationSeconds(mission: Mission | null | undefined, now?: number): number | null;
