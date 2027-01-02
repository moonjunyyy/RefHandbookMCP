// The sandbox (/sandbox…), over /sandbox/api/v1 (refhandbook/agents/containers.py): the containers, the images they stand
// on, the units of function they stack, and what ran in them. A container is an image with units chosen on it, a way out,
// folders of the person's and limits, and nothing here asks for anything else of it. What is left from before there were
// images stands under the containers as what is to be moved: nothing new comes there, and it goes when it is empty.

import { act, api, button, empty, form, go, h, help, link, main, menuButton, newLink, pageHead, replace, section, size, tag, title, when } from '/auth/static/site.js';
import type { AppContext, Child, Json, PageLink } from '/auth/static/site.js';
import { lastWord } from '/apps/site/shared/1/time.js';
import { ticks } from '/apps/site/shared/1/picks.js';
import { gauge } from '/apps/site/shared/1/room.js';
import { n_, t } from './i18n';
import { dated } from '/apps/site/shared/1/dated.js';
import { fields, historyHref, HOST, recordHref, recordMenu, STATE, stateTag, unitRef, usedBy, written } from './lib/records';
import { here, jobRef, policyRef } from './lib/refs';

const channel = api('/sandbox/api/v1');
const seg = encodeURIComponent;

/** What is said of the room in /work (shared/room.ts): whose limit it is, that runs are stopped over it, and where what takes it is seen. */
export const roomNotes = (d: Json): Child[] => [[t('한도를 정한 컨테이너:'), ' ', policyRef(d.container)],
  d.full === 'over' ? t('한도를 넘어 작업이 멈춥니다. 다 쓴 것을 지우세요.') : d.full === 'near' && t('한도에 가깝습니다. 넘으면 작업이 멈춥니다.'),
  !location.pathname.startsWith('/sandbox/use') && link('/sandbox/use', t('무엇이 차지하나'))];

export const VIEWS = (): PageLink[] => [
  { href: '/sandbox', label: t('컨테이너') }, { href: '/sandbox/use', label: t('사용량') }, { href: '/sandbox/images', label: t('이미지') },
  { href: '/sandbox/units', label: t('기능 단위') }, { href: '/sandbox/jobs', label: t('작업') }];

const BUILT: Record<string, [string, string]> = { built: [n_('지음'), 'ok'], building: [n_('짓는 중'), 'warn'], failed: [n_('짓기 실패'), 'bad'], gone: [n_('지은 것이 없음'), 'bad'] };
const JOB: Record<string, [string, string]> = { queued: [n_('대기'), ''], running: [n_('실행 중'), 'warn'], done: [n_('완료'), 'ok'],
  failed: [n_('실패'), 'bad'], cancelled: [n_('취소됨'), 'warn'], lost: [n_('사라짐'), 'bad'] };
const HOW: Record<string, [string, string]> = { new: ['', ''], changed: [n_('아래 것을 바꿈'), 'warn'], gone: [n_('아래 것을 지움'), 'warn'] };
const LIMIT: [string, string][] = [['timeout', n_('시간(초)')], ['memory_mb', n_('메모리 MB')], ['cpus', 'CPU'],
  ['disk_mb', n_('디스크 MB')], ['tmp_mb', 'tmp MB'], ['concurrent', n_('동시 실행')]];

/** The disk against its limit, over the pages of the sandbox where one looks when a run was stopped. */
const disk = (d: Json): HTMLElement => gauge(d, { name: '/work', notes: roomNotes, again: () => channel.get('/use/disk') });
const imageRef = (name: string): HTMLElement => link(`/sandbox/images#${seg(name)}`, name);
const list = (names: string[], ref: (n: string) => Child): Child => names.map((n, i) => [i > 0 && ', ', ref(n)]);

/** The sizes, which are measured apart: put where they belong once they come. */
async function sizes(of: 'images' | 'units'): Promise<void> {
  const d = (await channel.get('/sizes').catch(() => null))?.[of] as Record<string, number> | undefined;
  for (const el of document.querySelectorAll<HTMLElement>('main [data-size]')) if (d?.[el.dataset.size!]) replace(el, size(d[el.dataset.size!]));
}
const sizeOf = (key: string): HTMLElement => h('span', { class: 'muted small', 'data-size': key });

// ── the containers ──────────────────────────────────────────────────────────

/** A container in short: what it reaches and what it may do. */
const lets = (c: Json): Child => [
  tag(c.egress.length ? t('외부 접속 {names}', { names: c.egress.join(' ') }) : t('오프라인')), c.exec_work && tag(t('루트 쓰기')),
  c.mounts.length > 0 && tag(t('폴더 {n}개', { n: c.mounts.length })), tag(`${lastWord(c.timeout)} · ${size(c.memory_mb * 1048576)}`)];

