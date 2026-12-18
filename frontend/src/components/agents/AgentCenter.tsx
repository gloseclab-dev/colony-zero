import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { runtimeStore } from '../../state/runtimeStore';
import type { ActivityRecord, Agent, RuntimeEvent } from '../../types';
import { EmptyState, StatusPill } from '../common/JsonPanel';

export function AgentCenter({ agents, events }: { agents: Agent[]; events: RuntimeEvent[] }) {
  const [selectedId, setSelectedId] = useState<string | null>(agents[0]?.id ?? null);
  const [activity, setActivity] = useState<ActivityRecord[]>([]);
  const [error, setError] = useState<string | null>(null);
  const selected = agents.find((agent) => agent.id === selectedId) ?? agents[0] ?? null;
  const latestInference = selected
    ? [...events].filter((event) => event.agent_id === selected.id && event.type === 'llm.inference')
      .sort((a, b) => b.sequence - a.sequence)[0]
    : null;
  const inferenceAttempts = Array.isArray(latestInference?.payload?.attempts)
    ? latestInference.payload.attempts as Record<string, unknown>[] : [];

  useEffect(() => {
    if (!selected) return;
    let active = true;
    api.activity(selected.id).then((rows) => { if (active) setActivity(rows); })
      .catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [selected?.id]);

  async function togglePause(agent: Agent) {
    setError(null);
    try { runtimeStore.upsert('agents', await api.setAgentPaused(agent.id, agent.lifecycle_state !== 'PAUSED')); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Agent control failed'); }
  }

  return <div className="view-stack">
    <div className="view-heading"><div><p className="eyebrow">PERSONNEL / LIVE ROSTER</p><h1>Agent control center</h1><p>Identity, lifecycle, workstation, and activity read from the local runtime.</p></div></div>
    {error && <div className="inline-error" role="alert">{error}</div>}
    <div className="agent-center-layout">
      <section className="agent-roster panel">
        <div className="panel-heading"><span className="section-kicker">REGISTERED AGENTS</span><small>{agents.length} identities</small></div>
        {agents.map((agent) => <button key={agent.id} onClick={() => setSelectedId(agent.id)} className={`roster-row ${selected?.id === agent.id ? 'selected' : ''} accent-${agent.personality.visual_accent}`}>
          <span className="roster-avatar">{agent.name.slice(0, 1)}</span><span className="roster-copy"><b>{agent.name}</b><small>{agent.role}</small></span><StatusPill status={agent.lifecycle_state} />
        </button>)}
        {agents.length === 0 && <EmptyState title="Registry unavailable" detail="Agent identities will appear after the backend connects." />}
      </section>
      {selected && <section className="panel agent-detail">
        <div className="agent-detail-top"><div><span className={`agent-orb accent-${selected.personality.visual_accent}`}>{selected.name.slice(0, 1)}</span><div><p className="eyebrow">AGENT ID / {selected.id.toUpperCase()}</p><h2>{selected.name}</h2><p>{selected.role}</p></div></div>
          <StatusPill status={selected.lifecycle_state} />
        </div>
        <div className="detail-metrics agent-metrics">
          <div><span>PERSONALITY</span><b>{selected.personality.voice}</b></div>
          <div><span>TRAITS</span><b>{selected.personality.traits.join(' · ')}</b></div>
          <div><span>WORKSTATION</span><b>{selected.workstation}</b></div>
          <div><span>CURRENT TASK</span><b>{selected.current_task?.title ?? 'No active task'}</b></div>
          <div><span>INFERENCE PROVIDER / MODEL</span><b>{String(latestInference?.payload?.provider ?? '—')} · {String(latestInference?.payload?.model ?? '—')}</b></div>
          <div><span>INFERENCE STATE</span><b>{String(latestInference?.payload?.status ?? 'No inference recorded').toUpperCase()}</b></div>
          <div><span>LATENCY</span><b>{typeof latestInference?.payload?.latency_ms === 'number' ? `${(latestInference.payload.latency_ms / 1000).toFixed(2)} s` : '—'}</b></div>
          <div><span>TOKENS IN / OUT</span><b>{String(latestInference?.payload?.input_tokens ?? '—')} / {String(latestInference?.payload?.output_tokens ?? '—')}</b></div>
          <div><span>RETRIES</span><b>{String(latestInference?.payload?.retry_count ?? 0)}</b></div>
        </div>
        {latestInference && ['failed', 'rejected'].includes(String(latestInference.payload?.status)) &&
          <div className="inference-failure agent-inference-error" role="alert">
            {String(latestInference.payload?.failure_type ?? 'Provider failure')}
            {latestInference.payload?.failure_stage ? ` · ${String(latestInference.payload.failure_stage)}` : ''}
            {latestInference.payload?.failure_reason ? ` · ${String(latestInference.payload.failure_reason)}` : ''}
          </div>}
        {inferenceAttempts.length > 0 ? <div className="agent-attempts"><span className="section-kicker">PHYSICAL ATTEMPTS</span>
          {inferenceAttempts.map((attempt, index) => <div key={index}><b>ATTEMPT {String(attempt.attempt ?? index + 1)}</b><span>{String(attempt.status ?? 'unknown')}</span><span>{typeof attempt.latency_ms === 'number' ? `${(attempt.latency_ms / 1000).toFixed(2)} s` : '—'}</span></div>)}
        </div> : null}
        <button className={selected.lifecycle_state === 'PAUSED' ? 'secondary-action' : 'primary-action'}
          onClick={() => void togglePause(selected)} disabled={!['IDLE', 'PAUSED'].includes(selected.lifecycle_state)}>
          {selected.lifecycle_state === 'PAUSED' ? 'RESUME AGENT' : 'PAUSE AGENT'}
        </button>
        <div className="activity-panel"><div className="panel-heading"><span className="section-kicker">ACTIVITY HISTORY</span><small>Persisted runtime records</small></div>
          {activity.map((item) => <div className="activity-row" key={item.id}><time>{new Date(item.created_at).toLocaleTimeString()}</time><b>{item.type.replaceAll('.', ' ').toUpperCase()}</b><span>{item.task_title ?? JSON.stringify(item.details)}</span></div>)}
          {activity.length === 0 && <EmptyState title="No activity recorded" detail="Agent activity will be listed here as the runtime changes state." />}
        </div>
      </section>}
    </div>
  </div>;
}
