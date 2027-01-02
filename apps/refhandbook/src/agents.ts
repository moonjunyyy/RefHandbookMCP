// The agents' pages over /agents/api/v1: runs (start one from a preset, follow one), API keys, the
// workspace's files (the presets, each a flow, are flows.ts's). Approving a run the model asked for is the approval page's.

import { act, agents, clock, dialog, empty, flashNext, form, go, h, link, main, menuButton, meta, newLink, num, pageHead, replace, section, tag, title, values, when } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { n_, t } from './i18n';
import { flowProgress, flowView, presetItem, stateWord } from './flows';
import { Key, providerName, roleName } from './grant';
import { folderPage, pathHere, placesOf } from '/apps/site/shared/1/folder.js';
import { here as intoView, keyRef, policyRef, presetRef, sandboxPathRef } from './lib/refs';
import { byDay, roomNotes } from './sandbox';

const PHASE: Record<string, [string, string]> = {
  requested: [n_('승인 대기'), 'warn'], approved: [n_('시작 대기'), ''], running: [n_('실행 중'), 'ok'], done: [n_('완료'), 'ok'],
  cancelled: [n_('취소됨'), 'bad'], failed: [n_('실패'), 'bad'],
};
const phase = (p: string) => tag(PHASE[p] ? t(PHASE[p][0]) : p, PHASE[p]?.[1] ?? '');

// ── runs ────────────────────────────────────────────────────────────────

/** The runs: the presets to start one from (each with an input), a new one, and every run so far. */
export async function runs(): Promise<void> {
  const [keys, list, presets] = await Promise.all([agents.get('/keys') as Promise<Key[]>, agents.get('/runs') as Promise<Json[]>,
    agents.get('/presets') as Promise<Json[]>]);
  const waiting = list.filter(r => r.phase === 'requested').length;
  const mine = new Set(keys.map(k => k.ref));
  replace(main(),
    pageHead(t('에이전트 실행')),
    !keys.length && h('p', { class: 'flash error' }, t('실행하려면 먼저 API 키를 등록하세요.'), ' ', link('/agents/keys', t('API 키 등록'))),
    waiting > 0 && h('p', { class: 'flash' }, t('승인을 기다리는 요청이 {n}건 있습니다.', { n: waiting }), ' ', link('/approvals', t('승인 화면으로'))),
    section({ name: t('새 실행'), tools: [link('/agents/presets', t('프리셋 보기')), newLink('/agents/presets/new', t('새로 만들어 실행'))] },
      presets.length ? presets.map(p => presetItem(p, mine))
        : empty(t('저장한 프리셋이 없습니다. 새로 만들어 실행하고, 이름을 적어 두면 여기서 바로 다시 씁니다.'))),
    section({ name: t('실행'), n: list.length }, list.length ? h('div', { class: 'table-wrap' }, h('table', null,
      h('thead', null, h('tr', null, [t('실행'), t('상태'), t('에이전트'), t('토큰'), t('요청'), t('시작'), ''].map(x => h('th', x ? null : { class: 'actions' }, x)))),
      byDay(list.map(r => h('tr', null,
        h('td', { class: 'wrap' }, link(`/agents/runs/${r.id}`, r.title || r.id),
          r.preset && [' · ', link(`/agents/presets/${r.preset}`, h('span', { class: 'muted small' }, r.preset))]),
        h('td', null, phase(r.phase)), h('td', { class: 'num' }, String(r.agents)), h('td', { class: 'num' }, num(r.tokens)),
        h('td', null, r.requested_by === 'model' ? 'Claude' : t('나')), h('td', null, when(r.requested)),
        h('td', { class: 'actions' }, r.phase === 'requested' ? link(`/approvals/runs/${encodeURIComponent(r.id)}`, t('승인하기'))
          : link(`/agents/presets/new?from=${encodeURIComponent(r.id)}`, t('다시'))))), list.map(r => r.requested)))) : empty(t('아직 실행이 없습니다.'))));
}

