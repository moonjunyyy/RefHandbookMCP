// An app of a folder of its own (apps/<id>), built: `npm run build` in it, or `node web/app.mjs apps/<id>` (docs/apps.md
// "앱의 폴더", docs/frame.md §1.10). What the app may be is by the name of its sources, and each becomes the module of that
// name, which its app.toml names:
//
//   src/app.ts      dist/app.js       its pages (`module`)
//   src/widgets.ts  dist/widgets.js   its widgets (`widgets`)
//   src/parts.ts    dist/parts.js     what it lends the other apps (`provides`)
//
// Its types are checked first; `--unchecked` leaves that out (alone.mjs, which builds the same sources many times over). What was
// built before is gone before that: a build that fails leaves nothing that looks like one.
// The app is not told its address, nor the site's: its own files are found beside the module, wherever it is published.

import { existsSync, rmSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { modules, tsc } from './modules.mjs';

const args = process.argv.slice(2), app = resolve(args.find(x => !x.startsWith('--')) ?? '.');
const input = Object.fromEntries(['app', 'widgets', 'parts'].map(x => [x, join(app, 'src', `${x}.ts`)]).filter(([, from]) => existsSync(from)));
if (!Object.keys(input).length) { console.error(`${app}: no src/app.ts, src/widgets.ts or src/parts.ts`); process.exit(2); }
rmSync(join(app, 'dist'), { recursive: true, force: true });
if (!args.includes('--unchecked')) tsc(join(app, 'tsconfig.json'), '--noEmit');
await modules({ root: app, base: './', input, empty: true });
