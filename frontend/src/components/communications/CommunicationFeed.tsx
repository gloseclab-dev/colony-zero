import { useMemo, useState } from 'react';
import type { Agent, ColonyMessage, Mission } from '../../types';
import { EmptyState } from '../common/JsonPanel';
import { missionLabel } from '../../utils/missionLabel';

export function CommunicationFeed({ messages, agents, tasks, initialSelectedId = null }: {
  messages: ColonyMessage[]; agents: Agent[]; tasks: Mission[]; initialSelectedId?: string | null;
}) {
  const [agentFilter, setAgentFilter] = useState('ALL');
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [correlationFilter, setCorrelationFilter] = useState('ALL');
  const [selectedId, setSelectedId] = useState<string | null>(initialSelectedId);
  const types = [...new Set(messages.map((message) => message.type))].sort();
  const correlations = [...new Set(messages.map((message) => message.correlation_id))];
  const filtered = useMemo(() => messages.filter((message) =>
    (agentFilter === 'ALL' || message.sender_id === agentFilter || message.recipient_id === agentFilter) &&
    (typeFilter === 'ALL' || message.type === typeFilter) &&
    (correlationFilter === 'ALL' || message.correlation_id === correlationFilter)),
  [messages, agentFilter, typeFilter, correlationFilter]);
  const selected = filtered.find((message) => message.id === selectedId) ?? filtered[0] ?? null;
  const mission = selected ? tasks.find((task) => task.id === selected.correlation_id) : null;

  return <div className="view-stack">
    <div className="view-heading"><div><p className="eyebrow">PROTOCOL / PERSISTED HISTORY</p><h1>Communication feed</h1><p>Inspect typed agent messages grouped by their mission correlation ID.</p></div></div>
    <div className="filter-bar panel">
      <label>AGENT<select value={agentFilter} onChange={(event) => setAgentFilter(event.target.value)}><option value="ALL">ALL AGENTS</option>{agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}</select></label>
      <label>MESSAGE TYPE<select value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}><option value="ALL">ALL TYPES</option>{types.map((type) => <option key={type}>{type}</option>)}</select></label>
      <label>MISSION GROUP<select value={correlationFilter} onChange={(event) => setCorrelationFilter(event.target.value)}><option value="ALL">ALL MISSIONS</option>{correlations.map((id) => { const task = tasks.find((item) => item.id === id); return <option key={id} value={id}>{task ? missionLabel(task) : id.slice(0, 12)}</option>; })}</select></label>
    </div>
    <div className="communication-layout">
      <section className="panel feed-list"><div className="panel-heading"><span className="section-kicker">MESSAGE RECORDS</span><small>{filtered.length} matched</small></div>
        {[...filtered].reverse().map((message) => <button key={message.id} className={`feed-row ${selected?.id === message.id ? 'selected' : ''}`} onClick={() => setSelectedId(message.id)}>
          <div><b>{message.sender_id.toUpperCase()} <i>→</i> {message.recipient_id.toUpperCase()}</b><span>{message.type}</span></div><time>{new Date(message.created_at).toLocaleString()}</time>
        </button>)}
        {filtered.length === 0 && <EmptyState title="No messages match" detail="Stored messages will appear here after agent communication." />}
      </section>
      <section className="panel feed-detail"><div className="panel-heading"><span className="section-kicker">MESSAGE DETAILS</span></div>
        {selected ? <><div className="result-summary"><span>MISSION</span><p>{mission?.title ?? 'Mission record is outside the loaded history.'}</p></div><dl><dt>Correlation ID</dt><dd>{selected.correlation_id}</dd><dt>Protocol type</dt><dd>{selected.type}</dd><dt>Sequence</dt><dd>{selected.sequence}</dd><dt>Timestamp</dt><dd>{new Date(selected.created_at).toLocaleString()}</dd></dl><pre>{JSON.stringify(selected.payload, null, 2)}</pre></> : <EmptyState title="Select a message" detail="Message envelope and payload details will appear here." />}
      </section>
    </div>
  </div>;
}
