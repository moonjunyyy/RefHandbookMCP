// Files of a place taken to the person's computer, or deleted, however many there are (docs/files.md §2): an address holds a few
// dozen names, and hundreds are picked.

import { api } from '/auth/static/site.js';

const MOST = 4000;  // letters of an address that go everywhere

const named = (path: string): string => `path=${encodeURIComponent(path)}`;

/** Downloads entries of the place whose files are at `files`: one as it is (a folder as a zip), several as one zip. `pack`: the
 * place takes their names by themselves first, so there may be any number, and of one name too. */
export async function take(files: string, paths: string[], pack = false): Promise<void> {
  const asked = pack && paths.length > 1 ? `pack=${(await api(files).post('/pack', { paths })).pack}` : paths.map(named).join('&');
  location.assign(`${files}/download?${asked}`);
}

/** Paths in as many turns as addresses can hold them. */
export function turns(paths: string[]): string[][] {
  const out: string[][] = [];
  let long = MOST;
  for (const p of paths) {
    const n = named(p).length + 1;
    if (long + n > MOST) { out.push([]); long = 0; }
    out[out.length - 1].push(p);
    long += n;
  }
  return out;
}

/** Deletes entries of the place. Where each is now: in the place's trash, or ('') nowhere. */
export async function remove(files: string, paths: string[]): Promise<{ from: string; path: string }[]> {
  const out: { from: string; path: string }[] = [];
  for (const some of turns(paths)) {
    const d = await api(files).del(`?${some.map(named).join('&')}`);
    out.push(...some.map((from, i) => ({ from, path: d?.trash?.[i] ?? '' })));
  }
  return out;
}
