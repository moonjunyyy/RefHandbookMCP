// What the mock site (web/e2e/mock.js) has of the notes' service (portal/vault.py), in memory and in its shapes: the vaults, the
// notes of one, and the storage places, which the files app opens.
const { json, body, uploaded, placeFiles } = require('../../../web/e2e/serve');

let stores;
// a few files to be looked at (apps/files/e2e/samples), in a folder of their own
const fs = require('fs'), path = require('path'), AT = path.join(__dirname, '../../files/e2e/samples');
const SAMPLES = fs.readdirSync(AT).map((name) => [`Papers/Samples/${name}`, fs.readFileSync(path.join(AT, name))]);
let slowLinks = 0;  // ms the /links answer is held back (the page must not wait for it)
// where a vault may be: the tester's storage, a project's, and a project whose storage is not there yet (listed, not choosable)
const PLACES = [{ path: '/data/tester', group: null, ready: true, why: '' }, { path: '/project/chain', group: 'chain', ready: true, why: '' },
                { path: '/project/lab', group: 'lab', ready: false, why: 'no-storage' }];
let places = PLACES;
let vaults, files, folders;  // folders: the ones made empty (a folder with a file in it is in the files' paths)
const sha = (text) => require('crypto').createHash('sha256').update(text).digest('hex');
function tree() {
  const top = { name: '', path: '', type: 'dir', children: [] };
  const nodes = { '': top };
  const folder = (rel) => {
    if (nodes[rel]) return nodes[rel];
    const parent = folder(rel.includes('/') ? rel.slice(0, rel.lastIndexOf('/')) : '');
    const node = { name: rel.split('/').pop(), path: rel, type: 'dir', children: [] };
    parent.children.push(node); nodes[rel] = node; return node;
  };
  for (const rel of [...files.keys()].sort()) {
    const parent = folder(rel.includes('/') ? rel.slice(0, rel.lastIndexOf('/')) : '');
    parent.children.push({ name: rel.split('/').pop(), path: rel, type: rel.endsWith('.md') ? 'note' : 'file', mtime: files.get(rel).mtime, size: files.get(rel).text.length });
  }
  for (const rel of [...folders].sort()) folder(rel);
  return top;
}
const links = (text) => [...text.matchAll(/\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|[^\[\]]*)?\]\]/g)].map((m) => m[1].trim());
const resolve = (target) => { const t = target.replace(/^\/+|\/+$/g, ''); for (const c of [t, `${t}.md`]) if (files.has(c)) return c; const tail = `${t.split('/').pop().toLowerCase()}.md`; return [...files.keys()].find((p) => p.split('/').pop().toLowerCase() === tail) || null; };
// the storage places (portal/vault.py storage()): the tester's, a project's, and a project with no storage yet
const STORAGE = [{ id: 'aaaa000011112222', path: '/data/tester', group: null, ready: true, why: '', ro: false, status: 'ok', reason: '' },
                 { id: 'bbbb000011112222', path: '/project/chain', group: 'chain', ready: true, why: '', ro: false, status: 'ok', reason: '' },
                 { id: '', path: '/project/lab', group: 'lab', ready: false, why: 'no-storage', ro: false, status: '', reason: '' }];
function resetStores() {
  stores = new Map([['aaaa000011112222', new Map([['Papers/draft.md', '# Draft\n'], ...SAMPLES, ['photo.png', 'PNG'], ['.bashrc', 'hidden\n']])],
                    ['bbbb000011112222', new Map([['plan.txt', 'the plan\n']])]]);
}