export async function containers(): Promise<void> {
  title(t('컨테이너'));
  const d = await channel.get('/containers');
  const { moving } = d, left = moving.containers.length + moving.units.length;
  replace(main(), pageHead(t('컨테이너'), undefined, VIEWS(), { about: [t('컨테이너는 이미지 위에 기능 단위를 골라 쌓은 것입니다'), '. ', t('Claude 의 명령과 스크립트, 에이전트의 작업이 여기서 돕니다. 한 번 허용한 컨테이너 안의 일은 다시 묻지 않습니다. 넓히는 변경을 모델이 제안하면 승인 화면에서 기다립니다.')] }),
    disk(d.disk),
    d.waiting.length > 0 && h('p', { class: 'flash' }, t('승인을 기다리는 것:'), ' ', d.waiting.map((w: Json, i: number) => [i > 0 && ', ', link(historyHref(w.kind, w.name), w.name)]), ' · ', link('/approvals', t('승인 화면으로'))),
    !d.offered.images.length ? section('', empty(t('이미지가 없습니다. 서버의 관리자가 하나 들여야 컨테이너를 만들 수 있습니다.')), bringIn())
      : section({ name: t('컨테이너'), n: d.containers.length, tools: newLink('/sandbox/new-container', t('새 컨테이너')) },
        d.containers.map((c: Json) => h('div', { class: 'item' },
          h('div', { class: 'item-head' }, link(recordHref('policy', c.name), h('b', null, c.name)), lets(c), c.record && c.record.state !== 'active' && stateTag(STATE, c.record.state), written(c.record)),
          c.description && h('p', { class: 'small muted' }, c.description),
          h('p', { class: 'small' }, imageRef(c.image), c.units.length > 0 && [' + ', list(c.units, u => unitRef(u))]))),
        !d.containers.length && empty(t('아직 컨테이너가 없습니다.'))),
    left > 0 && section({ name: t('옮길 것'), n: left, about: t('이미지가 있기 전에 만든 것입니다. 호스트의 명령을 빌려 쓰는 방식이라 컨테이너가 아닙니다. 지금도 돌지만 새로 만들 수는 없고, 옮기거나 지우면 여기서 빠집니다.') },
      moving.containers.map((c: Json) => h('div', { class: 'item' },
        h('div', { class: 'item-head' }, link(recordHref('policy', c.name), h('b', null, c.name)), tag(t('호스트의 명령을 빌림'), 'warn'), written(c.record)),
        c.description && h('p', { class: 'small muted' }, c.description),
        h('p', { class: 'actions' }, link(`${recordHref('policy', c.name)}?move`, t('이미지 위로 옮기기'))))),
      moving.units.map((u: Json) => h('div', { class: 'item' },
        h('div', { class: 'item-head' }, link(recordHref('layer', u.name), h('b', null, u.name)), tag(t('호스트 위에서 지음'), 'warn'), written(u.record)),
        u.description && h('p', { class: 'small muted rec-desc' }, u.description),
        !u.server && h('p', { class: 'actions' }, link(`${recordHref('layer', u.name)}#build`, t('이미지 위에서 다시 짓기')))))));
}

const bringIn = (): HTMLElement => h('p', { class: 'small muted' }, t('서버의 터미널에서:'), ' ', h('code', null, 'refhandbook images import <name> <archive.tar>'));

