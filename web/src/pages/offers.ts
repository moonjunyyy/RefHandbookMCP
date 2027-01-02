// Apps that stand without an install (/apps/offers…; docs/apps.md, portal/shelf.py): handing one in, what became of it, and — for an
// administrator — looking one over and taking it. What is decided here is what everyone may add, so the page shows what an app
// asks for before how it looks: the site's APIs its code names, the places outside, what changed since the one people have.

import { api, button, dialog, empty, flashNext, frame, go, h, link, loading, main, message, mountPage, pageHead, person, replace, section, size, stand, tag, title, when } from '/auth/static/site.js';
import type { Child, Json, Leave, PageLink } from '/auth/static/site.js';
import { dropped, pick } from '/apps/site/shared/1/upload.js';
import { t } from '../i18n/site';
import { fromSandbox, gather } from '../lib/build';
import type { Build, Item } from '../lib/build';

const shelf = api('/apps/site/api/v1');
const seg = encodeURIComponent;

/** The pages of the apps: all there are, and those handed in. */
export const PAGES = (): PageLink[] => [
  { href: '/apps', label: t('모든 앱') }, { href: '/apps/offers', label: t('낸 앱'), n: frame.waits || undefined }];
const UP = { href: '/apps/offers', label: t('낸 앱') };

const STATE: Record<string, () => [string, string]> = {
  draft: () => [t('올리는 중'), ''], offered: () => [t('승인을 기다림'), 'warn'], on: () => [t('쓰는 중'), 'ok'], kept: () => [t('앞의 판'), ''],
  refused: () => [t('돌려보냄'), 'bad'], over: () => [t('지난 판'), ''] };
const state = (v: Json): HTMLElement => tag(...(STATE[v.state] ?? STATE.over)());
const at = (o: Json): string => `/apps/offers/${seg(o.id)}`;

/** An app in the list: its mark and name, whose it is, where its newest version and the one people have are. */
function row(o: Json, mine: boolean): HTMLElement {
  const [v] = o.versions, on = o.versions.find((x: Json) => x.state === 'on');
  return h('div', { class: 'item', 'data-app': o.id },
    h('div', { class: 'item-head' }, h('span', { class: 'app-icon', 'aria-hidden': 'true' }, o.icon || o.title.slice(0, 1)), link(at(o), h('b', null, o.title)), state(v),
      on && on !== v && tag(t('판 {n} 쓰는 중', { n: on.n }), 'ok'),
      h('span', { class: 'muted small' }, !mine && [person(o.author), ' · '], when(v.offered ?? v.created))),
    o.description && h('p', { class: 'small' }, o.description),
    v.state === 'refused' && h('p', { class: 'small muted' }, v.why));
}

/** Handing one in: the folder it was built in, what was found in it, and one button. `from`: a folder of the sandbox a link names. */
function handIn(from: string): HTMLElement {
  const found = h('div'), note = h('input', { type: 'text', maxlength: 500, 'aria-label': t('한마디'), placeholder: t('한마디 (바뀐 것, 봐 줄 것)') }) as HTMLInputElement;
  const path = h('input', { type: 'text', value: from, placeholder: '/work/lablog', 'aria-label': t('샌드박스의 폴더') }) as HTMLInputElement;
  async function show(items: Promise<Item[]>): Promise<void> {
    loading(found);
    try {
      const all = await items;
      if (!all.length) { replace(found); return; }
      ready(await gather(all));
    } catch (e) { replace(found, h('p', { class: 'flash error', role: 'alert' }, message(e))); }
  }
  function ready(b: Build): void {
    const id = /^\s*id\s*=\s*["']([^"']*)["']/m.exec(b.declaration)?.[1] ?? '';
    const bar = h('progress', { max: b.files.length, value: 0, hidden: true }) as HTMLProgressElement;
    replace(found, h('p', null, h('b', null, id), ' ', h('span', { class: 'muted small' }, t('파일 {n}개, {size}', { n: b.files.length, size: size(b.size) }))), note, bar,
      h('div', { class: 'actions' }, button(t('내기'), async () => {
        const d = await shelf.post('/offers', { declaration: b.declaration, note: note.value });
        bar.hidden = false;
        for (const { file, path: p } of b.files) {
          const r = await fetch(`/apps/site/api/v1/offers/${seg(d.id)}/files/${p.split('/').map(seg).join('/')}`, { method: 'PUT', credentials: 'same-origin', body: file,
            headers: { 'Content-Type': 'application/octet-stream', 'X-Requested-With': 'fetch' } });
          if (!r.ok) throw new Error(((await r.json().catch(() => null)) as Json)?.error?.message ?? t('{path} 을(를) 올리지 못했습니다.', { path: p }));
          bar.value += 1;
        }
        await shelf.post(`/offers/${seg(d.id)}/hand-in`);
        flashNext('ok', t('냈습니다. 관리자가 승인하면 모두의 앱 목록에 섭니다.'));
        go(`/apps/offers/${seg(d.id)}`);
      })));
  }
  const box = h('form', { class: 'row' }, path, h('button', { type: 'submit', class: 'secondary' }, t('샌드박스에서 가져오기')));
  box.addEventListener('submit', ev => { ev.preventDefault(); if (path.value.trim()) void show(fromSandbox(path.value)); });
  if (from) void show(fromSandbox(from));
  const el = section({ name: t('앱 내기'), about: t('app.toml 과 지은 파일이 든 폴더입니다. 화면과 위젯, 사람마다의 저장소를 갖는 앱이면 설치 없이 섭니다. 제 서버나 경로가 필요한 앱은 관리자가 설치합니다.') },
    h('p', { class: 'actions' }, button(t('폴더 고르기…'), () => show(pick(true)), 'secondary'), h('span', { class: 'muted small' }, t('폴더를 이 칸에 끌어다 놓아도 됩니다.'))), box, found);
  el.addEventListener('dragover', ev => { ev.preventDefault(); el.classList.add('drop'); });
  el.addEventListener('dragleave', () => el.classList.remove('drop'));
  el.addEventListener('drop', ev => { ev.preventDefault(); el.classList.remove('drop'); if (ev.dataTransfer) void show(dropped(ev.dataTransfer)); });
  return el;
}

