// How a service of the mock site answers, whichever app's folder it is in (apps/<id>/e2e/site.js): JSON, a file sent in pieces
// (portal/uploads.py), and a place of files (portal/filecore.py, the one API behind the files app, the vaults' storage and the
// sandbox's files).

const json = (route, status, body) => route.fulfill({ status, contentType: 'application/json; charset=utf-8', body: JSON.stringify(body) });
const body = (req) => JSON.parse(req.postData() || '{}');

// uploads in pieces (portal/uploads.py): one protocol for every place. The mock's piece is 8 bytes, so a file takes several;
// `taken` says whether a name stands in the place, `put` puts the whole there
const sending = new Map();
let sendingN = 0;
function uploaded(route, req, id, taken, put) {
  const CHUNK = 8;
  const free = (p) => {
    if (!taken(p)) return p;
    const i = p.lastIndexOf('/'), head = p.slice(0, i + 1), name = p.slice(i + 1), dot = name.lastIndexOf('.');
    const [stem, ext] = dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, ''];
    for (let n = 2; ; n++) { const c = `${head}${stem} (${n})${ext}`; if (!taken(c)) return c; }
  };
  if (!id && req.method() === 'POST') {
    const d = body(req);
    if (taken(d.path) && d.rename !== true) return json(route, 409, { error: { code: 'conflict', message: `이미 있는 이름입니다: ${d.path}` } });
    const u = { id: `u${++sendingN}`, path: free(d.path), size: d.size, parts: [], at: 0 };
    if (!u.size) { put(u.path, Buffer.alloc(0)); return json(route, 201, { path: u.path, size: 0, done: true }); }
    sending.set(u.id, u);
    return json(route, 201, { id: u.id, path: u.path, size: u.size, offset: 0, chunk: CHUNK });
  }
  const u = sending.get(id);
  if (!u) return json(route, 404, { error: { code: 'not_found', message: '그런 올리기가 없습니다.' } });
  if (req.method() === 'GET') return json(route, 200, { id, path: u.path, size: u.size, offset: u.at, chunk: CHUNK });
  if (req.method() === 'DELETE') { sending.delete(id); return json(route, 200, { cancelled: id }); }
  const at = Number(new URL(req.url()).searchParams.get('offset'));
  const data = req.postDataBuffer() || Buffer.alloc(0);
  if (at !== u.at) return json(route, 409, { error: { code: 'conflict', message: `the upload stands at ${u.at}` } });
  u.parts.push(data);
  u.at += data.length;
  if (u.at < u.size) return json(route, 200, { id, offset: u.at });
  const path = free(u.path);
  put(path, Buffer.concat(u.parts));
  sending.delete(id);
  return json(route, 200, { path, size: u.size, done: true });
}

// ── a place of files, in memory: path → text for a file, null for a folder
const under = (rel, top) => rel === top || rel.startsWith(`${top}/`);
function entriesOf(map, dir) {
  const out = new Map();
  for (const [rel, text] of map) {
    if (dir && !rel.startsWith(`${dir}/`)) continue;
    const rest = dir ? rel.slice(dir.length + 1) : rel;
    if (!rest) continue;
    const name = rest.split('/')[0], deeper = rest.includes('/');
    if (!out.has(name)) out.set(name, { ...rowOf(map, dir ? `${dir}/${name}` : name, deeper || text === null), name });
  }
  return [...out.values()].sort((a, b) => (a.name < b.name ? -1 : 1));
}
// what a listing says of an entry besides its name (portal/filecore.py listing); the time goes by the name, so a sort by it shows
function rowOf(map, rel, dir) {
  const inside = [...map.keys()].filter((k) => k.startsWith(`${rel}/`)).map((k) => k.slice(rel.length + 1).split('/')[0]);
  const mtime = Date.UTC(2026, 11, 1 + (rel.length * 7) % 20, 3, 10) / 1000;
  return dir ? { kind: 'dir', size: 0, mtime, mode: 0o755, items: new Set(inside).size }
    : { kind: 'file', size: Buffer.byteLength(map.get(rel)), mtime, mode: /\.sh$|^tool$/.test(rel) ? 0o755 : 0o644 };
}
const isDir = (map, rel) => !rel || map.get(rel) === null || [...map.keys()].some((k) => k.startsWith(`${rel}/`));

const KINDS = { png: 'image/png', jpg: 'image/jpeg', svg: 'image/svg+xml', heic: 'image/heic', pdf: 'application/pdf', mp4: 'video/mp4', txt: 'text/plain', md: 'text/markdown', csv: 'text/csv' };
/** A file's words, or null when it is not text (portal/vault.py storage_files). */
const wordsOf = (data) => { const s = typeof data === 'string' ? data : data.toString('utf8'); return s.slice(0, 8000).includes('\u0000') ? null : s; };

