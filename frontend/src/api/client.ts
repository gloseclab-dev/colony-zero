import type { ActivityRecord, Agent, ColonyMessage, HealthStatus, MemoryRecord, Mission, RuntimeEvent, WorldState } from '../types';
import { readJsonResponse } from './response';
import { operatorHeaders } from './operatorSession.js';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, redirect: 'error',
    headers: { 'Content-Type': 'application/json', ...init?.headers, ...operatorHeaders() } });
  return readJsonResponse<T>(response, path);
}

export const api = {
  health: () => request<HealthStatus>('/health'),
  agents: () => request<Agent[]>('/api/v1/agents'),
  activity: (agentId: string) => request<ActivityRecord[]>(`/api/v1/agents/${encodeURIComponent(agentId)}/activity?limit=50`),
  world: () => request<WorldState[]>('/api/v1/world'),
  tasks: () => request<Mission[]>('/api/v1/tasks?limit=100'),
  task: (taskId: string) => request<Mission>(`/api/v1/tasks/${encodeURIComponent(taskId)}`),
  messages: (filters: { agent_id?: string; message_type?: string; correlation_id?: string } = {}) => {
    const query = new URLSearchParams({ limit: '500' });
    Object.entries(filters).forEach(([key, value]) => value && query.set(key, value));
    return request<ColonyMessage[]>(`/api/v1/messages?${query}`);
  },
  events: (filters: { after?: number; task_id?: string; agent_id?: string; event_type?: string } = {}) => {
    const query = new URLSearchParams({ limit: '500' });
    Object.entries(filters).forEach(([key, value]) => value !== undefined && query.set(key, String(value)));
    return request<RuntimeEvent[]>(`/api/v1/events?${query}`);
  },
  eventsAfter: (sequence: number) => request<RuntimeEvent[]>(`/api/v1/events?limit=500&after=${sequence}`),
  missionEvents: (taskId: string, after?: number) => {
    const query = new URLSearchParams({ limit: '500', task_id: taskId });
    if (after !== undefined) query.set('after', String(after));
    return request<RuntimeEvent[]>(`/api/v1/events?${query}`);
  },
  memories: () => request<MemoryRecord[]>('/api/v1/memories?limit=200'),
  searchMemories: (payload: { agent_id: string; request: { query: string; include_private: boolean; include_collective: boolean; max_results: number; kind?: string; source_mission_id?: string } }) =>
    request<{ agent_id: string; applied_scopes: string[]; result_count: number; context_size_bytes: number; latency_ms: number; records: MemoryRecord[] }>(
      '/api/v1/memories/search', { method: 'POST', body: JSON.stringify(payload) },
    ),
  memoryGovernance: (scope: string, memoryId: string, action: string, token: string) =>
    request<MemoryRecord>(`/api/v1/memory-governance/${scope}/${encodeURIComponent(memoryId)}`, {
      method: 'POST', headers: { 'X-Colony-Reviewer-Token': token },
      body: JSON.stringify({ action, reason_code: action === 'approve' ? 'evidence_verified' : 'operator_request' }),
    }),
  requestPublication: (memoryId: string, token: string) => request<Record<string, unknown>>(
    `/api/v1/memories/${encodeURIComponent(memoryId)}/publication-requests`,
    { method: 'POST', headers: { 'X-Colony-Reviewer-Token': token } },
  ),
  publicationQueue: (token: string) => request<Record<string, unknown>[]>(
    '/api/v1/memory-publications?status=pending', { headers: { 'X-Colony-Reviewer-Token': token } },
  ),
  decidePublication: (id: string, decision: 'approve' | 'reject', token: string) => request<Record<string, unknown>>(
    `/api/v1/memory-publications/${encodeURIComponent(id)}/decision`,
    { method: 'POST', headers: { 'X-Colony-Reviewer-Token': token }, body: JSON.stringify({ decision }) },
  ),
  memoryConflicts: (token: string) => request<Record<string, unknown>[]>(
    '/api/v1/memory-conflicts?status=open', { headers: { 'X-Colony-Reviewer-Token': token } },
  ),
  collectiveMemoriesForReview: (token: string) => request<MemoryRecord[]>(
    '/api/v1/memories/collective?limit=200', { headers: { 'X-Colony-Reviewer-Token': token } },
  ),
  runDemo: () => request<Mission>('/api/v1/demo/run', { method: 'POST' }),
  cancelTask: (taskId: string) => request<Mission>(`/api/v1/tasks/${encodeURIComponent(taskId)}/cancel`, { method: 'POST' }),
  setAgentPaused: (agentId: string, paused: boolean) => request<Agent>(
    `/api/v1/agents/${encodeURIComponent(agentId)}/${paused ? 'pause' : 'resume'}`, { method: 'POST' },
  ),
};

export async function loadSnapshot() {
  const [health, agents, world, tasks, messages, events, memories] = await Promise.all([
    api.health(), api.agents(), api.world(), api.tasks(), api.messages(), api.events(), api.memories(),
  ]);
  return { mode: health.mode, provider: health.provider, model: health.model,
    agents, world, tasks, messages, events, memories };
}
