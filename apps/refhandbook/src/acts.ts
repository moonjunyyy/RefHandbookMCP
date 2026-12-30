// What a model does in the site's apps for the person (docs/apps.md, "모델이 앱을 다루는 길"): the acts that wait for their word, as
// the approvals' first page shows them, and the page where they say how far it may go in each app. What is said there is kept by
// the sign-in (/auth/api/v1/acting), which gives a model its tokens by it, under a password of this session; an act is carried out
// by the handbook with the token this very click brings.
//
// An act on an app's own things (an event, a to-do, a note; src/portal/things.py) comes in the words that app gives its fields:
// which of them change, before and after, a long text by its lines. This page knows none of the kinds: one more needs nothing here.

import { api, empty, frame, h, help, locale, main, meta, num, pageHead, ref, replace, section, select, tag, title, when } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { repeats } from '/apps/site/shared/1/repeats.js';
import { t } from './i18n';
import { policyRef } from './lib/refs';
import { VIEWS, waits } from './lib/waits';

const channel = api('/approvals/api/v1'), signin = api('/auth/api/v1'), shelf = api('/apps/site/api/v1'), sandbox = api('/sandbox/api/v1');
const seg = encodeURIComponent;
const LIST = 'site';  // the list of apps itself, among the apps: whether a model may hand one in

type Deed = 'read' | 'write' | 'remove' | 'share';
type Say = 'no' | 'ask' | 'yes';
interface Said { deeds: Record<Deed, Say[]>; usual: Record<Deed, Say>; apps: Record<string, Partial<Record<Deed, Say>>> }

const SAY: Record<Say, () => string> = { no: () => t('끔'), ask: () => t('물어보고'), yes: () => t('바로') };
const say = (deed: Deed, s: Say): string => (deed === 'read' && s === 'yes' ? t('켬') : SAY[s]());

const bytes = (n: number): string => (n < 1024 ? `${n} B` : n < 1 << 20 ? `${num(Math.round(n / 1024))} KB` : `${(n / (1 << 20)).toFixed(1)} MB`);
const named = (id: string): string => frame.cards.find(c => c.id === id)?.title ?? id;
const folded = (label: string, text: string): Child => !!text && h('details', null, h('summary', null, label), h('pre', null, text));

/** Lets the model do this from now on, in this app: the same as choosing it on the page below. `deeds`: `write`, or `write share`. */
const always = (app: string, deeds: string) => signin.put(`/acting/${seg(app)}`, Object.fromEntries(deeds.split(' ').map(d => [d, 'yes'])));

/** A text's change by its lines, as refhandbook/acts.py `difference` gives it: + put in, - taken out, a space for one that stays; '@' n: n that stay, passed over. */
interface Lines { lines: [string, string | number][]; more: number }
interface Line { label: string; before?: unknown; after?: unknown; text?: Lines }
interface Change { title: string; lines: Line[] }

/** A value as a person reads it: an instant in their own zone, a day, a rule in words. */
function read(v: unknown): Child {
  if (v === null || v === undefined) return h('span', { class: 'muted' }, t('없음'));
  if (v === true) return t('예');
  if (Array.isArray(v)) return v.map((x, i) => [i > 0 && ', ', read(x)]);
  const s = String(v), day = { year: 'numeric', month: 'short', day: 'numeric', weekday: 'short' } as const;
  if (/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(s)) return new Date(s).toLocaleString(locale(), { ...day, hour: '2-digit', minute: '2-digit' });
  if (/^\d{4}-\d\d-\d\d$/.test(s)) return new Date(`${s}T00:00:00`).toLocaleDateString(locale(), day);
  return s.startsWith('FREQ=') ? repeats(s) : s;
}

const OPEN = 40;  // lines of a text that stand open; a longer one is opened by its reader

/** Two lines one of which became the other: what they do not share, marked. */
function within(line: string, other: string): Child {
  const most = Math.min(line.length, other.length);
  let a = 0, z = 0;
  while (a < most && line[a] === other[a]) a++;
  while (z < most - a && line[line.length - 1 - z] === other[other.length - 1 - z]) z++;
  return a + z < 3 ? line : [line.slice(0, a), h('mark', null, line.slice(a, line.length - z)), line.slice(line.length - z)];
}

