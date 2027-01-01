import assert from 'node:assert/strict';
import { readFileSync, statSync } from 'node:fs';

const root = new URL('../site/', import.meta.url);
const html = readFileSync(new URL('index.html', root), 'utf8');
const ids = Array.from(html.matchAll(/\sid="([^"]+)"/g), match => match[1]);
assert.equal(new Set(ids).size, ids.length, 'Duplicate page anchor');
for (const [, anchor] of html.matchAll(/href="#([^"]+)"/g)) {
  assert.ok(ids.includes(anchor), 'Missing anchor ' + anchor);
}
for (const id of ['avera','desk','orbit','refined','trace','install']) {
  assert.ok(ids.includes(id), 'Missing showcase element ' + id);
}
for (const [, src] of html.matchAll(/\ssrc="([^"]+)"/g)) {
  assert.ok(statSync(new URL(src, root)).size > 0, 'Empty asset ' + src);
}
const {packages:[pkg]} = JSON.parse(readFileSync(new URL('../server.json',root)));
assert.ok(html.includes('uvx ' + pkg.identifier + '@' + pkg.version + ' setup --client codex'));
console.log('Showcase anchors, local assets and install version verified');