/** A container: its form, where its folders stand, what runs in it, and what may be done with it. */
export async function container(ctx: AppContext, name = ''): Promise<void> {
  const fresh = !name;  // a new one: its page is an address of its own, so a container may have any name
  const start = fresh ? await channel.get('/containers') : null;
  const c: Json = fresh ? { name: '', description: '', image: start.offered.image ?? '', egress: [], exec_work: false, units: [], ...start.base, mounts: [], offered: start.offered, used_by: [], actions: [], record: null }
    : await channel.get(`/containers/${seg(name)}`);
  title(fresh ? t('새 컨테이너') : c.name);
  const moving = c.image === HOST;
  const images: string[] = c.offered.images;

  let dirty = false;
  const saved = h('span', { class: 'muted small', role: 'status' });
  const changed = () => { dirty = true; replace(saved, t('저장하지 않은 변경이 있습니다')); };
  const field = (key: string, v: Json, attrs: Record<string, unknown> = {}) => h('input', { name: key, value: v ?? '', oninput: changed, ...attrs });

  // the folders: a row each — the person's directory, where the container sees it, whether it may write there
  const rows = h('div', { class: 'mount-rows' });
  const offered = `offered-${c.name || 'new'}`;
  const row = (m: Json = {}): HTMLElement => {
    const el = h('div', { class: 'mount-row' },
      h('input', { name: 'source', value: m.source ?? '', list: offered, placeholder: t('내 폴더 (/data/…)'), 'aria-label': t('원본 경로'), spellcheck: 'false', oninput: changed }),
      h('span', { class: 'muted', 'aria-hidden': 'true' }, '→'),
      h('input', { name: 'target', value: m.target ?? '', placeholder: '/Workspace', 'aria-label': t('컨테이너 안의 경로'), spellcheck: 'false', oninput: changed }),
      h('label', { class: 'switch' }, h('input', { type: 'checkbox', name: 'rw', checked: m.rw === true, onchange: changed }), t('쓰기')),
      h('span', { class: 'mount-stands small' }, m.status === 'ok' ? link(`/agents/files/${m.place}`, t('파일 보기')) : m.status === 'pending' ? tag(t('준비 중'), 'warn')
        : m.status ? [tag(t('안 됨'), 'bad'), ' ', m.reason] : null),
      button('✕', () => { el.remove(); changed(); }, 'link'));
    el.lastElementChild!.setAttribute('aria-label', t('이 폴더 빼기'));
    return el;
  };
  replace(rows, c.mounts.map(row));
  const roots: Json[] = c.offered.roots;

  // the units: those built on the image that is chosen, each at the build the container took until a newer one is taken
  const unitBox = ticks(h('div', { class: 'fields-if' }), '.unit-row');
  const pinned = new Map<string, number>(c.units.map((u: string) => { const [n, b] = u.split('@'); return [n, Number(b)]; }));
  const drawUnits = (image: string): void => {
    const here: Json[] = c.offered.units.filter((u: Json) => u.image === image);
    const gone = image === c.image ? c.units.filter((u: string) => !here.some(x => x.name === u.split('@')[0])) : [];  // retired, but this one keeps its build
    const lines = here.map((u: Json) => {
      const had = image === c.image ? pinned.get(u.name) : undefined;
      const box = h('input', { type: 'checkbox', name: 'unit', value: had ? `${u.name}@${had}` : u.name, checked: had !== undefined || (moving && pinned.has(u.name)), onchange: changed });
      const label = h('span', null, `${u.name}@${had ?? u.build}`);
      return h('div', { class: 'unit-row' }, h('label', { class: 'check' }, box, ' ', label),
        h('span', { class: 'small muted' }, u.description, u.needs.length > 0 && ` · ${t('{names} 와(과) 함께', { names: u.needs.join(' ') })}`),
        had !== undefined && had < u.build ? button(t('새 빌드 @{build} 로', { build: u.build }), b => { box.value = `${u.name}@${u.build}`; box.checked = true; replace(label, box.value); b.remove(); changed(); }, 'link') : link(recordHref('layer', u.name), t('보기')));
    });
    const missing = moving && image !== HOST ? [...pinned.keys()].filter(n => !here.some(u => u.name === n)) : [];
    replace(unitBox, image !== HOST && h('fieldset', null, h('legend', null, t('기능 단위')),
      gone.map((u: string) => h('div', { class: 'unit-row' }, h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'unit', value: u, checked: true, onchange: changed }), ' ', u), h('span', { class: 'small muted' }, t('더는 지어지지 않음')), h('span'))),
      lines, !lines.length && !gone.length && h('p', { class: 'small muted' }, t('이 이미지 위에서 지은 단위가 없습니다.'), ' ', link('/sandbox/new-unit', t('새 기능 단위'))),
      missing.length > 0 && h('p', { class: 'small' }, t('쓰던 것 가운데 이 이미지 위에 아직 없는 것:'), ' ', list(missing, n => link(`${recordHref('layer', n)}#build`, n)))));
  };
  const asked = new URLSearchParams(location.search).has('move') ? c.offered.image : null;
  const image = h('select', { name: 'image', required: true, onchange: () => { changed(); drawUnits(image.value); } },
    [...(moving ? [HOST] : []), ...new Set<string>([...images, ...(moving || !c.image ? [] : [c.image])])].map(x => h('option', { value: x, selected: x === (moving && asked ? asked : c.image) }, x === HOST ? t('아직 옮기지 않음 (호스트)') : x)));
  drawUnits(image.value);

  const f = form({ class: 'policy-form' }, async (el, b) => {
    const text = (k: string) => (el.elements.namedItem(k) as HTMLInputElement).value;
    const to = fresh ? text('name').trim() : c.name;
    const picked = (k: string) => [...el.querySelectorAll<HTMLInputElement>(`input[name=${k}]:checked`)].map(x => x.value);
    const body = { description: text('description'), image: image.value, exec_work: (el.elements.namedItem('exec_work') as HTMLInputElement).checked, egress: picked('egress'),
      ...(image.value === HOST ? {} : { units: picked('unit') }),
      mounts: [...rows.children].map(x => ({ source: x.querySelector<HTMLInputElement>('[name=source]')!.value, target: x.querySelector<HTMLInputElement>('[name=target]')!.value, rw: x.querySelector<HTMLInputElement>('[name=rw]')!.checked })),
      ...Object.fromEntries(LIMIT.map(([k]) => [k, text(k)])) };
    if (!await act(b, () => channel.put(`/containers/${seg(to)}`, body))) return;
    dirty = false;
    if (fresh || (moving && image.value !== HOST)) { go(recordHref('policy', to)); return; }
    await container(ctx, to);
    replace(main().querySelector('.policy-form [role=status]')!, t('저장함'));
  },
    h('div', { class: 'cols' },
      fresh && h('label', null, t('이름'), field('name', '', { required: true, pattern: '[a-z0-9][a-z0-9._\\-]*', maxlength: 64 })),
      h('label', null, t('설명'), field('description', c.description))),
    h('label', null, t('이미지'), ' ', help(t('컨테이너의 바닥입니다. 이미지에 있는 명령은 모두 쓸 수 있습니다. 이미지는 서버의 관리자가 들입니다.')), image),
    moving && h('p', { class: 'small muted' }, t('옮기면 없어지는 것: 호스트의 명령 {commands}, 호스트의 네트워크 {network}. 이미지의 명령과 외부 접속이 그 자리를 대신합니다.',
      { commands: c.host.commands.includes('*') ? t('전부') : t('{n}개', { n: c.host.commands.length }), network: c.host.network ? t('켜짐') : t('꺼짐') })),
    unitBox,
    ticks(h('fieldset', { class: 'name-set' }, h('legend', null, t('외부 접속'), ' ', help(t('고른 곳으로만 https 로 나갑니다. 하나도 고르지 않으면 오프라인입니다.'))),
      [...new Set<string>([...c.offered.egress.map((x: Json) => x.name), ...c.egress])].map(v => h('label', { class: 'check', title: c.offered.egress.find((x: Json) => x.name === v)?.description ?? '' },
        h('input', { type: 'checkbox', name: 'egress', value: v, checked: c.egress.includes(v), onchange: changed }), ' ', link(recordHref('egress', v), v)))), 'label.check'),
    h('label', { class: 'switch' }, h('input', { type: 'checkbox', name: 'exec_work', checked: c.exec_work, onchange: changed }), t('루트에 쓰고, 만든 것을 실행'),
      help(t('컨테이너의 어디에나 쓸 수 있고, 컴파일한 것을 바로 실행할 수 있습니다. /work 와 내 폴더에 쓴 것은 남고, 나머지는 실행이 끝나면 버려집니다.'))),
    h('fieldset', null, h('legend', null, t('내 폴더')),
      c.offered.error ? h('p', { class: 'reason' }, c.offered.error) : !roots.length ? h('p', { class: 'small muted' }, t('이 서버는 폴더를 붙이지 못하게 해 두었습니다'))
        : h('p', { class: 'small muted' }, t('고를 수 있는 곳:'), ' ', roots.map((r, i) => [i > 0 && ', ', h('code', null, r.path), r.ro && ` (${t('읽기 전용')})`])),
      h('datalist', { id: offered }, roots.map(r => h('option', { value: r.path }))),
      rows, button(t('폴더 추가'), () => { rows.append(row()); (rows.lastElementChild!.querySelector('input') as HTMLInputElement).focus(); }, 'secondary')),
    h('fieldset', null, h('legend', null, t('한도')), h('div', { class: 'fields' }, LIMIT.map(([k, label]) => h('label', null, t(label), field(k, c[k], { inputmode: 'decimal' }))))),
    h('div', { class: 'actions' }, h('button', null, fresh ? t('만들기') : moving && image.value !== HOST ? t('옮기기') : t('저장')), saved));
  ctx.guard(f, () => dirty);

  replace(main(), pageHead(fresh ? t('새 컨테이너') : c.name, undefined, VIEWS(), { up: { href: '/sandbox', label: moving ? t('옮길 것') : t('컨테이너') },
      says: !fresh && c.record && [stateTag(STATE, c.record.state), ' ', written(c.record)],
      tools: !fresh && c.record && menuButton(() => recordMenu('policy', c.name, c.actions, to => go(to ? recordHref('policy', to) : '/sandbox')), t('{name} 의 메뉴', { name: c.name })) }),
    fresh && !images.length ? section('', empty(t('이미지가 없습니다. 서버의 관리자가 하나 들여야 컨테이너를 만들 수 있습니다.')), bringIn()) : section('', f),
    c.used_by.length > 0 && section({ name: t('이 컨테이너를 쓰는 것'), n: c.used_by.length }, usedBy(c.used_by)),
    !fresh && c.record && section(t('기록'), h('p', { class: 'actions' }, link(historyHref('policy', c.name), t('버전과 이력')))));
}

