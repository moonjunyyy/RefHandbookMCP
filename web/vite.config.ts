import { readdirSync } from 'node:fs';
import { defineConfig } from 'vite';

// The site's shell and the apps built with it (docs/frame.md §1.8). The shell is published at /apps/site/
// (deploy/install.sh --app site web/dist) and served for every page path, so its assets are named from the site's root.
// Each src/apps/<id>.ts is an app's module, at /apps/site/apps/<id>.js — the name the site file gives; what the shell and
// the apps share is in chunks of its own, one instance for all. The frame (/auth/static/site.js) is imported at run time
// from the sign-in, never bundled (docs/frame.md §1).
const apps = Object.fromEntries(readdirSync('src/apps').filter(x => x.endsWith('.ts')).map(x => [`apps/${x.slice(0, -3)}`, `src/apps/${x}`]));

export default defineConfig({
  base: '/apps/site/',
  build: {
    outDir: 'dist', emptyOutDir: true, sourcemap: false,
    rollupOptions: {
      external: ['/auth/static/site.js'], input: { index: 'index.html', ...apps }, preserveEntrySignatures: 'strict',
      output: { entryFileNames: c => (c.name.startsWith('apps/') ? '[name].js' : 'assets/[name]-[hash].js') },
    },
  },
});
