import { Box3, Vector3 } from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js";
import { expandGeometry } from "./trace-geometry.mjs";
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// Require self-contained, static web exports. Keep the studio setup out of Pages.
for (const name of ['avera', 'desk']) {
  const glb = readFileSync(new URL('../site/' + name + '.glb', import.meta.url));
  assert.equal(glb.toString('ascii', 0, 4), 'glTF');
  assert.equal(glb.readUInt32LE(4), 2);
  assert.equal(glb.readUInt32LE(8), glb.length);
  assert.equal(glb.toString('ascii', 16, 20), 'JSON');
  const json = glb.toString('utf8', 20, 20 + glb.readUInt32LE(12));
  const model = JSON.parse(json);
  assert.ok(model.meshes.length && model.materials.length && model.scenes.length);
  assert.ok(model.extensionsRequired.includes('EXT_meshopt_compression'));
  assert.ok(!model.cameras && !model.animations && !model.extensions?.KHR_lights_punctual);
  assert.doesNotMatch(json, /"uri"\s*:|\/Users\/|\.blend\b/);
  // Quantized positions must survive baking into the path tracer's world frame.
  const {scene} = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
    .parseAsync(glb.buffer.slice(glb.byteOffset, glb.byteOffset + glb.length), '');
  const before = new Box3().setFromObject(scene, true);
  expandGeometry(scene);
  const baked = new Box3();
  scene.traverse(mesh => {
    if (!mesh.isMesh) return;
    const {position, normal} = mesh.geometry.attributes;
    assert.ok(position.array instanceof Float32Array && normal.array instanceof Float32Array);
    const transformed = position.clone().applyMatrix4(mesh.matrixWorld);
    const point = new Vector3();
    for (let i=0; i<transformed.count; i++) baked.expandByPoint(point.fromBufferAttribute(transformed,i));
  });
  assert.ok(!baked.isEmpty() && before.min.distanceTo(baked.min)<1e-5 && before.max.distanceTo(baked.max)<1e-5);
  console.log(name, glb.length, 'bytes');
}

// The Cycles bakes are loaded independently of the GLBs. Catch missing or
// accidentally uncompressed files before the Pages artifact is uploaded.
for (const map of ['leather', 'satin', 'oak', 'avera-contact', 'desk-contact', 'top-contact']) {
  const data = readFileSync(new URL('../site/' + map + '.webp', import.meta.url));
  assert.equal(data.toString('ascii', 0, 4), 'RIFF');
  assert.equal(data.toString('ascii', 8, 12), 'WEBP');
  assert.equal(data.readUInt32LE(4) + 8, data.length);
}