/** A long text of a thing: all of it where it is new or goes, and of a change the lines that change with two beside each. */
function byLines(l: Line, whole: boolean): Child {
  const { lines, more } = l.text!, body: Child[] = [];
  const how = (sign: string) => lines.filter(x => x[0] === sign).length;
  if (whole) body.push(lines.map(x => x[1]).join('\n'));
  else for (let i = 0; i < lines.length;) {
    if (lines[i][0] === '@' || lines[i][0] === ' ') {
      const [sign, x] = lines[i++];
      body.push(sign === '@' ? h('span', { class: 'passed' }, t('같은 줄 {n}개', { n: x })) : h('span', null, `  ${x}`));
      continue;
    }
    const run = (sign: string): string[] => { const out: string[] = []; while (lines[i]?.[0] === sign) out.push(String(lines[i++][1])); return out; };
    const off = run('-'), on = run('+'), pair = off.length === on.length;
    body.push(off.map((x, k) => h('del', null, '- ', pair ? within(x, on[k]) : x)), on.map((x, k) => h('ins', null, '+ ', pair ? within(x, off[k]) : x)));
  }
  const count = whole ? t('{n}줄', { n: lines.length + more }) : !lines.length ? t('줄 끝의 꼴만 바뀝니다') : t('넣는 줄 {on}개, 빼는 줄 {off}개', { on: how('+'), off: how('-') });
  return h('details', { class: 'by-lines', open: lines.length <= OPEN }, h('summary', null, l.label, ' ', h('span', { class: 'muted' }, count)),
    lines.length > 0 && h('pre', null, body), more > 0 && h('p', { class: 'small muted' }, t('{n}줄 더 있음', { n: more })));
}

/** What would be of one thing: its fields, and for one that is there what each was. Of several new ones, a line each. */
function changed(all: Change[], fresh: boolean, gone: boolean): Child {
  const texts = (c: Change): Child => c.lines.filter(l => l.text).map(l => byLines(l, fresh || gone));
  if (all.length > 1) return h('ul', { class: 'act-many' }, all.map(c => h('li', null, h('b', null, c.title),
    c.lines.slice(1).filter(l => !l.text).map(l => [' · ', h('span', { class: 'muted' }, l.label), ' ', read(l.after)]), texts(c))));
  const short = all[0].lines.filter(l => !l.text);
  return [short.length > 0 && h('dl', { class: 'kv said' }, short.map(l => [h('dt', null, l.label),
    h('dd', null, fresh ? read(l.after) : gone ? read(l.before) : [h('s', { class: 'muted' }, read(l.before)), ' → ', read(l.after)])])), texts(all[0])];
}

/** An act on what an app has: said by the app's own words for it. */
function thingWaits(a: Json): HTMLElement {
  const id = String(a.what).slice(String(a.what).indexOf(':') + 1), [deed] = String(a.deed).split(' ');
  const gone = deed === 'remove', shared = String(a.deed).includes('share'), all = a.changes as Change[], thing = a.thing;
  return waits(
    [h('b', null, gone ? t('{thing} 지우기', { thing }) : !a.new ? t('{thing} 고치기', { thing }) : all.length > 1 ? t('{thing} {n}개 더하기', { thing, n: all.length }) : t('{thing} 더하기', { thing })),
     a.new ? named(a.app) !== thing && ref('app', a.app, named(a.app)) : ref(a.kind, id, all[0].title), shared && tag(t('함께 쓰는 것'), 'warn'), h('span', { class: 'muted small' }, when(a.asked))],
    [a.why && h('p', { class: 'small' }, a.why), changed(all, !!a.new, gone), shared && h('p', { class: 'small muted' }, t('프로젝트의 것이라 구성원에게도 보입니다.'))],
    t('이번만'),
    async yes => { await channel.post(`/acts/${seg(a.id)}`, { decision: yes ? 'approve' : 'reject' }); return {}; },
    { label: shared ? t('이 앱은 함께 쓰는 것도 앞으로 바로') : t('이 앱은 앞으로 바로'), first: () => always(a.app, a.deed) });
}

