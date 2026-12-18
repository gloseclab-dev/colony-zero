import { stationFor, type Point } from './labLayout';

export type GraphicsPreset = 'low' | 'balanced' | 'cinematic';
export type CameraShot = 'overview' | 'command' | 'portrait' | 'workstation' | 'hub' | 'showcase';

export const graphicsPresets: Record<GraphicsPreset, { dpr: number; ambient: number; key: number; rim: number; detail: boolean }> = {
  low: { dpr: 0.7, ambient: 1.35, key: 2.2, rim: 1.15, detail: false },
  balanced: { dpr: 1, ambient: 1.4, key: 2.35, rim: 1.35, detail: false },
  cinematic: { dpr: 1.35, ambient: 1.5, key: 2.5, rim: 1.55, detail: true },
};

export function shotPose(shot: CameraShot, agentId = 'architect'): { eye: Point; target: Point } {
  if (shot === 'overview') return { eye: [19, 23, 28], target: [0, 0.6, 0] };
  if (shot === 'hub') return { eye: [7, 6, 9], target: [0, 1.2, 0] };
  if (shot === 'showcase') return { eye: [13, 12, 18], target: [-2, 1.1, -3] };
  const place = stationFor(shot === 'command' ? 'architect' : agentId) ?? stationFor('architect')!;
  const [x, , z] = place.position, r = Math.hypot(x, z);
  const inwardX = -x / r, inwardZ = -z / r;
  if (shot === 'portrait') {
    const tx = x + inwardX * 1.15, tz = z + inwardZ * 1.15;
    // A three-quarter view from the workstation side reveals the visor and chest.
    return { eye: [tx - inwardX * .65 + inwardZ * 1.65, 1.95, tz - inwardZ * .65 - inwardX * 1.65], target: [tx, 1.25, tz] };
  }
  if (shot === 'workstation') return {
    eye: [x + inwardX * 4 + inwardZ * 2.4, 3.1, z + inwardZ * 4 - inwardX * 2.4],
    target: [x, 1.35, z],
  };
  return { eye: [x + inwardX * 7 + 1, 4.4, z + inwardZ * 7], target: [x, 1.4, z] };
}
