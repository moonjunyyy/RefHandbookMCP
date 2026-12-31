// Projects: groups people make themselves (docs/projects.md). The list (mine, the listed ones, a new
// one), a project (its members and their permission groups, how one joins, who may do what, what its
// owner and managers do), and an invitation link. The operations are the portal API's
// (/account/api/v1/projects); who may do what is the project's (portal/permissions.py): what the apps do
// is every member's, and of the project unit's own features one owner holds all, the base
// is every member's, and groups the owner makes from the catalogue are given to members.

import { account, act, api as service, button, dialog, empty, flash, flashNext, form, frame, go, h, help, href, link, main, menuButton, message, meta, pageHead, parts, person, replace, section, tag, values, when } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { n_, t } from './i18n';
import { copyText } from '/apps/site/shared/1/clipboard.js';
import { ticks } from '/apps/site/shared/1/picks.js';

const api = () => account();
const P = '/projects';

const POLICIES: Record<string, string> = {
  open: n_('누구나 바로 들어옴'), request: n_('신청하면 소유자가 승인'), invite: n_('초대 링크로만'),
};

const policySelect = (current = 'request') =>
  h('select', { name: 'join_policy' }, Object.entries(POLICIES).map(([k, v]) =>
    h('option', { value: k, selected: k === current }, t(v))));

function state(p: Json): HTMLElement[] {
  return [
    p.archived && tag(t('보관됨'), 'bad'),
    p.role === 'owner' ? tag(t('소유자'), 'ok') : p.member ? tag(t('구성원')) : p.requested ? tag(t('신청 중'), 'warn') : null,
    !p.listed && tag(t('숨김')),
  ].filter(Boolean) as HTMLElement[];
}

function row(p: Json): HTMLElement {
  return h('tr', null,
    h('td', null, link(`${P}/${p.cn}`, h('b', null, p.title), ' ', h('code', { class: 'muted small' }, p.cn))),
    h('td', { class: 'wrap' }, p.description),
    h('td', null, t(POLICIES[p.join_policy] ?? p.join_policy)),
    h('td', null, String(p.members.length)),
    h('td', null, state(p)));
}

/** What a project says to someone who may join it: what it is, how one gets in, how many are in it, and the way there
 * (the board offers the ones one is not in). */
export const about = (p: Json): Child[] => [
  p.description && h('p', { class: 'desc' }, p.description),
  meta(t(POLICIES[p.join_policy] ?? p.join_policy), ' · ', t('구성원 {n}명', { n: p.members.length }), p.requested && [' ', tag(t('신청 중'), 'warn')]),
  h('p', { class: 'actions' }, link(`${P}/${p.cn}`, t('프로젝트 열기')))];

function table(list: Json[]): HTMLElement {
  return h('div', { class: 'table-wrap' }, h('table', null,
    h('thead', null, h('tr', null, [t('프로젝트'), t('설명'), t('가입'), t('구성원'), t('상태')].map(x => h('th', null, x)))),
    h('tbody', null, list.map(row))));
}

// ── the list ────────────────────────────────────────────────────────────