/** What a usage cost, and the calls no price counted (each after ' · '); '' when neither. */
function spent(u: Json): string {
  const out: string[] = [];
  if (u.usd_micro) out.push(t('비용 {cost}', { cost: `$${(u.usd_micro / 1e6).toFixed(4)}` }));
  if (u.unpriced) out.push(t('가격 모름 {n}턴', { n: u.unpriced }));
  return out.map(x => ` · ${x}`).join('');
}

/** How hard an agent thinks: the level its model got, after the one that was set where the two differ. */
function thinks(n: Json): string {
  if (n.effort === null || n.effort === undefined) return '';
  const got = n.effort || t('받지 않음');
  return ` · ${t('사고 수준')} ${n.asked && n.asked !== n.effort ? `${n.asked} → ${got}` : got}`;
}

// what is unfolded on a run's page and what was read for it: the page is drawn again as the run goes on
const unfolded = new Set<string>(), whole = new Map<string, Json>();

/** A line that opens to the rest of it, and stays open as the page is drawn again. */
function fold(key: string, line: Child, rest: () => Child | Promise<Child>): HTMLElement {
  const body = h('div', { class: 'told' });
  const fill = async (): Promise<void> => {
    try { replace(body, await rest()); } catch (e) { replace(body, h('p', { class: 'small' }, e instanceof Error ? e.message : String(e))); }
  };
  const d = h('details', { class: 'told-of', open: unfolded.has(key) }, h('summary', null, line), body);
  d.addEventListener('toggle', () => { if (d.open) { unfolded.add(key); if (!body.hasChildNodes()) void fill(); } else unfolded.delete(key); });
  if (d.open) void fill();
  return d;
}

const hour = (ts: number): string => clock(new Date(ts * 1000));

/** What an agent handed in when it ended: its first line, and the whole of it when opened. */
function handedIn(run: string, n: Json, who: Map<string, string>): Child {
  const p = n.handed;
  if (!p) return null;
  const line = [h('b', null, p.outcome === 'partial' ? t('일부 제출') : p.outcome === 'failed' ? t('실패 보고') : p.outcome === 'cancelled' ? t('취소됨') : t('제출')), ' ', p.text];
  if (!p.more) return h('p', { class: 'small' }, line);
  return fold(`${run}/${p.id}`, line, async () => {
    const got = whole.get(`${run}/${p.id}`) ?? await agents.get(`/runs/${encodeURIComponent(run)}/handed/${p.id}`) as Json;
    whole.set(`${run}/${p.id}`, got);
    return [h('pre', { class: 'wrap' }, got.text), (got.notes as Json[]).map(x => noteLine(x, who))];
  });
}

/** The agents, each under the one that called it, in the order they began: when each worked and what it handed in. A
 * flow's blocks stand on the first level (the conductor that opens them calls no model: it is the flow itself, and is not
 * shown); under a team block, those its agent called. */
function tree(run: string, all: Json[], who = names(all)): Child {
  const nodes = all.flatMap(n => n.conductor ? n.children as Json[] : [n]);
  if (!nodes.length) return null;
  return h('ul', { class: 'tree' }, nodes.map(n => {
    const st = n.status || n.state, id = n.id.split(':').pop();
    return h('li', { id }, n.block
      ? [h('b', null, n.block), ' ', h('code', null, id), n.visit > 1 && [' ', tag(t('{k}번째', { k: n.visit }))], n.team && [' ', tag(t('팀'))]]
      : [h('b', null, id), ' ', tag(roleName(n.role))], ' ',
      tag(stateWord(st), ['done', 'running'].includes(st) ? 'ok' : ['cancelled', 'failed'].includes(st) ? 'bad' : 'warn'),
      h('span', { class: 'muted small' }, ` ${n.model}${thinks(n)} · `, n.began && `${when(n.began)}–${n.ended ? hour(n.ended) : ''} · `, t('{n}턴', { n: n.steps }), ' · ', t('{n} 토큰', { n: num((n.usage.input ?? 0) + (n.usage.output ?? 0)) }),
        spent(n.usage)),
      !n.block && h('div', { class: 'small' }, n.goal), handedIn(run, n, who), tree(run, n.children, who));  // a block's goal is its command, in the flow
  }));
}

