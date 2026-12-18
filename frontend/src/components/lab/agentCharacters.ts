import {
  BoxGeometry, CylinderGeometry, Euler, Float32BufferAttribute, Group, IcosahedronGeometry, Matrix4, Mesh,
  MeshPhongMaterial, Quaternion, Vector3, type BufferGeometry,
} from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

export type CharacterId = 'architect' | 'sentinel' | 'analyst' | 'specter' | 'mnemos';
type Vec = [number, number, number];

/** Each finish is batched into one mesh. Character fronts point along local +Z. */
export function createCharacter(id: CharacterId, accent: string, rigged = false) {
  const parts: BufferGeometry[][] = [[], [], []];
  const materials = [
    new MeshPhongMaterial({ color: '#263243', flatShading: true, shininess: 28 }),
    new MeshPhongMaterial({ color: '#68798a', flatShading: true, shininess: 45 }),
    new MeshPhongMaterial({ color: accent, emissive: accent, emissiveIntensity: 0.38, flatShading: true }),
  ];
  function add(shape: BufferGeometry, at: Vec, finish: number, rotation: Vec = [0, 0, 0]) {
    const geometry = shape.index ? shape.toNonIndexed() : shape;
    if (geometry !== shape) shape.dispose();
    geometry.applyMatrix4(new Matrix4().compose(new Vector3(...at),
      new Quaternion().setFromEuler(new Euler(...rotation)), new Vector3(1, 1, 1)));
    if (rigged) {
      const [x, y] = at;
      const side = x < 0 ? 0 : 1;
      const bone = y >= 1.68 ? 1 : y < 0.66 ? 4 + side : y < 0.94 ? 2 + side :
        Math.abs(x) > width / 2 + 0.045 && y >= 0.99 && y <= 1.64 ?
          (y < 1.21 ? 8 + side : 6 + side) : 0;
      geometry.setAttribute('labBone', new Float32BufferAttribute(
        new Float32Array(geometry.getAttribute('position').count).fill(bone), 1));
    }
    parts[finish].push(geometry);
  }
  const box = (at: Vec, size: Vec, finish: number, rot?: Vec) => add(new BoxGeometry(...size), at, finish, rot);
  const tube = (at: Vec, top: number, bottom: number, height: number, finish: number, rot?: Vec) =>
    add(new CylinderGeometry(top, bottom, height, 6), at, finish, rot);
  const joint = (at: Vec) => add(new IcosahedronGeometry(0.105, 0), at, 1);
  const broad = id === 'architect' || id === 'sentinel';
  const width = broad ? 0.53 : id === 'specter' ? 0.39 : 0.45;
  for (const side of [-1, 1]) {
    const x = side * 0.17;
    box([x, 0.09, 0.07], [0.23, 0.17, 0.46], 0);
    box([x, 0.055, 0.22], [0.19, 0.06, 0.13], 1);
    tube([x, 0.37, 0], 0.105, 0.085, 0.42, 0);
    joint([x, 0.59, 0]);
    tube([x, 0.81, 0], 0.12, 0.105, 0.36, 0);
    box([x, 0.61, 0.085], [0.14, 0.12, 0.055], 1);
    const shoulder = side * (width / 2 + 0.085);
    joint([shoulder, 1.49, 0]);
    tube([shoulder + side * 0.035, 1.30, 0.015], 0.11, 0.085, 0.28, 0);
    joint([shoulder + side * 0.055, 1.15, 0.045]);
    const reach = id === 'analyst' && side === -1 ? 0.43 : id === 'sentinel' ? 0.24 : 0.34;
    tube([shoulder + side * 0.055, 1.09, reach * 0.58], 0.085, 0.1, 0.31, 1, [1.1, 0, 0]);
    box([shoulder + side * 0.055, 1.00, reach], [0.15, 0.13, 0.18], 0);
    if (broad) box([shoulder, 1.57, 0], [0.22, 0.13, 0.32], 1, [0, 0, side * -0.2]);
  }
  tube([0, 0.99, 0], 0.22, 0.24, 0.18, 1);
  // Tapered chest and collar, with a separate illuminated instrument panel.
  add(new CylinderGeometry(width * 0.63, 0.19, 0.48, 6), [0, 1.29, 0], 0);
  box([0, 1.39, 0.20], [width * 0.59, 0.20, 0.085], 1);
  box([0, 1.4, 0.248], [width * 0.38, 0.07, 0.025], 2);
  tube([0, 1.57, 0], 0.12, 0.15, 0.12, 1);
  const heads = {
    architect: { top: 0.19, bottom: 0.24, height: 0.31 },
    sentinel: { top: 0.24, bottom: 0.22, height: 0.29 },
    analyst: { top: 0.16, bottom: 0.21, height: 0.34 },
    specter: { top: 0.13, bottom: 0.23, height: 0.39 },
    mnemos: { top: 0.20, bottom: 0.19, height: 0.35 },
  };
  const head = heads[id];
  tube([0, 1.78, 0], head.top, head.bottom, head.height, 0);
  box([0, 1.79, 0.18], [id === 'specter' ? 0.20 : 0.31, 0.07, 0.065], 2);
  if (id === 'architect') {
    box([0, 1.99, -0.025], [0.10, 0.16, 0.25], 1);
    box([0, 1.48, -0.23], [0.48, 0.30, 0.14], 1);
    box([0, 1.27, -0.23], [0.42, 0.28, 0.09], 0, [-0.18, 0, 0]);
  } else if (id === 'sentinel') {
    for (const side of [-1, 1]) box([side * 0.22, 1.78, 0], [0.10, 0.20, 0.22], 1);
    tube([0.23, 1.98, -0.08], 0.025, 0.035, 0.27, 1);
    box([-0.49, 1.20, 0.13], [0.12, 0.38, 0.27], 0, [0.15, 0, 0]);
    box([-0.56, 1.22, 0.13], [0.025, 0.21, 0.18], 2);
  } else if (id === 'analyst') {
    tube([-0.19, 1.79, 0.15], 0.10, 0.10, 0.09, 1, [Math.PI / 2, 0, 0]);
    tube([-0.19, 1.79, 0.20], 0.06, 0.06, 0.035, 2, [Math.PI / 2, 0, 0]);
    box([0.27, 1.49, -0.12], [0.14, 0.24, 0.18], 1);
  } else if (id === 'specter') {
    box([0, 1.57, -0.18], [0.52, 0.12, 0.27], 1);
    box([0, 1.99, -0.10], [0.12, 0.13, 0.27], 0);
    box([0, 1.31, -0.20], [0.32, 0.43, 0.09], 0, [-0.20, 0, 0]);
  } else if (id === 'mnemos') {
    box([0, 1.30, -0.24], [0.36, 0.42, 0.17], 1);
    for (const y of [1.18, 1.30, 1.42]) box([0.19, y, -0.25], [0.055, 0.055, 0.15], 2);
    for (const side of [-1, 1]) tube([side * 0.20, 1.77, 0], 0.085, 0.085, 0.07, 1, [0, 0, Math.PI / 2]);
  }
  const group = new Group();
  for (let i = 0; i < parts.length; i++) {
    const geometry = mergeGeometries(parts[i]);
    parts[i].forEach((part) => part.dispose());
    if (geometry) group.add(new Mesh(geometry, materials[i]));
  }
  return { group, dispose() {
    group.traverse((object) => { if (object instanceof Mesh) object.geometry.dispose(); });
    materials.forEach((material) => material.dispose());
  } };
}