/** One place's files API (the agents' /files, a storage place's …/files): `sub` is what follows the files prefix. */
function placeFiles(route, req, sub, q, map, opts) {
  const rel = (q.get('path') || '').replace(/^\/+|\/+$/g, '');
  const no = (what) => json(route, 400, { error: { code: 'invalid', message: what } });
  if (sub === '' && req.method() === 'GET') {
    if (isDir(map, rel)) return json(route, 200, { path: rel, kind: 'dir', entries: entriesOf(map, rel), ro: !!opts.ro, room: opts.room ?? { size: 120 * 2 ** 30, limit: 500 * 2 ** 30, full: '' } });
    return map.has(rel) ? json(route, 200, { path: rel, kind: 'file', ro: !!opts.ro, size: Buffer.byteLength(map.get(rel)), text: wordsOf(map.get(rel)) })
      : json(route, 404, { error: { code: 'not_found', message: `${rel}: no such file or directory` } });
  }
  if (sub === '/download' && q.getAll('path').length > 1) {
    const ps = q.getAll('path'), parents = [...new Set(ps.map((x) => x.slice(0, Math.max(0, x.lastIndexOf('/')))))];
    const name = (parents.length === 1 && parents[0].split('/').pop()) || opts.name;
    if (ps.some((x) => !map.has(x) && !isDir(map, x))) return json(route, 404, { error: { code: 'not_found', message: 'no such file' } });
    return route.fulfill({ status: 200, contentType: 'application/zip', headers: { 'Content-Disposition': `attachment; filename="${name}.zip"` }, body: 'PK\u0005\u0006' + '\u0000'.repeat(18) });
  }
  if (sub === '/download') {
    const name = rel.split('/').pop() || opts.name;
    if (isDir(map, rel)) return route.fulfill({ status: 200, contentType: 'application/zip', headers: { 'Content-Disposition': `attachment; filename="${name}.zip"` }, body: 'PK\u0005\u0006' + '\u0000'.repeat(18) });
    return route.fulfill({ status: 200, contentType: 'application/octet-stream', headers: { 'Content-Disposition': `attachment; filename="${name}"` }, body: map.get(rel) });
  }
  if (sub === '/info') {
    const held = [...map].filter(([k]) => !rel || k.startsWith(`${rel}/`));
    if (rel && !map.has(rel) && !held.length) return json(route, 404, { error: { code: 'not_found', message: `${rel}: no such file or directory` } });
    const row = rowOf(map, rel, isDir(map, rel));
    return json(route, 200, { path: rel, name: rel.split('/').pop(), ...row, where: [opts.where, rel].filter(Boolean).join('/'),
      ...(row.kind === 'dir' ? { total: { files: held.filter(([, x]) => x !== null).length, folders: 0, bytes: held.reduce((n, [, x]) => n + (x ? Buffer.byteLength(x) : 0), 0), more: false } } : {}) });
  }
  if (opts.ro && req.method() !== 'GET') return no(`${opts.where} is read-only`);
  if (sub === '/raw') {  // the whole, or the range that is asked for (portal/filecore.py part)
    if (!map.get(rel)) return route.fulfill({ status: 404, body: '' });
    const data = Buffer.from(map.get(rel)), m = /^bytes=(\d+)-(\d*)$/.exec(req.headers().range || ''), headers = { 'Accept-Ranges': 'bytes', 'Content-Type': KINDS[rel.split('.').pop().toLowerCase()] || 'application/octet-stream' };
    if (!m) return route.fulfill({ status: 200, headers: { ...headers, 'Content-Length': String(data.length) }, body: data });
    const end = Math.min(m[2] ? +m[2] + 1 : data.length, data.length), part = data.subarray(+m[1], end);
    return route.fulfill({ status: 206, headers: { ...headers, 'Content-Range': `bytes ${m[1]}-${end - 1}/${data.length}`, 'Content-Length': String(part.length) }, body: part });
  }
  const up = /^\/upload(?:\/(\w+))?$/.exec(sub);
  if (up) return uploaded(route, req, up[1], (x) => map.has(x) || isDir(map, x), (x, data) => map.set(x, data.toString()));
  if (sub === '/mkdir' && req.method() === 'POST') {
    const d = body(req).path;
    if (map.has(d) || isDir(map, d)) return no(`'${d}' already exists`);
    map.set(d, null); return json(route, 201, { path: d });
  }
  const move = (f, t) => { for (const k of [...map.keys()].filter((k) => under(k, f))) { map.set(t + k.slice(f.length), map.get(k)); map.delete(k); } };
  if (sub === '/move' && req.method() === 'POST' && Array.isArray(body(req).from)) {
    const { from, into } = body(req);
    const pairs = from.map((f) => [f, (into ? `${into}/` : '') + f.split('/').pop()]);
    for (const [f, t] of pairs) {
      if (map.has(t) || isDir(map, t)) return no(`'${t}' already exists`);
      if (under(into, f)) return no(`'${into}' is '${f}' itself or inside it`);
    }
    for (const [f, t] of pairs) move(f, t);
    return json(route, 200, { moved: pairs.map(([f, t]) => ({ from: f, path: t })) });
  }
  if (sub === '/move' && req.method() === 'POST') {
    const { from, to } = body(req);
    if (map.has(to) || isDir(map, to)) return no(`'${to}' already exists`);
    if (under(to, from)) return no(`'${to}' is '${from}' itself or inside it`);
    if (![...map.keys()].some((k) => under(k, from))) return no(`no '${from}' in ${opts.name}`);
    move(from, to);
    return json(route, 200, { from, path: to });
  }
  if (sub === '' && req.method() === 'DELETE') {
    const rels = q.getAll('path').map((x) => x.replace(/^\/+|\/+$/g, ''));
    if (!rels.length || rels.some((x) => !x)) return no(`${opts.name} itself cannot be removed`);
    if (rels.some((x) => ![...map.keys()].some((k) => under(k, x)))) return no(`no such entry in ${opts.name}`);
    if (opts.trash && !rels.every((x) => under(x, '.trash'))) { for (const x of rels) move(x, `.trash/${x}`); return json(route, 200, { deleted: rels, trash: rels.map((x) => `.trash/${x}`) }); }
    for (const x of rels) for (const k of [...map.keys()].filter((k) => under(k, x))) map.delete(k);
    return json(route, 200, { deleted: rels.length === 1 ? rels[0] : rels });
  }
  return json(route, 404, { error: { code: 'not_found', message: 'no such api' } });
}

module.exports = { json, body, uploaded, placeFiles };
