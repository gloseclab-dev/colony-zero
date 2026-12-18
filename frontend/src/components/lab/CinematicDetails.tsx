import { useEffect, useMemo } from 'react';
import { DoubleSide, Mesh, MeshBasicMaterial, RingGeometry } from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

/** Optional, static holographic contours. One draw, no render targets or postprocessing. */
export function CinematicDetails() {
  const detail = useMemo(() => {
    const rings = [1.0, 1.3, 1.6].map((radius, i) => {
      const ring = new RingGeometry(radius, radius + .012, 48);
      ring.rotateX(-Math.PI / 2);
      ring.translate(0, 1.38 + i * .18, 0);
      return ring;
    });
    const geometry = mergeGeometries(rings)!;
    rings.forEach((ring) => ring.dispose());
    return new Mesh(geometry, new MeshBasicMaterial({ color: '#6de5ef', transparent: true,
      opacity: .32, side: DoubleSide, depthWrite: false }));
  }, []);
  useEffect(() => () => { detail.geometry.dispose(); detail.material.dispose(); }, [detail]);
  return <primitive object={detail} dispose={null} />;
}
