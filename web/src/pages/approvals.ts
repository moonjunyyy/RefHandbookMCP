// The approvals (/approvals…): the user's channel, where what a model proposes, asks for and may do is decided — over
// /approvals/api/v1 (refhandbook/agents/approvals.py). What waits is one page and is all it shows; what is in force has
// its own beside it (the views under the page's head): the sandbox's policies, the capability records, the jobs that ran,
// each a list whose rows open the thing in full. The same parts as every page of the site: nothing here is drawn elsewhere.

import { act, agents, api, button, choice, dialog, empty, flash, flashNext, form, go, h, help, link, main, message, meta, menuButton, num, pageHead, primaryLink, replace, section, tag, title, when } from '/auth/static/site.js';
import type { Child, Json, MenuItem, MenuSection } from '/auth/static/site.js';
import { n_, t } from '../lib/i18n';
import { watchDraft } from '../lib/navigation';
import { size } from '../lib/filekind';
import { flowView } from './flows';
import { grantForm, routesForm } from './grant';
import type { Key, Options } from './grant';

const channel = api('/approvals/api/v1');

const VIEWS = (): { href: string; label: string }[] => [
  { href: '/approvals', label: t('기다리는 것') }, { href: '/approvals/policies', label: t('정책') },
  { href: '/approvals/records', label: t('기능 기록') }, { href: '/approvals/jobs', label: t('작업') }];

const KIND: Record<string, string> = { policy: n_('정책'), script: n_('스크립트'), layer: n_('레이어'), egress: n_('외부 접속'),
  alias: n_('별칭'), card: n_('카드'), rule: n_('규칙'), form: n_('틀') };
const STATE: Record<string, [string, string]> = { active: [n_('사용 중'), 'ok'], proposed: [n_('승인 대기'), 'warn'],
  deprecated: [n_('폐기 예정'), 'bad'], retired: [n_('은퇴'), ''] };
const JOB: Record<string, [string, string]> = { queued: [n_('대기'), ''], running: [n_('실행 중'), 'warn'], done: [n_('완료'), 'ok'],
  failed: [n_('실패'), 'bad'], cancelled: [n_('취소됨'), 'warn'], lost: [n_('사라짐'), 'bad'] };
/** The fields of a policy a person reads and sets, in the words of the form. */
const LIMIT: [string, string][] = [['timeout', n_('시간(초)')], ['memory_mb', n_('메모리 MB')], ['cpus', 'CPU'],
  ['disk_mb', n_('디스크 MB')], ['tmp_mb', 'tmp MB'], ['concurrent', n_('동시 실행')]];

const kindWord = (k: string) => (KIND[k] ? t(KIND[k]) : k);
const stateTag = (table: Record<string, [string, string]>, s: string) => tag(table[s] ? t(table[s][0]) : s, table[s]?.[1] ?? '');
const seg = encodeURIComponent;
/** Who wrote a version: the model is Claude everywhere on these pages, and its own user is named as they are. */
const who = (author: string): string => (author === 'model' ? 'Claude' : author);
const policyHref = (name: string) => `/approvals/policies/${seg(name)}`;
/** Where a record is shown in full: a policy on its own form, any other on its record. */
const recordHref = (kind: string, name: string) => (kind === 'policy' ? policyHref(name) : `/approvals/records/${seg(kind)}/${seg(name)}`);
/** A layer a record names (name@build): its record; the server's own (sys:…) has none. */
const layerRef = (x: string): Child => (x.startsWith('sys:') ? x : link(recordHref('layer', x.split('@')[0]), x));
const jobHref = (id: string) => `/approvals/jobs/${seg(id)}`;

const HOST = 'host';  // what a policy without an image stands on: the host's userland (sandbox.py HOST)

/** A value of a record's spec, a list joined, a switch in words; a name of another record a link to it. */
function value(key: string, v: Json): Child {
  if (typeof v === 'boolean') return v ? t('예') : t('아니오');
  if (key === 'policy' && typeof v === 'string' && v) return link(policyHref(v), v);
  if ((key === 'layers' || key === 'parents') && Array.isArray(v) && v.length) return v.map((x, i) => [i > 0 && ' ', layerRef(String(x))]);
  if (key === 'egress' && Array.isArray(v)) return v.map((x, i) => [i > 0 && ' ', link(recordHref('egress', String(x)), String(x))]);
  if (Array.isArray(v) && v.every(x => typeof x === 'string' || typeof x === 'number')) return v.join(' ') || h('span', { class: 'muted' }, '-');
  if (v === null || v === undefined || v === '') return h('span', { class: 'muted' }, '-');
  return typeof v === 'object' ? h('code', null, JSON.stringify(v)) : String(v);
}
const fields = (spec: Json): HTMLElement => h('dl', { class: 'kv' }, Object.keys(spec).sort().map(k => [h('dt', null, k), h('dd', null, value(k, spec[k]))]));

