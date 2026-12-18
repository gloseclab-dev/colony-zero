import type { Agent } from '../../types';

export type Point = [number, number, number];

export const stations = [
  { id: 'architect', title: 'Command Center', position: [0, 0, -10.5], color: '#54e8ed', number: '01' },
  { id: 'sentinel', title: 'Monitoring Room', position: [9.1, 0, -5.5], color: '#f2b76e', number: '02' },
  { id: 'analyst', title: 'Evidence Laboratory', position: [-9.1, 0, -5.5], color: '#80b9f5', number: '03' },
  { id: 'specter', title: 'Advisory Chamber', position: [-10.2, 0, 5], color: '#c1a0f4', number: '04' },
  { id: 'mnemos', title: 'Memory Vault', position: [10.2, 0, 5], color: '#9bdc8a', number: '05' },
] satisfies { id: string; title: string; position: Point; color: string; number: string }[];

export function stationFor(id: string) {
  return stations.find((station) => station.id === id);
}
const accentColors: Record<string, string> = {
  cyan: '#54e8ed', amber: '#f2b76e', blue: '#80b9f5', violet: '#c1a0f4', green: '#9bdc8a',
};

export function stationColor(agent: Agent | undefined, fallback: string) {
  return agent ? (accentColors[agent.personality.visual_accent] ?? fallback) : fallback;
}
