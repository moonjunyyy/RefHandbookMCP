// Whether each part of the front is published by itself (docs/frame.md §1.10, build.mjs), on a copy of the sources: built
// twice it is the same, byte for byte; a change in one app, or in its words, changes files of that app alone; one in a
// shared module those of the shared; one in the frame none of the site's; and one app built alone is what building
// everything makes of it. Then what a person's browser loads before the shell and every app can draw, each file once.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { appendFileSync, cpSync, existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';

const FIRST = 150 * 1024;   // what the first loading of the shell and every app together may weigh, gzipped
const web = resolve(dirname(fileURLToPath(import.meta.url)), '..'), root = mkdtempSync(join(tmpdir(), 'alone-'));
const at = join(root, 'web'), dist = join(at, 'dist');
const lines = []; let failed = 0;
const step = (name, ok, detail = '') => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ` — ${detail}` : ''}`); if (!ok) failed += 1; };

for (const x of readdirSync(web)) if (!['node_modules', 'dist', 'e2e'].includes(x)) cpSync(join(web, x), join(at, x), { recursive: true });
cpSync(resolve(web, '../src/portal/static'), join(root, 'src/portal/static'), { recursive: true });
symlinkSync(packages(web), join(root, 'node_modules'));
/** Where the packages are: beside the sources, or beside the workspace they are part of. */
function packages(from) { return existsSync(join(from, 'node_modules/vite')) ? join(from, 'node_modules') : packages(dirname(from)); }

const apps = readdirSync(join(at, 'src/apps')).map(x => x.slice(0, -3));
const build = (...parts) => execFileSync(process.execPath, [join(at, 'build.mjs'), ...parts], { stdio: 'pipe' });
const ALL = ['shared', ...apps, 'shell'];   // the fonts are copies, and the frame is not the site's
const files = (d = dist) => Object.fromEntries(readdirSync(d, { recursive: true, withFileTypes: true }).filter(x => x.isFile())
  .map(x => { const p = join(x.parentPath, x.name); return [p.slice(d.length + 1), createHash('sha256').update(readFileSync(p)).digest('hex')]; }));
const changed = (a, b) => [...new Set([...Object.keys(a), ...Object.keys(b)])].filter(x => a[x] !== b[x]).sort();
const whose = f => { const m = /^(?:apps|widgets|parts)\/([\w-]+?)(?:\.js$|\/)/.exec(f); return m ? m[1] : f.startsWith('shared/') ? 'shared' : 'shell'; };
/** Everything built again with a file of the sources changed, and what that changed. */
function after(file, change) {
  const p = join(at, file), was = readFileSync(p, 'utf8');
  change(p, was);
  try { build(...ALL); return [changed(first, files()), files()]; } finally { writeFileSync(p, was); }
}
const more = p => appendFileSync(p, '\nconsole.debug("changed");\n');

try {
  build('frame', ...ALL);
  var first = files();
  build(...ALL);
  step('같은 소스는 같은 파일이 된다', changed(first, files()).length === 0, changed(first, files()).join(' '));
  for (const id of apps) {
    const [out, all] = after(`src/apps/${id}.ts`, more);
    step(`${id}: 앱 하나를 고치면 그 앱의 파일만 바뀐다`, out.length > 0 && out.every(f => whose(f) === id), out.join(' '));
    build(...ALL);
    const p = join(at, `src/apps/${id}.ts`), was = readFileSync(p, 'utf8');
    more(p); build(id); writeFileSync(p, was);
    step(`${id}: 그 앱만 지어도 전부 지은 것과 같다`, changed(all, files()).length === 0, changed(all, files()).join(' '));
    const [said] = after(`src/i18n/en/${id}.ts`, (q, s) => writeFileSync(q, s.replace('export default {', "export default {\n  '새 말': 'New words',")));
    step(`${id}: 말을 고치면 그 앱의 파일만 바뀐다`, said.length > 0 && said.every(f => whose(f) === id), said.join(' '));
  }
  for (const n of readdirSync(join(at, 'shared'))) for (const x of readdirSync(join(at, 'shared', n)).filter(f => f.endsWith('.ts'))) {
    const [out] = after(`shared/${n}/${x}`, more);
    step(`shared/${n}/${x}: 공유 모듈을 고쳐도 앱은 그대로다`, out.length > 0 && out.every(f => whose(f) === 'shared'), out.join(' '));
  }
  more(join(at, 'frame/index.ts'));
  build('frame', ...ALL);
  step('프레임을 고쳐도 사이트의 파일은 그대로다', changed(first, files()).length === 0, changed(first, files()).join(' '));

  // what a module needs before it can be called: itself and what it imports, at its address or beside it
  const seen = new Map(), stack = [...readFileSync(join(dist, 'index.html'), 'utf8').matchAll(/src="\/apps\/site\/([^"]+)"/g)].map(m => m[1]);
  stack.push(...apps.map(a => `apps/${a}.js`), ...readdirSync(join(dist, 'parts')).map(x => `parts/${x}`));
  while (stack.length) {
    const f = stack.pop();
    if (seen.has(f)) continue;
    const s = readFileSync(join(dist, f), 'utf8');
    seen.set(f, gzipSync(s, { level: 9 }).length);
    for (const [, x] of s.matchAll(/(?:from|import)\s*["']([^"']+)["']/g)) {
      if (x.startsWith('.')) stack.push(join(dirname(f), x)); else if (x.startsWith('/apps/site/')) stack.push(x.slice('/apps/site/'.length));
    }
  }
  const sum = [...seen.values()].reduce((a, b) => a + b, 0), kb = n => `${(n / 1024).toFixed(1)} KB`;
  step(`셸과 모든 앱의 첫 로딩은 합해서 ${kb(FIRST)} 이하다`, sum <= FIRST, `${kb(sum)} (gzip, 파일 ${seen.size}개); 셸 ${kb([...seen].filter(([f]) => whose(f) === 'shell').reduce((a, [, n]) => a + n, 0))}`);
} catch (e) { step('예외', false, (String(e.stderr ?? '').trim() || String(e.stack || e)).slice(0, 700)); } finally { rmSync(root, { recursive: true, force: true }); }
console.log(`alone: ${lines.length} steps, failed: ${failed}`);
console.log(lines.join('\n'));
process.exit(failed ? 1 : 0);