/** What a version changes of the one in force: each field that differs, as it is and as it would be. */
function changes(now: Json | null, spec: Json): HTMLElement {
  if (now && 'image' in spec) now = { image: HOST, ...now };  // a version from before the images stands on the host
  const same = (k: string) => JSON.stringify(now?.[k]) === JSON.stringify(spec[k]);
  const names = [...new Set([...Object.keys(now ?? {}), ...Object.keys(spec)])].filter(k => !same(k)).sort();
  if (!now) return fields(spec);
  return names.length ? h('dl', { class: 'kv' }, names.map(k => [h('dt', null, k), h('dd', null, h('s', { class: 'muted' }, value(k, now[k])), ' → ', value(k, spec[k]))]))
    : h('p', { class: 'small muted' }, t('설정은 그대로이고 본문이 바뀝니다.'));
}
const folded = (label: string, text: string): Child => !!text && h('details', null, h('summary', null, label), h('pre', null, text));

// ── what waits ──────────────────────────────────────────────────────────────

/** One thing that waits: what it is and what deciding it does, and the two answers. Decided, it says so where it stood. */
function waits(head: Child, body: Child, yes: string, decide: (approve: boolean) => Promise<Json>): HTMLElement {
  const acts = h('div', { class: 'actions' });
  const el = h('div', { class: 'item' }, h('div', { class: 'item-head' }, head), body, acts);
  const answer = (approve: boolean) => async () => {
    await decide(approve);
    replace(acts, tag(approve ? t('승인함') : t('거절함'), approve ? 'ok' : ''));
    el.classList.add('decided');
  };
  replace(acts, button(yes, answer(true)), button(t('거절'), answer(false), 'secondary'));
  return el;
}

export async function waiting(): Promise<void> {
  const old = /^#policy-(.+)$/.exec(location.hash);  // where a policy's form was before it had a page of its own
  if (old) { history.replaceState(null, '', policyHref(decodeURIComponent(old[1]))); return policy(decodeURIComponent(old[1])); }
  title(t('승인'));
  const d = await channel.get('/overview');
  const grant = (g: Json) => waits(
    [link(recordHref(g.kind, g.name), h('b', null, `${kindWord(g.kind)} ${g.name}`)), tag(g.current ? `v${g.current} → v${g.version}` : t('새 기록')),
     h('span', { class: 'muted small' }, t('{who} 이(가) 씀 · {when}', { who: who(g.author), when: when(g.asked) }))],
    [h('p', null, t('넓어지는 것:'), ' ', g.widens.length ? g.widens.map((w: string) => tag(w, 'warn')) : '-'), g.note && h('p', { class: 'small muted' }, g.note),
     changes(g.now, g.spec), folded(t('본문'), g.body), g.now && h('details', null, h('summary', null, t('설정 전부')), fields(g.spec))],
    t('승인'), yes => channel.post(`/grants/${seg(g.kind)}/${seg(g.name)}`, { version: g.version, decision: yes ? 'approve' : 'reject' }));
  const rule = (r: Json) => waits(
    [r.record ? link(recordHref('rule', r.id), h('b', null, r.id)) : h('b', null, r.id), tag(r.phase), tag(t('승인하면 {severity}', { severity: r.severity }), 'warn')],
    [h('p', null, r.message), r.why && h('p', { class: 'small muted' }, r.why), h('pre', null, r.body),
     r.replaces.map((o: Json) => h('details', null, h('summary', null, t('승인하면 은퇴하는 규칙 {id}', { id: o.id })), h('p', { class: 'small muted' }, o.message), h('pre', null, o.body)))],
    r.replaces.length ? t('승인 ({ids} 대체)', { ids: r.replaces.map((o: Json) => o.id).join(' ') }) : t('승인'),
    yes => channel.post(`/rules/${seg(r.id)}`, { decision: yes ? 'approve' : 'reject', seen: r.approval }));
  const run = (r: Json) => h('div', { class: 'item' },
    h('div', { class: 'item-head' }, link(`/approvals/runs/${seg(r.id)}`, h('b', null, r.title || r.id)),
      r.preset && link(`/agents/presets/${seg(r.preset)}`, h('span', { class: 'small' }, t('프리셋 {name}', { name: r.preset }))),
      h('span', { class: 'muted small' }, t('{who} 요청 · {when}', { who: who(r.by), when: when(r.requested) }))),
    r.goal && r.goal !== r.title && h('p', { class: 'small' }, r.goal),
    h('div', { class: 'actions' }, primaryLink(`/approvals/runs/${seg(r.id)}`, t('키와 한도를 정해 승인'))));
  const n = d.grants.length + d.rules.length + d.runs.length;
  replace(main(), pageHead(t('승인'), undefined, VIEWS()),
    meta(t('여기서 정하는 것은 모델이 대신할 수 없습니다'), ' ', help(t('모델이 쓴 것 가운데 할 수 있는 일을 넓히는 버전, 막는 규칙이 될 제안, 모델이 요청한 실행이 여기서 기다립니다. 좁히는 변경과 스크립트는 승인 없이 바로 적용됩니다.'))),
    !n && section('', empty(t('기다리는 것이 없습니다.')),
      h('p', { class: 'actions' }, link('/approvals/policies', t('정책 {n}개', { n: d.policies })), link('/approvals/records', t('기능 기록 {n}개', { n: d.records })))),
    d.runs.length > 0 && section(t('모델이 요청한 실행 ({n})', { n: d.runs.length }), d.runs.map(run)),
    d.grants.length > 0 && section(t('넓어지는 권한 ({n})', { n: d.grants.length }), d.grants.map(grant)),
    d.rules.length > 0 && section([t('제안된 규칙 ({n})', { n: d.rules.length }), help(t('제안은 경고로만 돌다가, 여기서 승인하면 막는 규칙이 됩니다.'))], d.rules.map(rule)));
}

