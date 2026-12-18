import type { Agent, ColonyMessage, MemoryRecord, Mission, RuntimeEvent, RuntimeStatus, WorldState } from '../types';

export interface SequenceGap { from: number; to: number }
export interface RuntimeSnapshot {
  agents: Agent[]; world: WorldState[]; tasks: Mission[]; messages: ColonyMessage[];
  events: RuntimeEvent[]; memories: MemoryRecord[]; status: RuntimeStatus;
  error: string | null; sequenceGaps: SequenceGap[]; lastSequence: number | null;
  lastLiveMessageId: string | null; mode: string; provider: string; model: string;
  liveMessages: { id: string; receivedAt: number }[];
  agentStateCursors: Record<string, number>;
}
export interface EventStore {
  getSnapshot(): RuntimeSnapshot;
  subscribe(listener: () => void): () => void;
  setResource(name: keyof Pick<RuntimeSnapshot, 'agents'|'world'|'tasks'|'messages'|'events'|'memories'>,
              items: unknown[], key?: string): void;
  setStatus(status: RuntimeStatus): void;
  setError(error: string | null): void;
  replaceSnapshot(snapshot: Partial<RuntimeSnapshot> & { provider?: string; model?: string }): void;
  ingestEvent(event: RuntimeEvent, options?: { animate?: boolean }): { duplicate: boolean; gap: SequenceGap | null };
  upsert(name: 'tasks'|'agents'|'messages'|'memories'|'world', item: unknown, key?: string): void;
}
export function createRuntimeStore(): EventStore;
export function mergeEvents(existing: RuntimeEvent[], incoming: RuntimeEvent[], limit?: number): RuntimeEvent[];
export function detectSequenceGap(previousSequence: number | null, nextSequence: number): SequenceGap | null;
