import type { Agent, ColonyMessage, MemoryRecord } from '../../types';

export function AgentInspector({ agent, messages, memories, historical, onMessage, onFocus, onFollow }: {
  agent: Agent; messages: ColonyMessage[]; memories: MemoryRecord[]; historical: boolean;
  onMessage: (id: string) => void; onFocus: () => void; onFollow: () => void;
}) {
  const recent = messages.filter((m) => m.sender_id === agent.id || m.recipient_id === agent.id)
    .sort((a, b) => b.sequence - a.sequence).slice(0, 5);
  // The snapshot does not expose capability grants. Show owned references only.
  const refs = historical ? [] : memories.filter((m) => (!m.governance_status || m.governance_status === 'active') &&
    (!m.retrieval_status || m.retrieval_status === 'active') && m.review_status !== 'rejected' &&
    m.scope !== 'collective' && (m.owner_agent_id ?? m.agent_id) === agent.id).slice(0, 5);
  return <section className="lab-selection" aria-label="Agent inspector">
    <span className="lab-kicker">AGENT INSPECTOR</span><h3>{agent.name}</h3>
    <p>{agent.role}</p><p>Lifecycle · {agent.lifecycle_state}</p>
    <p>Task · {agent.current_task?.title ?? 'Unknown or none'}</p>
    <div className="lab-replay-buttons"><button className="lab-button" onClick={onFocus}>Focus agent</button>
      <button className="lab-button" onClick={onFollow}>Follow agent</button></div>
    <div className="lab-message-list"><span className="lab-kicker">{historical ? 'RECORDED MESSAGES' : 'LATEST MESSAGES'}</span>
      {recent.map((m) => <button key={m.id} onClick={() => onMessage(m.id)}><b>{m.sender_id.toUpperCase()} → {m.recipient_id.toUpperCase()}</b>
        <small>{m.type} · {new Date(m.created_at).toLocaleTimeString()}</small></button>)}
      {!recent.length && <p>No messages available.</p>}
    </div>
    <div className="lab-message-list"><span className="lab-kicker">MEMORY REFERENCES</span>
      {refs.map((m) => <small key={m.id}>{m.id} · {m.scope ?? 'legacy'} · {m.source_mission_id ?? m.source_ref ?? 'source unknown'}</small>)}
      {!refs.length && <p>{historical ? 'Historical authorization state is unknown.' : 'No eligible references in snapshot.'}</p>}
    </div>
  </section>;
}