// ── a run the model asked for ───────────────────────────────────────────────

export async function runAsked(id: string): Promise<void> {
  const r = await channel.get(`/runs/${seg(id)}`);
  const own = `/agents/runs/${seg(id)}`;
  if (!r.waits) { history.replaceState(null, '', own); go(own); return; }  // nothing to decide any more: the run's own page
  const [keys, opts] = await Promise.all([agents.get('/keys') as Promise<Key[]>, agents.get('/options') as Promise<Options>]);
  title(r.title || r.id);
  const limits = grantForm(opts, r.proposal);
  const routes = r.flow ? null : routesForm(keys, opts, r.proposal);
  const decide = (yes: boolean) => async (): Promise<void> => {
    const d = await channel.post(`/runs/${seg(id)}`, yes ? { decision: 'approve', grant: { ...limits.grant(), ...(routes ? { routes: routes.routes() } : {}) } } : { decision: 'reject' });
    if (d.warnings?.length) flashNext('ok', d.warnings.join(' '));
    go(yes ? own : '/approvals');
  };
  replace(main(), pageHead(r.title || r.id, undefined, VIEWS()),
    meta(h('code', null, r.id), ' ', tag(t('승인 대기'), 'warn'), ' · ', t('{who} 요청 · {when}', { who: who(r.by), when: when(r.requested) }),
      r.preset && [' · ', link(`/agents/presets/${seg(r.preset)}`, t('프리셋 {name}', { name: r.preset }))]),
    r.error && h('p', { class: 'flash error' }, r.error),
    r.input && section(r.flow ? t('입력') : t('목표'), h('p', null, r.input)),
    r.flow && section([t('순서도'), help(t('프리셋의 순서도대로 실행합니다. 블럭의 키·모델은 프리셋에서 고칩니다.'))], flowView(r.flow, {}, new Map()),
      h('ol', null, r.flow.steps.map((s: Json) => h('li', null, h('b', null, s.title), ' ', h('span', { class: 'muted small' }, `${s.key} · ${s.model}`, s.team && ` · ${t('팀')}`),
        h('div', { class: 'small' }, s.command))))),
    !keys.length ? section('', h('p', { class: 'flash error' }, t('먼저 API 키를 등록하세요.'), ' ', link('/agents/keys', t('API 키'))), h('p', { class: 'actions' }, button(t('거절'), decide(false), 'secondary')))
      : section([t('실행 승인'), help(t('모델이 제안한 값으로 채워져 있습니다. 키·모델·한도를 정해 승인하면 시작합니다.'))],
          routes?.el, limits.el,
          r.unbounded.length > 0 && h('p', { class: 'small muted' }, t('Gemini 키({keys})로 도는 경로는 사고를 한도로 제한할 수 없습니다.', { keys: r.unbounded.join(', ') })),
          h('div', { class: 'actions' }, button(t('승인하고 시작'), decide(true)), button(t('거절'), decide(false), 'secondary'))));
}

// ── the policies ────────────────────────────────────────────────────────────

/** A policy in short: what it lets a sandbox do. */
const lets = (p: Json): Child => [
  tag(p.network ? `${t('네트워크 켜짐')}${p.ports === 'any' ? '' : ` · ${p.ports.join(' ')}`}` : p.egress.length ? t('외부 접속 {names}', { names: p.egress.join(' ') }) : t('네트워크 꺼짐'), p.network ? 'warn' : ''),
  tag(p.image !== HOST ? t('컨테이너 {image}', { image: p.image }) : p.commands.includes('*') ? t('명령 전부') : t('명령 {n}개', { n: p.commands.length })), p.exec_work && tag(t('빌드 실행'), 'warn'),
  p.mounts.length > 0 && tag(t('마운트 {n}개', { n: p.mounts.length })), tag(`${num(p.timeout)}s · ${num(p.memory_mb)} MB`)];

const written = (r: Json | null): Child => !!r && h('span', { class: 'muted small' }, `v${r.version ?? '-'} · ${who(r.changed_by ?? r.author)} · ${when(r.changed)}`);

