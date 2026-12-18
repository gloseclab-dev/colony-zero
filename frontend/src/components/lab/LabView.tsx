import { Component, type CSSProperties, type ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import type { RuntimeSnapshot } from '../../state/eventStore.js';
import { LabScene, type Focus, type RenderMeasurement } from './LabScene';
import { stations, stationColor, stationFor } from './labLayout';
import { RendererInitializationError, rendererFailureDetail } from './rendererDiagnostics.js';
import './lab.css';
import { hubMission, liveSignals, messageExcerpt, SIGNAL_LIFETIME_MS } from './hubData';
import { AgentInspector } from './AgentInspector';
import { ReplayControls, useMissionReplay } from './ReplayControls';
import { type CameraShot, type GraphicsPreset } from './cinema';

const shots: { id: CameraShot; label: string }[] = [
  { id: 'overview', label: 'Laboratory overview' }, { id: 'command', label: 'Command center' },
  { id: 'portrait', label: 'Agent portrait' }, { id: 'workstation', label: 'Workstation close-up' },
  { id: 'hub', label: 'Collective intelligence hub' }, { id: 'showcase', label: 'Architectural showcase' },
];

class SceneBoundary extends Component<{ children: ReactNode; onBack: () => void }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error('Unknown scene error') };
  }
  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const initializationFailed = error instanceof RendererInitializationError;
    return <div className="lab-fallback" role="alert">
      <h3>{initializationFailed ? 'WebGL initialization failed' : '3D scene failed'}</h3>
      <p>{initializationFailed ? rendererFailureDetail(error) : 'The laboratory scene could not be rendered.'}</p>
      <p>The 2D dashboard remains available.</p>
      <button type="button" onClick={this.props.onBack}>Return to 2D dashboard</button>
    </div>;
  }
}

