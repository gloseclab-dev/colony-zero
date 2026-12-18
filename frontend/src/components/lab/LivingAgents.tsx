import { useEffect, useMemo, useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import { Group, Vector3 } from 'three';
import type { Agent, WorldState } from '../../types';
import type { CharacterId } from './agentCharacters';
import { advanceWalker, createWalker, intentFor, stationAt, stationIds, type Point2, type Walker } from './agentNavigation';
import { createChairs, createLivingRig } from './livingRig';
import { stations } from './labLayout';

function floorAt(p: Point2) {
  for (const station of stations) {
    const [x, , z] = station.position, r = Math.hypot(x, z);
    const lateral = Math.abs((p.x - x) * z / r - (p.z - z) * x / r);
    const inward = ((x - p.x) * x + (z - p.z) * z) / r;
    if (lateral < 1 && inward >= 0 && inward < 2.55) {
      const ramp = Math.max(0, Math.min(1, (2.55 - inward) / .5));
      return .08 + ((station.id === 'architect' ? .30 : .20) - .08) * ramp;
    }
  }
  return .08;
}

function LivingCharacter({ agent, world, accent, live, positions, onSelect }: {
  agent: Agent; world: WorldState; accent: string; live: boolean;
  positions: Record<string, Vector3>; onSelect: (id: string) => void;
}) {
  const id = agent.id as CharacterId;
  const rig = useMemo(() => createLivingRig(id, accent), [id, accent]);
  const station = stationAt(world) ?? id;
  const intent = intentFor(agent, world, live);
  const walker = useRef<Walker | null>(null);
  if (!walker.current) walker.current = createWalker(intent ?? { station, working: false, active: false });
  const root = useRef<Group>(null);
  const { invalidate } = useThree();
  const reduced = useMemo(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches, []);
  const lane = stationIds.indexOf(id);
  useEffect(() => () => rig.dispose(), [rig]);
  useEffect(() => { invalidate(); }, [invalidate, live, agent.lifecycle_state, world.workstation, world.state]);
  useFrame((_, delta) => {
    const w = walker.current!;
    if (reduced && intent) {
      // Respect reduced motion by switching directly to the confirmed destination.
      Object.assign(w, createWalker(intent));
    } else advanceWalker(w, intent, delta, lane);
    if (!root.current) return;
    const forwardX = Math.sin(w.yaw), forwardZ = Math.cos(w.yaw);
    root.current.position.set(w.position.x + forwardX * .7 * w.sit, floorAt(w.position) - .23 * w.sit,
      w.position.z + forwardZ * .7 * w.sit);
    root.current.rotation.y = w.yaw;
    (positions[id] ??= new Vector3()).copy(root.current.position).y += 1.9;
    rig.pose(w, performance.now() / 1000, !!intent && !reduced);
  });
  return <group ref={root} userData={{ agentId: id }} onClick={(event) => { event.stopPropagation(); onSelect(id); }}>
    <primitive object={rig.group} dispose={null} /></group>;
}

export function LivingAgents({ agents, world, colors, live, positions, onSelect }: {
  agents: Agent[]; world: WorldState[]; colors: Record<string, string>; live: boolean;
  positions: Record<string, Vector3>; onSelect: (id: string) => void;
}) {
  const chairs = useMemo(() => createChairs(), []);
  const { invalidate, gl } = useThree();
  const reduced = useMemo(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches, []);
  useEffect(() => () => chairs.dispose(), [chairs]);
  useEffect(() => {
    invalidate();
    if (!live || reduced) return;
    let timer: number | undefined;
    let visible = false;
    const update = () => {
      const active = visible && document.visibilityState === 'visible';
      if (active && timer === undefined) { invalidate(); timer = window.setInterval(invalidate, 34); }
      if (!active && timer !== undefined) { window.clearInterval(timer); timer = undefined; }
    };
    const observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; update(); });
    observer.observe(gl.domElement); document.addEventListener('visibilitychange', update);
    return () => { observer.disconnect(); document.removeEventListener('visibilitychange', update);
      if (timer !== undefined) window.clearInterval(timer); };
  }, [invalidate, gl, live, reduced]);
  return <><primitive object={chairs.mesh} dispose={null} />
    {agents.map((agent) => {
      const state = world.find((item) => item.agent_id === agent.id);
      return stationIds.includes(agent.id as CharacterId) && state && (stationAt(state) || state.workstation === 'Collective Intelligence Hub')
        ? <LivingCharacter key={agent.id} agent={agent} world={state} accent={colors[agent.id]} live={live}
            positions={positions} onSelect={onSelect} /> : null;
    })}
  </>;
}