export function actWaits(a: Json): HTMLElement {
  if (a.changes) return thingWaits(a);
  const own = String(a.what).slice(String(a.what).indexOf(':') + 1);
  const isApp = a.kind === 'app', gone = a.deed === 'remove';
  const head = isApp ? (gone ? t('낸 앱 {name} 지우기', { name: own }) : t('앱 내기: {title}', { title: a.title }))
    : gone ? t('{app}에 둔 것 지우기', { app: named(a.app) }) : t('{app}에 적기', { app: named(a.app) });
  return waits(
    [h('b', null, head), h('code', null, isApp ? own : own.slice(own.indexOf('/') + 1)), h('span', { class: 'muted small' }, when(a.asked))],
    [a.why && h('p', { class: 'small' }, a.why),
     isApp && !gone && [h('p', { class: 'small muted' }, h('code', null, a.folder), ' · ', t('파일 {n}개, {size}', { n: a.files, size: bytes(a.size) }), ' · ', t('승인하면 관리자에게 갑니다.')), folded('app.toml', a.declaration)],
     !isApp && [a.before !== undefined && folded(gone ? t('지울 것') : t('지금 있는 것'), a.before), !gone && h('details', { open: true }, h('summary', null, a.before === undefined ? t('새로 적을 것') : t('바꿀 것')), h('pre', null, a.value))]],
    t('이번만'),
    async yes => { await channel.post(`/acts/${seg(a.id)}`, { decision: yes ? 'approve' : 'reject' }); return { told: yes && isApp && !gone ? t('관리자가 승인하면 모두의 앱 목록에 섭니다.') : '' }; },
    { label: isApp ? t('앞으로는 바로') : t('이 앱은 앞으로 바로'), first: () => always(a.app, a.deed) });
}

interface Folder { id: string; name: string; path: string }  // where an app's things lie on the host, as its kind says (src/portal/things.py)
interface Mount { source: string; target: string; rw: boolean }

/** The containers that mount a folder those things lie in: a model's commands reach the files there, past the choices above, so it
    is said here, and whether they may write is chosen here too. Nothing where there is none. */
async function byFolder(kinds: { title: string; api: string }[]): Promise<Child> {
  const [told, boxes] = await Promise.all([Promise.all(kinds.map(k => api(k.api).options().catch(() => null))), sandbox.get('/containers').catch(() => null)]);
  const folders = told.flatMap((x, i): [string, Folder][] => ((x?.folders ?? []) as Folder[]).map(f => [kinds[i].title, f]));
  if (!folders.length || !boxes) return null;
  const holds = (a: string, b: string): boolean => a === b || b.startsWith(`${a.replace(/\/$/, '')}/`);
  const same = (a: Mount, b: Mount): boolean => a.source === b.source && a.target === b.target;
  const rows = ([...boxes.containers, ...boxes.moving.containers] as Json[]).flatMap(c => (c.mounts as Mount[]).map((m): [string, Mount, [string, Folder][]] =>
    [c.name, m, folders.filter(([, f]) => holds(m.source, f.path) || holds(f.path, m.source))])).filter(x => x[2].length);
  if (!rows.length) return null;
  const may = (box: string, m: Mount): HTMLElement => {
    const el = select(`${box}:${m.target}`, [['ro', t('읽기만')], ['rw', t('쓰기')]], m.rw ? 'rw' : 'ro', async v => {
      const now = (await sandbox.get(`/containers/${seg(box)}`)).mounts as Mount[];  // as they are by now: the rest of them stay
      if (!now.some(x => same(x, m))) throw new Error(t('이 폴더는 이미 떼어졌습니다.'));
      await sandbox.put(`/containers/${seg(box)}`, { mounts: now.map(x => ({ source: x.source, target: x.target, rw: same(x, m) ? v === 'rw' : x.rw })) });
    });
    el.setAttribute('aria-label', `${box} · ${m.target}`);
    return el;
  };
  return section([t('폴더로 닿는 길'), ' ', help(t('컨테이너에 붙은 폴더 안의 것은 모델이 그 컨테이너의 명령으로도 읽고 씁니다. 위에서 고른 것과 따로이고, 쓰기이면 하나하나 묻지 않습니다. 고른 것은 다음 명령부터 적용됩니다. 폴더를 떼는 것은 컨테이너의 화면에서 합니다.'))],
    h('div', { class: 'table-wrap' }, h('table', { class: 'by-folder' },
      h('thead', null, h('tr', null, h('th', null, t('폴더')), h('th', null, t('컨테이너')), h('th', null, t('명령으로')))),
      h('tbody', null, rows.map(([box, m, in_]) => h('tr', { 'data-mount': `${box}:${m.target}` },
        h('td', { class: 'wrap' }, in_.map(([thing, f]) => h('div', null, h('b', null, f.name), ' ', h('span', { class: 'small muted' }, thing))), h('div', { class: 'small muted' }, h('code', null, m.source))),
        h('td', null, policyRef(box), ' ', h('code', null, m.target)), h('td', null, may(box, m))))))));
}

