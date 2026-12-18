import type { Agent, WorldState } from '../../types';
import { stations } from './labLayout';
import type { CharacterId } from './agentCharacters';

export type StationId = CharacterId;
export type Point2 = { x: number; z: number };
const names: Record<StationId, string> = {
  architect: 'Command Nexus', sentinel: 'Signal Observatory', analyst: 'Analysis Bay',
  specter: 'Advisory Archive', mnemos: 'Memory Core',
};
export const stationIds = Object.keys(names) as StationId[];
const position = (id: StationId) => stations.find((s) => s.id === id)!.position;
const distance = (a: Point2, b: Point2) => Math.hypot(a.x - b.x, a.z - b.z);
export const angleDelta = (a: number, b: number) => Math.atan2(Math.sin(b - a), Math.cos(b - a));
export function stationAt(world: WorldState | undefined): StationId | null {
  if (!world) return null;
  return stationIds.find((id) => names[id] === world.workstation || stations.find((s) => s.id === id)?.title === world.workstation) ?? null;
}
export function stationPoint(id: StationId, inset: number): Point2 {
  const [x, , z] = position(id), radius = Math.hypot(x, z);
  return { x: x - x / radius * inset, z: z - z / radius * inset };
}
export function stationYaw(id: StationId) {
  const [x, , z] = position(id);
  return Math.atan2(x, z); // local +Z faces the workstation, away from the hub
}
// These positions are reserved for an explicit world assignment to the hub.
export function meetingPoint(id: StationId): Point2 {
  const index = stationIds.indexOf(id);
  return polar(index * Math.PI * 2 / 5, 3.05);
}
export function meetingYaw(id: StationId) {
  const p = meetingPoint(id);
  return Math.atan2(-p.x, -p.z);
}
const polar = (angle: number, radius: number): Point2 => ({ x: Math.sin(angle) * radius, z: Math.cos(angle) * radius });
export function planPath(from: Point2, target: StationId, working: boolean, lane: number, meeting = false): Point2[] {
  const goal = meeting ? meetingPoint(target) : stationPoint(target, working ? 2.05 : 3.55);
  if (distance(from, goal) < 0.04) return [];
  const a = Math.atan2(from.x, from.z), b = Math.atan2(goal.x, goal.z);
  const turn = angleDelta(a, b);
  if (Math.abs(turn) < 0.015) return [goal];
  // Walk around the hub on the inner circulation ring, then along the destination spoke.
  const radius = 5.15 + Math.max(0, Math.min(4, lane)) * 0.24;
  const points = [polar(a, radius)];
  const steps = Math.ceil(Math.abs(turn) / (Math.PI / 12));
  for (let i = 1; i <= steps; i++) points.push(polar(a + turn * i / steps, radius));
  points.push(goal);
  return points.filter((p, i) => distance(i ? points[i - 1] : from, p) > 0.04);
}
export function intentFor(agent: Agent, world: WorldState | undefined, live: boolean) {
  const meeting = world?.workstation === 'Collective Intelligence Hub' && stationIds.includes(agent.id as StationId);
  const station = meeting ? agent.id as StationId : stationAt(world);
  if (!live || !station || !world || world.agent_id !== agent.id || world.state !== agent.lifecycle_state) return null;
  const state = agent.lifecycle_state;
  if (meeting && ['CLAIMING', 'RUNNING', 'WAITING_LLM', 'WAITING_APPROVAL', 'RETRY_DELAY'].includes(state))
    return { station, working: true, active: state === 'RUNNING', meeting: true };
  if (state === 'IDLE') return { station, working: false, active: false };
  if (['CLAIMING', 'RUNNING', 'WAITING_LLM', 'WAITING_APPROVAL', 'RETRY_DELAY'].includes(state))
    return { station, working: true, active: state === 'RUNNING' };
  return null; // Paused, stopped, failed and unknown states freeze in place.
}

export type Walker = {
  position: Point2; yaw: number; path: Point2[]; sit: number; work: number; phase: number; gait: number;
  target: string; animation: 'walking' | 'sitting' | 'standing' | 'working' | 'idle' | 'frozen';
};
export type Intent = NonNullable<ReturnType<typeof intentFor>>;
export function createWalker(intent: Intent): Walker {
  return { position: intent.meeting ? meetingPoint(intent.station) : stationPoint(intent.station, intent.working ? 2.05 : 3.55),
    yaw: intent.meeting ? meetingYaw(intent.station) : stationYaw(intent.station),
    path: [], sit: intent.working && !intent.meeting ? 1 : 0, work: intent.active ? 1 : 0, phase: 0, gait: 0,
    target: `${intent.station}:${intent.working}:${!!intent.meeting}`, animation: intent.active ? 'working' : 'idle' };
}
const approach = (value: number, target: number, step: number) => value + Math.max(-step, Math.min(step, target - value));
export function advanceWalker(w: Walker, intent: Intent | null, delta: number, lane: number) {
  const dt = Math.max(0, Math.min(delta, 0.08));
  if (!intent) { w.animation = 'frozen'; w.work = approach(w.work, 0, dt * 4); w.gait = 0; return; }
  const target = `${intent.station}:${intent.working}:${!!intent.meeting}`;
  if (w.target !== target) {
    w.target = target;
    w.path = planPath(w.position, intent.station, intent.working, lane, intent.meeting);
  }
  const next = w.path[0];
  if (next && w.sit > 0) {
    w.gait = approach(w.gait, 0, dt * 4);
    w.sit = approach(w.sit, 0, dt * 1.8); w.work = approach(w.work, 0, dt * 4);
    w.animation = 'standing'; return;
  }
  if (next) {
    const d = distance(w.position, next), desired = Math.atan2(next.x - w.position.x, next.z - w.position.z);
    w.yaw += Math.max(-dt * 5, Math.min(dt * 5, angleDelta(w.yaw, desired)));
    const step = Math.min(d, dt * 2.5);
    if (Math.abs(angleDelta(w.yaw, desired)) < 1.1) {
      w.gait = approach(w.gait, 1, dt * 4);
      w.position.x += (next.x - w.position.x) * step / d;
      w.position.z += (next.z - w.position.z) * step / d;
      w.phase += step * 5;
      if (step >= d) w.path.shift();
    } else w.gait = approach(w.gait, 0, dt * 4);
    w.work = approach(w.work, 0, dt * 4); w.animation = 'walking'; return;
  }
  const turn = angleDelta(w.yaw, intent.meeting ? meetingYaw(intent.station) : stationYaw(intent.station));
  w.gait = approach(w.gait, 0, dt * 4);
  w.yaw += Math.max(-dt * 5, Math.min(dt * 5, turn));
  const oldSit = w.sit;
  w.sit = approach(w.sit, intent.working && !intent.meeting && Math.abs(turn) < 0.2 ? 1 : 0, dt * 1.8);
  w.work = approach(w.work, intent.active && (intent.meeting ? Math.abs(turn) < 0.2 : w.sit > 0.95) ? 1 : 0, dt * 3);
  w.animation = w.sit !== oldSit ? (w.sit > oldSit ? 'sitting' : 'standing') : w.work > 0 ? 'working' : 'idle';
}
