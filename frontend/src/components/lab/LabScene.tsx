import { useEffect, useMemo, useRef, type ComponentRef, type CSSProperties } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import { Vector3 } from 'three';
import type { Agent, WorldState } from '../../types';
import { stations, stationColor, stationFor } from './labLayout';
import { createLabGeometry, disposeLabGeometry } from './labGeometry';
import { createLabRenderer } from './labRenderer';
import type { CharacterId } from './agentCharacters';
import { createCharacterBatch } from './characterBatch';
import { FrameTiming, type RenderTiming } from './renderTiming';
import { LivingAgents } from './LivingAgents';
import { stationAt, stationPoint, meetingPoint, type StationId, stationIds } from './agentNavigation';
import { HubVisuals } from './HubVisuals';
import type { liveSignals } from './hubData';
import { WorldInteraction } from './WorldInteraction';
import { graphicsPresets, shotPose, type CameraShot, type GraphicsPreset } from './cinema';
import { CinematicDetails } from './CinematicDetails';

export type RenderMeasurement = RenderTiming & { calls: number; triangles: number; geometries: number; textures: number;
  raf: RenderTiming | null; longTasks: number | null };
export type Focus = { id: string; revision: number; mode?: 'room' | 'agent' | 'follow'; shot?: CameraShot } | null;
type LabelRefs = { current: Record<string, HTMLElement | null> };

function ProjectLabels({ labels }: { labels: LabelRefs }) {
  const projected = useMemo(() => new Vector3(), []);
  const { invalidate } = useThree();
  useEffect(() => { invalidate(); }, [invalidate]);
  useFrame(({ camera, size }) => {
    const placeLabel = (id: string, x: number, y: number, z: number) => {
      const element = labels.current[id];
      if (!element) return;
      projected.set(x, y, z).project(camera);
      element.style.visibility = projected.z < -1 || projected.z > 1 ? 'hidden' : 'visible';
      const left = (projected.x * 0.5 + 0.5) * size.width;
      const top = (-projected.y * 0.5 + 0.5) * size.height;
      element.style.transform = `translate(-50%, -50%) translate(${left}px, ${top}px)`;
    };
    placeLabel('hub', 0, 0.65, 0);
    stations.forEach(({ id, position: [x, , z] }) => placeLabel(id, x, 2.8, z));
  });
  return null;
}

function StaticSet({ colorKey }: { colorKey: string }) {
  const geometry = useMemo(() => createLabGeometry(JSON.parse(colorKey) as Record<string, string>), [colorKey]);
  useEffect(() => () => disposeLabGeometry(geometry), [geometry]);
  return <primitive object={geometry} dispose={null} />;
}

function Characters({ agents, colors, animate }: { agents: Agent[]; colors: Record<string, string>; animate: boolean }) {
  const { invalidate, gl } = useThree();
  const entriesKey = JSON.stringify(stations.filter((s) => agents.some((a) => a.id === s.id))
    .map((s) => ({ id: s.id as CharacterId, accent: colors[s.id] })));
  const batch = useMemo(() => createCharacterBatch(JSON.parse(entriesKey)), [entriesKey]);
  const idleKey = JSON.stringify(stations.map((s) => agents.some((a) => a.id === s.id && a.lifecycle_state === 'IDLE')));
  const reducedMotion = useMemo(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches, []);
  useEffect(() => () => batch.dispose(), [batch]);
  useEffect(() => {
    const idle = JSON.parse(idleKey) as boolean[];
    idle.forEach((value, index) => { batch.uniforms.labCharacterIdle.value[index] = value ? 1 : 0; });
    batch.uniforms.labCharacterAnimate.value = animate && !reducedMotion ? 1 : 0;
    invalidate();
    if (!animate || reducedMotion || !idle.some(Boolean)) return;
    let timer: number | undefined;
    let inView = false;
    const update = () => {
      const active = inView && document.visibilityState === 'visible';
      if (active && timer === undefined) {
        invalidate();
        timer = window.setInterval(invalidate, 34);
      } else if (!active && timer !== undefined) {
        window.clearInterval(timer); timer = undefined;
      }
    };
    const observer = new IntersectionObserver(([entry]) => { inView = entry.isIntersecting; update(); });
    observer.observe(gl.domElement);
    document.addEventListener('visibilitychange', update);
    return () => {
      observer.disconnect(); document.removeEventListener('visibilitychange', update);
      if (timer !== undefined) window.clearInterval(timer);
    };
  }, [batch, idleKey, animate, reducedMotion, invalidate, gl]);
  useFrame(() => { batch.uniforms.labCharacterTime.value = performance.now() / 1000; });
  return <primitive object={batch.group} dispose={null} />;
}

