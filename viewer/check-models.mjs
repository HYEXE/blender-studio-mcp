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