// ── the images ──────────────────────────────────────────────────────────────

export async function images(): Promise<void> {
  title(t('이미지'));
  const all: Json[] = (await channel.get('/images')).images;
  replace(main(), pageHead(t('이미지'), undefined, VIEWS(), { about: [t('컨테이너의 바닥이 되는 루트 하나'), '. ', t('이미지는 같은 이름으로 바뀌지 않습니다. 새 것은 새 이름으로 들어오고, 그 위의 단위는 다시 지어야 합니다.')] }),
    section({ name: t('이미지'), n: all.length }, !all.length && empty(t('이미지가 없습니다.')),
      all.map(im => h('div', { class: 'item', id: im.name },
        h('div', { class: 'item-head' }, h('b', null, im.name), im.current && tag(t('새 컨테이너의 기본'), 'ok'), sizeOf(im.name), h('span', { class: 'muted small' }, when(Date.parse(im.created) / 1000))),
        im.description && im.description !== im.name && h('p', { class: 'small muted' }, im.description),
        h('dl', null, h('dt', null, t('컨테이너')), h('dd', null, im.containers.length ? list(im.containers, n => policyRef(n)) : '-'),
          h('dt', null, t('기능 단위')), h('dd', null, im.units.length ? list(im.units, n => unitRef(n)) : '-'), h('dt', null, 'sha256'), h('dd', null, h('code', null, im.sha256.slice(0, 16)))))),
      bringIn()));
  here();
  void sizes('images');
}

