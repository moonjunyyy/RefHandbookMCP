// What a model does in the site's apps for the person (docs/apps.md, "모델이 앱을 다루는 길"): the acts that wait for their word, as
// the approvals' first page shows them, and the page where they say how far it may go in each app. What is said there is kept by
// the sign-in (/auth/api/v1/acting), which gives a model its tokens by it, under a password of this session; an act is carried out
// by the handbook with the token this very click brings.

import { api, empty, frame, h, help, main, meta, num, pageHead, replace, section, select, title, when } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { t } from './i18n';
import { VIEWS, waits } from './lib/waits';

const channel = api('/approvals/api/v1'), signin = api('/auth/api/v1'), shelf = api('/apps/site/api/v1');
const seg = encodeURIComponent;
const LIST = 'site';  // the list of apps itself, among the apps: whether a model may hand one in

type Deed = 'read' | 'write' | 'remove';
type Say = 'no' | 'ask' | 'yes';
interface Said { deeds: Record<Deed, Say[]>; usual: Record<Deed, Say>; apps: Record<string, Partial<Record<Deed, Say>>> }

const SAY: Record<Say, () => string> = { no: () => t('끔'), ask: () => t('물어보고'), yes: () => t('바로') };
const say = (deed: Deed, s: Say): string => (deed === 'read' && s === 'yes' ? t('켬') : SAY[s]());

const bytes = (n: number): string => (n < 1024 ? `${n} B` : n < 1 << 20 ? `${num(Math.round(n / 1024))} KB` : `${(n / (1 << 20)).toFixed(1)} MB`);
const named = (id: string): string => frame.cards.find(c => c.id === id)?.title ?? id;
const folded = (label: string, text: string): Child => !!text && h('details', null, h('summary', null, label), h('pre', null, text));

/** Lets the model do this from now on, in this app: the same as choosing it on the page below. */
const always = (app: string, deed: Deed) => signin.put(`/acting/${seg(app)}`, { [deed]: 'yes' });

export function actWaits(a: Json): HTMLElement {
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

/** How far a model may go: a row an app, a column a deed. */
export async function entrusted(): Promise<void> {
  title(t('앱 맡기기'));
  const [said, there] = await Promise.all([signin.get('/acting') as Promise<Said>, shelf.get('/apps')]);
  const deeds = Object.keys(said.deeds) as Deed[];
  const DEED: Record<Deed, string> = { read: t('읽기'), write: t('쓰기'), remove: t('지우기') };
  const cell = (app: string, name: string, deed: Deed): HTMLElement => {
    const el = select(`${app}.${deed}`, said.deeds[deed].map((s): [string, string] => [s, say(deed, s)]), said.apps[app]?.[deed] ?? said.usual[deed],
      v => signin.put(`/acting/${seg(app)}`, { [deed]: v }));
    el.setAttribute('aria-label', `${name} · ${DEED[deed]}`);
    return h('td', null, el);
  };
  const row = (app: string, mark: Child, name: string, about: string) => h('tr', { 'data-app': app },
    h('td', { class: 'wrap' }, h('b', null, mark, ' ', name), h('div', { class: 'small muted' }, about)), deeds.map(d => cell(app, name, d)));
  const all: Json[] = there.apps, keeps = all.filter(a => a.keeps), shut = all.filter(a => !a.keeps).map(a => a.title);
  replace(main(), pageHead(t('앱 맡기기'), undefined, VIEWS()),
    meta(t('모델이 내 이름으로 어디까지 할 수 있는지 앱마다 고릅니다'), ' ', help(t('MCP 로 이어진 모델(Claude 등)에게만 적용됩니다. 물어보고: 모델이 하려는 일이 승인 화면에 서고, 누르기 전에는 아무 일도 없습니다. 바로: 묻지 않고 합니다. 끔: 할 수 없습니다. 이 화면에서만 바뀌고, 모델은 바꿀 수 없습니다.'))),
    section('', h('div', { class: 'table-wrap' }, h('table', { class: 'entrusted' },
      h('thead', null, h('tr', null, h('th', null, t('앱')), deeds.map(d => h('th', null, DEED[d])))),
      h('tbody', null, row(LIST, '🧩', t('앱 목록'), t('어떤 앱이 있는지 보고, 지은 앱을 내 이름으로 냅니다. 모두에게 서는 것은 관리자의 승인 뒤입니다.')),
        keeps.map(a => row(a.id, a.icon || a.title.slice(0, 1), a.title, t('이 앱이 나를 위해 둔 것')))))),
      !keeps.length && empty(t('사람마다의 저장소를 두는 앱이 없습니다.'))),
    shut.length > 0 && h('p', { class: 'small muted' }, t('아직 이 길로 열리지 않은 앱: {names}', { names: shut.join(', ') })));
}
