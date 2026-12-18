import { useEffect, useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import { Mesh, Vector3 } from 'three';
import { meetingPoint, stationPoint, type StationId, stationIds } from './agentNavigation';
import type { WorldState } from '../../types';

export function WorldInteraction({ selected, positions, living, world, onSelect }: {
  selected: string | null; positions: Record<string, Vector3>; living: boolean; world: WorldState[]; onSelect: (id: string) => void;
}) {
  const ring = useRef<Mesh>(null);
  const { invalidate } = useThree();
  useEffect(() => { invalidate(); }, [selected, living, world, invalidate]);
  useFrame(() => {
    if (!ring.current) return;
    const id = selected as StationId;
    const point = stationIds.includes(id) ? (world.find((w) => w.agent_id === id)?.workstation === 'Collective Intelligence Hub'
      ? meetingPoint(id) : stationPoint(id, 1.15)) : null;
    const p = living && selected ? positions[selected] : null;
    ring.current.visible = !!point;
    if (p && [p.x, p.y, p.z].every(Number.isFinite)) ring.current.position.set(p.x, Math.max(.14, p.y - 1.86), p.z);
    else if (point) ring.current.position.set(point.x, .33, point.z);
  });
  return <>
    <mesh ref={ring} rotation={[-Math.PI / 2, 0, 0]} raycast={() => {}}>
      <ringGeometry args={[.38, .43, 16]} /><meshBasicMaterial color="#8bf3f5" transparent opacity={.85} />
    </mesh>
    {!living && stationIds.map((id) => {
      const p = stationPoint(id, 1.15);
      return <mesh key={id} position={[p.x, 1.2, p.z]} onClick={(e) => { e.stopPropagation(); onSelect(id); }}>
        <capsuleGeometry args={[.32, 1.25, 3, 6]} /><meshBasicMaterial transparent opacity={0} depthWrite={false} />
      </mesh>;
    })}
  </>;
}
