// The folders of a library as the tree they are: the service names the ones that hold photos, each by its whole way; what
// stands between them and the top is made here, in the order the service gave them.

import type { Folder, Library } from './lib';

export interface Node { path: string; name: string; own: number; all: number; cover: number | null; book: boolean; waiting: boolean; kids: Node[]; full: Folder[] /* the folders here and below that hold photos */ }

export const above = (path: string): string => (path.startsWith('/') ? '' : path.slice(0, Math.max(0, path.lastIndexOf('/'))));
/** The folder and all it is in, the outermost first; a folder outside the library ('/…') stands at the top by its whole way. */
export const ways = (path: string): string[] => (path.startsWith('/') || !path ? [path].filter(Boolean) : path.split('/').map((_, i, all) => all.slice(0, i + 1).join('/')));
/** The zip a folder is, or is in (portal/photozip.py reads one as a folder of pages); '' when there is none. */
export const zipOf = (path: string): string => /^(.*?\.(?:zip|cbz))(?:\/|$)/i.exec(path)?.[1] ?? '';
/** A folder by its own name; a zip without what only says that it is one. */
export const nameOf = (path: string): string => path.slice(path.lastIndexOf('/') + 1).replace(/(?<=.)\.(?:zip|cbz)$/i, '');
export const under = (path: string, top: string): boolean => top === '' || path === top || path.startsWith(`${top}/`);

const made = new WeakMap<Library, Map<string, Node>>();
export function nodes(lib: Library): Map<string, Node> {
  const had = made.get(lib);
  if (had) return had;
  const out = new Map<string, Node>(), node = (path: string): Node => {
    const was = out.get(path);
    if (was) return was;
    const n: Node = { path, name: path.startsWith('/') ? path : nameOf(path), own: 0, all: 0, cover: null, book: !!zipOf(path) || lib.books.some(b => under(path, b)), waiting: false, kids: [], full: [] };
    out.set(path, n);
    if (path) node(above(path)).kids.push(n);
    return n;
  };
  node('');
  for (const f of lib.folders) {
    const n = node(f.path);
    n.own = f.n; n.waiting = f.waiting;
    for (const w of ['', ...ways(f.path)]) { const a = node(w); a.all += f.n; a.full.push(f); a.cover ??= f.cover; }
    n.cover = f.cover;  // its own first page, not the first of what is in it
  }
  made.set(lib, out);
  return out;
}
export const nodeOf = (lib: Library, path: string): Node | undefined => nodes(lib).get(path);