/** The run's agents as the page names them: a block by its title (and which time round), a helper under the block that
 * called it. Each is the way to its row above, where what it did and handed in stands. */
function names(all: Json[], under = '', out = new Map<string, string>()): Map<string, string> {
  for (const n of all) {
    const id = n.id.split(':').pop();
    const own = n.conductor ? '' : n.block ? `${n.block}${n.visit > 1 ? ' ' + t('{k}번째', { k: n.visit }) : ''}` : `${under ? under + ' › ' : ''}${roleName(n.role)} ${id}`;
    out.set(n.id, own);
    names(n.children, own, out);
  }
  return out;
}
const agentRef = (who: Map<string, string>, id: string): Child => {
  const short = (id ?? '').split(':').pop()!;
  return who.get(id) ? h('a', { class: 'by', href: `#${short}` }, who.get(id)!) : h('span', { class: 'by' }, short);
};

/** A note of the run: when, who wrote it, whether another agent checked it (and who), and its title, which opens to the note. */
function noteLine(n: Json, who: Map<string, string>): HTMLElement {
  const text = n.text.trim(), first = n.title || text.split('\n')[0];
  const checked = n.state === 'verified' ? tag(t('검증됨'), 'ok') : n.state === 'disputed' ? tag(t('이의 있음'), 'bad') : null;
  const line = [h('span', { class: 'small' }, h('span', { class: 'muted' }, n.at && `${hour(n.at)} `), agentRef(who, n.by), ' '), first];
  const on = (n.on ?? []) as Json[];  // what it was written from, so that a finding can be followed back
  const more = [checked && h('p', { class: 'small' }, checked, ' ', n.verified_by && agentRef(who, n.verified_by)), h('pre', { class: 'wrap' }, text),
    on.length > 0 && h('ul', { class: 'plain small' }, on.map(x => h('li', null, t('근거'), ' ', x.by && agentRef(who, x.by), ' ', x.title)))];
  return h('div', { class: 'run-note' }, first === text && !checked && !on.length ? h('p', { class: 'small' }, line) : fold(n.id, [line, checked && [' ', checked.cloneNode(true)]], () => more));
}

/** The notes the agents shared, the earliest first. */
function sharedNotes(r: Json): Child {
  if (!r.board.length) return false;
  const who = names(r.tree), all = r.board_all ?? r.board.length;
  return section({ name: t('공유된 노트'), about: t('에이전트들이 일하면서 서로 보라고 올린 노트입니다. 쓴 차례대로 서고, 앞의 이름이 쓴 에이전트입니다. 이름을 누르면 그 에이전트의 줄로 갑니다.') },
    all > r.board.length && meta(t('모두 {all}개 가운데 최근 {n}개', { all, n: r.board.length })), r.board.map((n: Json) => noteLine(n, who)));
}

function flowSection(r: Json): HTMLElement {
  const { states, taken, path } = flowProgress(r);
  const end = r.flow_end && r.flow_end !== 'end' ? r.flow_end : '';
  return section(t('순서도'),
    h('p', { class: 'small' }, h('b', null, t('지나온 길:')), ' ', path.length ? path.join(' → ') : t('아직 시작하지 않았습니다.')),
    end && h('p', { class: 'flash error' }, t('순서도가 중간에 멈췄습니다: {reason}', { reason: end })),
    flowView(r.flow, states, taken));
}

let poll = 0, runVersion = 0;
let lastRun: { id: string; data: string; root: HTMLElement } | undefined;

