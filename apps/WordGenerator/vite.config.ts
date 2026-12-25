import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The app is one module, app.js, and its stylesheet, app.css: the names the site's file and src/page.tsx give. The site's
// frame (/auth/static/site.js) is imported at run time from the sign-in, never bundled (RefHandbookMCP docs/frame.md §1).
const FRAME = fileURLToPath(new URL('../../src/portal/static/', import.meta.url));

export default defineConfig(({ command }) => ({
  base: command === 'serve' ? '/apps/wordgen/' : './',
  plugins: [react(), {
    // `npm run dev`: the frame from this repository, and nobody signed in — the page then keeps things in the browser
    name: 'the-site', apply: 'serve',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const path = (req.url ?? '').split('?')[0];
        if (path === '/auth/api/v1/me') { res.setHeader('Content-Type', 'application/json'); res.end('{"uid":null,"title":"글타래","signin":"/auth","portal":"/account","lang":"ko","theme":"auto","cards":[],"pages":[],"menu":[],"sizes":[],"grid":1}'); return; }
        const file = path.startsWith('/auth/static/') && !path.includes('..') ? FRAME + path.slice('/auth/static/'.length) : '';
        if (!file || !existsSync(file)) { next(); return; }
        res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript' : 'text/css');
        res.end(readFileSync(file));
      });
    },
  }],
  build: {
    outDir: 'dist', emptyOutDir: true, sourcemap: false,
    rollupOptions: {
      external: ['/auth/static/site.js'], input: { index: 'index.html', app: 'src/page.tsx' }, preserveEntrySignatures: 'strict',
      output: { entryFileNames: c => (c.name === 'app' ? 'app.js' : 'assets/[name]-[hash].js') },
    },
  },
}));