// ── the units ───────────────────────────────────────────────────────────────

const unitState = (u: Json): Child => [tag(BUILT[u.state] ? `${t(BUILT[u.state][0])}${u.build && u.state === 'built' ? ` @${u.build}` : ''}` : u.state, BUILT[u.state]?.[1]), u.server && tag(t('서버의 것'))];

export async function units(): Promise<void> {
  title(t('기능 단위'));
  const d = await channel.get('/units');
  const on = [...new Set<string>([...d.images, ...d.units.map((u: Json) => (u.image === HOST ? u.to : u.image))])];
  replace(main(), pageHead(t('기능 단위'), undefined, VIEWS(), { about: [t('나눠 지어 둔 도구와 라이브러리의 폴더'), '. ', t('컨테이너가 순서 없이 골라 쌓습니다. 같은 경로를 서로 다르게 가진 둘은 함께 고를 수 없고, 한쪽이 다른 쪽을 필요로 한다고 적은 때만 같이 갑니다. 지은 이미지 위에서만 쓸 수 있습니다.')] }),
    d.moving > 0 && h('p', { class: 'flash' }, t('호스트 위에서 지은 것 {n}개는 컨테이너에서 쓸 수 없습니다.', { n: d.moving }), ' ', link('/sandbox', t('옮길 것 보기'))),
    on.map((image, i) => {
      const here: Json[] = d.units.filter((u: Json) => (u.image === HOST ? u.to : u.image) === image);
      return section({ name: imageRef(image), n: here.length, tools: !i && newLink('/sandbox/new-unit', t('새 기능 단위')) }, here.length ? here.map(u => h('div', { class: 'item' },
        h('div', { class: 'item-head' }, link(recordHref('layer', u.name), h('b', null, u.name)), unitState(u), u.build && sizeOf(`${u.name}@${u.build}`), written(u.record)),
        u.description && h('p', { class: 'small muted' }, u.description),
        u.error && h('p', { class: 'reason' }, u.error.slice(0, 300)),
        (u.containers.length > 0 || u.needs.length > 0) && h('p', { class: 'small' }, u.containers.length > 0 && [t('쓰는 컨테이너'), ' ', list(u.containers.map((x: Json) => x.container), n => policyRef(n))],
          u.needs.length > 0 && [u.containers.length > 0 && ' · ', t('필요한 단위'), ' ', list(u.needs, n => unitRef(n))])))
        : empty(t('이 이미지 위에서 지은 단위가 없습니다.')));
    }),
    !on.length && section({ name: t('기능 단위'), n: 0, tools: newLink('/sandbox/new-unit', t('새 기능 단위')) }, empty(t('아직 기능 단위가 없습니다.'))));
  void sizes('units');
}

let poll = 0;