/** Why a run's work in a repository was not merged, in words (agents/branches.py says it as git or the run did). */
function unmerged(why: string): Child {
  if (why === 'the run ended cancelled') return t('실행이 취소되어 합치지 않았습니다.');
  if (why === 'the run ended failed') return t('실행이 실패해서 합치지 않았습니다.');
  const files = /^conflicts:\n([\s\S]+)$/.exec(why)?.[1];
  return files ? [t('같은 데를 고친 것이 있어 합치지 않았습니다:'), h('pre', { class: 'wrap small' }, files)]
    : [t('git이 합치지 못했습니다:'), h('pre', { class: 'wrap small' }, why)];
}

/** What the run changed in the person's repositories, and where it is now (agents/branches.py): merged, or on the run's
 * branch with the way to merge it, or — where no branch could be made — read only. Of those it took and did not change, the
 * count; those it did not take are not spoken of. */
function repositories(r: Json): Child {
  const b = r.branches as Json | null;
  if (!b) return false;
  const live = r.state === 'open', all = b.repos as Json[];
  const row = (x: Json, label: string, kind: string, ...more: Child[]): HTMLElement => {
    const at = sandboxPathRef([], x.repo);
    // where the repository is among the person's files: a link on its path once that is known — the page never waits for it
    void places().then(ps => at.replaceWith(sandboxPathRef(ps, x.repo)), () => { /* the path stands as words */ });
    return h('li', null, at, ' ', tag(label, kind), x.files > 0 && [' ', h('span', { class: 'small' }, t('파일 {n}개', { n: x.files }))], ...more);
  };
  const said = (why: string) => why && h('pre', { class: 'wrap small' }, why);
  const note = (...c: Child[]) => h('p', { class: 'small' }, ...c);
  const rows = all.flatMap(x => {
    if (x.state === 'merged') return [row(x, x.into ? t('{branch}에 합쳐짐', { branch: x.into }) : t('합쳐짐'), 'ok')];
    if (x.state === 'kept') return [row(x, t('합치지 않고 남김'), 'warn', note(unmerged(x.why)), note(t('합치려면 이 저장소에서:'), ' ', h('code', null, `git merge ${b.branch}`)))];
    if (x.state === 'closed') return [row(x, t('읽기만'), 'warn', note(t('브랜치를 만들지 못해, 이 실행은 이 저장소를 읽기만 합니다.')), said(x.why))];
    if (x.state === 'lost') return [row(x, t('사라짐'), 'bad', said(x.why))];
    if (x.state === 'failed' && x.made) return [row(x, t('마무리하지 못함'), 'bad', note(t('고친 것이 브랜치에 다 담기지 않았습니다. 작업하던 폴더는 그대로 두었습니다.')), said(x.why))];
    if (x.state === 'failed') return [row(x, t('저장소를 바로 고침'), 'bad', note(t('브랜치를 만들지 못해 저장소를 바로 고쳤습니다. 실행이 끝나도 따로 합쳐지지 않습니다.')), said(x.why))];
    return [];
  });
  const open = all.filter(x => x.state === 'open'), same = all.filter(x => x.state === 'unchanged').length;
  return section({ name: t('고친 저장소'), about: t('에이전트는 고칠 저장소만 이 실행의 브랜치로 열어 거기서 고칩니다. 나머지 저장소는 읽기만 합니다. 실행이 완료로 끝나면 저장소가 열어 둔 브랜치에 합쳐지고, 취소되거나 실패하면 합치지 않고 남습니다. 깃 저장소가 아닌 폴더는 그 자리에서 바로 고칩니다.') },
    b.why && meta(b.why.startsWith('the policy offers no git') ? t('이 컨테이너에는 git이 없어, 저장소를 바로 고칩니다.') : b.why),
    live && open.length > 0 && h('p', null, t('고친 것은 브랜치'), ' ', h('code', null, b.branch), t('에 따로 쌓이고 있습니다. 완료로 끝나면 합쳐집니다.')),
    rows.length > 0 && h('ul', { class: 'plain branches' }, rows),
    live && open.length > 0 && fold(`${r.id}/open`, t('이 브랜치로 연 저장소 {n}개', { n: open.length }), () => h('ul', { class: 'plain branches' }, open.map(x => h('li', null, h('code', null, x.repo))))),
    !live && !rows.length && all.length > 0 && empty(t('고친 저장소가 없습니다.')),
    !live && rows.length > 0 && same > 0 && meta(t('열었지만 고치지 않은 저장소 {n}개', { n: same })));
}
let placed: Promise<Json[]> | undefined;
const places = (): Promise<Json[]> => placed ??= agents.get('/places').then((x: Json) => x.places, e => { placed = undefined; throw e; });

