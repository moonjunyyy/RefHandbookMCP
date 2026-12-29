// How much the sandbox is used (/sandbox/use, over GET /sandbox/api/v1/use; refhandbook/agents/usage.py): how near /work is to
// where a run is stopped (shared/room.ts, which the sandbox's first page and its jobs have too) and what it holds by folder, the runs of this moment, what each container ran these days, and what the
// images and the units take. A folder is measured beside the page: the last measure is shown at once with its time, and the new
// one takes its place when it comes.

import { api, empty, h, help, link, main, meta, meter, num, pageHead, replace, section, tag, title, when } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { size } from '/apps/site/shared/1/filekind.js';
import { gauge, toned } from '/apps/site/shared/1/room.js';
import { t } from './i18n';
import { jobRef, policyRef } from './lib/refs';
import { lasted, ran, roomNotes, VIEWS } from './sandbox';

const channel = api('/sandbox/api/v1');
const seg = encodeURIComponent;
const MB = 1 << 20;
const OLD = 7 * 86400;  // s: what nothing has changed in for this long is marked (refhandbook/leavings.py asks about it then)
const SERVERS = 'sys:';

const table = (cls: string, heads: string[], rows: Child[]): HTMLElement => h('div', { class: 'table-wrap' }, h('table', { class: cls },
  h('thead', null, h('tr', null, heads.map(x => h('th', null, x)))), h('tbody', null, rows)));
const of = (used: number | null, max: number | null | undefined, words: (n: number) => string): Child =>
  (used === null || used === undefined ? '' : max ? meter(used, max, `${words(used)} / ${words(max)}`) : words(used));

/** A folder of /work, name by name. */
function folder(d: Json, free?: number): Child {
  const path = String(d.path ?? ''), parts = path ? path.split('/') : [], under = (name: string) => [...parts, name].join('/');
  const files = (p: string) => `/agents/files${p ? `?path=${seg(p)}` : ''}`, use = (p: string) => `/sandbox/use${p ? `?path=${seg(p)}` : ''}`;
  const crumbs = parts.length > 0 && h('nav', { class: 'crumbs', 'aria-label': t('경로') }, link(use(''), '/work'),
    parts.map((p, i) => [' / ', i === parts.length - 1 ? h('b', null, p) : link(use(parts.slice(0, i + 1).join('/')), p)]));
  if (d.size === undefined) return [crumbs, empty(d.busy ? t('재는 중입니다…') : t('잴 수 없었습니다.'))];
  const now = Date.now() / 1000;
  return [crumbs,
    parts.length > 0 && h('p', null, h('b', null, size(d.size))),
    h('p', { class: 'small muted' }, t('파일 {n}개', { n: num(d.files) }), free !== undefined && [' · ', t('디스크에 남은 곳 {size}', { size: size(free) })],
      ' · ', t('잰 때'), ' ', when(d.at), d.busy && [' · ', t('다시 재는 중')], ' · ', link(files(path), t('파일 보기'))),
    d.names.length ? table('use', [t('이름'), t('크기'), t('파일'), t('마지막으로 바뀐 때')], [
      ...d.names.map((x: Json) => h('tr', null,
        h('td', { class: 'wrap' }, x.dir ? link(use(under(x.name)), x.name) : x.name, now - x.last > OLD && [' ', tag(t('7일 넘게 그대로'), 'warn')]),
        h('td', null, meter(x.size, d.size, size(x.size))), h('td', { class: 'num small' }, x.dir ? num(x.files) : ''), h('td', { class: 'small' }, when(x.last)))),
      d.more.n > 0 && h('tr', null, h('td', { class: 'muted' }, t('그 밖의 {n}개', { n: num(d.more.n) })), h('td', null, meter(d.more.size, d.size, size(d.more.size))), h('td', null), h('td', null)),
    ]) : empty(t('비어 있습니다.'))];
}