export async function policies(): Promise<void> {
  title(t('정책'));
  const d = await channel.get('/policies');
  replace(main(), pageHead(t('정책'), undefined, VIEWS()),
    meta(t('정책이 곧 샌드박스입니다'), ' ', help(t('이미지나 보이는 명령, 네트워크, 마운트, 한도를 정책 하나가 정합니다. 한 번 허용하면 그 안의 스크립트와 실행은 다시 묻지 않습니다.'))),
    section(t('정책 ({n})', { n: d.policies.length }), h('p', { class: 'actions' }, link('/approvals/new-policy', t('새 정책'))),
      d.policies.map((p: Json) => h('div', { class: 'item' },
        h('div', { class: 'item-head' }, link(policyHref(p.name), h('b', null, p.name)), lets(p), p.record?.state !== 'active' && p.record && stateTag(STATE, p.record.state), written(p.record)),
        p.description && h('p', { class: 'small muted' }, p.description)))));
}

/** A policy: its form, where its mounts stand, what runs under it, and what may be done with its record. */
export async function policy(name = ''): Promise<void> {
  const fresh = !name;  // a new one: its page is an address of its own, so a policy may have any name
  const list = fresh ? await channel.get('/policies') : null;
  const p: Json = fresh ? { name: '', description: '', ...list.base, mounts: [], offered: list.offered, used_by: [], actions: [], record: null }
    : await channel.get(`/policies/${seg(name)}`);
  title(fresh ? t('새 정책') : p.name);

  let dirty = false;
  const saved = h('span', { class: 'muted small', role: 'status' });
  const changed = () => { dirty = true; replace(saved, t('저장하지 않은 변경이 있습니다')); };
  const field = (key: string, v: Json, attrs: Record<string, unknown> = {}) => h('input', { name: key, value: v ?? '', oninput: changed, ...attrs });
  const box = (key: string, on: boolean, label: Child, hint?: string) =>
    h('label', { class: 'switch' }, h('input', { type: 'checkbox', name: key, checked: on, onchange: changed }), label, hint && help(hint));

  // the mounts: a row each — the person's directory, where the sandbox sees it, whether it may write there
  const rows = h('div', { class: 'mount-rows' });
  const offered = `offered-${p.name || 'new'}`;
  const row = (m: Json = {}): HTMLElement => {
    const el = h('div', { class: 'mount-row' },
      h('input', { name: 'source', value: m.source ?? '', list: offered, placeholder: t('내 폴더 (/data/…)'), 'aria-label': t('원본 경로'), spellcheck: 'false', oninput: changed }),
      h('span', { class: 'muted', 'aria-hidden': 'true' }, '→'),
      h('input', { name: 'target', value: m.target ?? '', placeholder: '/Workspace', 'aria-label': t('샌드박스 안의 경로'), spellcheck: 'false', oninput: changed }),
      h('label', { class: 'switch' }, h('input', { type: 'checkbox', name: 'rw', checked: m.rw === true, onchange: changed }), t('쓰기')),
      h('span', { class: 'mount-stands small' }, m.status === 'ok' ? link(`/agents/files/${m.place}`, t('파일 보기')) : m.status === 'pending' ? tag(t('준비 중'), 'warn')
        : m.status ? [tag(t('안 됨'), 'bad'), ' ', m.reason] : null),
      button('✕', () => { el.remove(); changed(); }, 'link'));
    el.lastElementChild!.setAttribute('aria-label', t('이 마운트 빼기'));
    return el;
  };
  replace(rows, p.mounts.map(row));
  const roots: Json[] = p.offered.roots;

  // what the sandbox stands on: the host's userland, with the commands it shows of it and its network, or an image,
  // whose own commands are what there is and whose network is its own — and the layers built on the same
  const { images, egress } = p.offered as { images: string[]; egress: string[] };
  const image = h('select', { name: 'image', onchange: () => { changed(); stand(); } }, [HOST, ...new Set([...images, ...(p.image === HOST ? [] : [p.image])])]
    .map(x => h('option', { value: x, selected: x === p.image }, x === HOST ? t('없음 (호스트의 명령을 빌려 씀)') : x)));
  const picks = (legend: string, name: string, of: [value: string, on: boolean][]) => of.length > 0 && h('fieldset', { class: 'name-set' }, h('legend', null, legend),
    of.map(([v, on]) => h('label', { class: 'check' }, h('input', { type: 'checkbox', name, value: v, checked: on, onchange: changed }), ' ', name === 'layer' ? layerRef(v) : link(recordHref(name, v), v))));
  const layersOn = (base: string) => {
    const pinned: string[] = base === p.image ? p.layers : [];  // a layer keeps the build the policy pinned
    const rest: string[] = p.offered.layers.filter((x: Json) => x.image === base && !pinned.some(y => y.split('@')[0] === x.name)).map((x: Json) => x.name);
    return picks(t('레이어'), 'layer', [...pinned, ...rest].map(x => [x, pinned.includes(x)]));
  };
  const hostOnly = [
    h('label', null, t('명령'), ' ', h('span', { class: 'muted small' }, t('공백으로 구분, * 는 모든 명령')), h('textarea', { name: 'commands', rows: 3, spellcheck: 'false', oninput: changed }, p.commands.join(' '))),
    h('div', { class: 'cols' }, box('network', p.network, t('네트워크 허용'), t('호스트의 네트워크를 통째로 씁니다. 끄면 아래의 외부 접속으로만 나갑니다.')), h('label', null, t('포트'), ' ', h('span', { class: 'muted small' }, t('공백으로 구분, any 는 전부')), field('ports', p.ports === 'any' ? 'any' : p.ports.join(' '))))];
  const onHost = h('div', { class: 'fields-if' }), layerBox = h('div', { class: 'fields-if' });
  const stand = () => { replace(onHost, image.value === HOST ? hostOnly : null); replace(layerBox, layersOn(image.value)); };
  stand();

  const f = form({ class: 'policy-form' }, async (el, b) => {
    const text = (k: string) => (el.elements.namedItem(k) as HTMLInputElement).value;
    const on = (k: string) => (el.elements.namedItem(k) as HTMLInputElement).checked;
    const to = fresh ? text('name').trim() : p.name;
    const picked = (k: string) => [...el.querySelectorAll<HTMLInputElement>(`input[name=${k}]:checked`)].map(x => x.value);
    const body = { description: text('description'), image: image.value, exec_work: on('exec_work'), egress: picked('egress'), layers: picked('layer'),
      ...(image.value === HOST ? { commands: text('commands'), network: on('network'), ports: text('ports').trim() || 'any' } : { network: false }),
      mounts: [...rows.children].map(x => ({ source: x.querySelector<HTMLInputElement>('[name=source]')!.value, target: x.querySelector<HTMLInputElement>('[name=target]')!.value, rw: x.querySelector<HTMLInputElement>('[name=rw]')!.checked })),
      ...Object.fromEntries(LIMIT.map(([k]) => [k, text(k)])) };
    if (!await act(b, () => channel.put(`/policies/${seg(to)}`, body))) return;
    dirty = false;
    if (fresh) { go(policyHref(to)); return; }
    await policy(to);
    replace(main().querySelector('.policy-form [role=status]')!, t('저장함'));
  },
    h('div', { class: 'cols' },
      fresh && h('label', null, t('이름'), field('name', '', { required: true, pattern: '[a-z0-9][a-z0-9._\\-]*', maxlength: 64 })),
      h('label', null, t('설명'), field('description', p.description))),
    h('label', null, t('이미지'), ' ', help(t('고르면 샌드박스가 그 이미지의 컨테이너가 됩니다: 이미지에 있는 명령을 모두 쓰고, 네트워크는 외부 접속으로만 나갑니다. 이미지는 서버의 관리자가 들입니다.')), image),
    onHost,
    picks(t('외부 접속'), 'egress', [...new Set<string>([...egress, ...p.egress])].map(x => [x, p.egress.includes(x)])),
    box('exec_work', p.exec_work, t('빌드 결과 실행 허용'), t('/work·/tmp에서 만든 실행 파일(컴파일 결과, 빌드 도구)을 실행할 수 있게 합니다. 끄면 인터프리터로만 실행됩니다. 이미지 위에서는 루트 전체에 쓸 수 있게 되고, 쓴 것은 실행이 끝나면 버려집니다.')),
    layerBox,
    h('fieldset', null, h('legend', null, t('마운트')),
      p.offered.error ? h('p', { class: 'reason' }, p.offered.error) : !roots.length ? h('p', { class: 'small muted' }, t('이 서버는 마운트를 허용하지 않습니다'))
        : h('p', { class: 'small muted' }, t('고를 수 있는 곳:'), ' ', roots.map((r, i) => [i > 0 && ', ', h('code', null, r.path), r.ro && ` (${t('읽기 전용')})`])),
      h('datalist', { id: offered }, roots.map(r => h('option', { value: r.path }))),
      rows, button(t('마운트 더하기'), () => { rows.append(row()); (rows.lastElementChild!.querySelector('input') as HTMLInputElement).focus(); }, 'secondary')),
    h('fieldset', null, h('legend', null, t('한도')), h('div', { class: 'fields' }, LIMIT.map(([k, label]) => h('label', null, t(label), field(k, p[k], { inputmode: 'decimal' }))))),
    h('div', { class: 'actions' }, h('button', null, fresh ? t('만들기') : t('저장')), saved));
  watchDraft(f, () => dirty);

  replace(main(), pageHead(fresh ? t('새 정책') : p.name, undefined, VIEWS()),
    !fresh && meta(link('/approvals/policies', t('정책')), ' · ', p.record && stateTag(STATE, p.record.state), ' ', written(p.record), ' ',
      p.record && menuButton(() => recordMenu('policy', p.name, p.actions, () => void policy(p.name)), t('{name} 의 메뉴', { name: p.name }))),
    section('', f),
    p.used_by.length > 0 && section(t('이 정책을 쓰는 것 ({n})', { n: p.used_by.length }), usedBy(p.used_by)),
    !fresh && p.record && section(t('기록'), h('p', { class: 'actions' }, link(`/approvals/records/policy/${seg(p.name)}`, t('버전과 이력')))));
}

