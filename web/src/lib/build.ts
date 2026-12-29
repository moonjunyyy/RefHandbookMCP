// An app to hand in, gathered from where it was built: its app.toml, and the files of the folder that names as `build`. From the
// person's computer (a folder picked or dropped), or from their sandbox, where a model built it (/agents/api/v1/files).

import { agents } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from '../i18n/site';

export interface Item { file: Blob; path: string }
export interface Build { declaration: string; files: Item[]; size: number }

const TOML = 'app.toml';
const PASSED = /(?:^|\/)(?:node_modules|\.git)\//;  // never of a build, and thousands of files
const under = (dir: string, path: string) => (dir && !path.startsWith(`${dir}/`) ? null : dir ? path.slice(dir.length + 1) : path);
/** The folder app.toml says its files are in; the folder it stands in itself where it says none. */
const named = (toml: string) => (/^\s*build\s*=\s*["']([^"']*)["']/m.exec(toml)?.[1] ?? '').replace(/^\.\/|\/+$/g, '').replace(/^\.$/, '');

/** What of `items` is an app: the app.toml nearest the top, and what is beside it that it says is built. */
export async function gather(items: Item[]): Promise<Build> {
  const own = items.filter(x => !PASSED.test(x.path));
  const toml = own.filter(x => x.path === TOML || x.path.endsWith(`/${TOML}`)).sort((a, b) => a.path.split('/').length - b.path.split('/').length)[0];
  if (!toml) throw new Error(t('이 폴더에 app.toml 이 없습니다. 앱의 폴더를 골라 주세요.'));
  const declaration = await toml.file.text();
  const top = toml.path.slice(0, -TOML.length).replace(/\/$/, '');
  const build = [top, named(declaration)].filter(Boolean).join('/');
  const files = own.map(x => ({ file: x.file, path: under(build, x.path) })).filter((x): x is Item => x.path !== null && x.path !== TOML
    && !/(?:^|\/)\./.test(x.path) && !x.path.endsWith('.map') && !x.path.endsWith('.html'));  // a module's page is the site's: the build's own is not asked for
  if (!files.length) throw new Error(t('지은 파일이 없습니다: {folder}. 앱을 먼저 지어 주세요.', { folder: build || '.' }));
  return { declaration, files, size: files.reduce((n, x) => n + x.file.size, 0) };
}

/** The files of a folder of the person's sandbox, by its path there (/work/lablog, /Workspace/lablog). */
export async function fromSandbox(where: string): Promise<Item[]> {
  const path = `/${where.trim().replace(/^\/+|\/+$/g, '')}`;
  const places: Json[] = (await agents.get('/places')).places;
  const at = places.filter(p => path === p.where || path.startsWith(`${p.where}/`)).sort((a, b) => b.where.length - a.where.length)[0];
  if (!at) throw new Error(t('샌드박스에 그런 폴더가 없습니다: {path}', { path }));
  const base = `/agents/api/v1/${at.id === 'work' ? '' : `places/${encodeURIComponent(at.id)}/`}files`;
  const top = path.slice(at.where.length + 1);
  const out: Item[] = [];
  const ask = async (what: string, rel: string, as: string): Promise<Response> => {
    for (let tries = 0; ; tries++) {
      const r = await fetch(`${base}${what}?path=${encodeURIComponent(rel)}`, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
      if (r.ok) return r;
      if (r.status !== 503 || tries > 20) throw new Error(t('{path} 을(를) 읽지 못했습니다.', { path: as || path }));
      await new Promise(done => setTimeout(done, 500));  // a build of many files asks faster than the site lets one person (nginx, limit)
    }
  };
  const take = async (rel: string, as: string): Promise<void> => { out.push({ file: await (await ask('/download', rel, as)).blob(), path: as }); };
  const walk = async (rel: string, as: string): Promise<void> => {
    for (const e of (await (await ask('', rel, as)).json()).entries as Json[]) {
      const [to, name] = [[rel, e.name].filter(Boolean).join('/'), [as, e.name].filter(Boolean).join('/')];
      if (e.kind === 'dir') { if (!PASSED.test(`${name}/`)) await walk(to, name); } else if (e.kind === 'file') await take(to, name);
    }
  };
  await take([top, TOML].filter(Boolean).join('/'), TOML);
  const build = named(await out[0].file.text());
  if (build) await walk([top, build].filter(Boolean).join('/'), build);  // not the sources beside it
  else await walk(top, '');
  return out.filter((x, i) => out.findIndex(y => y.path === x.path) === i);
}
