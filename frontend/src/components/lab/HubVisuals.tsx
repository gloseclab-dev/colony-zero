import { useEffect, useMemo } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import { BufferAttribute, BufferGeometry, Color, Line, LineBasicMaterial, Mesh, MeshBasicMaterial, Sphere, SphereGeometry, Vector3 } from 'three';
import type { Agent } from '../../types';
import type { liveSignals } from './hubData';
import { meetingPoint, stationIds, stationPoint } from './agentNavigation';
import type { CharacterId } from './agentCharacters';

type Signal = ReturnType<typeof liveSignals>[number];
function SignalLink({ signal, positions, colors, living, replay }: {
  signal: Signal; positions: Record<string, Vector3>; colors: Record<string, string>; living: boolean; replay: boolean;
}) {
  const { invalidate } = useThree();
  const visual = useMemo(() => {
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(6), 3));
    // Links are decorative and span the lab. Avoid computing bounds from a partially updated buffer.
    geometry.boundingSphere = new Sphere(new Vector3(), 30);
    const material = new LineBasicMaterial({ color: colors[signal.message.sender_id] ?? '#54e8ed', transparent: true, opacity: .65 });
    const line = new Line(geometry, material); line.frustumCulled = false;
    const dot = new Mesh(new SphereGeometry(.075, 6, 4), new MeshBasicMaterial({ color: material.color }));
    line.raycast = () => {}; dot.raycast = () => {};
    return { line, dot };
  }, [colors, signal.message.sender_id]);
  const a = useMemo(() => new Vector3(), []), b = useMemo(() => new Vector3(), []);
  useEffect(() => () => { visual.line.geometry.dispose(); visual.line.material.dispose();
    visual.dot.geometry.dispose(); visual.dot.material.dispose(); }, [visual]);
  useEffect(() => { invalidate(); }, [invalidate, signal]);
  useFrame(() => {
    const endpoint = (id: string, out: Vector3) => {
      if (living && positions[id] && [positions[id].x, positions[id].y, positions[id].z].every(Number.isFinite))
        return out.copy(positions[id]);
      const p = stationIds.includes(id as CharacterId) ? stationPoint(id as CharacterId, 1.15) : null;
      return p ? out.set(p.x, 2.1, p.z) : null;
    };
    if (!endpoint(signal.message.sender_id, a) || !endpoint(signal.message.recipient_id, b)) {
      visual.line.visible = false; visual.dot.visible = false; return;
    }
    visual.line.visible = true; visual.dot.visible = true;
    const attr = visual.line.geometry.getAttribute('position');
    attr.setXYZ(0, a.x, a.y, a.z); attr.setXYZ(1, b.x, b.y, b.z); attr.needsUpdate = true;
    const age = Math.max(0, Date.now() - signal.receivedAt);
    visual.dot.position.lerpVectors(a, b, replay ? .5 : (age % 1200) / 1200);
    visual.line.material.opacity = replay ? .7 : .7 * Math.max(0, 1 - age / 6000);
    if (!replay && age < 6000 && document.visibilityState === 'visible') invalidate();
  });
  return <><primitive object={visual.line} dispose={null} /><primitive object={visual.dot} dispose={null} /></>;
}

export function HubVisuals({ agents, colors, signals, positions, living, onHub, replay }: {
  agents: Agent[]; colors: Record<string, string>; signals: Signal[]; positions: Record<string, Vector3>;
  living: boolean; onHub: () => void; replay: boolean;
}) {
  const points = useMemo(() => stationIds.filter((id) => agents.some((a) => a.id === id)).map((id) => ({ id, ...meetingPoint(id) })), [agents]);
  return <group>
    {/* The table is a camera target, never an instruction to convene. */}
    <mesh position={[0, 1.31, 0]} rotation={[-Math.PI / 2, 0, 0]} onClick={(event) => { event.stopPropagation(); onHub(); }}>
      <circleGeometry args={[1.75, 24]} /><meshBasicMaterial transparent opacity={0} depthWrite={false} />
    </mesh>
    <mesh position={[0, 1.39, 0]} rotation={[Math.PI / 2, 0, 0]}>
      <torusGeometry args={[1.28, .018, 4, 32]} /><meshBasicMaterial color="#54dbe6" />
    </mesh>
    {points.map(({ id, x, z }) => {
      const color = new Color(colors[id] ?? '#54e8ed');
      return <mesh key={id} position={[x, .13, z]} rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[.22, .27, 12]} /><meshBasicMaterial color={color} />
      </mesh>;
    })}
    {signals.map((signal) => <SignalLink key={signal.message.id} signal={signal} positions={positions} colors={colors} living={living} replay={replay} />)}
  </group>;
}