const usedBy = (list: Json[]): HTMLElement => h('ul', { class: 'plain used-by' }, list.map(u => h('li', null, link(recordHref(u.kind, u.name), u.name), ' ', h('span', { class: 'muted small' }, kindWord(u.kind)))));

// ── the records ─────────────────────────────────────────────────────────────

/** What may be done with a record, as its menu: each asks what it needs, then the page is drawn again. */
function recordMenu(kind: string, name: string, actions: string[], redraw: (to?: string) => void): MenuSection[] {
  const send = async (body: Json): Promise<void> => {
    const d = await channel.post(`/records/${seg(kind)}/${seg(name)}`, body);
    redraw(body.new);
    flash('ok', d.said);
  };
  const ask = async (heading: string, why: string, label: string, opts: { required?: boolean; ok: string; danger?: boolean; extra?: HTMLElement; pattern?: string }): Promise<string | null> => {
    const input = h('input', { type: 'text', required: opts.required ?? false, pattern: opts.pattern, maxlength: opts.pattern ? 64 : null, autofocus: true });
    return await dialog(heading, h('div', { class: 'fields' }, h('p', null, why), h('label', null, label, input), opts.extra), { ok: opts.ok, danger: opts.danger }) ? input.value.trim() : null;
  };
  const items: Record<string, MenuItem> = {
    rename: { label: t('이름 바꾸기…'), run: async () => {
      const move = h('input', { type: 'checkbox', checked: true });
      const q = await ask(t('이름 바꾸기'), t('옛 이름은 새 이름을 가리키다 은퇴합니다'), t('새 이름'), { required: true, ok: t('바꾸기'), pattern: '[a-z0-9][a-z0-9._\\-]*',
        extra: kind === 'policy' ? h('label', { class: 'check' }, move, ' ', t('이 정책을 쓰는 스크립트도 옮기기')) : undefined });
      if (q) await send({ action: 'rename', new: q, move: move.checked });
    } },
    review: { label: t('지금 점검'), detail: t('기한을 기다리지 않고'), run: () => send({ action: 'review' }) },
    deprecate: { label: t('폐기 예정으로…'), run: async () => {
      const q = await ask(t('폐기 예정으로'), t('유예 기간 동안 경고와 함께 동작합니다'), t('사유'), { required: true, ok: t('폐기 예정으로') });
      if (q) await send({ action: 'deprecate', why: q });
    } },
    restore: { label: t('복원'), detail: t('마지막으로 쓰던 버전'), run: () => send({ action: 'restore' }) },
    remove: { label: t('제거…'), danger: true, run: async () => {
      const q = await ask(t('제거'), t('바로 은퇴합니다. 이력은 남고 복원할 수 있습니다'), t('사유 (선택)'), { ok: t('제거'), danger: true });
      if (q !== null) await send({ action: 'remove', why: q });
    } },
  };
  return [{ title: `${kindWord(kind)} ${name}`, items: ['restore', 'rename', 'review', 'deprecate', 'remove'].filter(a => actions.includes(a)).map(a => items[a]) }];
}

