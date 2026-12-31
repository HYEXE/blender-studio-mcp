import { Float32BufferAttribute } from 'three';

export function expandGeometry(object) {
  // The BVH baker writes world coordinates into attribute copies. In the desk
  // GLB local positions are unsigned shorts with a tiny node scale. Expand
  // them first or the transformed vertices collapse to integers.
  object.traverse(mesh => {
    if (!mesh.isMesh) return;
    for (const key of ['position','normal']) {
      const attr = mesh.geometry.getAttribute(key);
      if (!attr || attr.array instanceof Float32Array) continue;
      const floats = new Float32BufferAttribute(attr.count * 3,3);
      for (let i=0;i<attr.count;i++) floats.setXYZ(i,attr.getX(i),attr.getY(i),attr.getZ(i));
      mesh.geometry.setAttribute(key,floats);
    }
  });
}