export async function run(id: string): Promise<void> {
  await drawRun(id);
}

async function drawRun(id: string, background = false): Promise<void> {
  window.clearTimeout(poll);
  const version = ++runVersion;
  const here = () => decodeURIComponent(location.pathname.replace(/\/$/, '')) === '/agents/runs/' + id;
  const schedule = () => {
    poll = window.setTimeout(() => { if (here()) void drawRun(id, true); }, 5000);
  };
  let r: Json;
  try {
    r = await agents.get('/runs/' + encodeURIComponent(id));
  } catch (e) {
    if (!background) throw e;
    if (version === runVersion && here()) {
      const status = lastRun?.root.querySelector('[data-run-update]');
      if (status) replace(status, t('실행 상태를 갱신하지 못했습니다. 잠시 후 다시 시도합니다.'));
      schedule();
    }
    return;
  }
  if (version !== runVersion || !here()) return;
  if (r.state === 'open') schedule();
  const data = JSON.stringify(r);
  const current = lastRun?.id === id && lastRun.root.isConnected ? lastRun : undefined;
  if (background && current?.data === data) {
    const status = current.root.querySelector('[data-run-update]');
    if (status) replace(status);
    return;
  }
  const previous = current?.root.querySelector<HTMLInputElement>('input[name=name]');
  const focused = previous === document.activeElement;
  const draft = previous?.value;
  const root = h('div');
  const g = r.grant;
  replace(root,
    pageHead(r.title || r.id, undefined, undefined, { up: { href: '/agents/', label: t('에이전트 실행') }, says: [h('code', null, r.id), ' ', phase(r.phase),
      ' ', t('요청 {who}', { who: r.requested_by === 'model' ? 'Claude' : t('나') }), r.preset && [' · ', t('프리셋'), ' ', presetRef(r.preset)]] }),
    r.approve_url && h('p', { class: 'flash' }, t('Claude가 요청한 실행입니다. 승인 화면에서 키·모델·한도를 정해 승인하면 시작합니다.'), ' ',
      h('a', { href: r.approve_url }, t('승인 화면으로'))),
    h('div', { role: 'status', class: 'muted small', 'data-run-update': '' }),
    r.error && r.error !== r.flow_end && h('p', { class: 'flash error' }, r.error),  // where a flow stopped is said at the flow
    r.stuck && h('p', { class: 'flash error' }, t('이 실행을 진행하지 못하고 있습니다: {reason}', { reason: r.stuck })),
    r.flow ? section(t('입력'), r.input ? h('p', null, r.input) : empty(t('없음 (블록의 명령만으로 실행)')))
      : section(t('목표'), h('p', null, r.goal)),
    g && section(t('허가'),
      !r.flow && h('ol', null, g.routes.map((x: Json) => h('li', null, h('b', null, keyRef(x.key)), ` ${x.model} `,
        h('span', { class: 'muted small' }, x.roles.map(roleName).join(', '), x.effort && ` · ${t('사고 수준')} ${x.effort}`)))),
      meta((r.flow ? t('동시 {agents} · 하위 에이전트 {spawns}', { agents: g.max_agents, spawns: g.max_spawns })
        : t('동시 {agents} · 총 {spawns}', { agents: g.max_agents, spawns: g.max_spawns })), ' · ', t('깊이 {depth} · 턴 {steps} · 토큰 {tokens} · 문맥 {context} · 보관 {retention}',
        { depth: g.max_depth, steps: g.max_steps, tokens: g.max_tokens || t('무제한'),
          context: g.context, retention: g.retention }), ' · ', g.effort && `${t('사고 수준')} ${g.effort} · `, t('컨테이너'), ' ', policyRef(g.policy),
        Number(g.max_cost) ? ` · ${t('비용 한도 {cost}', { cost: `$${Number(g.max_cost)}` })}` : ''),
      (r.warnings ?? []).map((w: string) => h('p', { class: 'flash' }, w))),
    r.flow && flowSection(r),
    section({ name: t('에이전트'), about: r.flow && t('순서도가 연 블록들이 돈 차례대로 서고, 팀 블록 아래에는 그 블록이 부른 하위 에이전트가 섭니다.') },
      meta(t('입력 {input} · 출력 {output} · 캐시 {cache} 토큰',
        { input: num(r.usage.input), output: num(r.usage.output), cache: num(r.usage.cache_read) }), spent(r.usage)),
      tree(r.id, r.tree) ?? empty(r.phase === 'requested' ? t('승인되면 시작합니다.') : t('아직 시작하지 않았습니다.')),
      r.state === 'open' && h('div', { class: 'actions' }, h('button', { class: 'secondary', onclick: async (e: Event) => {
        if (await act(e.target as HTMLButtonElement, () => agents.post(`/runs/${r.id}/cancel`))) void run(id);
      } }, t('실행 취소')))),
    section({ name: t('다시 쓰기'), about: t('이 실행의 순서도·입력·한도를 그대로 씁니다. 처음 순서도가 없던 실행은 블록 하나(팀)로 엽니다.') },
      h('div', { class: 'actions' },
        link(`/agents/presets/new?from=${encodeURIComponent(r.id)}`, t('열어서 편집하고 실행')),
        h('button', { class: 'secondary', disabled: !r.grant, onclick: async (e: Event) => {
          const rc = r.recipe;
          const again = await act(e.target as HTMLButtonElement,
            () => agents.post('/runs', { goal: rc.input, title: rc.title, grant: rc.grant, flow: rc.flow }));
          if (again) { flashNext('ok', t('같은 설정으로 다시 시작했습니다.')); go(`/agents/runs/${again.id}`); }
        } }, t('바로 다시 실행')),
        form({ class: 'inline' }, async (f, b) => {
          const rc = r.recipe;
          const name = String(values(f).name);
          const p = await act(b, () => agents.put(`/presets/${encodeURIComponent(name)}`,
            { goal: rc.input, title: rc.title, grant: rc.grant, flow: rc.flow }));
          if (p) { flashNext('ok', t('프리셋 {name}(으)로 저장했습니다. 여기서 예약할 수 있습니다.', { name })); go(`/agents/presets/${name}`); }
        }, h('input', { name: 'name', required: true, pattern: '[a-z0-9][a-z0-9._\\-]*', placeholder: t('프리셋 이름') }),
          h('button', { class: 'secondary' }, t('프리셋으로 저장'))))),
    r.result && section(h('span', null, t('결과'), ' ', tag(r.result.outcome)), h('pre', { class: 'wrap' }, r.result.text),
      r.result.notes.map((n: Json) => noteLine(n, names(r.tree)))),
    repositories(r),
    sharedNotes(r));
  const field = root.querySelector<HTMLInputElement>('input[name=name]');
  if (field && draft !== undefined) field.value = draft;
  replace(main(), root);
  lastRun = { id, data, root };
  if (focused) field?.focus();

}