export default function LabView({ state, onBack, onOpenMessage }: { state: RuntimeSnapshot; onBack: () => void; onOpenMessage: (id: string) => void }) {
  const stage = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [focus, setFocus] = useState<Focus>(null);
  const [cameraMode, setCameraMode] = useState('overview');
  const [indicators, setIndicators] = useState(true);
  const [replayMessage, setReplayMessage] = useState<string | null>(null);
  const replay = useMissionReplay(state.agents, state.tasks);
  const replaying = !!replay.taskId;
  const agents = replaying ? replay.frame?.agents ?? state.agents.map((a) => ({ ...a, lifecycle_state: 'UNKNOWN', current_task: null })) : state.agents;
  const messages = replaying ? replay.frame?.messages ?? [] : state.messages;
  const [reset, setReset] = useState(0);
  const [lost, setLost] = useState(false);
  const [measuring, setMeasuring] = useState(false);
  const [quality, setQuality] = useState<GraphicsPreset>('low');
  const [presenting, setPresenting] = useState(false);
  const [shot, setShot] = useState<CameraShot>('overview');
  const [shotAgent, setShotAgent] = useState('architect');
  const [characters, setCharacters] = useState(false);
  const [living, setLiving] = useState(false);
  const [hubEnabled, setHubEnabled] = useState(false);
  const [communications, setCommunications] = useState(false);
  const [hubSelected, setHubSelected] = useState(false);
  const [tick, setTick] = useState(0);
  const signals = replaying ? messages.slice(-3).reverse().map((message) => ({ message, receivedAt: 0 })) :
    liveSignals(state.messages, state.liveMessages, Date.now());
  useEffect(() => {
    if (!hubEnabled || !communications || !state.liveMessages.length) return;
    const next = state.liveMessages.map((item) => item.receivedAt + SIGNAL_LIFETIME_MS)
      .filter((time) => time > Date.now()).sort((a, b) => a - b)[0];
    if (next === undefined) return;
    const timer = window.setTimeout(() => setTick((n) => n + 1), Math.max(1, next - Date.now() + 20));
    return () => window.clearTimeout(timer);
  }, [hubEnabled, communications, state.liveMessages, tick]);
  const [animateCharacters, setAnimateCharacters] = useState(true);
  const [sampleSeconds, setSampleSeconds] = useState(10);
  const [measurement, setMeasurement] = useState<RenderMeasurement | null>(null);
  const finishMeasurement = useCallback((result: RenderMeasurement) => {
    setMeasurement(result);
    setMeasuring(false);
  }, []);
  const agent = agents.find((item) => item.id === selected);
  const station = selected ? stationFor(selected) : undefined;
  const mission = replaying ? hubMission(replay.task && replay.frame?.status === 'COMPLETED'
    ? [{ ...replay.task, status: 'COMPLETED' }] : [], []) : hubMission(state.tasks, state.memories);
  useEffect(() => {
    const onFullscreen = () => { if (!document.fullscreenElement) setPresenting(false); };
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setPresenting(false); };
    document.addEventListener('fullscreenchange', onFullscreen);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('fullscreenchange', onFullscreen); document.removeEventListener('keydown', onKey); };
  }, []);
  async function togglePresentation() {
    if (presenting) {
      setPresenting(false);
      if (document.fullscreenElement === stage.current) await document.exitFullscreen().catch(() => {});
    } else {
      setPresenting(true);
      // CSS immersive mode remains usable when fullscreen is unsupported or denied.
      if (stage.current?.requestFullscreen) await stage.current.requestFullscreen().catch(() => {});
    }
  }
  function chooseShot(next: CameraShot, id = shotAgent) {
    setShot(next);
    if (next === 'overview') { resetCamera(); return; }
    if (next === 'portrait' || next === 'workstation') { setCharacters(true); selectAgent(id); }
    if (next === 'command') { setCharacters(true); selectAgent('architect'); }
    if (next === 'hub') { setHubEnabled(true); setHubSelected(true); setSelected(null); }
    setCameraMode(next);
    setFocus((previous) => ({ id, shot: next, revision: (previous?.revision ?? 0) + 1 }));
  }
  function selectAgent(id: string) { setSelected(id); setShotAgent(id); setHubSelected(false); }
  function focusHub() { setSelected(null); setHubSelected(true); setCameraMode('hub'); setFocus({ id: 'hub', revision: (focus?.revision ?? 0) + 1 }); }
  function focusPlace(id: string, mode: 'room' | 'agent' | 'follow') { if (mode !== 'room') setCharacters(true); setCameraMode(mode); setFocus({ id, mode, revision: (focus?.revision ?? 0) + 1 }); }
  function resetCamera() { setFocus(null); setShot('overview'); setCameraMode('overview'); setReset((value) => value + 1); }
  function openMessage(id: string) { if (replaying) setReplayMessage(id); else onOpenMessage(id); }
  const recordedMessage = replaying ? messages.find((m) => m.id === replayMessage) : null;
  return <section className="lab-view" aria-label="Experimental virtual laboratory">
    <div className="lab-heading">
      <div><span className="lab-kicker">COLONY ZERO / SPATIAL INTERFACE</span>
        <h1>Virtual laboratory <span>EXPERIMENTAL</span></h1>
        <p>Live runtime identities mapped to the research floor.</p></div>
      <button type="button" className="lab-button" onClick={onBack}>← 2D dashboard</button>
    </div>
    <div className="lab-cinema-toolbar" aria-label="Cinematic controls">
      <label>Graphics <select value={quality} onChange={(e) => { setQuality(e.target.value as GraphicsPreset); setMeasurement(null); }}>
        <option value="low">Low</option><option value="balanced">Balanced</option><option value="cinematic">Cinematic</option>
      </select></label>
      <label>Camera shot <select value={shot} onChange={(e) => chooseShot(e.target.value as CameraShot)}>
        {shots.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
      </select></label>
      <label>Portrait subject <select value={shotAgent} onChange={(e) => {
        setShotAgent(e.target.value); if (shot === 'portrait' || shot === 'workstation') chooseShot(shot, e.target.value);
      }}>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
      <button type="button" className="lab-button" onClick={() => void togglePresentation()}>Presentation mode</button>
    </div>
    <div className="lab-layout">
      <div className={`lab-stage${presenting ? ' lab-presenting' : ''}`} ref={stage}>
        {lost ? <div className="lab-fallback" role="alert">
          <h3>WebGL context lost</h3><p>Return to the dashboard or retry the renderer.</p>
          <button type="button" onClick={() => { setLost(false); resetCamera(); }}>Retry renderer</button>
        </div> : <SceneBoundary onBack={onBack}>
          <LabScene agents={agents} world={replaying ? [] : state.world} live={!replaying && state.status === 'live'} living={!replaying && living}
            hubEnabled={hubEnabled || replaying} signals={(hubEnabled || replaying) && communications && (replaying || state.status === 'live') ? signals : []} onHub={focusHub}
            replay={replaying} indicators={indicators} onManual={() => { setFocus(null); setCameraMode('manual'); }}
            selected={selected} onSelect={selectAgent}
            focus={focus} reset={reset} onContextLost={() => { setLost(true); setMeasuring(false); }}
            measuring={measuring} onMeasurement={finishMeasurement} quality={quality} characters={characters || replaying}
            animateCharacters={!replaying && animateCharacters} sampleSeconds={sampleSeconds} />
        </SceneBoundary>}
        <div className="lab-stage-top" aria-hidden="true"><span>LAB / 01</span><span>SPATIAL VIEW</span></div>
        {(hubEnabled || replaying) && communications && (replaying || state.status === 'live') && signals.length > 0 && <div className="lab-signal-bubbles" aria-label="Communication excerpts">
          {signals.slice(0, 2).map(({ message }) => <button type="button" key={message.id} onClick={() => openMessage(message.id)}>
            <b>{message.sender_id.toUpperCase()} → {message.recipient_id.toUpperCase()}</b><small>{replaying ? 'RECORDED' : 'LIVE'} · {message.type}</small>
            <span>{messageExcerpt(message)}</span>
          </button>)}
        </div>}
        <div className="lab-stage-bottom">
          <span>Drag to orbit · Scroll to zoom · Right drag to pan</span>
          <button type="button" className="lab-button" onClick={resetCamera}>Reset camera</button>
        </div>
        <div className="lab-world-hud" aria-label="World status"><b>{replaying ? 'HISTORICAL REPLAY' : 'LIVE WORLD'}</b>
          <span>CAMERA · {cameraMode.toUpperCase()}</span><span>MISSION · {replaying ? replay.frame?.status ?? 'UNKNOWN' : state.tasks.find((t) => t.status === 'RUNNING')?.status ?? 'IDLE'}</span>
          {replaying && <small>Station positions are schematic. Historical coordinates are unavailable.</small>}</div>
        {presenting && <div className="lab-presentation-controls" aria-label="Presentation controls">
          <label>Camera <select value={shot} onChange={(e) => chooseShot(e.target.value as CameraShot)}>
            {shots.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select></label>
          <label>Agent <select value={shotAgent} onChange={(e) => { setShotAgent(e.target.value); chooseShot('portrait', e.target.value); }}>
            {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select></label>
          <button className="lab-button" type="button" onClick={() => void togglePresentation()}>Exit presentation · Esc</button>
        </div>}
      </div>
      <aside className="lab-sidebar">
        <ReplayControls replay={replay} tasks={state.tasks} />
        <div className="lab-side-heading"><span className="lab-kicker">RUNTIME LINK</span>
          <div className="lab-link"><i className={state.status === 'live' ? 'live' : ''} />{state.status.toUpperCase()}</div>
          <p>{state.provider} · {state.model}</p>
          <p>{state.agents.length} registered agents</p>
        </div>
        <div className="lab-side-heading"><span className="lab-kicker">STATION DIRECTORY</span></div>
        <div className="lab-directory">{stations.map((place) => {
          const occupant = agents.find((item) => item.id === place.id);
          return <button type="button" key={place.id} className={selected === place.id ? 'lab-station selected' : 'lab-station'}
            style={{ '--station-color': stationColor(occupant, place.color) } as CSSProperties} onClick={() => selectAgent(place.id)}
            aria-pressed={selected === place.id}>
            <span className="lab-station-number">{place.number}</span>
            <span><b>{occupant?.name ?? place.id.toUpperCase()}</b><small>{place.title}</small></span>
            <em>{occupant?.lifecycle_state.replaceAll('_', ' ') ?? 'NO STATE'}</em>
          </button>;
        })}</div>
        {station && agent && <><AgentInspector agent={agent} messages={messages} memories={state.memories} historical={replaying}
          onMessage={openMessage} onFocus={() => focusPlace(station.id, 'agent')} onFollow={() => focusPlace(station.id, 'follow')} />
          <button className="lab-button" onClick={() => focusPlace(station.id, 'room')}>Focus room</button></>}
        {recordedMessage && <section className="lab-selection"><span className="lab-kicker">RECORDED MESSAGE</span>
          <p>{recordedMessage.sender_id} → {recordedMessage.recipient_id} · {recordedMessage.type}</p>
          <pre>{JSON.stringify(recordedMessage.payload, null, 2)}</pre><button className="lab-button" onClick={() => setReplayMessage(null)}>Close</button></section>}
        <div className="lab-hub-note"><span className="lab-kicker">CENTRAL PLATFORM</span><p>Collective Intelligence Hub</p>
          <button type="button" className="lab-button" onClick={focusHub}>Focus hub</button>
          {hubEnabled && hubSelected && <div className="lab-hub-data">
            <span className="lab-kicker">{mission.task?.status === 'RUNNING' ? 'CURRENT MISSION' : 'LATEST COMPLETED MISSION'}</span>
            <p>{mission.task ? `${mission.task.title} · ${mission.task.status}` : 'No loaded mission'}</p>
            {agents.map((a) => <p key={a.id}>{a.name} · {a.lifecycle_state}</p>)}
            {mission.findings.length > 0 && <><span className="lab-kicker">VALIDATED FINDINGS</span>
              {mission.findings.map((f, i) => <p key={i}>{typeof f.code === 'string' ? f.code : 'Finding'}</p>)}</>}
            {mission.sources.length > 0 && <p>Evidence · {mission.sources.join(' · ')}</p>}
            {mission.synthesis && <><span className="lab-kicker">ARCHITECT SYNTHESIS</span><p>{mission.synthesis}</p></>}
            <p>MNEMOS memory · {mission.memoryPersisted ? 'Present in snapshot' : 'Not confirmed in snapshot'}</p>
          </div>}
        </div>
        <div className="lab-hub-note"><span className="lab-kicker">RENDER DIAGNOSTICS</span>
          <label className="lab-quality"><span>Selection indicator</span><input type="checkbox" checked={indicators} onChange={(e) => setIndicators(e.target.checked)} /></label>
          <label className="lab-quality"><span>Collective hub (experimental)</span>
            <input type="checkbox" checked={hubEnabled} disabled={measuring} onChange={(e) => setHubEnabled(e.target.checked)} /></label>
          <label className="lab-quality"><span>Live communications</span>
            <input type="checkbox" checked={communications} disabled={(!hubEnabled && !replaying) || measuring} onChange={(e) => setCommunications(e.target.checked)} /></label>
          <label className="lab-quality"><span>Experimental characters</span>
            <input type="checkbox" checked={characters} disabled={measuring}
              onChange={(event) => { setCharacters(event.target.checked); setMeasurement(null); }} />
          </label>
          <label className="lab-quality"><span>Idle animation</span>
            <input type="checkbox" checked={animateCharacters} disabled={!characters || living || measuring}
              onChange={(event) => { setAnimateCharacters(event.target.checked); setMeasurement(null); }} />
          </label>
          <label className="lab-quality"><span>Living movement (experimental)</span>
            <input type="checkbox" checked={living} disabled={!characters || measuring}
              onChange={(event) => { setLiving(event.target.checked); setMeasurement(null); }} />
          </label>
          <label className="lab-quality">Sample duration
            <select value={sampleSeconds} disabled={measuring} onChange={(event) => {
              setSampleSeconds(Number(event.target.value)); setMeasurement(null);
            }}><option value={10}>10 seconds</option><option value={120}>120 seconds</option></select>
          </label>
          <p>{measurement ? `${measurement.fps.toFixed(1)} FPS · ${measurement.calls} draw calls · ${measurement.triangles.toLocaleString()} triangles` : 'Measure a foreground render interval.'}</p>
          {measurement && <p>Median {measurement.medianMs?.toFixed(1) ?? '—'} ms · p95 {measurement.p95Ms?.toFixed(1) ?? '—'} ms<br />
            {measurement.geometries} geometries · {measurement.textures} textures<br />
            Max {measurement.maxFrameMs?.toFixed(1) ?? '—'} ms · {measurement.longFrames} gaps over 250 ms<br />
            Browser RAF {measurement.raf?.fps.toFixed(1) ?? '—'} FPS · long tasks {measurement.longTasks ?? '—'}<br />
            {measurement.foreground && measurement.visible ? 'Focused and visible' : 'Invalid sample — focus or canvas visibility lost'}</p>}
          <button type="button" className="lab-button" disabled={measuring || lost}
            onClick={() => {
              stage.current?.scrollIntoView({ block: 'center', behavior: 'auto' });
              setMeasuring(true);
            }}>{measuring ? 'Measuring…' : 'Measure rendering'}</button>
        </div>
      </aside>
    </div>
  </section>;
}
