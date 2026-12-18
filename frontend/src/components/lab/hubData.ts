import type { ColonyMessage, MemoryRecord, Mission } from '../../types';

export const SIGNAL_LIFETIME_MS = 6000;
export type LiveReceipt = { id: string; receivedAt: number };
export function liveSignals(messages: ColonyMessage[], receipts: LiveReceipt[], now: number) {
  const byId = new Map(messages.map((message) => [message.id, message]));
  const seen = new Set<string>();
  return [...receipts].reverse().filter(({ id, receivedAt }) => {
    if (seen.has(id) || now < receivedAt || now - receivedAt >= SIGNAL_LIFETIME_MS || !byId.has(id)) return false;
    seen.add(id); return true;
  }).slice(0, 3).map(({ id, receivedAt }) => ({ message: byId.get(id)!, receivedAt }));
}

// Show only protocol data suitable for a short bubble; full envelopes stay in Communications.
export function messageExcerpt(message: ColonyMessage) {
  const p = message.payload;
  const codes = Array.isArray(p.findings) ? p.findings.flatMap((item) =>
    item && typeof item === 'object' && typeof item.code === 'string' ? [item.code] : []) : [];
  const refs = Array.isArray(p.event_ids) ? p.event_ids : Array.isArray(p.evidence_ids) ? p.evidence_ids : [];
  const values = [...codes, ...refs].filter((v): v is string => typeof v === 'string').slice(0, 4);
  const text = values.length ? values.join(' · ') : typeof p.finding_code === 'string' ? p.finding_code :
    typeof p.dataset_id === 'string' ? p.dataset_id : message.type;
  return text.replace(/\s+/g, ' ').slice(0, 100);
}

export function hubMission(tasks: Mission[], memories: MemoryRecord[]) {
  const task = tasks.find((item) => item.status === 'RUNNING') ??
    [...tasks].filter((item) => item.status === 'COMPLETED').sort((a, b) =>
      Date.parse(b.completed_at ?? b.updated_at) - Date.parse(a.completed_at ?? a.updated_at))[0];
  const result = task?.status === 'COMPLETED' ? task.result : null;
  const summaries = result?.summaries as Record<string, unknown> | undefined;
  const analyst = summaries?.analyst as Record<string, unknown> | undefined;
  const architect = result?.mission_synthesis as Record<string, unknown> | undefined;
  const memoryId = typeof result?.memory_id === 'string' ? result.memory_id : null;
  return { task, findings: Array.isArray(analyst?.findings) ? analyst.findings.slice(0, 4) as Record<string, unknown>[] : [],
    sources: Array.isArray(result?.source_ids) ? result.source_ids.filter((x): x is string => typeof x === 'string').slice(0, 8) : [],
    synthesis: typeof architect?.summary === 'string' ? architect.summary.slice(0, 300) : null,
    memoryId, memoryPersisted: !!memoryId && memories.some((memory) => memory.id === memoryId) };
}