function reset() {
  slowLinks = 0;
  places = PLACES;
  resetStores();
  vaults = [{ id: 'v1', name: 'Research', path: '/data/tester/Research', status: 'ok', reason: '', created: 1 }];
  folders = new Set();
  files = new Map([
    ['Home.md', { text: '# Home\n\nStart at [[Ideas/Operators]] and [[Lie algebras|the algebras]]. An operator $T$ acts. #math\n\n$$\\int_0^1 x\\,dx = \\tfrac12$$\n', mtime: 3 }],
    ['Ideas/Operators.md', { text: '# Operators\n\nSee [[Home]] and [[Missing note]]. #draft\n', mtime: 2 }],
    ['Lie algebras.md', { text: 'The algebras: $[x, y]$, a bracket. Back to [[Ideas/Operators#Chain]].\n', mtime: 1 }],
    ['Wide.md', { text: '# Wide\n\nA table wider than the page, and a long code line.\n\n| ' + [...Array(14)].map((_, i) => `column ${i + 1} with a long heading`).join(' | ') + ' |\n|' + ' --- |'.repeat(14) + '\n| ' + [...Array(14)].map((_, i) => `cell ${i + 1} of the only row`).join(' | ') + ' |\n\n```\n' + 'x'.repeat(400) + '\n```\n', mtime: 0 }],
  ]);
  folders = new Set();
}

