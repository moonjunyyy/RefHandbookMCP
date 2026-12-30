// What a person's browser loads before the shell and every app can draw, each file once, gzipped: of what is built (docs/frame.md
// §1.10). An app may stand on a shared module that another stands on too; the sum counts it once.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';

const FIRST = 150 * 1024;   // what the shell and every app together may weigh
const web = resolve(dirname(fileURLToPath(import.meta.url)), '..'), theirs = resolve(web, '../apps');
const apps = readdirSync(theirs).filter(x => existsSync(join(theirs, x, 'package.json')) && readFileSync(join(theirs, x, 'package.json'), 'utf8').includes('web/app.mjs'));
const BUILDS = { site: join(web, 'dist'), ...Object.fromEntries(apps.map(x => [x, join(theirs, x, 'dist')])) };

// what a module needs before it can be called: itself and what it imports, at its address or beside it
const seen = new Map(), stack = [...readFileSync(join(BUILDS.site, 'index.html'), 'utf8').matchAll(/src="\/apps\/([^"]+)"/g)].map(m => m[1]);
stack.push(...apps.flatMap(a => ['app.js', 'parts.js'].filter(x => existsSync(join(BUILDS[a], x))).map(x => `${a}/${x}`)));
while (stack.length) {
  const f = stack.pop();
  if (seen.has(f)) continue;
  const [id, ...rest] = f.split('/'), s = readFileSync(join(BUILDS[id], ...rest), 'utf8');
  seen.set(f, gzipSync(s, { level: 9 }).length);
  for (const [, x] of s.matchAll(/(?:from|import)\s*["']([^"']+)["']/g)) {
    if (x.startsWith('.')) stack.push(join(dirname(f), x)); else if (x.startsWith('/apps/')) stack.push(x.slice('/apps/'.length));
  }
}
const shell = f => f.startsWith('site/') && !f.startsWith('site/shared/'), of = xs => xs.reduce((a, [, n]) => a + n, 0), kb = n => `${(n / 1024).toFixed(1)} KB`;
const sum = of([...seen]), failed = sum > FIRST ? 1 : 0;
console.log(`weight: 1 steps, failed: ${failed}`);
console.log(`${failed ? 'FAIL' : 'ok  '} 셸과 모든 앱의 첫 로딩은 합해서 ${kb(FIRST)} 이하다 — ${kb(sum)} (gzip, 파일 ${seen.size}개); 셸 ${kb(of([...seen].filter(([f]) => shell(f))))}`);
process.exit(failed);