/** The runs of this moment. */
const running = (runs: Json[]): Child => (!runs.length ? empty(t('지금 도는 작업이 없습니다.')) : table('running', [t('한 일'), t('컨테이너'), 'CPU', t('메모리'), t('걸린 시간')],
  runs.map(j => h('tr', null, h('td', { class: 'wrap' }, jobRef(j.id, h('b', { class: j.command ? 'command' : '' }, h('span', { class: 'clip' }, ran(j).slice(0, 200))))),
    h('td', null, j.container ? policyRef(j.container) : ''), h('td', null, of(j.takes.cpus, j.limits.cpus, n => n.toFixed(n === Math.round(n) ? 0 : 1))),
    h('td', null, of(j.takes.memory, j.limits.memory_mb && j.limits.memory_mb * MB, size)), h('td', { class: 'num small' }, j.started ? lasted(Math.max(0, Date.now() / 1000 - j.started)) : '')))));

const days = (list: Json[], held: number | null, full: Record<string, string>): Child => table('use-days', [t('컨테이너'), t('작업'), t('돈 시간'), t('CPU 시간'), t('최고 메모리'), t('디스크')],
  list.map(c => h('tr', null, h('td', null, policyRef(c.name)), h('td', { class: 'num' }, num(c.runs)), h('td', { class: 'num' }, c.wall_s ? lasted(c.wall_s) : ''),
    h('td', { class: 'num' }, c.cpu_s ? lasted(c.cpu_s) : ''), h('td', null, of(c.memory, c.memory_mb * MB, size)),
    h('td', null, held === null ? size(c.disk_mb * MB) : toned(meter(held, c.disk_mb * MB, `${size(held)} / ${size(c.disk_mb * MB)}`), full[c.name])))));

/** What the images and the units' builds take, told apart by whose they are. */
function built(d: Json): Child {
  const sum = (o: Record<string, number>, servers: boolean) => {
    const xs = Object.entries(o).filter(([k]) => k.startsWith(SERVERS) === servers).map(([, v]) => v);
    return { n: xs.length, size: xs.reduce((a, b) => a + b, 0) };
  };
  const row = (label: Child, x: { n: number; size: number }) => x.n > 0 && [h('dt', null, label), h('dd', null, t('{n}개, {size}', { n: x.n, size: size(x.size) }))];
  return h('dl', null, row(t('내가 지은 기능 단위'), sum(d.units, false)), row(t('내 이미지'), sum(d.images, false)),
    row(t('서버가 준 기능 단위'), sum(d.units, true)), row(t('서버가 준 이미지'), sum(d.images, true)));
}

let poll = 0;
export async function use(): Promise<void> {
  window.clearTimeout(poll);
  const at = location.pathname + location.search, path = new URLSearchParams(location.search).get('path') ?? '';
  title(t('사용량'));
  const [d, there] = await Promise.all([channel.get('/use'), path ? channel.get(`/use/folder?path=${seg(path)}`) : null]);
  const shown = h('div'), now = h('div'), these = h('div'), units = h('div', null, empty(t('재는 중입니다…')));
  let work: Json = there ?? d.work;
  const draw = () => {
    replace(shown, folder(work, path ? undefined : d.filesystem.free));
  };
  draw();
  const near = gauge(d.disk, { name: '/work', notes: roomNotes, again: () => channel.get('/use/disk'), then: x => replace(these, days(d.containers, x.size, x.by)) });
  replace(main(), pageHead(t('사용량'), undefined, VIEWS()),
    meta(t('샌드박스가 얼마나 쓰이고 있는지'), ' ', help(t('/work 는 내 컨테이너들이 함께 쓰는 폴더입니다. 다 합친 크기가 컨테이너의 디스크 한도를 넘으면 그 컨테이너의 작업이 멈춥니다. CPU 시간은 프로세서 하나를 다 쓴 시간으로 셉니다.'))),
    !path && near, section('/work', shown),
    !path && [section(t('지금 도는 작업'), now), section(t('지난 {n}일', { n: d.days }), these), section(t('이미지와 기능 단위'), units)]);
  const here = () => location.pathname + location.search === at;
  const look = async () => {
    if (!here()) return;
    if (!path && !document.hidden) await channel.get('/use/now').then(x => replace(now, running(x.runs)), () => undefined);
    if (work.busy) { work = await channel.get(`/use/folder?path=${seg(path)}`).catch(() => ({ ...work, busy: false })); if (here()) draw(); }
    if (here() && (work.busy || !path)) poll = window.setTimeout(() => { void look(); }, work.busy ? 1500 : 5000);
  };
  void look();
  if (!path) void channel.get('/sizes').then(x => replace(units, built(x)), () => replace(units, empty(t('잴 수 없었습니다.'))));
}
