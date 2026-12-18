import { useMemo, useState } from 'react';
import type { Agent, Mission, RuntimeEvent } from '../../types';
import { EmptyState } from '../common/JsonPanel';
import { missionLabel } from '../../utils/missionLabel';

export function EventTimeline({ events, agents, tasks, gaps }: {
  events: RuntimeEvent[]; agents: Agent[]; tasks: Mission[]; gaps: { from: number; to: number }[];
}) {
  const [agentFilter, setAgentFilter] = useState('ALL');
  const [taskFilter, setTaskFilter] = useState('ALL');
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [selectedSequence, setSelectedSequence] = useState<number | null>(null);
  const types = [...new Set(events.map((event) => event.type))].sort();
  const filtered = useMemo(() => events.filter((event) =>
    (agentFilter === 'ALL' || event.agent_id === agentFilter) &&
    (taskFilter === 'ALL' || event.task_id === taskFilter) &&
    (typeFilter === 'ALL' || event.type === typeFilter)),
  [events, agentFilter, taskFilter, typeFilter]);
  const selected = filtered.find((event) => event.sequence === selectedSequence) ?? filtered.at(-1) ?? null;

  return <div className="view-stack">
    <div className="view-heading"><div><p className="eyebrow">OBSERVABILITY / SEQUENCED LOG</p><h1>Event timeline</h1><p>Persistent runtime events are ordered by SQLite sequence and replayed over REST.</p></div></div>
    {gaps.length > 0 && <div className="gap-banner" role="status">A sequence gap was detected ({gaps.slice(-1)[0].from}–{gaps.slice(-1)[0].to}). The client attempted REST replay; older event pages remain available by sequence.</div>}
    <div className="filter-bar panel">
      <label>AGENT<select value={agentFilter} onChange={(event) => setAgentFilter(event.target.value)}><option value="ALL">ALL AGENTS</option>{agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}</select></label>
      <label>MISSION<select value={taskFilter} onChange={(event) => setTaskFilter(event.target.value)}><option value="ALL">ALL MISSIONS</option>{tasks.map((task) => <option key={task.id} value={task.id}>{missionLabel(task)}</option>)}</select></label>
      <label>EVENT TYPE<select value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}><option value="ALL">ALL TYPES</option>{types.map((type) => <option key={type}>{type}</option>)}</select></label>
    </div>
    <div className="timeline-layout">
      <section className="panel timeline-list"><div className="panel-heading"><span className="section-kicker">EVENTS · NEWEST IN VIEW</span><small>{filtered.length} loaded / {events.length} capped</small></div>
        {[...filtered].reverse().map((event) => <button className={`timeline-row ${selected?.sequence === event.sequence ? 'selected' : ''}`} key={event.sequence} onClick={() => setSelectedSequence(event.sequence)}>
          <code>#{event.sequence}</code><time>{new Date(event.occurred_at).toLocaleTimeString()}</time><b>{event.type}</b><span>{event.agent_id?.toUpperCase() ?? event.task_id?.slice(0, 8) ?? 'COLONY'}</span>
        </button>)}
        {filtered.length === 0 && <EmptyState title="No events match" detail="The event timeline will update from persistent runtime history." />}
      </section>
      <section className="panel timeline-detail"><div className="panel-heading"><span className="section-kicker">EVENT DETAIL</span></div>
        {selected ? <><dl><dt>Sequence</dt><dd>{selected.sequence}</dd><dt>Event ID</dt><dd>{selected.id}</dd><dt>Type</dt><dd>{selected.type}</dd><dt>Timestamp</dt><dd>{new Date(selected.occurred_at).toLocaleString()}</dd><dt>Agent</dt><dd>{selected.agent_id ?? '—'}</dd><dt>Mission</dt><dd>{selected.task_id ?? '—'}</dd></dl><pre>{JSON.stringify(selected.payload, null, 2)}</pre></> : <EmptyState title="Select an event" detail="The stored event envelope and payload will appear here." />}
      </section>
    </div>
  </div>;
}
