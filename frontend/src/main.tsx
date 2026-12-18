import React, { lazy, Suspense, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import { Header, AgentStrip, type PanelId } from './components/app/Header';
import { LabLoadBoundary } from './components/app/LabLoadBoundary';
import { MissionControl } from './components/missions/MissionControl';
import { AgentCenter } from './components/agents/AgentCenter';
import { AgentNetwork } from './components/network/AgentNetwork';
import { CommunicationFeed } from './components/communications/CommunicationFeed';
import { EventTimeline } from './components/timeline/EventTimeline';
import { MemoryInspector } from './components/memory/MemoryInspector';
import { EmptyState } from './components/common/JsonPanel';
import { useLiveConnection } from './hooks/useLiveConnection';
import { useRuntimeState } from './state/runtimeStore';
import { OperatorGate } from './components/app/OperatorGate';

const LabView = lazy(() => import('./components/lab/LabView'));

function ColonyControl() {
  useLiveConnection();
  const state = useRuntimeState();
  const [panel, setPanel] = useState<PanelId>('missions');
  const [messageId, setMessageId] = useState<string | null>(null);
  return <main className="app-shell">
    <Header state={state} panel={panel} onPanelChange={setPanel} />
    <AgentStrip agents={state.agents} />
    {state.error && <div className="global-error" role="alert">{state.error}</div>}
    {state.sequenceGaps.length > 0 && panel !== 'timeline' && <div className="gap-notice">A runtime event sequence gap was detected. The interface has attempted REST replay; inspect the Event Timeline for details.</div>}
    {state.status === 'error' && <EmptyState title="Runtime connection error" detail={state.error ?? 'Reconnect to the local backend to synchronize state.'} />}
    {panel === 'lab' ? <LabLoadBoundary onBack={() => setPanel('missions')}><Suspense fallback={<div className="panel startup-panel" role="status">Loading 3D laboratory…</div>}>
      <LabView state={state} onBack={() => setPanel('missions')} onOpenMessage={(id) => { setMessageId(id); setPanel('messages'); }} />
    </Suspense></LabLoadBoundary> : state.status !== 'error' && state.agents.length === 0 ? <section className="panel startup-panel"><EmptyState title={state.status === 'live' ? 'Loading laboratory state' : 'Waiting for local backend'} detail="Agent identities, missions, and event history are read from the local runtime." /></section> : <div className="main-view">
      {panel === 'missions' && <MissionControl tasks={state.tasks} events={state.events} memories={state.memories} />}
      {panel === 'agents' && <AgentCenter agents={state.agents} events={state.events} />}
      {panel === 'network' && <AgentNetwork agents={state.agents} messages={state.messages} lastLiveMessageId={state.lastLiveMessageId} />}
      {panel === 'messages' && <CommunicationFeed messages={state.messages} agents={state.agents} tasks={state.tasks} initialSelectedId={messageId} />}
      {panel === 'timeline' && <EventTimeline events={state.events} agents={state.agents} tasks={state.tasks} gaps={state.sequenceGaps} />}
      {panel === 'memory' && <MemoryInspector memories={state.memories} />}
    </div>}
    <footer className="shell-footer"><span>COLONY ZERO / LOCAL-FIRST RESEARCH ENVIRONMENT</span><span>{state.mode.toUpperCase()} · {panel === 'lab' ? 'EXPERIMENTAL 3D LAB' : 'LOCAL 2D CONTROL SURFACE'}</span></footer>
  </main>;
}

createRoot(document.getElementById('root')!).render(
  <React.StrictMode><OperatorGate><ColonyControl /></OperatorGate></React.StrictMode>,
);
