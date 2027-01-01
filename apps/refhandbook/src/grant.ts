// What a run is given besides its blocks (a preset, a run): the limits, the pruning levels, the sandbox
// policy and effort; and the parts a block's key, model and effort are picked with.

import { grip, h, help, link, sortable } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { n_, t } from './i18n';

export interface Key { ref: string; provider: string; label: string; format: string; models: string[];
                       models_listed: boolean; status: string; levels?: Record<string, string[]> }
export interface Options { roles: string[]; context: string[]; handoff: string[]; retention: string[];
                           efforts: string[]; effort_order: Record<string, string[]>; policies: string[]; defaults: Json; max_routes: number }

const ROLE = { lead: n_('리드'), worker: n_('워커'), verifier: n_('검증') } as Record<string, string>;
const LEVEL: Record<string, string> = {
  full: n_('전체'), trim: n_('오래된 출력 정리'), digest: n_('주기적 요약'), minimal: n_('최소'),
  refs: n_('id만'), all: n_('모두 보관'), verified: n_('검증된 것만'), exits: n_('결과만'), purge: n_('결과 외 지우기'),
};
const PROVIDER: Record<string, string> = { anthropic: 'Claude', openai: 'OpenAI', gemini: 'Gemini', custom: 'Custom' };
const LIMITS: [string, string][] = [['max_agents', n_('동시 에이전트')], ['max_spawns', n_('총 에이전트 수')],
  ['max_depth', n_('최대 깊이')], ['max_steps', n_('에이전트당 턴')], ['max_tokens', n_('토큰 한도 (0: 없음)')],
  ['max_cost', n_('비용 한도 USD (0: 없음)')]];
const OTHER = '__other__';
export const ANY = '*';  // a team block's helper_model: whichever of the flow's models its agent names

export const roleName = (r: string) => (ROLE[r] ? t(ROLE[r]) : r);
export const providerName = (p: string) => PROVIDER[p] ?? p;
/** What the agents a team block spawns run on, in a word (agents/flows.py `helpers`). */
export const helpersOn = (s: Json): string => !s.helper_model ? t('같은 모델') : s.helper_model === ANY ? t('에이전트가 고름') : s.helper_model;

/** A model of a key: the key's own list, or typed (when it lists none, or "직접 입력"). `set` hears each
 * change; a key that lists models starts on its first when nothing is chosen yet. */
export function modelPicker(listed: string[], value: string, set: (model: string) => void): HTMLElement {
  const custom = value !== '' && !listed.includes(value);
  const input = h('input', { value, placeholder: t('모델 이름'), class: custom || !listed.length ? '' : 'hidden',
                             oninput: (e: Event) => set((e.target as HTMLInputElement).value.trim()) });
  if (!listed.length) return input;  // nothing listed for this key: type it
  const sel = h('select', { onchange: (e: Event) => {
    const v = (e.target as HTMLSelectElement).value;
    if (v === OTHER) { input.classList.remove('hidden'); set(input.value.trim()); input.focus(); }
    else { input.classList.add('hidden'); set(v); }
  } },
    listed.map(m => h('option', { value: m, selected: m === value }, m)),
    h('option', { value: OTHER, selected: custom }, t('직접 입력…')));
  if (!value) set(listed[0]);
  return h('div', { class: 'model-pick' }, sel, input);
}

/** The level a model gets for the one set: the nearest it takes, in the order the server tries them; '' when it takes
 * none; null when what it takes is not known yet. */
export function levelSent(opts: Options, takes: string[] | undefined, want: string): string | null {
  return takes && want ? (opts.effort_order[want] ?? [want]).find(x => takes.includes(x)) ?? '' : null;
}

/** How hard an agent thinks: the levels its model takes (every level while they are not known) under the one that sets
 * nothing here. `run` is what applies then (null: this is the run's own). Under it, what the model gets where that is
 * not what is set. */