export async function projects(): Promise<void> {
  const d = await api().get(P);
  const list = d.projects as Json[];
  const mine = list.filter(p => p.member), others = list.filter(p => !p.member);
  replace(main(),
    pageHead(t('프로젝트')),
    section({ name: t('내 프로젝트'), n: mine.length }, mine.length ? table(mine) : empty(t('아직 들어 있는 프로젝트가 없습니다.'))),
    section({ name: t('다른 프로젝트'), n: others.length }, others.length ? table(others) : empty(t('들어갈 수 있는 다른 프로젝트가 없습니다.'))),
    d.may_create && section(t('새 프로젝트'), form({}, async (f, b) => {
      const v = values(f);
      const r = await act(b, () => api().post(P, v));
      if (r) { flashNext('ok', t('프로젝트를 만들었습니다.')); go(`${P}/${r.cn}`); }
    },
      h('div', { class: 'cols' },
        h('label', null, t('이름 (그룹·공유 이름)'), help(t('이름은 영문 소문자로 시작하는 2–32자이고 나중에 바꿀 수 없습니다. 만든 사람이 첫 소유자입니다.')), h('input', { name: 'name', required: true, pattern: '[a-z][a-z0-9_-]{1,31}',
          autocomplete: 'off', placeholder: 'chain-image' })),
        h('label', null, t('제목'), h('input', { name: 'title', maxlength: 64, placeholder: t('사람이 읽는 이름') }))),
      h('label', null, t('설명'), h('textarea', { name: 'description', rows: 2, maxlength: 500 })),
      h('div', { class: 'cols' },
        h('label', null, t('가입'), policySelect()),
        h('label', { class: 'check' }, h('input', { name: 'listed', type: 'checkbox', checked: true }), ' ', t('목록에 보이기'))),
      h('div', { class: 'actions' }, h('button', null, t('만들기'))))));
}

// ── who may do what ─────────────────────────────────────────────────────

interface Column { id: string; title: string; held: string[]; head: Child; save: (keys: string[]) => Promise<unknown> }

/** Who may do what, as a table: a row a feature, under the app it is of; a column for every member and one for each
 * group, a box where they meet. What the apps do is any member's: a word, no box. An app of several features has a box a
 * column beside its name, for all of them. One 저장 takes every column that changed; read-only without `edit`. */
function permissions(catalogue: Json[], common: Json[], columns: Column[], edit: boolean, done: () => void): HTMLElement {
  const boxes = new Map(columns.map(c => [c.id, [] as HTMLInputElement[]]));
  const box = (c: Column, name: string, label: string, checked = false) =>
    h('input', { type: 'checkbox', name, 'data-perm': c.id, 'aria-label': `${c.title}: ${label}`, checked, disabled: !edit }) as HTMLInputElement;
  const apps = [...catalogue.map(a => ({ app: a.app as string, name: a.name as string })), ...common.filter(c => !catalogue.some(a => a.app === c.app)).map(c => ({ app: c.app as string, name: c.name as string }))];
  const save = h('button', { type: 'button', class: 'secondary', disabled: true, onclick: async () => {
    if (await act(save, async () => { for (const c of changed()) await c.save(keysOf(c)); return true; })) done();
  } }, t('저장')) as HTMLButtonElement;
  const keysOf = (c: Column) => boxes.get(c.id)!.filter(b => b.checked).map(b => b.name);
  const changed = () => columns.filter(c => boxes.get(c.id)!.some(b => b.checked !== c.held.includes(b.name)));
  const bodies = apps.map(({ app, name }) => {
    const keys = (catalogue.find(a => a.app === app)?.keys ?? []) as Json[], free = (common.find(c => c.app === app)?.what ?? []) as string[];
    const mine = new Map(columns.map(c => [c.id, keys.map(k => box(c, k.key, k.name, c.held.includes(k.key)))]));
    for (const c of columns) boxes.get(c.id)!.push(...mine.get(c.id)!);
    const heads = keys.length < 2 ? [] : columns.map(c => {
      const all = box(c, app, name), own = mine.get(c.id)!;
      const sync = () => { const n = own.filter(b => b.checked).length; all.checked = n === own.length; all.indeterminate = n > 0 && n < own.length; };
      all.addEventListener('change', () => { for (const b of own) b.checked = all.checked; });
      for (const b of own) b.addEventListener('change', sync);
      sync();
      return all;
    });
    return h('tbody', { 'data-app': app },
      h('tr', { class: 'of' }, h('th', { scope: 'rowgroup', colspan: heads.length ? 1 : columns.length + 1 }, name), heads.map(b => h('td', null, b))),
      free.map(w => h('tr', null, h('td', null, w), h('td', { class: 'anyone muted', colspan: columns.length }, t('누구나')))),
      keys.map((k, i) => h('tr', null, h('td', null, k.name), columns.map(c => h('td', null, mine.get(c.id)![i])))));
  });
  const el = h('div', { class: 'perm' },
    h('div', { class: 'table-wrap' }, h('table', { class: 'rights' },
      h('thead', null, h('tr', null, h('th', null), columns.map(c => h('th', { scope: 'col', 'data-perm': c.id, 'data-name': c.title }, c.head)))), bodies)),
    edit && h('div', { class: 'actions' }, save));
  el.addEventListener('change', () => { save.disabled = !changed().length; });
  if (edit) ticks(el, 'tbody tr:not(.of) td:has(input)', (a, b) => {  // drawn over, all in the rectangle from one box to the other
    const cells = [...el.querySelectorAll<HTMLTableCellElement>('tbody tr:not(.of) td:has(input)')], i = cells.indexOf(a as HTMLTableCellElement), j = cells.indexOf(b as HTMLTableCellElement), at = [cells[i].cellIndex, cells[j].cellIndex], rows = [cells[i], cells[j]].map(x => (x.parentElement as HTMLTableRowElement).rowIndex);
    return cells.filter(x => { const r = (x.parentElement as HTMLTableRowElement).rowIndex; return x.cellIndex >= Math.min(...at) && x.cellIndex <= Math.max(...at) && r >= Math.min(...rows) && r <= Math.max(...rows); });
  });
  return el;
}

