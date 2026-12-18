import type { Agent, ColonyMessage, Mission, RuntimeEvent } from '../../types';
import { api } from '../../api/client';

export type ReplayFrame = { agents: Agent[]; messages: ColonyMessage[]; events: RuntimeEvent[]; status: string };
export type ReplayTrack = { events: RuntimeEvent[]; offsets: number[]; duration: number; truncated: boolean };

// Fetch only persisted events. No runtime store writes or mutation endpoints are used.
export async function loadReplay(taskId: string): Promise<ReplayTrack> {
  const first = await api.missionEvents(taskId);
  let events = first.length < 500 ? first : await api.missionEvents(taskId, 1);
  if (first[0]?.sequence === 1 && !events.some((e) => e.sequence === 1)) events = [first[0], ...events];
  const collected = [...events];
  while (events.length >= 500 && collected.length < 5000) {
    const last = events.at(-1)?.sequence;
    if (last === undefined) break;
    events = await api.missionEvents(taskId, last);
    if (!events.length || events[0].sequence <= last) break;
    collected.push(...events);
  }
  const unique = [...new Map(collected.filter((e) => e.task_id === taskId).map((e) => [e.sequence, e])).values()];
  return makeTrack(unique, collected.length >= 5000);
}

export function makeTrack(input: RuntimeEvent[], truncated = false): ReplayTrack {
  const events = [...new Map(input.filter((e) => Number.isInteger(e.sequence)).map((e) => [e.sequence, e])).values()]
    .sort((a, b) => a.sequence - b.sequence);
  const base = Date.parse(events[0]?.occurred_at ?? '');
  let previous = -1;
  const offsets = events.map((event) => {
    const time = Date.parse(event.occurred_at);
    // Preserve sequence order for equal/missing timestamps without rewriting recorded timestamps.
    previous = Math.max(previous + 1, Number.isFinite(time - base) ? time - base : 0);
    return previous;
  });
  return { events, offsets, duration: offsets.at(-1) ?? 0, truncated };
}

export function replayAt(track: ReplayTrack, cursor: number, identities: Agent[], task: Mission): ReplayFrame {
  const events = track.events.filter((_, i) => track.offsets[i] <= cursor);
  const states = new Map<string, string>();
  const messages: ColonyMessage[] = [];
  let status = 'UNKNOWN';
  for (const event of events) {
    if (event.type === 'agent.state' && event.agent_id && typeof event.payload.state === 'string')
      states.set(event.agent_id, event.payload.state);
    if (event.type === 'task.queued') status = 'QUEUED';
    if (event.type === 'task.started' || event.type === 'task.running') status = 'RUNNING';
    if (event.type === 'task.completed') status = 'COMPLETED';
    if (event.type === 'task.failed') status = 'FAILED';
    if (event.type === 'task.cancelled') status = 'CANCELLED';
    const p = event.payload;
    if (event.type === 'message.created' && typeof p.id === 'string' && typeof p.sender === 'string' &&
        typeof p.recipient === 'string' && typeof p.type === 'string') {
      messages.push({ id: p.id, sequence: event.sequence, type: p.type, sender_id: p.sender, recipient_id: p.recipient,
        correlation_id: event.task_id ?? '', created_at: typeof p.created_at === 'string' ? p.created_at : event.occurred_at,
        payload: p.payload && typeof p.payload === 'object' ? p.payload as Record<string, unknown> : {} });
    }
  }
  const base = Date.parse(track.events[0]?.occurred_at ?? '');
  const started = Date.parse(task.started_at ?? '');
  if (!['COMPLETED', 'FAILED', 'CANCELLED'].includes(status) && Number.isFinite(base) && Number.isFinite(started) && base + cursor >= started)
    status = 'RUNNING';
  return { events, messages, status, agents: identities.map((agent) => ({ ...agent,
    lifecycle_state: states.get(agent.id) ?? 'UNKNOWN',
    current_task: states.has(agent.id) && !['IDLE', 'PAUSED', 'STOPPED', 'FAILED'].includes(states.get(agent.id)!)
      ? { id: task.id, title: task.title } : null,
  })) };
}
