import { readdirSync } from 'node:fs';
import { defineConfig } from 'vite';

// The site's shell and the apps built with it (docs/frame.md §1.8). The shell is published at /apps/site/
// (deploy/install.sh --app site web/dist) and served for every page path, so its assets are named from the site's root.
// Each src/apps/<id>.ts is an app's module, at /apps/site/apps/<id>.js — the name its app.toml gives — and each parts/<id>.ts
// what it lends the others, at /apps/site/parts/<id>.js; what they share is in chunks of its own, one instance for all. The frame (/auth/static/site.js) is imported at run time
// from the sign-in, never bundled (docs/frame.md §1).
const each = (to: string, from: string) => readdirSync(from).filter(x => x.endsWith('.ts')).map(x => [`${to}/${x.slice(0, -3)}`, `${from}/${x}`]);
const modules = Object.fromEntries([...each('apps', 'src/apps'), ...each('parts', 'parts')]);

export default defineConfig({
  base: '/apps/site/',
  build: {
    outDir: 'dist', emptyOutDir: true, sourcemap: false,
    rollupOptions: {
      external: ['/auth/static/site.js'], input: { index: 'index.html', ...modules }, preserveEntrySignatures: 'strict',
      output: { entryFileNames: c => (c.name in modules ? '[name].js' : 'assets/[name]-[hash].js') },
    },
  },
});