// ── keys ────────────────────────────────────────────────────────────────

/** What the last look at a key came to. */
const KEPT: Record<string, string> = { ok: n_('쓸 수 있음'), unchecked: n_('확인 안 함') };
const FORMAT: Record<string, string> = {
  anthropic: 'Anthropic Messages', openai: 'OpenAI Responses',
  'openai-chat': 'OpenAI Chat Completions (vLLM, Ollama, OpenRouter …)', gemini: 'Gemini generateContent',
};

/** A key's models, together where they take the same levels of thinking; those not known yet last. */
function modelsOf(k: Json): Child {
  const by = new Map<string, string[]>();
  for (const m of k.models as string[]) {
    const levels = k.levels?.[m] as string[] | undefined;
    const said = !levels ? '' : levels.length ? levels.join(' · ') : t('받지 않음');
    by.set(said, [...by.get(said) ?? [], m]);
  }
  const names = (ms: string[]) => h('p', { class: 'small' }, ms.map(m => h('code', null, m, ' ')));
  if (by.size === 1 && by.has('')) return names(by.get('')!);
  return h('dl', { class: 'kv' }, [...by].sort(([a], [b]) => Number(!a) - Number(!b)).map(([said, ms]) =>
    [h('dt', null, said || t('아직 모름')), h('dd', null, names(ms))]));
}

