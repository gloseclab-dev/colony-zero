import type { RuntimeSnapshot } from '../../state/eventStore.js';
import type { Agent } from '../../types';

const primaryTabs = [
  ['missions', 'MISSION CONTROL'], ['agents', 'AGENT CENTER'], ['network', 'AGENT NETWORK'],
  ['messages', 'COMMUNICATIONS'], ['timeline', 'EVENT TIMELINE'], ['memory', 'MEMORY'],
  ['lab', '3D LAB'],
] as const;

export type PanelId = typeof primaryTabs[number][0];

export function Header({ state, panel, onPanelChange }: {
  state: RuntimeSnapshot; panel: PanelId; onPanelChange: (panel: PanelId) => void;
}) {
  return <>
    <header className="topbar">
      <div className="brand"><span className="mark">CZ</span><span>COLONY ZERO</span><small>LOCAL RESEARCH LAB</small></div>
      <div className="top-status">
        <span className={`connection connection-${state.status}`}><i />{state.status.toUpperCase()}</span>
        <span className="mode-label" title={`${state.provider} · ${state.model}`}>
          {state.provider.toUpperCase()} · {state.model}
        </span>
        <span className="host-label">LOCAL RUNTIME</span>
      </div>
    </header>
    <nav className="nav-tabs" aria-label="Laboratory views">
      {primaryTabs.map(([id, label]) => <button key={id} type="button" aria-pressed={panel === id}
        className={panel === id ? 'nav-tab active' : 'nav-tab'} onClick={() => onPanelChange(id)}>{label}</button>)}
    </nav>
  </>;
}

export function AgentStrip({ agents }: { agents: Agent[] }) {
  return <div className="agent-strip" aria-label="Agent status summary">
    {agents.map((agent) => <div key={agent.id} className={`strip-agent accent-${agent.personality.visual_accent}`}>
      <i /> <b>{agent.name}</b><span>{agent.lifecycle_state.replaceAll('_', ' ')}</span>
    </div>)}
  </div>;
}