function SceneControls({ focus, reset, onContextLost, positions, world, living, onManual }: {
  focus: Focus; reset: number; onContextLost: () => void; positions: Record<string, Vector3>;
  world: WorldState[]; living: boolean; onManual: () => void;
}) {
  const controls = useRef<ComponentRef<typeof OrbitControls>>(null);
  const { camera, gl, invalidate } = useThree();
  const destination = useRef<{ eye: Vector3; target: Vector3 } | null>(null);
  useEffect(() => {
    const onLost = (event: Event) => { event.preventDefault(); onContextLost(); };
    gl.domElement.addEventListener('webglcontextlost', onLost);
    return () => gl.domElement.removeEventListener('webglcontextlost', onLost);
  }, [gl, onContextLost]);
  useEffect(() => {
    if (!reset) return;
    const pose = shotPose('overview');
    destination.current = { eye: new Vector3(...pose.eye), target: new Vector3(...pose.target) };
    invalidate();
  }, [reset, invalidate]);
  useEffect(() => {
    if (!focus) return;
    if (focus.shot) {
      const pose = shotPose(focus.shot, focus.id);
      const current = focus.shot === 'portrait' && living ? positions[focus.id] : null;
      if (current && [current.x, current.y, current.z].every(Number.isFinite)) {
        const offset = new Vector3(...pose.eye).sub(new Vector3(...pose.target));
        const target = new Vector3(current.x, current.y - .65, current.z);
        destination.current = { eye: target.clone().add(offset), target };
        invalidate(); return;
      }
      destination.current = { eye: new Vector3(...pose.eye), target: new Vector3(...pose.target) };
      invalidate(); return;
    }
    const place = focus && stationFor(focus.id);
    if (focus?.id === 'hub') {
      destination.current = { eye: new Vector3(8, 8, 12), target: new Vector3(0, 1, 0) };
      invalidate();
      return;
    }
    if (!place) return;
    if (focus.mode === 'agent' || focus.mode === 'follow') {
      const p = stationPoint(focus.id as StationId, 1.15);
      const current = living ? positions[focus.id] : null;
      const target = current && [current.x, current.y, current.z].every(Number.isFinite)
        ? new Vector3(current.x, current.y - .7, current.z) : new Vector3(p.x, 1.2, p.z);
      destination.current = { eye: target.clone().add(new Vector3(4, 3.3, 6)), target };
      invalidate(); return;
    }
    const [x, , z] = place.position;
    // Approach from the hub so the room remains visible through its open front.
    const inward = new Vector3(-x, 0, -z).normalize();
    destination.current = {
      eye: new Vector3(x, 0, z).addScaledVector(inward, 7).add(new Vector3(2, 6.5, 2)),
      target: new Vector3(x, 1.2, z),
    };
    invalidate();
  }, [focus, invalidate]);
  useFrame((_, delta) => {
    if (focus?.mode === 'follow' && stationIds.includes(focus.id as StationId)) {
      const p = living ? positions[focus.id] : null;
      const fallback = world.find((w) => w.agent_id === focus.id)?.workstation === 'Collective Intelligence Hub'
        ? meetingPoint(focus.id as StationId) : stationPoint(focus.id as StationId, 1.15);
      const target = p && [p.x, p.y, p.z].every(Number.isFinite) ? new Vector3(p.x, p.y - .7, p.z) : new Vector3(fallback.x, 1.2, fallback.z);
      destination.current = { target, eye: target.clone().add(new Vector3(4, 3.3, 6)) };
    }
    const next = destination.current;
    if (!next || !controls.current) return;
    const amount = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : 1 - Math.exp(-7 * Math.min(delta, 0.1));
    camera.position.lerp(next.eye, amount);
    controls.current.target.lerp(next.target, amount);
    controls.current.update();
    if (camera.position.distanceToSquared(next.eye) < 0.001 &&
        controls.current.target.distanceToSquared(next.target) < 0.001) {
      camera.position.copy(next.eye);
      controls.current.target.copy(next.target);
      controls.current.update();
      destination.current = null;
    } else invalidate();
  });
  return <OrbitControls ref={controls} makeDefault target={[0, 0.6, 0]}
    minDistance={5} maxDistance={55} maxPolarAngle={Math.PI / 2.1} minPolarAngle={0.16}
    onStart={() => { destination.current = null; onManual(); }}
    enableDamping dampingFactor={0.08} />;
}