export function effortPicker(opts: Options, value: string, set: (level: string) => void, takes?: string[], run: string | null = null, name?: string): HTMLElement {
  const levels = opts.efforts.filter(e => e && (!takes || takes.includes(e) || e === value));
  const said = h('span', { class: 'muted small effort-sent' });
  const say = (v: string): void => {
    const want = v || run || '', gets = levelSent(opts, takes, want);
    said.textContent = gets === null || gets === want ? '' : gets ? t('이 모델이 받는 수준: {level}', { level: gets }) : t('이 모델은 사고 수준을 받지 않습니다');
  };
  const sel = h('select', { name, 'aria-label': t('사고 수준'), onchange: (e: Event) => { const v = (e.target as HTMLSelectElement).value; set(v); say(v); } },
    h('option', { value: '', selected: !value }, run === null ? t('기본값') : t('실행 설정대로 ({level})', { level: run || t('기본값') })),
    levels.map(e => h('option', { value: e, selected: e === value }, e)));
  say(value);
  return h('div', { class: 'effort-pick' }, sel, said);
}

export const keyLabel = (k: Key) => `${k.ref} (${providerName(k.provider)}${k.status !== 'ok' ? ', ' + k.status : ''})`;

/** The limits and levels a run is given (its blocks' keys and models are its routing), and a way to read
 * them back out of the form. `flow`: it has blocks, which are not counted among the agents it may spawn. */
export function grantForm(opts: Options, initial?: Json, flow = false):
    { el: HTMLElement; grant: () => Json; effort: () => string } {
  const g = { ...opts.defaults, ...(initial ?? {}) };
  const limitInputs = LIMITS.map(([k]) => h('input', { type: 'number', min: 0, step: 'any', name: k, value: g[k] ?? '' }));
  const level = (name: string, choices: string[]) =>
    h('select', { name }, choices.map(c => h('option', { value: c, selected: c === g[name] }, `${LEVEL[c] ? t(LEVEL[c]) : c} (${c})`)));
  const selects = {
    context: level('context', opts.context), handoff: level('handoff', opts.handoff),
    retention: level('retention', opts.retention),
    policy: h('select', { name: 'policy', required: true },
      // one that is no longer in force is said, not replaced by the first of the list: what a run may reach is chosen
      !opts.policies.includes(g.policy) && h('option', { value: '', selected: true, disabled: true }, t('{name} — 없음, 골라 주세요', { name: g.policy })),
      opts.policies.map(p => h('option', { value: p, selected: p === g.policy }, p))),
  };
  let effort: string = g.effort ?? '';
  const el = h('div', { class: 'grant' },
    h('h3', null, t('한도')),
    h('div', { class: 'fields' }, LIMITS.map(([k, label], i) => h('label', null, flow && k === 'max_spawns'
      ? [t('하위 에이전트 총 수'), ' ', help(t('팀 블록이 실행하는 동안 부를 수 있는 에이전트를 모두 센 수입니다. 블록의 에이전트는 여기 들지 않습니다. 블록마다 최대 반복만큼은 언제나 열립니다.'))]
      : t(label), limitInputs[i]))),
    h('h3', null, t('정리 · 실행 환경')),
    h('div', { class: 'fields' },
      h('label', null, t('문맥'), selects.context), h('label', null, t('전달'), selects.handoff),
      h('label', null, t('보관'), selects.retention),
      h('label', null, t('컨테이너'), ' ', h('span', { class: 'small' }, link('/sandbox', t('컨테이너 보기'))), selects.policy),
      h('label', null, t('사고 수준'), ' ', help(t('따로 정하지 않은 에이전트가 이 수준으로 생각합니다. 모델마다 받는 수준이 달라, 없는 수준은 그 모델이 받는 가장 가까운 수준으로 갑니다.')),
        effortPicker(opts, effort, v => { effort = v; }, undefined, null, 'effort'))));

  function grant(): Json {
    const out: Json = {};
    LIMITS.forEach(([k], i) => { if (limitInputs[i].value !== '') out[k] = Number(limitInputs[i].value); });
    for (const [k, sel] of Object.entries(selects)) out[k] = (sel as HTMLSelectElement).value;
    return { ...out, effort };
  }
  return { el, grant, effort: () => effort };
}

/** The routes of a run with no flow of its own: a key, a model of it, how hard its agents think and the roles it serves, in
 * order of preference, each carried to its turn by its grip (the first route of a role is where its agents start; the next
 * ones are where they go when a key is refused or a provider keeps failing). It starts from what was proposed — routes, or
 * a model (and a level) per role — else one route for every role. `run` is the level of a route that sets none. */
