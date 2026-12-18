import { BoxGeometry, CylinderGeometry, Euler, Float32BufferAttribute, Group, Matrix4, Mesh,
  MeshBasicMaterial, MeshPhongMaterial, Vector3, type BufferGeometry, type Material } from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { createCharacter, type CharacterId } from './agentCharacters';
import { stationIds, stationPoint, stationYaw, type Walker } from './agentNavigation';

const pivots = [new Vector3(0, .97, 0), new Vector3(0, 1.63, 0),
  new Vector3(-.17, .96, 0), new Vector3(.17, .96, 0),
  new Vector3(-.17, .59, 0), new Vector3(.17, .59, 0),
  new Vector3(-.32, 1.49, 0), new Vector3(.32, 1.49, 0),
  new Vector3(-.35, 1.15, .045), new Vector3(.35, 1.15, .045)];

export function createLivingRig(id: CharacterId, accent: string) {
  const model = createCharacter(id, accent, true);
  const parts: BufferGeometry[][] = [[], []];
  model.group.children.forEach((object, finish) => {
    if (!(object instanceof Mesh)) return;
    const geometry = object.geometry.clone();
    const color = (object.material as MeshPhongMaterial).color;
    const count = geometry.getAttribute('position').count;
    const colors = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) color.toArray(colors, i * 3);
    geometry.setAttribute('color', new Float32BufferAttribute(colors, 3));
    parts[finish === 2 ? 1 : 0].push(geometry);
  });
  model.dispose();
  const bones = Array.from({ length: 10 }, () => new Matrix4());
  const uniforms = { labBones: { value: bones } };
  const materials: Material[] = [new MeshPhongMaterial({ vertexColors: true, flatShading: true, shininess: 35 }),
    new MeshBasicMaterial({ vertexColors: true })];
  for (const material of materials) {
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = `attribute float labBone;\nuniform mat4 labBones[10];\n${shader.vertexShader}`
        .replace('#include <beginnormal_vertex>', `#include <beginnormal_vertex>
          objectNormal = mat3(labBones[int(labBone)]) * objectNormal;`)
        .replace('#include <begin_vertex>', `#include <begin_vertex>
          transformed = (labBones[int(labBone)] * vec4(transformed, 1.0)).xyz;`);
    };
    material.customProgramCacheKey = () => 'colony-living-rig-v1';
  }
  const group = new Group();
  parts.forEach((list, index) => {
    const geometry = mergeGeometries(list);
    list.forEach((part) => part.dispose());
    if (geometry) { const mesh = new Mesh(geometry, materials[index]); mesh.frustumCulled = false; group.add(mesh); }
  });
  const rotation = new Matrix4(), shift = new Matrix4(), euler = new Euler();
  const angles = Array.from({ length: 10 }, () => 0);
  function pose(w: Walker, time: number, motion: boolean) {
    const walk = motion ? 0.48 * w.gait : 0;
    const wave = Math.sin(w.phase) * walk;
    const typing = motion ? w.work * (0.12 + Math.sin(time * 5) * .10) : 0;
    angles[0] = -.08 * w.work + (motion ? Math.sin(time * 1.1) * .012 : 0);
    angles[1] = motion ? Math.sin(time * .7) * .06 : 0;
    angles[2] = -1.15 * w.sit + wave; angles[3] = -1.15 * w.sit - wave;
    angles[4] = 1.15 * w.sit + Math.max(0, -wave) * .65;
    angles[5] = 1.15 * w.sit + Math.max(0, wave) * .65;
    angles[6] = -wave * .65 - .28 * w.work; angles[7] = wave * .65 - .28 * w.work;
    angles[8] = -typing; angles[9] = motion ? -w.work * (.12 + Math.sin(time * 5 + 2) * .10) : 0;
    for (let i = 0; i < bones.length; i++) {
      const p = pivots[i];
      rotation.makeRotationFromEuler(euler.set(angles[i], i === 1 ? angles[i] : 0, 0));
      bones[i].makeTranslation(p.x, p.y, p.z).multiply(rotation)
        .multiply(shift.makeTranslation(-p.x, -p.y, -p.z));
      const parent = i === 1 || i === 6 || i === 7 ? 0 : i === 4 ? 2 : i === 5 ? 3 : i === 8 ? 6 : i === 9 ? 7 : -1;
      if (parent >= 0) bones[i].premultiply(bones[parent]);
    }
  }
  return { group, pose, dispose() {
    group.children.forEach((object) => { if (object instanceof Mesh) object.geometry.dispose(); });
    materials.forEach((material) => material.dispose());
  } };
}

export function createChairs() {
  const parts: BufferGeometry[] = [];
  for (const id of stationIds) {
    const p = stationPoint(id, 1.35), yaw = stationYaw(id), floor = id === 'architect' ? .30 : .20;
    const frame = new Matrix4().makeRotationY(yaw).setPosition(p.x, floor, p.z);
    const add = (g: BufferGeometry, x: number, y: number, z: number, color: string) => {
      const geometry = g.index ? g.toNonIndexed() : g;
      if (geometry !== g) g.dispose();
      geometry.translate(x, y, z).applyMatrix4(frame);
      const c = new MeshPhongMaterial({ color });
      const values = new Float32Array(geometry.getAttribute('position').count * 3);
      for (let i = 0; i < values.length / 3; i++) c.color.toArray(values, i * 3);
      c.dispose(); geometry.setAttribute('color', new Float32BufferAttribute(values, 3)); parts.push(geometry);
    };
    add(new CylinderGeometry(.36, .43, .08, 8), 0, .04, 0, '#26364a');
    add(new CylinderGeometry(.10, .14, .59, 6), 0, .34, 0, '#68798a');
    add(new BoxGeometry(.68, .12, .66), 0, .71, 0, '#26364a');
    add(new BoxGeometry(.68, .53, .10), 0, .98, -.29, '#415267');
  }
  const geometry = mergeGeometries(parts)!;
  parts.forEach((part) => part.dispose());
  const material = new MeshPhongMaterial({ vertexColors: true, flatShading: true });
  return { mesh: new Mesh(geometry, material), dispose() { geometry.dispose(); material.dispose(); } };
}