/** A unit: what it holds, its builds and who stacks each, and the script it is built by — with the form that builds it again. */
export async function unit(ctx: AppContext, name = ''): Promise<void> {
  window.clearTimeout(poll);
  const fresh = !name;
  const start = fresh ? await channel.get('/containers') : null;
  const u: Json = fresh ? { name: '', image: '', to: '', description: '', needs: [], env: {}, script: '', container: null, builds: [], holds: [], containers: [], used_by: [], actions: [], record: null, state: '',
    offered: { ...start.offered, containers: start.containers.map((c: Json) => c.name) } } : await channel.get(`/units/${seg(name)}`);
  title(fresh ? t('새 기능 단위') : u.name);
  const moving = !fresh && u.image === HOST && u.to === HOST;

  let dirty = false;
  const changed = () => { dirty = true; };
  const builders: string[] = u.offered.containers;
  const builder = h('select', { name: 'container', required: true, onchange: changed }, builders.map(x => h('option', { value: x, selected: x === u.container }, x)));
  const env = h('textarea', { name: 'env', rows: 2, spellcheck: 'false', placeholder: 'PATH=/opt/name/bin:$PATH', oninput: changed }, Object.entries(u.env).map(([k, v]) => `${k}=${v}`).join('\n'));
  const script = h('textarea', { name: 'script', rows: 16, spellcheck: 'false', required: true, placeholder: 'set -eu\nmkdir -p /opt/name/bin\n…', oninput: changed }, u.script);
  const f = form({ class: 'policy-form', id: 'build' }, async (el, b) => {
    const text = (k: string) => (el.elements.namedItem(k) as HTMLInputElement).value;
    const to = fresh ? text('name').trim() : u.name;
    const body = { container: builder.value, needs: [...el.querySelectorAll<HTMLInputElement>('input[name=needs]:checked')].map(x => x.value), description: text('description'), env: env.value, script: script.value, note: text('note') };
    if (!await act(b, () => channel.put(`/units/${seg(to)}`, body))) return;
    dirty = false;
    if (fresh) go(recordHref('layer', to)); else await unit(ctx, to);
  },
    h('div', { class: 'cols' }, fresh && h('label', null, t('이름'), h('input', { name: 'name', required: true, pattern: '[a-z0-9][a-z0-9._\\-]*', maxlength: 64, oninput: changed })),
      h('label', null, t('설명'), h('input', { name: 'description', value: u.description, oninput: changed }))),
    h('label', null, t('짓는 컨테이너'), ' ', help(t('이 컨테이너의 이미지 위에서, 이 컨테이너가 나갈 수 있는 곳만 써서 짓습니다. 내 폴더는 보이지 않습니다.')), builder),
    u.offered.units.length > 0 && h('fieldset', { class: 'name-set' }, h('legend', null, t('필요한 단위'), ' ', help(t('이 단위를 고르면 함께 쌓입니다. 이 단위는 그 위에서 지어집니다.'))),
      u.offered.units.filter((x: Json) => x.name !== u.name).map((x: Json) => h('label', { class: 'check', title: x.description }, h('input', { type: 'checkbox', name: 'needs', value: x.name, checked: u.needs.some((n: string) => n.split('@')[0] === x.name), onchange: changed }), ' ', x.name))),
    h('label', null, t('환경'), ' ', h('span', { class: 'muted small' }, t('한 줄에 이름=값, $PATH 는 아래에 있는 것')), env),
    h('label', null, t('빌드 스크립트'), ' ', h('span', { class: 'muted small' }, t('루트로 돌고, 바꾼 것이 그대로 단위가 됩니다. /opt/이름 아래에 두면 다른 단위와 부딪히지 않습니다')), script),
    h('label', null, t('메모'), h('input', { name: 'note', placeholder: t('무엇을 왜 바꿨는지'), oninput: changed })),
    h('div', { class: 'actions' }, h('button', null, fresh ? t('짓기') : t('새 빌드 짓기'))));
  ctx.guard(f, () => dirty);

  replace(main(), pageHead(fresh ? t('새 기능 단위') : u.name, undefined, VIEWS(), { up: { href: moving ? '/sandbox' : '/sandbox/units', label: moving ? t('옮길 것') : t('기능 단위') },
      says: !fresh && [unitState(u), ' ', written(u.record)],
      tools: u.actions.length > 0 && menuButton(() => recordMenu('layer', u.name, u.actions, to => go(to ? recordHref('layer', to) : '/sandbox/units')), t('{name} 의 메뉴', { name: u.name })) }),
    moving && h('p', { class: 'flash' }, t('호스트 위에서 지은 것이라 컨테이너에서 쓸 수 없습니다. 아래에서 짓는 컨테이너를 고르고 다시 지으면 그 이미지 위의 단위가 됩니다.')),
    u.state === 'building' && h('p', { class: 'flash' }, t('짓는 중입니다.'), ' ', u.job && jobRef(u.job, t('진행 보기'))),
    u.error && h('p', { class: 'flash error' }, u.error),
    !fresh && u.description && h('p', { class: 'record-about' }, u.description),
    !fresh && section(t('이 단위'), h('dl', null, h('dt', null, t('이미지')), h('dd', null, u.image === HOST ? t('호스트') : imageRef(u.image)),
      u.container && [h('dt', null, t('짓는 컨테이너')), h('dd', null, policyRef(u.container))],
      u.needs.length > 0 && [h('dt', null, t('필요한 단위')), h('dd', null, list(u.needs, n => unitRef(n)))],
      u.shared && [h('dt', null, t('모두에게 준 것')), h('dd', null, unitRef(u.shared))],
      Object.keys(u.env).length > 0 && [h('dt', null, t('환경')), h('dd', null, Object.entries(u.env).map(([k, v]) => h('div', null, h('code', null, `${k}=${v}`))))])),
    u.holds.length > 0 && section({ name: t('담은 것'), about: t('이미지에 더한 것을 가장 얕은 경로로 보입니다.') }, h('ul', { class: 'plain holds' }, u.holds.map((x: Json) => h('li', null, h('code', null, x.path), ' ', HOW[x.how]?.[0] && tag(t(HOW[x.how][0]), HOW[x.how][1])))),
      u.more && h('p', { class: 'small muted' }, t('더 있습니다.'))),
    u.builds.length > 0 && section({ name: t('빌드'), n: u.builds.length }, h('div', { class: 'table-wrap' }, h('table', { class: 'builds' },
      h('thead', null, h('tr', null, [t('빌드'), t('크기'), t('지은 때'), t('이미지'), t('쓰는 컨테이너')].map(x => h('th', null, x)))),
      h('tbody', null, u.builds.map((b: Json) => h('tr', null, h('td', null, `@${b.build}`), h('td', null, sizeOf(`${u.name}@${b.build}`)), h('td', { class: 'small' }, when(Date.parse(b.created) / 1000)),
        h('td', null, b.image === HOST ? t('호스트') : imageRef(b.image)), h('td', null, b.containers.length ? list(b.containers, (n: string) => policyRef(n)) : '-'))))))),
    u.to_share && section({ name: t('모두에게 주기'), about: t('지은 것을 필요한 단위와 함께 서버의 것으로 올립니다. 기본 구성을 그대로 쓰는 사용자의 개발 컨테이너에 바로 들어가고, 내 것은 그대로 남습니다. 거두는 것은 서버의 터미널에서 합니다: refhandbook layers remove') },
      h('div', { class: 'actions' }, button(t('모든 사용자에게 주기'), async () => { await channel.post(`/units/${seg(u.name)}/share`); await unit(ctx, u.name); }, 'secondary'))),
    !u.server && section(fresh ? '' : t('다시 짓기'), builders.length ? f : empty(t('이미지 위에 선 컨테이너가 없어 지을 곳이 없습니다.'))),
    u.used_by.length > 0 && section({ name: t('이것을 쓰는 것'), n: u.used_by.length }, usedBy(u.used_by)),
    !fresh && u.record && section(t('기록'), h('p', { class: 'actions' }, link(historyHref('layer', u.name), t('버전과 이력')))));
  here();
  void sizes('units');
  const at = location.pathname;
  if (u.state === 'building') poll = window.setTimeout(() => { if (location.pathname === at && !dirty) void unit(ctx, name); }, 5000);
}