module.exports = {
  reset,
  guides: ['vault'],
  pages: [['/vault', '.note-body'], ['/vault/v1/Ideas/Operators.md', '.note-body']],
  vaults: () => vaults.slice(),
  files: () => files,
  folders: () => folders,
  stores: () => stores,
  setFile: (rel, text) => { files.set(rel, { text, mtime: Date.now() / 1000 }); },
  places: (list) => { places = list || PLACES; },
  slowLinks: (ms) => { slowLinks = ms; },

  /** The answer to a request, or null: it is not for this service. */
  async answer(route, { req, path: p, query: q, uid }) {
    let m;
    if (p.startsWith('/vault/api/v1/')) {
      if (!uid) return json(route, 401, { error: 'sign in first' });
      const rest = p.slice('/vault/api/v1/'.length);
      if (rest === 'notes' && req.method() === 'OPTIONS') return json(route, 200, { about: '', list: 'notes', asks: {}, fields: {}, shows: {}, folders: vaults.map((v) => ({ id: v.id, name: v.name, path: v.path })) });
      if (rest === 'day' && req.method() === 'GET') {  // the note of a day (portal/daily.py): Daily/<day>.md, begun with a heading
        const v = vaults.find((x) => x.id === q.get('vault')) || vaults[0], day = q.get('at').slice(0, 10), rel = `Daily/${day}.md`, f = files.get(rel);
        if (!v) return json(route, 200, { vault: '', vaults: [] });
        return json(route, 200, { vault: v.id, vaults: vaults.map((x) => ({ id: x.id, name: x.name })), path: rel, there: !!f, text: f ? f.text : `# ${day}\n\n`, ...(f ? { sha256: sha(f.text) } : {}) });
      }
      if (rest === 'notes' && req.method() === 'POST') {
        const d = body(req);
        if (files.has(d.path)) return json(route, 409, { error: `이미 있는 이름입니다: ${d.path}` });
        files.set(d.path, { text: d.text, mtime: Date.now() / 1000 }); return json(route, 201, { id: `${d.vault}/${d.path}`, path: d.path });
      }
      if ((m = /^notes\/(\w+)\/(.+)$/.exec(rest)) && req.method() === 'PATCH') {
        const rel = decodeURIComponent(m[2]), f = files.get(rel), more = body(req).append;
        if (!f) return json(route, 404, { error: `그런 노트가 없습니다: ${rel}` });
        f.text = `${f.text.replace(/\n*$/, '\n')}${more}\n`; return json(route, 200, { id: `${m[1]}/${rel}`, path: rel });
      }
      if (rest === 'storage' && req.method() === 'GET') return json(route, 200, { places: STORAGE });
      if ((m = /^storage\/(\w+)\/files(\/.*)?$/.exec(rest))) {
        const map = stores.get(m[1]);
        if (!map) return null;  // another service's own (the photo folders' place, apps/photos/e2e/site.js), or nobody's
        return placeFiles(route, req, m[2] || '', q, map, { name: 'storage', trash: true, where: STORAGE.find((x) => x.id === m[1]).path });
      }
      if (rest === 'vaults' && req.method() === 'GET') return json(route, 200, { vaults, roots: places.filter((p) => p.ready).map((p) => p.path), places });  // my storage, and a project's
      if (rest === 'vaults' && req.method() === 'POST') {
        const d = body(req), where = '/data/tester';
        if (d.path && d.path.split('/').includes('..')) return json(route, 400, { error: "경로에 '..' 은 쓰지 않습니다." });
        if (!d.path || !(d.path === where || d.path.startsWith(`${where}/`))) return json(route, 400, { error: `${d.path} 은(는) 볼트로 등록할 수 있는 곳이 아닙니다. 등록할 수 있는 곳: ${where} 안의 폴더` });
        // a folder that is not there: asked about first ({error: {code: 'missing'}}), made when the person says so
        if (/Nowhere/.test(d.path) && d.create !== true) return json(route, 404, { error: { code: 'missing', message: `${d.path} 폴더가 없습니다. 만들까요?` } });
        const gone = /Gone/.test(d.path);  // registered while its storage was not reached: root says later that it is not there
        const v = { id: `v${vaults.length + 1}`, name: d.name || d.path.split('/').pop(), path: d.path, status: gone ? 'error' : 'ok', missing: gone,
                    reason: gone ? '그 폴더가 없습니다. 폴더를 만들거나, 경로를 고쳐 다시 등록하세요.' : '', created: 2 };
        vaults.push(v); return json(route, 201, v);
      }
      if ((m = /^vaults\/(\w+)$/.exec(rest))) {
        const v = vaults.find((x) => x.id === m[1]);
        if (!v) return json(route, 404, { error: '그런 볼트가 없습니다.' });
        if (req.method() === 'PATCH') { const name = (body(req).name || '').trim(); if (!name) return json(route, 400, { error: '이름을 적으세요.' }); v.name = name; return json(route, 200, v); }
        if (req.method() === 'DELETE') { vaults = vaults.filter((x) => x !== v); return route.fulfill({ status: 204, body: '' }); }
      }
      if ((m = /^vaults\/(\w+)\/create$/.exec(rest)) && req.method() === 'POST') {
        const v = vaults.find((x) => x.id === m[1]);
        if (!v) return json(route, 404, { error: '그런 볼트가 없습니다.' });
        v.status = 'ok'; v.reason = ''; v.missing = false;  // the folder made, as the person
        return json(route, 200, v);
      }
      if ((m = /^vaults\/(\w+)\/retry$/.exec(rest)) && req.method() === 'POST') {
        const v = vaults.find((x) => x.id === m[1]);
        if (!v) return json(route, 404, { error: '그런 볼트가 없습니다.' });
        v.status = 'ok'; v.reason = '';  // the folder was made meanwhile
        return json(route, 200, v);
      }
      if ((m = /^vaults\/(\w+)\/upload(?:\/(\w+))?$/.exec(rest))) {
        return uploaded(route, req, m[2], (x) => files.has(x) || folders.has(x), (x, data) => files.set(x, data.toString()));
      }
      if ((m = /^vaults\/(\w+)\/mkdir$/.exec(rest)) && req.method() === 'POST') {
        const d = body(req).path;
        if (files.has(d) || folders.has(d) || [...files.keys()].some((k) => k.startsWith(`${d}/`))) return json(route, 409, { error: `이미 있는 이름입니다: ${d}` });
        folders.add(d); return json(route, 201, { path: d });
      }
      if ((m = /^vaults\/(\w+)\/move$/.exec(rest)) && req.method() === 'POST') {
        const d = body(req);
        const held = [...files.keys()].filter((k) => k.startsWith(`${d.from}/`));
        if (folders.has(d.from) || held.length) {  // a folder moves with what it holds
          if (d.to === d.from || d.to.startsWith(`${d.from}/`)) return json(route, 400, { error: `폴더를 제 안으로 옮길 수 없습니다: ${d.to}` });
          for (const k of held) { files.set(d.to + k.slice(d.from.length), files.get(k)); files.delete(k); }
          for (const f of [...folders]) if (f === d.from || f.startsWith(`${d.from}/`)) { folders.delete(f); folders.add(d.to + f.slice(d.from.length)); }
          if (!held.length) folders.add(d.to);
          return json(route, 200, { path: d.to });
        }
        if (!files.has(d.from)) return json(route, 404, { error: `그런 노트가 없습니다: ${d.from}` });
        if (files.has(d.to)) return json(route, 409, { error: `이미 있는 이름입니다: ${d.to}` });
        files.set(d.to, files.get(d.from)); files.delete(d.from); return json(route, 200, { from: d.from, to: d.to });
      }
      if ((m = /^vaults\/(\w+)\/(\w+)$/.exec(rest))) {
        if (!vaults.find((v) => v.id === m[1])) return json(route, 404, { error: '그런 볼트가 없습니다.' });
        const what = m[2], rel = q.get('path') || '';
        if (what === 'tree') return json(route, 200, tree());
        if (what === 'file' && req.method() === 'GET') { const f = files.get(rel); return f ? json(route, 200, { path: rel, text: f.text, sha256: sha(f.text), mtime: f.mtime, size: f.text.length }) : json(route, 404, { error: `그런 노트가 없습니다: ${rel}` }); }
        if (what === 'file' && req.method() === 'PUT') {
          const f = files.get(rel), given = req.headers()['if-match'];
          if (f && !given) return json(route, 409, { error: '이미 있는 노트입니다. 지금 내용을 읽은 뒤 고치세요.' });
          if (f && given !== sha(f.text)) return json(route, 412, { error: '그 사이 다른 데서 고쳐졌습니다. 다시 읽은 뒤 고치세요.' });
          const text = body(req).text; files.set(rel, { text, mtime: Date.now() / 1000 });
          return json(route, 200, { path: rel, sha256: sha(text), mtime: Date.now() / 1000, size: text.length });
        }
        if (what === 'file' && req.method() === 'DELETE') {
          const held = [...files.keys()].filter((k) => k.startsWith(`${rel}/`)), dir = folders.has(rel) || held.length > 0;  // a folder goes whole
          for (const k of held) files.delete(k);
          for (const f of [...folders]) if (f === rel || f.startsWith(`${rel}/`)) folders.delete(f);
          if (!dir && !files.delete(rel)) return json(route, 404, { error: 'no such note' }); return json(route, 200, { path: rel, trash: `.trash/${rel}` }); }
        if (what === 'search') { const s = (q.get('q') || '').toLowerCase(); const hits = s ? [...files].filter(([, f]) => f.text.toLowerCase().includes(s)).map(([path_, f]) => ({ path: path_, title: path_.split('/').pop().replace(/\.md$/, ''), snippet: f.text.slice(0, 60) })) : []; return json(route, 200, { q: s, hits }); }
        if (what === 'links' && slowLinks) { await new Promise((r) => setTimeout(r, slowLinks)); }
        if (what === 'links') { const own = links((files.get(rel) || { text: '' }).text).map((x) => ({ path: resolve(x), text: x })); const back = [...files].filter(([src, f]) => src !== rel && links(f.text).some((x) => resolve(x) === rel)).map(([src]) => src).sort(); return json(route, 200, { path: rel, links: own, backlinks: back }); }
        if (what === 'recent') return json(route, 200, { notes: [...files].filter(([k]) => k.endsWith('.md')).sort((a, b) => b[1].mtime - a[1].mtime).slice(0, +(q.get('n') || 10)).map(([k, f]) => ({ path: k, title: k.split('/').pop().replace(/\.md$/, ''), mtime: f.mtime, size: f.text.length })) });
        if (what === 'tags') {  // portal/vault.py tags(): each tag with the notes that carry it, the most first
          const count = new Map();
          for (const [, f] of files) for (const tag of new Set([...f.text.matchAll(/(?:^|\s)#([\w/-]+)/g)].map((x) => x[1]))) count.set(tag, (count.get(tag) || 0) + 1);
          return json(route, 200, { tags: [...count].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([tag, notes]) => ({ tag, notes })) });
        }
        if (what === 'raw') return route.fulfill({ status: 404, body: 'not found' });
      }
      return json(route, 404, { error: 'no such api' });
    }
    return null;
  },
};