export async function keys(): Promise<void> {
  const [list, opts] = await Promise.all([agents.get('/keys') as Promise<Json[]>, agents.get('/options')]);
  const custom = h('div', { class: 'cols hidden' },
    h('label', null, t('형식'), h('select', { name: 'format' }, (opts.formats as string[]).map(f =>
      h('option', { value: f, selected: f === 'openai-chat' }, FORMAT[f] ?? f)))),
    h('label', null, 'Base URL ', h('span', { class: 'muted small' }, t('버전 경로까지 (예: https://openrouter.ai/api/v1)')),
      h('input', { name: 'base_url', placeholder: 'https://…/v1' })));
  const provider = h('select', { name: 'provider', onchange: () => custom.classList.toggle('hidden', provider.value !== 'custom') },
    (opts.providers as string[]).map(p => h('option', { value: p }, p === 'custom' ? t('Custom (표준 형식 서버)') : providerName(p))));
  replace(main(),
    pageHead(t('API 키'), undefined, undefined, { up: { href: '/agents/', label: t('에이전트 실행') } }),
    section({ name: t('등록된 키'), n: list.length }, list.length ? list.map(k => h('div', { class: 'item', id: k.ref },
      h('div', { class: 'item-head' }, h('b', null, k.ref), tag(providerName(k.provider)), h('code', null, k.fingerprint),
        tag(KEPT[k.status] ? t(KEPT[k.status]) : k.status, k.status === 'ok' ? 'ok' : k.status === 'unchecked' ? 'warn' : 'bad'),
        h('span', { class: 'muted small' }, `${FORMAT[k.format] ?? k.format}${k.base_url ? ' · ' + k.base_url : ''} · ${t('마지막 사용 {when}', { when: when(k.last_used) })}`),
        menuButton(() => [{ items: [{ label: t('지우기…'), danger: true, run: async () => {
          if (!await dialog(t('{key} 키 지우기', { key: k.ref }), h('p', null, k.used_by.length ? t('이 키를 쓰는 프리셋({names})은 블록의 키를 다시 고를 때까지 실행되지 않습니다.', { names: k.used_by.join(', ') })
            : t('이 키를 쓰는 프리셋은 없습니다.')), { ok: t('지우기'), danger: true })) return;
          await agents.del(`/keys/${k.provider}/${k.label}`);
          void keys();
        } }] }], t('{key} 메뉴', { key: k.ref }))),
      k.used_by.length > 0 && h('p', { class: 'small' }, t('쓰는 프리셋:'), ' ',
        k.used_by.map((n: string, i: number) => [i ? ', ' : '', link(`/agents/presets/${n}`, n)])),
      h('details', null, h('summary', null, k.models_listed ? t('모델 {n}개', { n: k.models.length }) : t('모델 {n}개 (제공자 목록 없음: 추천 목록)', { n: k.models.length })),
        modelsOf(k)))) : empty(t('등록한 키가 없습니다.'))),
    section({ name: t('키 등록'), about: t('등록할 때 제공자의 모델 목록을 한 번 불러와 키를 확인합니다. 그 목록이 이 키의 모델 선택지가 됩니다.') },
      form({ autocomplete: 'off' }, async (f, b) => {
        const k = await act(b, () => agents.post('/keys', values(f)));
        if (k) void keys();
      },
        h('div', { class: 'cols' }, h('label', null, t('제공자'), provider),
          h('label', null, t('이름'), ' ', h('span', { class: 'muted small' }, t('영문·숫자·.-_ (예: main, work)')),
            h('input', { name: 'label', required: true, pattern: '[A-Za-z0-9._\\-]{1,32}', value: 'main' }))),
        h('label', null, t('API 키'), ' ', h('span', { class: 'muted small' }, t('Custom 서버가 인증을 받지 않으면 비워 두세요')),
          h('input', { name: 'secret', type: 'password', autocomplete: 'new-password' })),
        custom,
        h('div', { class: 'actions' }, h('button', null, t('확인하고 등록'))))));
  intoView();
}