// ── the jobs ────────────────────────────────────────────────────────────────

/** How long a job took, or has been running. */
const took = (j: Json, now = Date.now() / 1000): string => (j.started ? lastWord(Math.max(0, (j.ended ?? now) - j.started)) : '');
/** What a job ran, in a line: a command as it was typed, the unit it built, or a script and its arguments. */
export const ran = (j: Json): string => (j.unit ? t('{name} 짓기', { name: j.unit }) : j.command ? `$ ${j.command.split('\n')[0]}` : j.script ?? j.id);

export async function jobs(): Promise<void> {
  title(t('작업'));
  const [{ jobs: all }, held] = await Promise.all([channel.get('/jobs?limit=100') as Promise<{ jobs: Json[] }>, channel.get('/use/disk')]);
  replace(main(), pageHead(t('작업'), undefined, VIEWS()), disk(held),
    section({ name: t('마지막 작업'), n: all.length }, all.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'jobs' },
      h('thead', null, h('tr', null, [t('한 일'), t('상태'), t('시작'), t('걸린 시간'), t('종료 코드'), t('컨테이너')].map(x => h('th', null, x)))),
      byDay(all.map(j => {
        const args = j.args.join(' ');
        return h('tr', null,
          h('td', { class: 'wrap' }, jobRef(j.id, h('b', { class: j.command ? 'command' : '' }, h('span', { class: 'clip' }, ran(j).slice(0, 200)))), args && h('div', { class: 'small muted' }, h('span', { class: 'clip' }, args.slice(0, 300)))),
          h('td', null, stateTag(JOB, j.state), j.verdict && tag(j.verdict.passed ? t('통과') : t('불통과'), j.verdict.passed ? 'ok' : 'bad')),
          h('td', { class: 'small' }, when(j.started ?? j.submitted)), h('td', { class: 'num small' }, took(j)), h('td', { class: 'num' }, j.exit === null || j.exit === undefined ? '' : String(j.exit)),
          h('td', null, j.container ? policyRef(j.container) : ''));
      }), all.map(j => j.started ?? j.submitted)))) : empty(t('아직 실행한 작업이 없습니다.'))));
}