// ── one project ─────────────────────────────────────────────────────────

export async function project(cn: string): Promise<void> {
  const p = await api().get(`${P}/${encodeURIComponent(cn)}`);
  const reload = () => project(cn);
  const may = p.may as Record<string, boolean>;
  const path = `${P}/${cn}`;
  const policy = (p.policy ?? null) as Json | null;
  const groups = (policy?.groups ?? []) as Json[];
  const grants = (policy?.grants ?? {}) as Record<string, string[]>;
  const titleOf = (rid: string) => groups.find(g => g.id === rid)?.title ?? rid;
  const live = !p.archived;
  /** Who has a permission group: any number of the members, given and taken at once. */
  async function holders(g: Json): Promise<void> {
    const { many } = await import('/apps/site/shared/1/many.js');
    const had = new Set((p.members as string[]).filter(uid => (grants[uid] ?? []).includes(g.id)));
    const list = many((p.members as string[]).map(uid => ({ id: uid, name: uid, fixed: uid === p.owner, note: uid === p.owner && tag(t('소유자'), 'ok') })), { label: t('구성원'), picked: had });
    if (!await dialog(t('{g} 권한을 받을 구성원', { g: g.title }), list.el, { ok: t('저장') })) return;
    await act(null, async () => {
      for (const uid of list.picked) if (!had.has(uid)) await api().put(`${path}/members/${uid}/roles/${g.id}`, {});
      for (const uid of had) if (!list.picked.has(uid)) await api().del(`${path}/members/${uid}/roles/${g.id}`);
    });
    reload();
  }
  /** Several requests to join, answered at once. */
  async function letIn(some: Json[]): Promise<void> {
    const { many } = await import('/apps/site/shared/1/many.js');
    const list = many(some.map(r => ({ id: String(r.id), name: r.uid, full: `${r.uid} ${r.note ?? ''}`.trim(), note: r.note && h('span', { class: 'small muted' }, r.note) })), { label: t('가입 신청'), picked: some.map(r => String(r.id)) });
    if (!await dialog(t('여럿 승인하기'), list.el, { ok: t('승인') }) || !list.picked.size) return;
    await act(null, async () => { for (const id of list.picked) await api().post(`${path}/requests/${id}/approve`); });
    reload();
  }
  const members = h('ul', { class: 'plain members' }, p.members.map((uid: string) => {
    const held = grants[uid] ?? [];
    const give = h('select', { 'aria-label': t('{uid}에게 권한 그룹 주기', { uid }), class: 'small' },
      h('option', { value: '' }, t('권한 그룹 주기…')), groups.filter(g => !held.includes(g.id)).map(g => h('option', { value: g.id }, g.title))) as HTMLSelectElement;
    give.addEventListener('change', async () => {
      if (give.value && await act(give as unknown as HTMLButtonElement, () => api().put(`${path}/members/${uid}/roles/${give.value}`, {}))) reload();
    });
    return h('li', { 'data-member': uid },
      person(uid), uid === p.owner && [' ', tag(t('소유자'), 'ok')],
      held.map(rid => h('span', { class: 'tag', 'data-role': rid }, titleOf(rid),
        may.grant && live && h('button', { class: 'link', 'aria-label': t('{g} 거두기', { g: titleOf(rid) }), onclick: async (e: Event) => {
          if (await act(e.target as HTMLButtonElement, () => api().del(`${path}/members/${uid}/roles/${rid}`))) reload();
        } }, '×'))),
      live && uid !== p.owner && [
        may.grant && groups.some(g => !held.includes(g.id)) && give,
        (may.hand_over || may.members) && menuButton(() => [{ title: uid, items: [
          ...(may.hand_over ? [{ label: t('소유자 넘기기…'), run: async () => {
            if (!await dialog(t('소유자 넘기기'), h('p', null, t('{uid}에게 이 프로젝트를 넘깁니다. 나는 구성원으로 남고, 받은 권한 그룹은 그대로입니다.', { uid })), { ok: t('넘기기'), danger: true })) return;
            if (await act(null, () => api().post(`${path}/owner`, { uid }))) reload();
          } }] : []),
          ...(may.members ? [{ label: t('빼기'), run: async () => { if (await act(null, () => api().del(`${path}/members/${uid}`))) reload(); } }] : [])] }], t('{title} 메뉴', { title: uid }))]);
  }));
  // who may do what: the project unit's features (the catalogue) by who holds them, beside what any member does in the
  // apps — the owner edits, the members read
  const catalogue = (p.catalogue ?? []) as Json[];
  const common = (p.common ?? []) as Json[];
  const edit = may.roles && live;
  const who = (h: string[]) => h.length ? h.join(', ') : t('준 사람 없음');
  const columns: Column[] = policy ? [
    { id: 'base', title: t('모든 구성원'), held: policy.base as string[], save: keys => api().put(`${path}/base`, { keys }),
      head: t('모든 구성원') },
    ...groups.map(g => ({ id: g.id as string, title: g.title as string, held: g.keys as string[],
      save: (keys: string[]) => api().put(`${path}/roles/${g.id}`, { title: g.title, keys }),
      head: [h('span', null, g.title), live && (may.grant || edit && g.id !== 'admin') && menuButton(() => [{ items: [
          ...(may.grant ? [{ label: t('구성원 고르기…'), run: () => holders(g) }] : []),
          ...(!edit || g.id === 'admin' ? [] : [
          { label: t('이름 바꾸기…'), run: async () => {
            const name = h('input', { name: 'title', value: g.title, maxlength: 64, required: true }) as HTMLInputElement;
            if (!await dialog(t('이름 바꾸기'), h('label', null, t('새 이름'), name), { ok: t('바꾸기') })) return;
            if (name.value.trim() && await act(null, () => api().put(`${path}/roles/${g.id}`, { title: name.value.trim(), keys: g.keys }))) reload();
          } },
          { label: t('지우기…'), danger: true, run: async () => {
            if (!await dialog(t('권한 그룹 지우기'), h('p', null, t('{g} 을(를) 지웁니다. 받은 구성원에게서도 빠집니다.', { g: g.title })), { ok: t('지우기'), danger: true })) return;
            if (await act(null, () => api().del(`${path}/roles/${g.id}`))) reload();
          } }])] }]),
        h('small', { class: 'muted' }, who(Object.entries(grants).filter(([, rs]) => rs.includes(g.id)).map(([u]) => u)))] }))] : [];
  const rights = policy && section({ name: t('권한'), about: t('프로젝트 기능 가운데 구성원 모두에게 줄 것을 소유자가 고릅니다. 그 밖의 것은 권한 그룹으로 줍니다.') }, permissions(catalogue, common, columns, edit, reload),
    edit && form({ class: 'row' }, async (f, b) => {
      const title = String(values(f).title).trim();
      if (title && await act(b, () => api().put(`${path}/roles/new`, { title, keys: [] }))) reload();
    }, h('input', { name: 'title', required: true, maxlength: 64, placeholder: t('새 권한 그룹 (예: 일정관리자)') }), h('button', { class: 'secondary' }, t('그룹 만들기'))));
  if (rights) rights.classList.add('whole');
  const joining = [
    may.join && form({ class: 'row' }, async (f, b) => {
      const r = await act(b, () => api().post(`${path}/join`, values(f)));
      if (r) { flash('ok', r.member ? t('프로젝트에 들어왔습니다.') : t('가입을 신청했습니다. 소유자가 승인하면 들어갑니다.')); reload(); }
    }, p.join_policy === 'request' && h('input', { name: 'note', maxlength: 200, placeholder: t('소유자에게 한마디 (선택)') }),
      h('button', null, p.join_policy === 'open' ? t('들어가기') : t('가입 신청'))),
    p.requested && h('button', { class: 'secondary', onclick: async (e: Event) => {
      if (await act(e.target as HTMLButtonElement, () => api().post(`${path}/withdraw`))) reload();
    } }, t('신청 거두기')),
    may.leave && h('button', { class: 'secondary danger-text', onclick: async (e: Event) => {
      if (!await dialog(t('프로젝트에서 나가기'), h('p', null, t('{title} 의 파일과 일정, 노트를 볼 수 없게 됩니다. 다시 들어오려면 가입하거나 초대를 받아야 합니다.', { title: p.title })), { ok: t('나가기'), danger: true })) return;
      if (await act(e.target as HTMLButtonElement, () => api().post(`${path}/leave`))) reload();
    } }, t('나가기…')),
    !p.member && !may.join && !p.requested && p.join_policy === 'invite' && tag(t('초대로만 가입')),
  ].filter(Boolean);
  // a member's door to what is the project's: its to-do list here, its calendar and its notes a step away
  const todo = h('div', { class: 'project-todo' });
  const lent = p.member && !p.archived ? await parts('todo') : null;
  void lent?.list(todo, { list: `@${p.cn}` }).catch(() => replace(todo, h('p', { class: 'flash error' }, t('할 일을 읽지 못했습니다.'))));
  // the doors to what is the project's in the other apps: its storage among the files, its vault among the notes (the
  // lists are those apps' own; until they answer, and when they do not, the doors are to the apps; no app, no door)
  const door = (kind: string, id: string, words: string) => { const to = href(kind, id); return to && link(to, words); };
  const files = h('span', null, door('app', 'files', t('파일에서 보기'))), notes = h('span', null, door('app', 'vault', t('노트에서 보기')));
  if (p.storage_ready && p.member) {
    const [storage, vaults] = [service('/vault/api/v1/storage'), service('/vault/api/v1/vaults')];
    void storage.get('').then((r: Json) => {
      const at = (r.places as Json[]).find(x => x.group === p.cn && x.ready);
      if (at) replace(files, door('storage', at.id, t('파일에서 보기')));
    }).catch(() => undefined);
    void vaults.get('').then((r: Json) => {
      const at = (r.vaults as Json[]).find(x => x.group === p.cn);
      if (at) replace(notes, door('vault', at.id, t('노트에서 보기')));
    }).catch(() => undefined);
  }
  replace(main(),
    pageHead(p.title, undefined, undefined, { up: { href: P, label: t('프로젝트') }, says: [h('code', null, p.cn), ' · gid ', String(p.gid), ' ', state(p)] }),
    h('div', { class: 'grid' },
      section(t('프로젝트'), h('dl', null,
        h('dt', null, t('설명')), h('dd', null, p.description || '-'),
        h('dt', null, t('가입')), h('dd', null, t(POLICIES[p.join_policy] ?? p.join_policy)),
        h('dt', null, t('만든 사람')), h('dd', null, person(p.created_by), ' · ', when(p.created)),
        h('dt', null, t('소유자')), h('dd', null, person(p.owner)),
        p.storage && [h('dt', null, t('저장소')), h('dd', null, h('code', null, p.storage), ' ',
          p.storage_ready ? p.member && files : tag(t('준비 중'), 'warn'))],
        p.archived && [h('dt', null, t('보관')), h('dd', null, when(p.archived))]),
        h('div', { class: 'actions' }, joining)),
      p.member && !p.archived && section({ name: lent ? t('할 일') : t('바로 가기'), tools: [door('app', 'calendar', t('캘린더에서 보기')), p.storage_ready && notes] }, lent && todo),
      section({ name: t('구성원'), n: p.members.length }, members,
        may.members && !p.archived && form({ class: 'row' }, async (f, b) => {
          const some = [...new Set(String(values(f).uid).split(/[\s,]+/).filter(Boolean))], not: string[] = [];
          await act(b, async () => { for (const uid of some) try { await api().put(`${path}/members/${encodeURIComponent(uid)}`, {}); } catch (e) { not.push(`${uid}: ${message(e)}`); } });
          if (not.length < some.length) await reload();
          if (not.length) flash('error', not.join(' · '));
        }, h('input', { name: 'uid', required: true, placeholder: t('사용자명 (여럿이면 띄어 씁니다)'), pattern: '[a-z][a-z0-9_\\-]{1,31}([\\s,]+[a-z][a-z0-9_\\-]{1,31})*[\\s,]*', autocomplete: 'off' }),
          h('button', { class: 'secondary' }, t('구성원 추가')))),
      rights,
      may.manage && section({ name: t('가입 신청'), n: (p.requests ?? []).length },
        (p.requests ?? []).length > 1 && h('div', { class: 'actions' }, button(t('여럿 승인하기…'), () => letIn(p.requests), 'secondary')),
        (p.requests ?? []).length ? (p.requests as Json[]).map(r => h('div', { class: 'item' },
          h('div', { class: 'item-head' }, person(r.uid), h('span', { class: 'muted small' }, when(r.created))),
          r.note && h('p', null, r.note),
          h('div', { class: 'actions' },
            h('button', { onclick: async (e: Event) => {
              if (await act(e.target as HTMLButtonElement, () => api().post(`${path}/requests/${r.id}/approve`))) reload();
            } }, t('승인')),
            h('button', { class: 'secondary', onclick: async (e: Event) => {
              if (await act(e.target as HTMLButtonElement, () => api().post(`${path}/requests/${r.id}/reject`))) reload();
            } }, t('거절'))))) : empty(t('기다리는 신청이 없습니다.'))),
      may.manage && section(t('초대 링크'),
        (p.invites ?? []).length ? h('div', { class: 'table-wrap' }, h('table', null,
          h('thead', null, h('tr', null, [t('메모'), t('만든 사람'), t('기한'), ''].map(x => h('th', x ? null : { class: 'actions' }, x)))),
          h('tbody', null, (p.invites as Json[]).map(i => h('tr', null, h('td', { class: 'wrap' }, i.note || '-'), h('td', null, person(i.created_by)),
            h('td', null, when(i.expires)), h('td', { class: 'actions' }, h('button', { class: 'secondary', onclick: async (e: Event) => {
              if (await act(e.target as HTMLButtonElement, () => api().post(`${path}/invites/${i.id}/revoke`))) reload();
            } }, t('거두기')))))))) : empty(t('살아 있는 링크가 없습니다.')),
        !p.archived && form({ class: 'row' }, async (f, b) => {
          const r = await act(b, () => api().post(`${path}/invites`, values(f)));
          if (r) replace(main(), pageHead(p.title, undefined, undefined, { up: { href: path, label: t('프로젝트로') } }), section(t('링크를 만들었습니다'),
            h('p', null, t('이 링크는 지금 한 번만 보입니다. 받은 사람이 로그인한 채 열면 바로 구성원이 됩니다.')),
            h('p', { class: 'secret' }, h('code', null, r.link)),
            h('div', { class: 'actions' },
              h('button', { type: 'button', class: 'secondary', onclick: () => copyText(r.link) }, t('복사')))));
        }, h('input', { name: 'note', maxlength: 120, placeholder: t('누구에게 줄 링크인지') }), h('button', { class: 'secondary' }, t('링크 만들기')))),
      (may.settings || may.delete) && section(t('설정'),
        may.settings && !p.archived && form({}, async (f, b) => {
          const v = values(f);
          if (await act(b, () => api().patch(path, v))) reload();
        },
          h('label', null, t('제목'), h('input', { name: 'title', value: p.title, maxlength: 64, required: true })),
          h('label', null, t('설명'), h('textarea', { name: 'description', rows: 2, maxlength: 500 }, p.description)),
          h('div', { class: 'cols' },
            h('label', null, t('가입'), policySelect(p.join_policy)),
            h('label', { class: 'check' }, h('input', { name: 'listed', type: 'checkbox', checked: p.listed }), ' ', t('목록에 보이기'))),
          h('div', { class: 'actions' }, h('button', null, t('저장')))),
        h('div', { class: 'actions' },
          may.archive && h('button', { class: 'secondary', onclick: async (e: Event) => {
            if (await act(e.target as HTMLButtonElement, () => api().post(`${path}/archive`))) reload();
          } }, t('프로젝트 보관')),
          may.restore && h('button', { onclick: async (e: Event) => {
            if (await act(e.target as HTMLButtonElement, () => api().post(`${path}/restore`))) reload();
          } }, t('되살리기')),
          (may.archive || may.restore) && help(t('보관하면 그룹과 구성원은 그대로 남고(파일은 그대로 읽힙니다), 바꾸거나 들어올 수는 없습니다.'))),
        may.delete && h('div', { class: 'actions' }, button(t('프로젝트 지우기…'), async () => {
          if (!await dialog(t('{cn} 지우기', { cn }), h('p', null, t('그룹과 모든 구성원 소속, 신청과 초대 링크를 지웁니다. 되돌릴 수 없습니다. 파일은 그대로 남습니다.'), ' ', t('확인하려면 이름을 입력하세요:'), ' ', h('code', null, cn)),
            { ok: t('지우기'), danger: true, confirmWith: cn })) return;
          await api().del(`${path}?confirm=${encodeURIComponent(cn)}`);
          flashNext('ok', t('{cn}을(를) 지웠습니다. 그 프로젝트의 파일은 그대로입니다.', { cn }));
          go(P);
        }, 'secondary danger-text')))));
}

// ── an invitation link ──────────────────────────────────────────────────

export async function join(token: string): Promise<void> {
  replace(main(), pageHead(t('프로젝트 초대'), undefined, undefined, { up: { href: P, label: t('프로젝트') } }),
    section(t('들어가기'), h('p', null, t('계정: '), h('code', null, frame.uid ?? '-')),
      h('div', { class: 'actions' }, h('button', { onclick: async (e: Event) => {
        const r = await act(e.target as HTMLButtonElement, () => api().post(`${P}/join`, { token }));
        if (r) { flashNext('ok', t('{title}에 들어왔습니다.', { title: r.title })); go(`${P}/${r.cn}`); }
      } }, t('이 프로젝트에 들어가기')))));
}