/** How far a model may go: a row an app, a column a deed. */
export async function entrusted(): Promise<void> {
  title(t('앱 맡기기'));
  const [said, there] = await Promise.all([signin.get('/acting') as Promise<Said>, shelf.get('/apps')]);
  const deeds = Object.keys(said.deeds) as Deed[];
  const DEED: Record<Deed, string> = { read: t('읽기'), write: t('쓰기'), remove: t('지우기'), share: t('함께 쓰는 것') };
  const cell = (app: string, name: string, deed: Deed): HTMLElement => {
    const el = select(`${app}.${deed}`, said.deeds[deed].map((s): [string, string] => [s, say(deed, s)]), said.apps[app]?.[deed] ?? said.usual[deed],
      v => signin.put(`/acting/${seg(app)}`, { [deed]: v }));
    el.setAttribute('aria-label', `${name} · ${DEED[deed]}`);
    return h('td', null, el);
  };
  // what others see is a question only where an app has things of its projects'; a store is the person's alone
  const row = (app: string, mark: Child, name: string, about: string, shares = false, only: string | undefined = undefined) => h('tr', { 'data-app': app },
    h('td', { class: 'wrap' }, h('b', null, mark, ' ', name), h('div', { class: 'small muted' }, about)),
    deeds.map(d => ((only ? d !== only : d === 'share' && !shares) ? h('td', { class: 'muted' }, '–') : cell(app, name, d))));
  const things = (a: Json): { title: string; api: string; only?: string }[] => Object.values(a.things ?? {});
  const all: Json[] = there.apps, opened = all.filter(a => a.keeps || things(a).length), shut = all.filter(a => !opened.includes(a)).map(a => a.title);
  replace(main(), pageHead(t('앱 맡기기'), undefined, VIEWS()),
    meta(t('모델이 내 이름으로 어디까지 할 수 있는지 앱마다 고릅니다'), ' ', help(t('MCP 로 이어진 모델(Claude 등)에게만 적용됩니다. 물어보고: 모델이 하려는 일이 승인 화면에 서고, 누르기 전에는 아무 일도 없습니다. 바로: 묻지 않고 합니다. 끔: 할 수 없습니다. 함께 쓰는 것: 프로젝트의 일정이나 할 일처럼 남에게도 보이는 것을 쓰거나 지울 때는 이것까지 허락되어야 합니다. 이 화면에서만 바뀌고, 모델은 바꿀 수 없습니다.'))),
    section('', h('div', { class: 'table-wrap' }, h('table', { class: 'entrusted' },
      h('thead', null, h('tr', null, h('th', null, t('앱')), deeds.map(d => h('th', null, DEED[d])))),
      h('tbody', null, row(LIST, '🧩', t('앱 목록'), t('어떤 앱이 있는지 보고, 지은 앱을 내 이름으로 냅니다. 모두에게 서는 것은 관리자의 승인 뒤입니다.')),
        opened.map(a => row(a.id, a.icon || a.title.slice(0, 1), a.title, things(a).length ? a.description || things(a).map(x => x.title).join(', ') : t('이 앱이 나를 위해 둔 것'), things(a).length > 0,
          !a.keeps && things(a).every(x => x.only) ? things(a)[0].only : undefined))))),
      !opened.length && empty(t('모델에게 맡길 것이 있는 앱이 없습니다.'))),
    shut.length > 0 && h('p', { class: 'small muted' }, t('아직 이 길로 열리지 않은 앱: {names}', { names: shut.join(', ') })));
  const table = main().querySelector('.section'), more = await byFolder(all.flatMap(things));
  if (more && table?.isConnected) table.after(more as Node);
}
