import { useMemo, useState } from 'react';
import type { Agent, ColonyMessage } from '../../types';
import { EmptyState } from '../common/JsonPanel';

const positions: Record<string, { x: number; y: number }> = {
  architect: { x: 135, y: 190 }, sentinel: { x: 300, y: 78 }, analyst: { x: 465, y: 190 },
  specter: { x: 630, y: 78 }, mnemos: { x: 795, y: 190 },
};

export function AgentNetwork({ agents, messages, lastLiveMessageId }: {
  agents: Agent[]; messages: ColonyMessage[]; lastLiveMessageId: string | null;
}) {
  const [selectedAgent, setSelectedAgent] = useState('ALL');
  const [selectedMessage, setSelectedMessage] = useState<string | null>(null);
  const visibleMessages = useMemo(() => messages.filter((message) => selectedAgent === 'ALL' ||
    message.sender_id === selectedAgent || message.recipient_id === selectedAgent).slice(-24), [messages, selectedAgent]);
  const selected = visibleMessages.find((message) => message.id === selectedMessage) ?? null;
  const agentMap = new Map(agents.map((agent) => [agent.id, agent]));

  return <div className="view-stack">
    <div className="view-heading"><div><p className="eyebrow">TOPOLOGY / PERSISTED MESSAGES</p><h1>Live agent network</h1><p>Links appear only for stored inter-agent messages. A pulse marks a newly received runtime event.</p></div>
      <select aria-label="Filter network by agent" value={selectedAgent} onChange={(event) => setSelectedAgent(event.target.value)}>
        <option value="ALL">ALL AGENTS</option>{agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
      </select>
    </div>
    <section className="panel network-panel">
      {visibleMessages.length === 0 ? <EmptyState title="No communication recorded" detail="Agent links will appear after a mission writes messages to persistent history." /> : <svg className="network-svg" viewBox="0 0 930 300" role="img" aria-label="Agent message network, based on persisted messages">
        <defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#6cddc0" /></marker></defs>
        {visibleMessages.map((message) => {
          const from = positions[message.sender_id]; const to = positions[message.recipient_id];
          if (!from || !to) return null;
          const fromAgent = agentMap.get(message.sender_id);
          const pulse = message.id === lastLiveMessageId;
          return <g key={message.id} className={pulse ? 'network-link pulse' : 'network-link'} onClick={() => setSelectedMessage(message.id)} role="button" tabIndex={0}
            aria-label={`${message.sender_id} to ${message.recipient_id}, ${message.type}`} onKeyDown={(event) => event.key === 'Enter' && setSelectedMessage(message.id)}>
            <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} markerEnd="url(#arrow)" style={{ '--link-accent': `var(--${fromAgent?.personality.visual_accent ?? 'cyan'})` } as React.CSSProperties} />
            <title>{`${message.sender_id} → ${message.recipient_id} · ${message.type} · ${message.created_at}`}</title>
          </g>;
        })}
        {agents.map((agent) => {
          const point = positions[agent.id] ?? { x: 465, y: 250 };
          return <g key={agent.id} transform={`translate(${point.x} ${point.y})`} className={`network-node accent-${agent.personality.visual_accent}`}>
            <circle r="31" /><text className="node-initial" y="5">{agent.name.slice(0, 1)}</text><text className="node-name" y="52">{agent.name}</text><text className="node-state" y="68">{agent.lifecycle_state}</text>
          </g>;
        })}
      </svg>}
    </section>
    <div className="network-lower">
      <section className="panel"><div className="panel-heading"><span className="section-kicker">MESSAGE ROUTES</span><small>{visibleMessages.length} visible of {messages.length}</small></div>
        <div className="route-list">{[...visibleMessages].reverse().map((message) => <button key={message.id} className={`route-row ${selectedMessage === message.id ? 'selected' : ''}`} onClick={() => setSelectedMessage(message.id)}>
          <span className="route-agents">{message.sender_id.toUpperCase()} <i>→</i> {message.recipient_id.toUpperCase()}</span><b>{message.type}</b><time>{new Date(message.created_at).toLocaleTimeString()}</time>
        </button>)}</div>
      </section>
      <section className="panel message-detail"><div className="panel-heading"><span className="section-kicker">SELECTED MESSAGE</span></div>
        {selected ? <><dl><dt>Correlation</dt><dd>{selected.correlation_id}</dd><dt>Message ID</dt><dd>{selected.id}</dd><dt>Timestamp</dt><dd>{new Date(selected.created_at).toLocaleString()}</dd></dl><pre>{JSON.stringify(selected.payload, null, 2)}</pre></> : <EmptyState title="Select a route" detail="Choose a persisted message to inspect its protocol details." />}
      </section>
    </div>
  </div>;
}
