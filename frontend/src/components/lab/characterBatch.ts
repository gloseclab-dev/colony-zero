import {
  BufferGeometry, Float32BufferAttribute, Group, Matrix4, Mesh, MeshBasicMaterial,
  MeshPhongMaterial, Quaternion, Vector3, Euler, type Material,
} from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { createCharacter, type CharacterId } from './agentCharacters';
import { stations } from './labLayout';

type Entry = { id: CharacterId; accent: string };

/** Bake the five poses into two draws. Motion is a small vertex displacement. */
export function createCharacterBatch(entries: Entry[]) {
  const uniforms = {
    labCharacterTime: { value: 0 },
    labCharacterIdle: { value: new Float32Array(5) },
    labCharacterAnimate: { value: 0 },
  };
  const finishes: BufferGeometry[][] = [[], []];
  for (const entry of entries) {
    const station = stations.find((s) => s.id === entry.id);
    if (!station) continue;
    const index = stations.indexOf(station);
    const [x, , z] = station.position;
    const angle = Math.atan2(-x, -z);
    const origin = new Vector3(x + Math.sin(angle) * 1.15, entry.id === 'architect' ? 0.30 : 0.20,
      z + Math.cos(angle) * 1.15);
    const transform = new Matrix4().compose(origin,
      new Quaternion().setFromEuler(new Euler(0, angle + Math.PI, 0)), new Vector3(1, 1, 1));
    const model = createCharacter(entry.id, entry.accent);
    model.group.children.forEach((object, finish) => {
      if (!(object instanceof Mesh)) return;
      const source = object.material as MeshPhongMaterial;
      const geometry = object.geometry.clone().applyMatrix4(transform);
      const count = geometry.getAttribute('position').count;
      const color = new Float32Array(count * 3);
      const motion = new Float32Array(count * 4);
      for (let i = 0; i < count; i++) {
        source.color.toArray(color, i * 3);
        motion.set([origin.x, origin.y, origin.z, index], i * 4);
      }
      geometry.setAttribute('color', new Float32BufferAttribute(color, 3));
      geometry.setAttribute('labCharacterOrigin', new Float32BufferAttribute(motion, 4));
      finishes[finish === 2 ? 1 : 0].push(geometry);
    });
    model.dispose();
  }
  const materials: Material[] = [
    new MeshPhongMaterial({ vertexColors: true, flatShading: true, shininess: 35 }),
    new MeshBasicMaterial({ vertexColors: true }),
  ];
  for (const material of materials) {
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = `attribute vec4 labCharacterOrigin;
uniform float labCharacterTime;
uniform float labCharacterIdle[5];
uniform float labCharacterAnimate;
${shader.vertexShader}`.replace('#include <begin_vertex>', `#include <begin_vertex>
        int agentIndex = int(labCharacterOrigin.w);
        float sway = sin(labCharacterTime * 0.9 + labCharacterOrigin.w * 1.3)
          * 0.009 * labCharacterIdle[agentIndex] * labCharacterAnimate;
        transformed.x += (position.y - labCharacterOrigin.y) * sway;`);
    };
    material.customProgramCacheKey = () => 'colony-character-batch-v1';
  }
  const group = new Group();
  finishes.forEach((parts, index) => {
    const merged = parts.length ? mergeGeometries(parts) : null;
    parts.forEach((part) => part.dispose());
    if (merged) { const mesh = new Mesh(merged, materials[index]); mesh.frustumCulled = false; group.add(mesh); }
  });
  return { group, uniforms, dispose() {
    group.children.forEach((object) => { if (object instanceof Mesh) object.geometry.dispose(); });
    materials.forEach((material) => material.dispose());
  } };
}