export async function records(): Promise<void> {
  title(t('기능 기록'));
  const all: Json[] = (await channel.get('/records')).records;
  const q = new URLSearchParams(location.search);
  let kind = q.get('kind') ?? '';
  const RETIRED = 'retired';
  const live = all.filter(r => r.state !== RETIRED);
  const kinds = [...Object.keys(KIND), ...new Set(all.map(r => r.kind as string))].filter((k, i, a) => a.indexOf(k) === i && live.some(r => r.kind === k));
  const search = h('input', { type: 'search', value: q.get('q') ?? '', placeholder: t('기록 찾기'), 'aria-label': t('기록 찾기'), oninput: () => draw() });
  const body = h('div');
  function draw(): void {
    const s = search.value.trim().toLowerCase();
    const p = new URLSearchParams();
    if (s) p.set('q', search.value);
    if (kind) p.set('kind', kind);
    history.replaceState(null, '', location.pathname + (p.toString() ? `?${p}` : ''));
    const list = all.filter(r => (kind === RETIRED ? r.state === RETIRED : r.state !== RETIRED && (!kind || r.kind === kind)) && (!s || `${r.name} ${r.description}`.toLowerCase().includes(s)));
    replace(body, list.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'records' },
      h('thead', null, h('tr', null, [t('이름'), t('종류'), t('상태'), t('마지막 수정'), t('다음')].map(x => h('th', null, x)))),
      h('tbody', null, list.map(r => h('tr', null,
        h('td', { class: 'wrap' }, link(recordHref(r.kind, r.name), h('b', null, r.name)), r.description && h('div', { class: 'small muted rec-desc' }, r.description), r.reason && h('div', { class: 'small rec-why' }, r.reason)),
        h('td', null, kindWord(r.kind)), h('td', null, stateTag(STATE, r.state), r.pending && link('/approvals', tag(t('v{version} 승인 대기', { version: r.pending }), 'warn'))),
        h('td', { class: 'small' }, `v${r.version ?? '-'} · ${who(r.changed_by ?? r.author)} · ${when(r.changed)}`),
        h('td', { class: 'small muted' }, r.replaced_by ? link(recordHref(r.kind, r.replaced_by), t('대체: {name}', { name: r.replaced_by })) : r.retire_at ? `${r.state === RETIRED ? t('은퇴') : t('은퇴 예정')} ${when(r.retire_at)}`
          : r.review_after ? `${t('검토')} ${when(r.review_after)}` : '')))))) : empty(t('찾는 기록이 없습니다.')));
  }
  replace(main(), pageHead(t('기능 기록'), undefined, VIEWS()),
    meta(t('모델과 내가 만든 정책 · 스크립트 · 레이어 …'), ' ', help(t('각 기록은 버전이 남고, 검토 기한이 지나면 스스로 점검해 갱신되거나 폐기 예정이 됩니다.'))),
    section('', search, choice([['', t('전체 {n}', { n: live.length })], ...kinds.map(k => [k, `${kindWord(k)} ${live.filter(r => r.kind === k).length}`] as [string, string]),
      ...(all.length > live.length ? [[RETIRED, t('은퇴 {n}', { n: all.length - live.length })] as [string, string]] : [])], kind, v => { kind = v; draw(); }, { 'aria-label': t('종류') }), body));
  draw();
}

