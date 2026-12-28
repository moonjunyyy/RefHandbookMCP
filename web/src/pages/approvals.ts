// The approvals (/approvals…): the user's channel, where what a model proposes, asks for and may do is decided — over
// /approvals/api/v1 (refhandbook/agents/approvals.py). What waits is one page and is all it shows; the capability records
// have their own beside it, a list whose rows open the thing in full. The sandbox itself — its containers, images, units and
// jobs — is pages/sandbox.ts. The same parts as every page of the site: nothing here is drawn elsewhere.

import { act, agents, api, button, choice, empty, flashNext, form, go, h, help, link, main, message, menuButton, meta, pageHead, primaryLink, replace, section, tag, title, when } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { t } from '../i18n/refhandbook';
import { fields, historyHref, HOST, KIND, kindWord, recordHref, recordMenu, STATE, stateTag, usedBy, value, who } from '../lib/records';
import { flowView } from './flows';
import { grantForm, helpersOn, routesForm } from './grant';
import type { Key, Options } from './grant';

const channel = api('/approvals/api/v1');

const VIEWS = (): { href: string; label: string }[] => [
  { href: '/approvals', label: t('기다리는 것') }, { href: '/approvals/records', label: t('기능 기록') }];

const seg = encodeURIComponent;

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
  if (old) { go(recordHref('policy', decodeURIComponent(old[1]))); return; }
  title(t('승인'));
  const d = await channel.get('/overview');
  const grant = (g: Json) => waits(
    [link((g.current ? recordHref : historyHref)(g.kind, g.name), h('b', null, `${kindWord(g.kind)} ${g.name}`)), tag(g.current ? `v${g.current} → v${g.version}` : t('새 기록')),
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
      h('p', { class: 'actions' }, link('/sandbox', t('컨테이너 {n}개', { n: d.containers })), link('/approvals/records', t('기능 기록 {n}개', { n: d.records })))),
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
  const limits = grantForm(opts, r.proposal, !!r.flow);
  const routes = r.flow ? null : routesForm(keys, opts, r.proposal, () => limits.effort());
  limits.el.querySelector('select[name=effort]')?.addEventListener('change', () => routes?.draw());  // a route that sets none has the run's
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
      h('ol', null, r.flow.steps.map((s: Json) => h('li', null, h('b', null, s.title), ' ', h('span', { class: 'muted small' }, `${s.key} · ${s.model}`, s.effort && ` · ${t('사고 수준')} ${s.effort}`,
          s.team && ` · ${t('팀')} · ${t('하위 에이전트')} ${helpersOn(s)}`, s.team && s.helper_effort && ` · ${t('사고 수준')} ${s.helper_effort}`),
        h('div', { class: 'small' }, s.command))))),
    !keys.length ? section('', h('p', { class: 'flash error' }, t('먼저 API 키를 등록하세요.'), ' ', link('/agents/keys', t('API 키'))), h('p', { class: 'actions' }, button(t('거절'), decide(false), 'secondary')))
      : section([t('실행 승인'), help(t('모델이 제안한 값으로 채워져 있습니다. 키·모델·한도를 정해 승인하면 시작합니다.'))],
          routes?.el, limits.el,
          r.unbounded.length > 0 && h('p', { class: 'small muted' }, t('Gemini 키({keys})로 도는 경로는 사고를 한도로 제한할 수 없습니다.', { keys: r.unbounded.join(', ') })),
          h('div', { class: 'actions' }, button(t('승인하고 시작'), decide(true)), button(t('거절'), decide(false), 'secondary'))));
}

// ── the records ─────────────────────────────────────────────────────────────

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
        h('td', { class: 'wrap' }, link((r.state === 'active' || r.state === 'deprecated' ? recordHref : historyHref)(r.kind, r.name), h('b', null, r.name)), r.description && h('div', { class: 'small muted rec-desc' }, r.description), r.reason && h('div', { class: 'small rec-why' }, r.reason)),
        h('td', null, kindWord(r.kind)), h('td', null, stateTag(STATE, r.state), r.pending && link('/approvals', tag(t('v{version} 승인 대기', { version: r.pending }), 'warn'))),
        h('td', { class: 'small' }, `v${r.version ?? '-'} · ${who(r.changed_by ?? r.author)} · ${when(r.changed)}`),
        h('td', { class: 'small muted' }, r.replaced_by ? link(recordHref(r.kind, r.replaced_by), t('대체: {name}', { name: r.replaced_by })) : r.retire_at ? `${r.state === RETIRED ? t('은퇴') : t('은퇴 예정')} ${when(r.retire_at)}`
          : r.review_after ? `${t('검토')} ${when(r.review_after)}` : '')))))) : empty(t('찾는 기록이 없습니다.')));
  }
  replace(main(), pageHead(t('기능 기록'), undefined, VIEWS()),
    meta(t('모델과 내가 만든 컨테이너 · 기능 단위 · 스크립트 …'), ' ', help(t('각 기록은 버전이 남고, 검토 기한이 지나면 스스로 점검해 갱신되거나 폐기 예정이 됩니다.'))),
    section('', search, choice([['', t('전체 {n}', { n: live.length })], ...kinds.map(k => [k, `${kindWord(k)} ${live.filter(r => r.kind === k).length}`] as [string, string]),
      ...(all.length > live.length ? [[RETIRED, t('은퇴 {n}', { n: all.length - live.length })] as [string, string]] : [])], kind, v => { kind = v; draw(); }, { 'aria-label': t('종류') }), body));
  draw();
}

export async function record(kind: string, name: string): Promise<void> {
  const r = await channel.get(`/records/${seg(kind)}/${seg(name)}`);
  title(r.name);
  const redraw = (to?: string) => { if (to) go(historyHref(kind, to)); else void record(kind, name); };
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
    section(t('설정'), fields(r.spec), recordHref(kind, name) !== historyHref(kind, name) && r.state !== 'retired' && h('p', { class: 'actions' }, link(recordHref(kind, name), t('{kind}의 페이지에서 고치기', { kind: kindWord(kind) })))),
    r.has_body && r.body && section(t('본문'), h('pre', null, r.body)),
    r.used_by.length > 0 && section(t('이것을 쓰는 것 ({n})', { n: r.used_by.length }), usedBy(r.used_by)),
    section(t('이력 ({n})', { n: r.history.length }), h('ol', { class: 'history' }, r.history.map((x: Json) => h('li', null, h('b', null, `v${x.version}`), ' ',
      h('span', { class: 'muted' }, `${who(x.author)} · ${when(x.created)}`), x.note && ` — ${x.note}`)))),
    r.actions.includes('edit') && kind !== 'layer' && section('', h('details', { class: 'edit' }, h('summary', null, t('새 버전으로 고치기')), form({}, async (_f, b) => {
      const done = await act(b, async () => {
        let s: Json;
        try { s = JSON.parse(spec.value || '{}'); } catch (e) { throw new Error(t('설정이 올바른 JSON이 아닙니다: {error}', { error: message(e) })); }
        return channel.post(`/records/${seg(kind)}/${seg(name)}`, { action: 'edit', spec: s, ...(r.has_body ? { body: text.value } : {}), note: note.value });
      });
      if (done) redraw();
    }, h('label', null, t('설정 (JSON)'), spec), r.has_body && h('label', null, t('본문'), text), h('label', null, t('메모'), note), h('div', { class: 'actions' }, h('button', null, t('새 버전 저장')))))));
}
