// The model beside the app's build: dist/model/model.json and the file it names, fetched once from where model.json says and
// kept in .model/ (a build empties dist). What came is held to the digest written here, so it is this file or none.
// Without it — no way out of the host while building — the app is whole but for the looks: the photos are read, shown and put
// away by the other rules, and the pages say so. The next build asks again.

import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

process.chdir(fileURLToPath(new URL('.', import.meta.url)));
const { url, about, ...model } = JSON.parse(readFileSync('model.json', 'utf8'));
const digest = at => createHash('sha256').update(readFileSync(at)).digest('hex');
const kept = `.model/${model.sha256}.onnx`;
if (!existsSync(kept) || digest(kept) !== model.sha256) {
  mkdirSync('.model', { recursive: true });
  try {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
    writeFileSync(`${kept}.part`, Buffer.from(await r.arrayBuffer()));
    if (digest(`${kept}.part`) !== model.sha256) throw new Error('what came is not the file model.json names');
    renameSync(`${kept}.part`, kept);
  } catch (e) {
    rmSync(`${kept}.part`, { force: true });
    console.warn(`apps/photos: no model (${e.cause?.code ?? e.message}): photos will not be compared by their look until a build fetches\n  ${url}`);
  }
}
if (existsSync(kept)) {
  const file = `assets/${model.name}-${model.sha256.slice(0, 8)}.onnx`;  // named by what it is: a browser keeps it for good (portal/site.py KEPT)
  mkdirSync('dist/model/assets', { recursive: true });
  copyFileSync(kept, `dist/model/${file}`);
  writeFileSync('dist/model/model.json', JSON.stringify({ file, ...model }));
}
