// The site's front, built (docs/frame.md §1.10): `npm run build` makes all of it, `npm run build -- shell` one part. A part
// is published by itself: building one writes the files that are its own and no other's, so what a change touches is what
// changes (web/e2e/alone.mjs holds it to that). The apps are not of it: each is built in its folder (apps/<id>, app.mjs).
//
//   frame       frame/index.ts       /auth/static/site.js — not minified: it is read as it is served, and it is committed
//                                    (src/portal/static), so a fresh install has it without a build
//   shared      shared/<n>/*.ts      /apps/site/shared/<n>/<name>.js, and their types beside them; what the reader of PDFs asks
//                                    for by name (its tables of letters, its fonts) under <n>/pdf/; the networks that draw
//                                    pictures larger (larger.json, scripts/larger.mjs)
//   shell       index.html           the page every address of the site is answered with (deploy: --app site web/dist)
//   fonts       fonts.json           /apps/site/fonts/ (scripts/fonts.mjs)
//
// What another part publishes is asked for at its address when the page runs, never bundled: one instance for all, and a
// part does not change because another did. A file named by its content is under an assets/ of its part's own (kept for good
// by the browser, portal/site.py); the addresses above stay, and are asked for again each time.
//
// The types are checked first, whoever calls it; `--unchecked` leaves that out (alone.mjs, which builds the same sources many
// times over). What was built before is gone before that: a build that fails leaves nothing that looks like one.

import { cpSync, readdirSync, rmSync } from 'node:fs';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'vite';
import { elsewhere, modules, tsc } from './modules.mjs';
import { larger } from './scripts/larger.mjs';

process.chdir(fileURLToPath(new URL('.', import.meta.url)));
const OUT = 'dist', BASE = '/apps/site/';
const names = dir => readdirSync(dir).filter(x => /^[a-z][\w-]*\.ts$/.test(x)).map(x => x.slice(0, -3));
const base = { configFile: false, base: BASE, logLevel: 'warn' };

const SHARED = readdirSync('shared').map(n => `shared/${n}`);

const PARTS = {
  frame: async () => {
    await build({ ...base, build: { lib: { entry: 'frame/index.ts', formats: ['es'], fileName: () => 'site.js' },
                                    outDir: '../src/portal/static', emptyOutDir: false, minify: false, target: 'es2022' } });
    tsc('tsconfig.frame.json');
  },
  shared: async () => {
    rmSync(`${OUT}/shared`, { recursive: true, force: true });
    for (const at of SHARED) await modules({ base: BASE, at: `${at}/`, input: Object.fromEntries(names(at).map(x => [`${at}/${x}`, `${at}/${x}.ts`])) });
    const pdf = dirname(fileURLToPath(import.meta.resolve('pdfjs-dist/package.json')));
    for (const what of ['cmaps', 'standard_fonts', 'wasm', 'iccs']) cpSync(`${pdf}/${what}`, `${OUT}/shared/1/pdf/${what}`, { recursive: true, filter: x => !/quickjs/i.test(x) });  // no script of a document is run
    await larger(`${OUT}/shared/1`);
    tsc('tsconfig.shared.json');
  },
  shell: async () => {
    rmSync(`${OUT}/assets`, { recursive: true, force: true });
    // what the shell asks of the others before it can draw is named in the page, so it comes with the shell and not after it
    const first = { name: 'first', transformIndexHtml: { order: 'post', handler: (_html, { chunk }) =>
      (chunk?.imports ?? []).filter(elsewhere).map(href => ({ tag: 'link', attrs: { rel: 'modulepreload', crossorigin: true, href }, injectTo: 'head' })) } };
    await build({ ...base, plugins: [first], build: { outDir: OUT, emptyOutDir: false, target: 'es2022', rollupOptions: { external: elsewhere, input: 'index.html' } } });
  },
  fonts: () => import('./scripts/fonts.mjs'),
};

const args = process.argv.slice(2), asked = args.filter(x => !x.startsWith('--')), unknown = asked.filter(x => !(x in PARTS));
if (unknown.length) { console.error(`no such part: ${unknown.join(', ')} (${Object.keys(PARTS).join(' ')})`); process.exit(2); }
if (!asked.length) rmSync(OUT, { recursive: true, force: true });
if (!args.includes('--unchecked')) tsc('tsconfig.json', '--noEmit');
for (const part of asked.length ? asked : Object.keys(PARTS)) await PARTS[part]();