export async function record(kind: string, name: string): Promise<void> {
  const r = await channel.get(`/records/${seg(kind)}/${seg(name)}`);
  title(r.name);
  const redraw = (to?: string) => { if (to) go(`/approvals/records/${seg(kind)}/${seg(to)}`); else void record(kind, name); };
  const spec = h('textarea', { name: 'spec', rows: 8, spellcheck: 'false' }, JSON.stringify(r.spec, null, 1));
  const text = h('textarea', { name: 'body', rows: 14, spellcheck: 'false' }, r.body);
  const note = h('input', { name: 'note', placeholder: t('무엇을 왜 바꿨는지') });
  replace(main(), pageHead(r.name, undefined, VIEWS()),
    meta(link(`/approvals/records?kind=${seg(kind)}`, kindWord(kind)), ' · ', stateTag(STATE, r.state), ' ', h('span', { class: 'muted small' }, `v${r.version ?? '-'} · `, t('만든 이 {author}', { author: who(r.author) }),
      r.review_after && ` · ${t('검토')} ${when(r.review_after)}`, r.retire_at && ` · ${r.state === 'retired' ? t('은퇴') : t('은퇴 예정')} ${when(r.retire_at)}`), ' ',
      r.actions.length > 0 && menuButton(() => recordMenu(kind, name, r.actions, redraw), t('{name} 의 메뉴', { name: r.name }))),
    r.pending && h('p', { class: 'flash' }, t('v{version} 이 승인을 기다립니다.', { version: r.pending }), ' ', link('/approvals', t('승인 화면으로'))),
    (r.reason || r.replaced_by) && h('p', { class: 'flash' }, r.reason, r.replaced_by && [' ', link(recordHref(kind, r.replaced_by), t('대체: {name}', { name: r.replaced_by }))]),
    r.description && h('p', { class: 'record-about' }, r.description),
    section(t('설정'), fields(r.spec), kind === 'policy' && r.state !== 'retired' && h('p', { class: 'actions' }, link(policyHref(name), t('정책 폼에서 고치기')))),
    r.has_body && r.body && section(t('본문'), h('pre', null, r.body)),
    r.used_by.length > 0 && section(t('이것을 쓰는 것 ({n})', { n: r.used_by.length }), usedBy(r.used_by)),
    section(t('이력 ({n})', { n: r.history.length }), h('ol', { class: 'history' }, r.history.map((x: Json) => h('li', null, h('b', null, `v${x.version}`), ' ',
      h('span', { class: 'muted' }, `${who(x.author)} · ${when(x.created)}`), x.note && ` — ${x.note}`)))),
    r.actions.includes('edit') && section('', h('details', { class: 'edit' }, h('summary', null, t('새 버전으로 고치기')), form({}, async (_f, b) => {
      const done = await act(b, async () => {
        let s: Json;
        try { s = JSON.parse(spec.value || '{}'); } catch (e) { throw new Error(t('설정이 올바른 JSON이 아닙니다: {error}', { error: message(e) })); }
        return channel.post(`/records/${seg(kind)}/${seg(name)}`, { action: 'edit', spec: s, ...(r.has_body ? { body: text.value } : {}), note: note.value });
      });
      if (done) redraw();
    }, h('label', null, t('설정 (JSON)'), spec), r.has_body && h('label', null, t('본문'), text), h('label', null, t('메모'), note), h('div', { class: 'actions' }, h('button', null, t('새 버전 저장')))))));
}