function RenderProbe({ measuring, seconds, onMeasurement }: {
  measuring: boolean; seconds: number; onMeasurement: (result: RenderMeasurement) => void;
}) {
  const sample = useRef<FrameTiming | null>(null);
  const rafSample = useRef<FrameTiming | null>(null);
  const longTasks = useRef<number | null>(null);
  const viewport = useRef({ checked: 0, visible: false });
  useEffect(() => { sample.current = null; }, [measuring]);
  useEffect(() => {
    if (!measuring) return;
    rafSample.current = null;
    longTasks.current = null;
    let raf = 0;
    const tick = (now: number) => {
      if (!rafSample.current) rafSample.current = new FrameTiming(now);
      rafSample.current.add(now, document.hasFocus(), document.visibilityState === 'visible');
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    let observer: PerformanceObserver | null = null;
    if (typeof PerformanceObserver !== 'undefined' && PerformanceObserver.supportedEntryTypes.includes('longtask')) {
      longTasks.current = 0;
      observer = new PerformanceObserver((list) => { longTasks.current = (longTasks.current ?? 0) + list.getEntries().length; });
      observer.observe({ type: 'longtask' });
    }
    const blur = () => sample.current?.markUnfocused();
    const visibility = () => { if (document.visibilityState !== 'visible') sample.current?.markHidden(); };
    window.addEventListener('blur', blur);
    document.addEventListener('visibilitychange', visibility);
    return () => {
      cancelAnimationFrame(raf); observer?.disconnect();
      window.removeEventListener('blur', blur);
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [measuring]);
  useFrame(({ gl }) => {
    if (!measuring) return;
    const now = performance.now();
    if (!sample.current) { sample.current = new FrameTiming(now); viewport.current.checked = 0; }
    if (now - viewport.current.checked >= 500 || !viewport.current.checked) {
      const rect = gl.domElement.getBoundingClientRect();
      const width = Math.max(0, Math.min(rect.right, window.innerWidth) - Math.max(rect.left, 0));
      const height = Math.max(0, Math.min(rect.bottom, window.innerHeight) - Math.max(rect.top, 0));
      viewport.current = { checked: now, visible: rect.width > 0 && rect.height > 0 && width * height >= rect.width * rect.height * 0.8 };
    }
    sample.current.add(now, document.hasFocus(), document.visibilityState === 'visible' && viewport.current.visible);
    if (sample.current.elapsed(now) >= seconds * 1000) {
      onMeasurement({ ...sample.current.result(), calls: gl.info.render.calls,
        triangles: gl.info.render.triangles, geometries: gl.info.memory.geometries, textures: gl.info.memory.textures,
        raf: rafSample.current?.result() ?? null, longTasks: longTasks.current });
      sample.current = null;
    }
  });
  return null;
}

export function LabScene({ agents, world, live, living, hubEnabled, signals, onHub, selected, onSelect, focus, reset, onContextLost, measuring, onMeasurement, quality, characters, animateCharacters, sampleSeconds, replay, onManual, indicators }: {
  agents: Agent[]; selected: string | null; onSelect: (id: string) => void;
  world: WorldState[]; live: boolean; living: boolean;
  hubEnabled: boolean; signals: ReturnType<typeof liveSignals>; onHub: () => void;
  replay: boolean; onManual: () => void; indicators: boolean;
  focus: Focus; reset: number; onContextLost: () => void;
  measuring: boolean; onMeasurement: (result: RenderMeasurement) => void;
  quality: GraphicsPreset;
  characters: boolean;
  animateCharacters: boolean; sampleSeconds: number;
}) {
  const labels = useRef<Record<string, HTMLElement | null>>({});
  const positions = useRef<Record<string, Vector3>>({});
  const colorKey = JSON.stringify(stations.map((place) => stationColor(agents.find((agent) => agent.id === place.id), place.color)));
  const colors = useMemo(() => Object.fromEntries(stations.map((place, index) => [place.id, (JSON.parse(colorKey) as string[])[index]])), [colorKey]);
  const unmapped = living ? agents.filter((agent) => {
    const state = world.find((w) => w.agent_id === agent.id);
    return !stationAt(state) && state?.workstation !== 'Collective Intelligence Hub';
  }) : [];
  const communicating = new Set(signals.flatMap(({ message }) => [message.sender_id, message.recipient_id]));
  const preset = graphicsPresets[quality];
  return <><Canvas className="lab-canvas" frameloop={measuring ? 'always' : 'demand'} dpr={preset.dpr}
    camera={{ position: [19, 23, 28], fov: 42, near: 0.1, far: 100 }}
    gl={createLabRenderer} shadows={false}
    fallback={<span>Canvas elements are unavailable in this browser.</span>}>
    <color attach="background" args={['#09121e']} />
    <fog attach="fog" args={['#09121e', 42, 78]} />
    <ambientLight intensity={preset.ambient} color="#b7cce4" />
    <directionalLight position={[4, 18, 10]} intensity={preset.key} color="#c4dfff" />
    <directionalLight position={[-12, 8, -10]} intensity={preset.rim} color="#50c6db" />
    {preset.detail && <directionalLight position={[10, 6, -12]} intensity={0.7} color="#a49bea" />}
    <StaticSet colorKey={JSON.stringify(colors)} />
    {preset.detail && <CinematicDetails />}
    {characters && (living ? <>
      <LivingAgents agents={agents} world={world} colors={colors} live={live} positions={positions.current} onSelect={onSelect} />
      {unmapped.length > 0 && <Characters agents={unmapped} colors={colors} animate={false} />}
    </> : <Characters agents={agents} colors={colors} animate={animateCharacters} />)}
    {hubEnabled && <HubVisuals agents={agents} colors={colors} signals={signals} positions={positions.current}
      living={living && characters} onHub={onHub} replay={replay} />}
    {characters && <WorldInteraction selected={indicators ? selected : null} positions={positions.current}
      living={living} world={world} onSelect={onSelect} />}
    <ProjectLabels labels={labels} />
    <SceneControls focus={focus} reset={reset} onContextLost={onContextLost} positions={positions.current}
      world={world} living={living && characters} onManual={onManual} />
    <RenderProbe measuring={measuring} seconds={sampleSeconds} onMeasurement={onMeasurement} />
  </Canvas>
    <div className="lab-label-layer">
      <div className="lab-hub-label lab-projected-label" ref={(element) => { labels.current.hub = element; }}>COLLECTIVE HUB</div>
      {stations.map((place) => {
        const agent = agents.find((item) => item.id === place.id);
        return <div key={place.id} className="lab-projected-label" ref={(element) => { labels.current[place.id] = element; }}>
        <button type="button" className={`lab-scene-label${selected === place.id ? ' selected' : ''}${communicating.has(place.id) ? ' communicating' : ''}`}
          style={{ '--station-color': colors[place.id] } as CSSProperties} onClick={() => onSelect(place.id)}>
          <b>{agent?.name ?? place.id.toUpperCase()}</b>
          <small>{place.number} · {place.title}</small>
          <small>{agent?.lifecycle_state.replaceAll('_', ' ') ?? 'NO STATE'}</small>
        </button>
        </div>;
      })}
    </div>
  </>;
}