// ── files ───────────────────────────────────────────────────────────────────

const WORK = 'work';  // the workspace's own id among the places (agents/places.py)
const filesHref = (place: string, p = '') => `/agents/files${place === WORK ? '' : `/${place}`}${p ? `?path=${encodeURIComponent(p)}` : ''}`;

/** The sandbox's files: the workspace (/work) and, beside it, every directory of the person's a policy mounts, under the
 * path the sandbox sees it at — a tab each, on the site's one folder page (lib/folder.ts). */
export async function files(pid = WORK): Promise<void> {
  const places: Json[] = (await agents.get('/places')).places;
  const p = places.find(x => x.id === pid);
  const beside = placesOf(places.map(x => ({ id: x.id, name: x.name, off: x.status !== 'ok' })), id => filesHref(id));
  if (!p || p.status !== 'ok') {  // no policy mounts it, or root has not staged it (yet): why, and the way back
    replace(main(), pageHead(p ? p.name : t('없는 폴더'), undefined, beside),
      section('',
        h('p', { class: 'reason' }, !p ? t('이 주소의 폴더를 붙인 컨테이너가 없습니다.')
          : p.status === 'pending' ? t('준비 중입니다 — 컨테이너를 저장하면 1분 안에 붙습니다.') : p.reason),
        p && meta(h('code', null, p.source), ' · ', policiesOf(p)),
        h('p', { class: 'actions' }, p ? link(filesHref(pid), t('다시 보기')) : link(filesHref(WORK), '/work'))));
    return;
  }
  const mounted = p.id !== WORK;
  const path = pathHere();
  const page = await folderPage({
    id: `sandbox.${pid}`,
    name: p.name,
    files: `/agents/api/v1${mounted ? `/places/${encodeURIComponent(pid)}` : ''}/files`,
    href: x => filesHref(pid, x),
    trash: mounted ? '.trash' : undefined,
    notes: mounted ? undefined : roomNotes,
  }, path);
  const named = () => title(`${path ? path.split('/').pop() + ' · ' : ''}${p.name} · ${t('파일')}`);
  replace(main(), pageHead(p.name, undefined, beside, mounted
      ? { about: t('컨테이너가 붙인 내 폴더입니다. 컨테이너가 쓸 수 없으면 여기서도 읽기만 합니다. 지운 것은 그 폴더의 .trash 로 갑니다.'),
        says: [h('code', null, p.source), p.targets.length > 1 && [' → ', h('code', null, p.targets.join(' '))], ' · ', policiesOf(p), p.ro && [' ', tag(t('읽기 전용'))]] }
      : { about: [t('스크립트와 에이전트가 쓰는 작업 공간입니다.'), ' ', t('에이전트 실행은 각자 이 폴더에서 일합니다:'), ' ', h('code', null, '/work/runs/<run>'), ' ',
        t('올린 파일에는 실행 권한이 없습니다 — 실행하려면 샌드박스에서 chmod +x 하세요.')] }),
    page);
  named();
}

/** The policies that mount a place, each a link to where it is set. */
const policiesOf = (p: Json): Child => [t('컨테이너'), ' ', p.policies.map((n: string, i: number) => [i > 0 && ', ', policyRef(n)])];