export async function offers(): Promise<void> {
  title(t('낸 앱'));
  const d = await shelf.get('/offers');
  const waits: Json[] = d.admin ? d.offers.filter((o: Json) => o.versions[0].state === 'offered') : [];
  const mine: Json[] = d.offers.filter((o: Json) => o.author === d.me && !waits.includes(o));
  const rest: Json[] = d.offers.filter((o: Json) => o.author !== d.me && !waits.includes(o));
  frame.waits = waits.length;
  replace(main(), pageHead(t('낸 앱'), PAGES()),
    waits.length > 0 && section({ name: t('승인을 기다리는 앱'), n: waits.length }, waits.map(o => row(o, false))),
    handIn(new URLSearchParams(location.search).get('from') ?? ''),
    section({ name: t('내가 낸 앱'), n: mine.length }, mine.length ? mine.map(o => row(o, true)) : empty(t('아직 낸 앱이 없습니다.'))),
    rest.length > 0 && section({ name: t('다른 사람이 낸 앱'), n: rest.length }, rest.map(o => row(o, false))));
}

/** What an app's code names, for who decides: read from what is written, so it is said what it cannot show. */
function asked(o: Json): HTMLElement {
  const by = new Map<string, string[]>();
  for (const x of o.asks.site as { path: string; app: string }[]) by.set(x.app, [...(by.get(x.app) ?? []), x.path]);
  const name = (id: string): string => frame.cards.find(c => c.id === id)?.title ?? id;
  const none = !by.size && !o.asks.outside.length && !o.asks.runs.length;
  return section({ name: t('이 앱이 부르는 것'), about: t('코드에 적힌 글자에서 읽었습니다. 조각을 이어 만든 주소는 보이지 않습니다. 앱은 여는 사람의 권한으로 돌므로, 모르는 것이 있으면 코드를 열어 보세요.') },
    none ? empty(t('사이트의 API 도 바깥의 주소도 적혀 있지 않습니다.')) : h('dl', { class: 'kv' },
      [...by].map(([app, paths]) => [h('dt', null, name(app)), h('dd', null, paths.map(p => h('div', null, h('code', null, p))))]),
      o.asks.outside.length > 0 && [h('dt', null, tag(t('사이트 밖'), 'warn')), h('dd', null, o.asks.outside.map((x: string) => h('div', null, h('code', null, x))))],
      o.asks.runs.length > 0 && [h('dt', null, tag(t('글자를 코드로 실행'), 'warn')), h('dd', null, o.asks.runs.map((x: string) => h('div', null, h('code', null, x))))]));
}

const CHANGE: Record<string, () => Child> = { new: () => tag(t('새 파일'), 'ok'), changed: () => tag(t('바뀜'), 'warn'), same: () => '' };

