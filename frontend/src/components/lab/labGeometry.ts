import {
  BoxGeometry, CylinderGeometry, DoubleSide, FrontSide, Euler, Group, IcosahedronGeometry,
  Matrix4, Mesh, MeshBasicMaterial, MeshPhongMaterial, Quaternion, RingGeometry,
  TorusGeometry, Vector3, type BufferGeometry, type Material,
} from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { stations, type Point } from './labLayout';

const tau = Math.PI * 2;
const navy = '#101d30', metal = '#26364a', edge = '#415267', cyan = '#42dbe8', dark = '#0a1422';
type Finish = { color: string; glow?: string; basic?: boolean; wire?: boolean; opacity?: number; double?: boolean };

/** Bake the static set into one mesh per finish. No objects are fetched at runtime. */
export function createLabGeometry(colors: Record<string, string>) {
  const batches = new Map<string, { finish: Finish; parts: BufferGeometry[] }>();
  let frame = new Matrix4();
  function add(shape: BufferGeometry, at: Point, rotation: Point, finish: Finish) {
    const transform = new Matrix4().compose(new Vector3(...at),
      new Quaternion().setFromEuler(new Euler(...rotation)), new Vector3(1, 1, 1));
    transform.premultiply(frame);
    const geometry = shape.index ? shape.toNonIndexed() : shape;
    if (geometry !== shape) shape.dispose();
    geometry.applyMatrix4(transform);
    const key = JSON.stringify(finish);
    const batch = batches.get(key) ?? { finish, parts: [] };
    batch.parts.push(geometry);
    batches.set(key, batch);
  }
  function box(at: Point, size: Point, color: string, glow?: string) {
    add(new BoxGeometry(...size), at, [0, 0, 0], { color, glow });
  }
  function disc(radius: number, height: number, y: number, color: string, segments = 48) {
    add(new CylinderGeometry(radius, radius, height, segments), [0, y, 0], [0, 0, 0], { color });
  }
  function ring(inner: number, outer: number, y: number, color: string, glow?: string, start = 0, length = tau) {
    add(new RingGeometry(inner, outer, Math.max(3, Math.ceil(64 * length / tau)), 1, start, length),
      [0, y, 0], [-Math.PI / 2, 0, 0], { color, glow, double: true });
  }
  function torus(at: Point, radius: number, thickness: number, rotation: Point, color: string, basic = false) {
    add(new TorusGeometry(radius, thickness, 5, 32), at, rotation, { color, glow: basic ? undefined : color, basic });
  }
  function withFrame(at: Point, angle: number, build: () => void) {
    const previous = frame;
    frame = new Matrix4().makeRotationY(angle).setPosition(...at);
    build();
    frame = previous;
  }
  disc(17, 0.55, -0.32, navy);
  disc(16.7, 0.12, -0.025, '#1a293b');
  [4.6, 8.2, 12.3, 15.1].forEach((r) => ring(r, r + 0.035, 0.045, dark));
  for (let i = 0; i < 32; i++)
    ring(12.4, 15.05, 0.045, i % 2 ? '#202f41' : '#243447', undefined, i / 32 * tau + 0.008, tau / 32 - 0.016);
  ring(15.95, 16.03, 0.055, cyan, cyan);
  // Recessed service marks break up the broad floor without textures or decals.
  for (let i = 0; i < 20; i++) {
    const a = i / 20 * tau;
    withFrame([0, 0, 0], a, () => {
      for (const radius of [8.5, 12.65, 14.7]) {
        box([0, 0.067, radius], [0.38, 0.018, 0.045], '#46566a');
        box([0.48, 0.067, radius], [0.15, 0.018, 0.045], '#46566a');
      }
    });
  }
  for (let i = 0; i < 96; i++) {
    const a = i / 96 * tau;
    withFrame([Math.sin(a) * 15.6, -0.015, Math.cos(a) * 15.6], a, () =>
      box([0, 0, 0], [0.06, 0.025, i % 4 === 0 ? 0.65 : 0.25], cyan, cyan));
  }
  for (let i = 0; i < 40; i++) {
    const a = i / 40 * tau, x = Math.sin(a) * 16.6, z = Math.cos(a) * 16.6;
    const rear = x + z < -5, height = rear ? 3.1 : 0.52;
    withFrame([x, 0, z], a, () => {
      box([0, height / 2, 0], [2.56, height, 0.36], rear ? metal : navy);
      box([0, height + 0.015, 0], [2.56, 0.07, 0.43], edge);
      box([0, 0.22, -0.2], [2.25, 0.055, 0.035], cyan, cyan);
      if (rear) {
        box([1.22, height / 2, 0], [0.13, height + 0.12, 0.52], edge);
        box([0, height / 2 + 0.72, -0.2], [1.85, 0.055, 0.04], '#268699', '#268699');
      }
    });
  }
  for (let i = 0; i < 48; i++) {
    const a = i / 48 * tau;
    withFrame([Math.sin(a) * 16.65, 0.34, Math.cos(a) * 16.65], a, () =>
      box([0, 0, 0], [0.12, 0.72, 0.62], edge));
  }
  for (const { position: [x, , z] } of stations) {
    const length = Math.hypot(x, z) - 4;
    withFrame([0, 0, 0], Math.atan2(x, z), () => {
      box([0, 0.055, 4 + length / 2], [1.35, 0.035, length], '#29394b');
      for (const side of [-0.66, 0.66])
        box([side, 0.08, 4 + length / 2], [0.045, 0.025, length], '#32a5b4', '#32a5b4');
    });
  }
  disc(3.85, 0.25, 0.15, dark); disc(3.55, 0.2, 0.35, metal); disc(3.18, 0.12, 0.49, '#18394a');
  ring(3.52, 3.59, 0.47, cyan, cyan); ring(2.78, 2.82, 0.56, cyan, cyan); ring(1.35, 1.42, 0.56, cyan, cyan);
  ring(1.72, 1.75, 0.565, '#53788a');
  ring(2.47, 2.49, 0.565, '#53788a');
  for (let i = 0; i < 12; i++) {
    const a = i / 12 * tau;
    withFrame([0, 0, 0], a, () => {
        box([0, 0.575, 2.36], [0.035, 0.018, i % 3 === 0 ? 0.22 : 0.10], '#64a6b5');
    });
  }
  for (let i = 0; i < 12; i++) ring(3.05, 3.34, 0.56, '#45b5c4', '#45b5c4', i / 12 * tau + 0.045, tau / 12 - 0.09);
  add(new IcosahedronGeometry(0.88, 1), [0, 1.65, 0], [0.2, 0.4, 0.1],
    { color: '#59e1f1', basic: true, wire: true, opacity: 0.8 });
  torus([0, 1.65, 0], 1.12, 0.018, [Math.PI / 2 - 0.2, 0, 0], '#4ab9d8', true);
  torus([0, 1.65, 0], 1.55, 0.018, [Math.PI / 2 + 0.35, 0, 0.3], '#4ab9d8', true);
  for (const place of stations) {
    const [x, , z] = place.position, color = colors[place.id] ?? place.color;
    withFrame(place.position, Math.atan2(-x, -z), () => {
      add(new CylinderGeometry(2.1, 2.22, 0.2, 12), [0, 0.1, 0], [0, 0, 0], { color: dark });
      ring(1.97, 2.03, 0.21, color, color);
      box([0, 0.63, 0], [2.3, 0.8, 0.72], navy);
      box([0, 1.08, 0], [3.05, 0.17, 1.3], edge);
      box([0, 1.17, 0.39], [2.65, 0.025, 0.045], color, color);
      box([0, 1.19, 0.02], [0.83, 0.045, 0.32], '#18293a');
      for (const mx of [-1.02, 0, 1.02]) {
        const my = mx === 0 ? 1.83 : 1.65;
        // Display faces and their engraved lines share the workstation's frame.
        box([mx, my - 0.42, -0.38], [0.12, 0.55, 0.13], edge);
        box([mx, my, -0.38], [0.97, 0.67, 0.12], edge);
        box([mx, my, -0.31], [0.86, 0.55, 0.025], '#102d3b', '#103b49');
        box([mx - 0.24, my + 0.16, -0.29], [0.29, 0.025, 0.014], color, color);
        box([mx, my + 0.05, -0.29], [0.77, 0.012, 0.014], '#378394', '#378394');
        box([mx - 0.1, my - 0.07, -0.29], [0.55, 0.014, 0.014], '#378394', '#378394');
      }
      if (place.id === 'architect') {
        for (const side of [-1.65, 1.65]) box([side, 1.3, -1.15], [0.22, 2.6, 0.38], edge);
        box([0, 2.55, -1.15], [3.5, 0.22, 0.38], metal);
        box([0, 2.42, -0.94], [2.8, 0.045, 0.035], color, color);
      } else if (place.id === 'sentinel') {
        box([1.45, 0.85, -0.75], [0.36, 1.7, 0.38], edge);
        torus([1.45, 1.95, -0.75], 0.46, 0.055, [0.65, 0, 0], color);
      } else if (place.id === 'mnemos') {
        add(new CylinderGeometry(0.32, 0.4, 2, 8), [1.48, 1, -0.7], [0, 0, 0], { color: metal });
        for (const y of [0.45, 0.85, 1.25, 1.65]) torus([1.48, y, -0.7], 0.35, 0.035, [Math.PI / 2, 0, 0], color);
      } else {
        const specter = place.id === 'specter';
        box([-1.48, specter ? 1.12 : 0.75, -0.7], [0.3, specter ? 2.15 : 1.5, 0.4], metal);
        for (const y of specter ? [0.8, 1.25, 1.7, 2.05] : [0.5, 0.8, 1.1])
          box([-1.48, y, -0.48], [0.22, 0.08, 0.035], color, color);
      }
      for (const side of [-1.92, 1.92]) {
        add(new BoxGeometry(0.035, 1.65, 1.65), [side, 0.98, -0.45], [0, 0, 0],
          { color: '#5db9d0', opacity: 0.18, double: true });
        box([side, 1.82, -0.45], [0.055, 0.05, 1.7], edge);
      }
    });
  }
  // Architectural cutaway bays sit behind the stations, leaving the hub visible.
  for (const place of stations) {
    const [x, , z] = place.position;
    const color = colors[place.id] ?? place.color;
    withFrame(place.position, Math.atan2(-x, -z), () => {
      // Segmented bulkhead and structural ribs, open toward the central spine.
      box([0, 1.65, -2.65], [5.5, 3.3, 0.23], navy);
      for (const px of [-2.55, -1.28, 0, 1.28, 2.55]) {
        box([px, 1.7, -2.48], [0.12, 3.4, 0.32], edge);
        box([px, 0.3, -2.29], [0.07, 0.32, 0.035], color, color);
      }
      for (const px of [-1.92, -0.64, 0.64, 1.92]) {
        box([px, 1.8, -2.5], [1.09, 2.45, 0.08], metal);
        box([px, 3.12, -2.42], [0.98, 0.045, 0.04], color, color);
        // Horizontal brushed-metal louvers catch the key light along the bulkhead.
        for (const y of [0.58, 0.78])
          box([px, y, -2.435], [0.82, 0.035, 0.045], edge);
      }
      box([0, 3.42, -2.45], [5.65, 0.23, 0.58], edge);
      // Side partitions are glass, with a cutaway roof beam.
      for (const side of [-2.7, 2.7]) {
        add(new BoxGeometry(0.045, 2.55, 3.5), [side, 1.5, -0.85], [0, 0, 0],
          { color: '#6ab9ce', opacity: 0.14, double: true });
        box([side, 2.82, -0.85], [0.14, 0.15, 3.7], edge);
        box([side, 1.45, 0.95], [0.18, 2.9, 0.22], metal);
        box([side, 0.12, -0.85], [0.22, 0.12, 3.6], color, color);
      }
      // Retracted sliding doors and a shallow overhead lintel mark each entrance.
      for (const side of [-1, 1]) {
        box([side * 2.38, 1.25, 1.1], [0.45, 2.5, 0.18], metal);
        box([side * 2.15, 1.3, 1.21], [0.045, 1.9, 0.035], color, color);
      }
      box([0, 2.92, 1.1], [5.55, 0.17, 0.28], edge);
      // Short ceiling ribs retain the open cutaway sightline.
      for (const px of [-1.85, 0, 1.85]) {
        box([px, 3.48, -2.02], [0.12, 0.14, 1.15], edge);
        box([px, 3.39, -2.02], [0.045, 0.035, 0.9], color, color);
      }
      // Threshold and recessed cable conduits.
      box([0, 0.08, 2.15], [4.7, 0.06, 0.22], edge);
      for (const side of [-2.32, 2.32]) {
        box([side, 0.065, -0.1], [0.18, 0.045, 4.5], dark);
        box([side, 0.09, -0.1], [0.035, 0.018, 4.3], color, color);
      }
      // Equipment is designed per room rather than repeated across the floor.
      if (place.id === 'architect') {
        box([0, 0.16, -0.1], [4.9, 0.28, 3.9], metal);
        box([0, 0.31, 1.76], [4.6, 0.035, 0.055], color, color);
        for (const px of [-1.75, 0, 1.75]) {
          box([px, 2.35, -2.31], [1.48, 0.82, 0.12], dark);
          box([px, 2.35, -2.23], [1.34, 0.65, 0.035], '#17394a', '#174653');
          box([px, 2.55, -2.2], [1.1, 0.035, 0.025], color, color);
        }
      } else if (place.id === 'sentinel') {
        for (const px of [-1.8, 1.8]) {
          box([px, 1.28, -2.12], [0.85, 2.5, 0.65], dark);
          for (let n = 0; n < 6; n++) {
            box([px, 0.35 + n * 0.36, -1.77], [0.73, 0.23, 0.08], edge);
            box([px + 0.23, 0.35 + n * 0.36, -1.72], [0.1, 0.05, 0.035], color, color);
          }
        }
      } else if (place.id === 'analyst') {
        add(new CylinderGeometry(0.72, 0.8, 0.22, 12), [-1.45, 0.85, -1.5], [0, 0, 0], { color: edge });
        add(new CylinderGeometry(0.52, 0.52, 0.035, 12), [-1.45, 0.98, -1.5], [0, 0, 0], { color, glow: color });
        for (const px of [-0.5, 0.5]) {
          box([px, 2.15, -2.28], [0.85, 0.72, 0.12], dark);
          box([px, 2.15, -2.2], [0.68, 0.54, 0.035], '#163949', '#174653');
        }
      } else if (place.id === 'specter') {
        for (const px of [-1.7, 0, 1.7]) {
          box([px, 2.15, -2.3], [1.42, 0.95, 0.12], dark);
          box([px, 2.15, -2.22], [1.27, 0.78, 0.035], '#20334c', '#253c54');
          for (let n = 0; n < 3; n++)
            box([px - 0.08, 2.4 - n * 0.2, -2.19], [0.92 - n * 0.19, 0.025, 0.025], color, color);
        }
      } else if (place.id === 'mnemos') {
        for (const px of [-1.8, 1.8]) {
          add(new CylinderGeometry(0.42, 0.52, 2.65, 8), [px, 1.36, -1.9], [0, 0, 0], { color: dark });
          for (let n = 0; n < 5; n++)
            torus([px, 0.4 + n * 0.49, -1.9], 0.45, 0.045, [Math.PI / 2, 0, 0], color);
        }
      }
      // A compact task chair faces the desk.
      add(new CylinderGeometry(0.38, 0.48, 0.1, 8), [0, 0.13, 1.35], [0, 0, 0], { color: dark });
      box([0, 0.4, 1.35], [0.14, 0.55, 0.14], edge);
      box([0, 0.7, 1.35], [0.7, 0.14, 0.65], metal);
      box([0, 1.02, 1.64], [0.7, 0.6, 0.13], navy);
    });
  }
  // Five fixed meeting positions around a low circular holographic table.
  add(new CylinderGeometry(1.15, 1.35, 0.65, 16), [0, 0.86, 0], [0, 0, 0], { color: metal });
  add(new CylinderGeometry(1.75, 1.75, 0.14, 24), [0, 1.2, 0], [0, 0, 0], { color: navy });
  ring(1.56, 1.65, 1.28, cyan, cyan);
  for (let i = 0; i < 5; i++) {
    const a = i * tau / 5;
    withFrame([0, 0, 0], a, () => {
      box([0, 0.59, 2.5], [0.72, 0.04, 0.5], edge);
      box([0, 0.62, 2.5], [0.48, 0.025, 0.31], cyan, cyan);
    });
  }
  const group = new Group();
  for (const { finish, parts } of batches.values()) {
    const merged = mergeGeometries(parts);
    parts.forEach((part) => part.dispose());
    if (!merged) throw new Error('Unable to batch laboratory geometry');
    let material: Material;
    if (finish.basic) material = new MeshBasicMaterial({
      color: finish.color, wireframe: !!finish.wire, transparent: !!finish.opacity, opacity: finish.opacity ?? 1,
    });
    else material = new MeshPhongMaterial({
      color: finish.color, emissive: finish.glow ?? '#000000', emissiveIntensity: finish.glow ? 0.7 : 0,
      specular: '#35465a', shininess: 24, side: finish.double ? DoubleSide : FrontSide,
      transparent: !!finish.opacity, opacity: finish.opacity ?? 1, depthWrite: !finish.opacity,
    });
    group.add(new Mesh(merged, material));
  }
  return group;
}

export function disposeLabGeometry(group: Group) {
  group.traverse((object) => {
    if (object instanceof Mesh) {
      object.geometry.dispose();
      if (Array.isArray(object.material)) object.material.forEach((material) => material.dispose());
      else object.material.dispose();
    }
  });
}