export function routesForm(keys: Key[], opts: Options, proposal: Json, run: () => string): { el: HTMLElement; routes: () => Json[]; draw: () => void } {
  const byRef = new Map(keys.map(k => [k.ref, k]));
  const list: { key: string; model: string; roles: Set<string>; effort: string }[] = [];
  const efforts = (proposal?.efforts ?? {}) as Record<string, string>;
  // A model that no key lists but that names a key or a provider ('anthropic') is not a model: the route goes to that key and
  // its first model, not to a model name the provider refuses when the run starts (run:8436a3ac: "anthropic 404: model: anthropic").
  const listing = (model: string): Key | undefined => keys.find(k => k.models.includes(model));
  const naming = (model: string): Key | undefined => listing(model) ? undefined : keys.find(k => [k.ref, k.provider, k.label].includes(model));
  if (Array.isArray(proposal?.routes) && proposal.routes.length) for (const r of proposal.routes) {
    const named = naming(r.model);
    list.push({ key: r.key || named?.ref || '', model: named ? '' : r.model, roles: new Set(r.roles), effort: r.effort ?? '' });
  }
  else for (const [role, model] of Object.entries((proposal?.roles ?? {}) as Record<string, string>)) {
    const named = naming(model), key = (listing(model) ?? named ?? keys[0])?.ref ?? '', chosen = named ? '' : model;
    const effort = efforts[role] ?? '', at = list.find(r => r.key === key && r.model === chosen && r.effort === effort);  // one row a model and a level
    if (at) at.roles.add(role);
    else list.push({ key, model: chosen, roles: new Set([role]), effort });
  }
  if (list.length && !list.some(r => r.roles.has('lead'))) list[0].roles.add('lead');
  if (!list.length) list.push({ key: keys[0]?.ref ?? '', model: keys[0]?.models[0] ?? '', roles: new Set(opts.roles), effort: '' });
  const rows = sortable(h('div', { class: 'route-rows' }), (from, to) => { list.splice(to, 0, ...list.splice(from, 1)); draw(); });
  const more = h('button', { type: 'button', class: 'secondary', onclick: () => { list.push({ key: keys[0]?.ref ?? '', model: '', roles: new Set(), effort: '' }); draw(); } }, t('경로 추가'));
  function draw(): void {
    rows.replaceChildren(...list.map((r, i) => h('div', { class: 'route-row' },
      h('span', { class: 'route-turn' }, list.length > 1 && grip(t('{n}번째 경로', { n: i + 1 })), h('span', { class: 'muted num' }, String(i + 1))),
      h('select', { 'aria-label': t('키'), onchange: (e: Event) => { r.key = (e.target as HTMLSelectElement).value; r.model = ''; draw(); } },
        !byRef.has(r.key) && h('option', { value: r.key, selected: true }, r.key || '-'), keys.map(k => h('option', { value: k.ref, selected: k.ref === r.key }, keyLabel(k)))),
      modelPicker(byRef.get(r.key)?.models ?? [], r.model, m => { if (m !== r.model) { r.model = m; if (rows.isConnected) draw(); } }),
      effortPicker(opts, r.effort, v => { r.effort = v; }, byRef.get(r.key)?.levels?.[r.model], run()),
      h('div', { class: 'route-roles' }, opts.roles.map(role => h('label', { class: 'check' },
        h('input', { type: 'checkbox', checked: r.roles.has(role), onchange: (e: Event) => { if ((e.target as HTMLInputElement).checked) r.roles.add(role); else r.roles.delete(role); } }), ' ', roleName(role)))),
      h('button', { type: 'button', class: 'link', 'aria-label': t('이 경로 빼기'), disabled: list.length < 2, onclick: () => { list.splice(i, 1); draw(); } }, t('빼기')))));
    more.hidden = list.length >= opts.max_routes;
  }
  draw();
  return { el: h('div', { class: 'grant' }, h('h3', null, t('라우팅'), ' ', help(t('역할마다 위에서부터 첫 경로로 시작하고, 키가 거부되거나 제공자가 계속 실패하면 같은 역할의 다음 경로로 넘어갑니다. 워커에는 싼 모델이나 낮은 사고 수준을 두면 비용이 줄어듭니다.'))), rows, more), draw,
    routes: () => list.map(r => ({ key: r.key, model: r.model, roles: [...r.roles], ...(r.effort ? { effort: r.effort } : {}) })) };
}