export async function offer(id: string): Promise<void> {
  const o = await shelf.get(`/offers/${seg(id)}`);
  const [v] = o.versions, kept = o.versions.some((x: Json) => x.state === 'kept'), on = o.versions.some((x: Json) => x.state === 'on');
  title(o.title);
  const decide = async (said: Json, done: string): Promise<void> => { await shelf.post(`/decisions/${seg(id)}`, said); await stand(); flashNext('ok', done); go('/apps/offers'); };
  const why = h('textarea', { rows: 3, maxlength: 500, 'aria-label': t('까닭') }) as HTMLTextAreaElement;
  const acts: Child[] = [
    o.try && link(o.try, t('써 보기')),
    o.admin && v.state === 'offered' && button(t('승인'), () => decide({ n: v.n, take: true }, t('승인했습니다. 모두의 앱 목록에 섭니다.'))),
    o.admin && v.state === 'offered' && button(t('돌려보내기…'), async () => {
      if (await dialog(t('돌려보내기'), h('label', null, t('까닭'), why), { ok: t('돌려보내기') })) await decide({ n: v.n, take: false, why: why.value }, t('돌려보냈습니다.'));
    }, 'secondary'),
    o.admin && kept && button(t('앞의 판으로…'), async () => {
      if (await dialog(t('앞의 판으로'), h('p', null, t('지금 쓰는 판 대신 바로 앞에 쓰던 판이 나갑니다. 한 번 더 누르면 다시 돌아옵니다.')))) await decide({ back: true }, t('앞의 판을 냈습니다.'));
    }, 'secondary'),
    button(on ? t('내리기…') : t('지우기…'), async () => {
      if (!await dialog(on ? t('내리기') : t('지우기'), h('p', null, on ? t('모두의 앱 목록에서 사라집니다. 사람들이 이 앱에 남긴 것은 지우지 않으며, 같은 앱을 다시 내면 이어집니다.') : t('낸 판과 파일을 지웁니다.')), { danger: true, ok: on ? t('내리기') : t('지우기') })) return;
      await shelf.del(`/offers/${seg(id)}`);
      await stand();
      flashNext('ok', on ? t('내렸습니다.') : t('지웠습니다.'));
      go('/apps/offers');
    }, 'secondary danger-text')];
  const past = o.versions.slice(1);
  replace(main(), pageHead(o.title, PAGES(), undefined, { up: UP, says: [h('code', null, o.id), ' ', state(v), ' ', t('판 {n}', { n: v.n }), ' · ', person(o.author), ' · ', when(v.offered ?? v.created)] }),
    o.problem && h('p', { class: 'flash error' }, o.problem),
    v.note && h('p', null, v.note), v.why && h('p', { class: 'flash error' }, v.why),
    h('p', { class: 'actions' }, acts),
    asked(o),
    section({ name: t('파일'), n: o.files.length }, h('div', { class: 'table-wrap' }, h('table', null, h('tbody', null,
      o.files.map((f: Json) => h('tr', null, h('td', { class: 'wrap' }, f.text ? h('a', { href: `/apps/site/api/v1/offers/${seg(id)}/files/${f.path.split('/').map(seg).join('/')}`, target: '_blank', rel: 'noopener' }, h('code', null, f.path)) : h('code', null, f.path)),
        h('td', null, CHANGE[f.change]?.()), h('td', { class: 'small muted' }, size(f.size)))),
      o.gone.map((p: string) => h('tr', null, h('td', { class: 'wrap' }, h('s', { class: 'muted' }, p)), h('td', null, tag(t('없어짐'))), h('td')))))),
      h('details', { open: o.before !== null && o.before !== o.declaration }, h('summary', null, 'app.toml'), o.before !== null && o.before !== o.declaration && [h('p', { class: 'small muted' }, t('쓰는 중인 판')), h('pre', null, o.before), h('p', { class: 'small muted' }, t('새 판'))],
        h('pre', null, o.declaration))),
    past.length > 0 && section({ name: t('지난 판'), n: past.length }, h('ul', { class: 'plain' }, past.map((x: Json) => h('li', null, t('판 {n}', { n: x.n }), ' ', state(x), ' ',
      h('span', { class: 'muted small' }, when(x.decided ?? x.offered ?? x.created), x.decided_by && [' · ', person(x.decided_by)]), x.note && h('div', { class: 'small' }, x.note), x.why && h('div', { class: 'small muted' }, x.why))))));
}

/** A version nobody has taken yet, drawn as it would be: for who handed it in and the administrators (the service says no to
 * others). It runs as whoever opens it, so to an administrator an address is not enough: they are asked, before any of it runs. */
export async function tryOut(id: string, n: string, path: string): Promise<Leave> {
  const o = await shelf.get(`/offers/${seg(id)}`);
  let leave: Leave | null = null;
  if (!o.try?.endsWith(`/~${n}/`)) { history.replaceState(history.state, '', at(o)); go(at(o)); return () => undefined; }  // decided, or handed in anew, since
  const own = `/apps/${id}/`, here = `${own}~${n}/`;
  const run = async (): Promise<void> => { leave = await mountPage(main(), { app: id, module: o.module.replace(own, here), paths: [here] }, path); };
  title(t('{app} 써 보기', { app: o.title }));
  if (o.author === frame.uid) await run();
  else replace(main(), pageHead(t('{app} 써 보기', { app: o.title }), PAGES(), undefined, { up: UP }), section('',
    h('p', null, t('아직 아무도 승인하지 않은 앱입니다. 열면 이 앱의 코드가 지금 로그인한 사람의 권한으로 돕니다.'), ' ', h('span', { class: 'muted small' }, t('낸 사람'), ' ', person(o.author))),
    h('p', { class: 'actions' }, button(t('열기'), run), link(at(o), t('먼저 코드와 부르는 것 보기')))));
  return () => leave?.();
}