/** A job in full: what it ran, in what, how it ended and what it said; drawn again while it runs. */
export async function job(id: string): Promise<void> {
  window.clearTimeout(poll);
  const j = await channel.get(`/jobs/${seg(id)}`);
  const live = j.state === 'queued' || j.state === 'running';
  const name = ran(j).slice(0, 120);
  title(name);
  const out = (label: string, which: 'stdout' | 'stderr') => !!j[which] && section(label,
    j.cut[which] > 0 && h('p', { class: 'small muted' }, t('앞의 {size} 는 줄였습니다.', { size: size(j.cut[which]) })), h('pre', { class: 'wrap' }, j[which]));
  replace(main(), pageHead(name, undefined, VIEWS(), { up: { href: '/sandbox/jobs', label: t('작업') },
      says: [h('code', null, j.id), ' ', stateTag(JOB, j.state), j.verdict && tag(j.verdict.passed ? t('통과') : t('불통과'), j.verdict.passed ? 'ok' : 'bad')] }),
    j.command && j.command.includes('\n') && section(t('명령'), h('pre', { class: 'wrap' }, j.command)),
    section(t('실행'), h('dl', null,
      j.record && [h('dt', null, t('스크립트')), h('dd', null, link(recordHref(j.record.kind, j.record.name), j.record.name))],
      j.unit && [h('dt', null, t('기능 단위')), h('dd', null, unitRef(j.unit))],
      j.args.length > 0 && [h('dt', null, t('인자')), h('dd', null, h('code', null, j.args.join(' ')))],
      j.container && [h('dt', null, t('컨테이너')), h('dd', null, policyRef(j.container))],
      j.cwd && j.cwd !== '/work' && [h('dt', null, t('폴더')), h('dd', null, h('code', null, j.cwd))],
      h('dt', null, t('시작')), h('dd', null, j.started ? when(j.started) : t('아직 시작하지 않았습니다.'), j.started && ` · ${took(j, j.now)}`),
      typeof j.cpu_s === 'number' && [h('dt', null, t('CPU 시간')), h('dd', null, lastWord(j.cpu_s))],
      typeof j.memory === 'number' && [h('dt', null, t('최고 메모리')), h('dd', null, size(j.memory))],
      j.exit !== null && j.exit !== undefined && [h('dt', null, t('종료 코드')), h('dd', null, String(j.exit))],
      j.verdict && [h('dt', null, t('통과 조건')), h('dd', null, h('code', null, j.verdict.condition))],
      j.awaited_by.length > 0 && [h('dt', null, t('기다리는 계획')), h('dd', null, j.awaited_by.map((p: Json) => h('div', null, link(`/handbook/tree?id=${seg(p.id)}`, p.text.slice(0, 120)))))]),
      live && h('div', { class: 'actions' }, button(t('취소'), async () => { await channel.post(`/jobs/${seg(id)}/cancel`); await job(id); }, 'secondary'))),
    j.why && h('p', { class: 'flash error' }, j.why),
    j.values && Object.keys(j.values).length > 0 && section(t('값'), fields(j.values)),
    out(t('출력'), 'stdout'), out(t('오류 출력'), 'stderr'),
    !live && !j.stdout && !j.stderr && section('', empty(t('남긴 출력이 없습니다.'))));
  const at = location.pathname;
  if (live) poll = window.setTimeout(() => { if (location.pathname === at) void job(id); }, 3000);
}

/** A table's body by the day of each row (site-frame U121, R38). */
export function byDay(rows: HTMLElement[], ats: (number | null)[]): HTMLElement {
  const body = h('tbody', null, rows);
  dated(body, rows.map((el, i) => ({ el, at: ats[i] ?? null })));
  return body;
}
