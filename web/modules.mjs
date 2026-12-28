// How a part of the front is built into modules, whichever part it is: the site's (build.mjs) and an app's of a folder of
// its own (app.mjs). One rule for all: what another part publishes is asked for at its address when the page runs, never
// bundled, so there is one instance of it and a part does not change because another did.

import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { build } from 'vite';

/** A module another part publishes: the frame, a shared module, an app's. */
export const elsewhere = id => /^\/(?:auth|apps)\/.*\.js$/.test(id);

/** Builds `input` ({name: source}) into ES modules `<out>/<name>.js`. What they have in common, their words and their
 * stylesheets go under `<at>assets/`, each named by its content: a browser keeps those for good (portal/site.py KEPT). */
export const modules = ({ root = '.', base, input, out = 'dist', at = '', empty = false }) => build({
  configFile: false, root, base, logLevel: 'warn',
  worker: { format: 'es', rollupOptions: { output: { entryFileNames: `${at}assets/[name]-[hash].js`, chunkFileNames: `${at}assets/[name]-[hash].js`, assetFileNames: `${at}assets/[name]-[hash][extname]` } } },  // a thread's program stands with the module that starts it
  build: { outDir: out, emptyOutDir: empty, target: 'es2022', modulePreload: false, assetsInlineLimit: 0,  // no data: addresses — the pages' policy takes none
           rollupOptions: { external: elsewhere, input, preserveEntrySignatures: 'strict',
                            output: { entryFileNames: '[name].js', chunkFileNames: `${at}assets/[name]-[hash].js`, assetFileNames: `${at}assets/[name]-[hash][extname]` } } },
});

/** The TypeScript compiler over a config: the types checked, or written. */
export const tsc = (config, ...more) => execFileSync(process.execPath, [fileURLToPath(import.meta.resolve('typescript/bin/tsc')), '-p', config, ...more], { stdio: 'inherit' });