// ── the jobs ────────────────────────────────────────────────────────────────

/** How long a job took, or has been running. */
const took = (j: Json, now = Date.now() / 1000): string => {
  if (!j.started) return '';
  const s = Math.max(0, (j.ended ?? now) - j.started);
  return s < 60 ? `${s.toFixed(s < 10 ? 1 : 0)}s` : s < 3600 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s` : `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;
};

export async function jobs(): Promise<void> {
  title(t('작업'));
  const list: Json[] = (await channel.get('/jobs?limit=100')).jobs;
  replace(main(), pageHead(t('작업'), undefined, VIEWS()), meta(t('샌드박스에서 돈 마지막 {n}개', { n: list.length })),
    section('', list.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'jobs' },
      h('thead', null, h('tr', null, [t('스크립트'), t('상태'), t('시작'), t('걸린 시간'), t('종료 코드'), t('정책')].map(x => h('th', null, x)))),
      h('tbody', null, list.map(j => {
        const args = j.args.join(' ');
        return h('tr', null,
          h('td', { class: 'wrap' }, link(jobHref(j.id), h('b', null, j.script ?? j.id)), args && h('div', { class: 'small muted' }, h('span', { class: 'clip' }, args.slice(0, 300)))),
          h('td', null, stateTag(JOB, j.state), j.verdict && tag(j.verdict.passed ? t('통과') : t('불통과'), j.verdict.passed ? 'ok' : 'bad')),
          h('td', { class: 'small' }, when(j.started ?? j.submitted)), h('td', { class: 'num small' }, took(j)), h('td', { class: 'num' }, j.exit === null || j.exit === undefined ? '' : String(j.exit)),
          h('td', null, j.policy ? link(policyHref(j.policy), j.policy) : ''));
      })))) : empty(t('아직 실행한 작업이 없습니다.'))));
}

let poll = 0;

/** A job in full: what it ran, under what, how it ended and what it said; drawn again while it runs. */
export async function job(id: string): Promise<void> {
  window.clearTimeout(poll);
  const j = await channel.get(`/jobs/${seg(id)}`);
  const live = j.state === 'queued' || j.state === 'running';
  title(j.script ?? j.id);
  const out = (label: string, which: 'stdout' | 'stderr') => !!j[which] && section(label,
    j.cut[which] > 0 && h('p', { class: 'small muted' }, t('앞의 {size} 는 줄였습니다.', { size: size(j.cut[which]) })), h('pre', { class: 'wrap' }, j[which]));
  replace(main(), pageHead(j.script ?? j.id, undefined, VIEWS()),
    meta(h('code', null, j.id), ' ', stateTag(JOB, j.state), j.verdict && tag(j.verdict.passed ? t('통과') : t('불통과'), j.verdict.passed ? 'ok' : 'bad')),
    section(t('실행'), h('dl', null,
      j.record && [h('dt', null, t('스크립트')), h('dd', null, link(recordHref(j.record.kind, j.record.name), j.record.name))],
      j.args.length > 0 && [h('dt', null, t('인자')), h('dd', null, h('code', null, j.args.join(' ')))],
      j.policy && [h('dt', null, t('정책')), h('dd', null, link(policyHref(j.policy), j.policy))],
      h('dt', null, t('시작')), h('dd', null, j.started ? when(j.started) : t('아직 시작하지 않았습니다.'), j.started && ` · ${took(j, j.now)}`),
      j.exit !== null && j.exit !== undefined && [h('dt', null, t('종료 코드')), h('dd', null, String(j.exit))],
      j.verdict && [h('dt', null, t('통과 조건')), h('dd', null, h('code', null, j.verdict.condition))],
      j.awaited_by.length > 0 && [h('dt', null, t('기다리는 계획')), h('dd', null, j.awaited_by.map((p: Json) => h('div', null, link(`/handbook/tree?id=${seg(p.id)}`, p.text.slice(0, 120)))))]),
      live && h('div', { class: 'actions' }, button(t('취소'), async () => { await channel.post(`/jobs/${seg(id)}/cancel`); await job(id); }, 'secondary'))),
    j.why && h('p', { class: 'flash error' }, j.why),
    j.values && Object.keys(j.values).length > 0 && section(t('값'), fields(j.values)),
    out(t('출력'), 'stdout'), out(t('오류 출력'), 'stderr'),
    !live && !j.stdout && !j.stderr && section('', empty(t('남긴 출력이 없습니다.'))));
  const here = location.pathname;
  if (live) poll = window.setTimeout(() => { if (location.pathname === here) void job(id); }, 3000);
}
