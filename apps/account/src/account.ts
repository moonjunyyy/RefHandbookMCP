// The account portal's pages: one's own account, and (for helpdesk and admins) the users, the
// account requests and the invitations. The operations are the portal API's (/account/api/v1).

import { account, act, button, dialog, empty, flash, flashNext, form, frame, go, h, help, link, main, newLink, pageHead, person, ref, replace, section, site, tag, values, when } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from './i18n';
import { copyText } from '/apps/site/shared/1/clipboard.js';

interface Me { user: Json; roles: string[]; may: Record<string, boolean>; shells: string[]; requests: boolean; invites: boolean }

let me: Me | null = null;

/** What the portal says when Kerberos took a change and the SMB side could not follow (docs/smb.md). */
function warn(answer: Json | undefined): void {
  if (answer?.warning) flash('error', String(answer.warning));
}

async function load(): Promise<Me> {
  me = (await account().get('/me')) as Me;
  return me;
}

function tabs(m: Me) {
  const p = frame.portal;
  const out = [{ href: `${p}/`, label: t('내 계정') }];
  if (m.may.view_users) out.push({ href: `${p}/admin/users`, label: t('사용자') });
  if (m.requests && m.may.review_requests) out.push({ href: `${p}/admin/requests`, label: t('사용 신청') });
  if (m.invites && m.may.manage_invites) out.push({ href: `${p}/admin/invites`, label: t('초대 링크') });
  return out;  // one: no tabs (the head draws none for one)
}

const shellSelect = (m: Me, current = '') =>
  h('select', { name: 'loginShell' }, m.shells.map(s => h('option', { value: s, selected: s === current }, s)));

/** A one-time password: shown once, with a way to copy it. */
function oneTime(uid: string, password: string, what: string): HTMLElement {
  return section(`${uid}: ${what}`,
    h('p', null, t('이 비밀번호는 지금 한 번만 보입니다. 본인에게 전하고, 처음 로그인할 때 바꾸게 됩니다.')),
    h('p', { class: 'secret' }, h('code', null, password)),
    h('div', { class: 'actions' }, h('button', { type: 'button', class: 'secondary',
      onclick: () => copyText(password) }, t('복사'))));
}

/** The groups that are projects, by name: each a page of its own (the rest are the system's, with nothing more to say). */
const projectGroups = (): Promise<Set<string>> => account().get('/projects').then((r: Json) => new Set((r.projects as Json[]).map(p => String(p.cn))), () => new Set<string>());
const groupTag = (g: string, projects: Set<string>): HTMLElement => tag(projects.has(g) ? ref('project', g) : g);

// ── one's own account ───────────────────────────────────────────────────

export async function mine(): Promise<void> {
  const [m, projects] = await Promise.all([load(), projectGroups()]);
  const u = m.user;
  replace(main(),
    pageHead(t('내 계정'), tabs(m), undefined, { says: u.display_name || u.uid }),
    h('div', { class: 'grid' },
      section(t('계정'), h('dl', null,
        h('dt', null, t('사용자명')), h('dd', null, h('code', null, u.uid)),
        h('dt', null, 'UID / GID'), h('dd', null, `${u.uid_number} / ${u.gid_number}`),
        h('dt', null, t('홈')), h('dd', null, h('code', null, u.home)),
        h('dt', null, t('그룹')), h('dd', null, u.groups.map((g: string) => groupTag(g, projects))),
        h('dt', null, t('역할')), h('dd', null, m.roles.filter(r => r !== 'user').join(', ') || t('사용자')),
        h('dt', null, t('기억된 기기')), h('dd', null, h('a', { href: `${frame.signin}/devices` }, t('보기 · 해제'))))),
      section(t('프로필'), form({}, async (f, b) => {
        const v = values(f);
        if (await act(b, () => account().patch('/me', v))) flash('ok', t('저장했습니다.'));
      },
        h('label', null, t('표시 이름'), h('input', { name: 'displayName', value: u.display_name, maxlength: 64 })),
        h('label', null, t('이메일'), h('input', { name: 'mail', type: 'email', value: u.mail })),
        h('label', null, t('로그인 셸'), shellSelect(m, u.login_shell)),
        h('div', { class: 'actions' }, h('button', null, t('저장'))))),
      Object.assign(section({ name: t('비밀번호 바꾸기'), about: t('이 사이트와 SSH에 함께 쓰는 비밀번호입니다.') },
        form({}, async (f, b) => {
          const done = await act(b, () => account().post('/me/password', values(f)));
          if (done) {
            f.reset();
            // a new password ends the remembered devices, as it does at the sign-in (portal/sso.py)
            const ended = await site.post('/devices/end').then((r: Json) => Number(r?.ended) || 0).catch(() => 0);
            flash('ok', ended ? t('비밀번호를 바꿨습니다. 기억된 기기 {n}개도 해제했습니다.', { n: ended }) : t('비밀번호를 바꿨습니다.'));
          }
          warn(done);  // after it: a warning stays in its place
        },
          h('label', null, t('지금 비밀번호'), h('input', { name: 'old', type: 'password', autocomplete: 'current-password', required: true })),
          h('label', null, t('새 비밀번호'), h('input', { name: 'new', type: 'password', minlength: 12, autocomplete: 'new-password', required: true })),
          h('label', null, t('새 비밀번호 확인'), h('input', { name: 'confirm', type: 'password', minlength: 12, autocomplete: 'new-password', required: true })),
          h('div', { class: 'actions' }, h('button', null, t('비밀번호 바꾸기'))))), { id: 'password' })));
  if (location.hash === '#password') document.getElementById('password')?.scrollIntoView();
}

// ── users ───────────────────────────────────────────────────────────────

export async function users(): Promise<void> {
  const m = await load();
  const q = new URLSearchParams(location.search).get('q') ?? '';
  const [list, projects] = await Promise.all([account().get(`/users?q=${encodeURIComponent(q)}`) as Promise<Json[]>, projectGroups()]);
  const p = frame.portal;
  replace(main(),
    pageHead(t('사용자'), tabs(m)),
    section({ name: t('사용자'), n: list.length, tools: m.may.create_user && newLink(`${p}/admin/users/new`, t('새 사용자')) },
      form({ class: 'search' }, async f => { go(`${p}/admin/users?q=${encodeURIComponent(String(values(f).q))}`); },
        h('input', { name: 'q', type: 'search', value: q, enterkeyhint: 'search', 'aria-label': t('사용자 찾기'), placeholder: t('사용자 찾기: 이름, 사용자명, 이메일') })),
      list.length ? h('div', { class: 'table-wrap' }, h('table', null,
        h('thead', null, h('tr', null, [t('사용자명'), t('이름'), t('이메일'), t('그룹'), t('상태')].map(x => h('th', null, x)))),
        h('tbody', null, list.map(u => h('tr', null,
          h('td', null, link(`${p}/admin/users/${u.uid}`, h('code', null, u.uid))),
          h('td', null, u.display_name || u.name), h('td', null, u.mail),
          h('td', { class: 'wrap' }, u.groups.map((g: string, i: number) => [i > 0 && ', ', projects.has(g) ? ref('project', g) : g])),
          h('td', null, u.disabled ? tag(t('비활성'), 'bad') : !u.complete ? tag(t('불완전'), 'warn') : tag(t('활성'), 'ok')))))))
        : empty(t('맞는 사용자가 없습니다.'))));
}

export async function newUser(): Promise<void> {
  const m = await load();
  const p = frame.portal;
  replace(main(),
    pageHead(t('새 사용자'), tabs(m), undefined, { up: { href: `${p}/admin/users`, label: t('사용자') } }),
    section('', form({}, async (f, b) => {
      const r = await act(b, () => account().post('/users', values(f)));
      if (r) replace(main(), pageHead(t('새 사용자'), tabs(m), undefined, { up: { href: `${p}/admin/users`, label: t('사용자') } }), oneTime(r.user.uid, r.password, t('계정을 만들었습니다')),
        h('p', null, link(`${p}/admin/users/${r.user.uid}`, t('계정 보기'))));
      warn(r);
    },
      h('div', { class: 'cols' },
        h('label', null, t('사용자명'), h('input', { name: 'uid', required: true, pattern: '[a-z][a-z0-9_-]{1,31}', autocomplete: 'off' })),
        h('label', null, t('이름 (선택)'), h('input', { name: 'name', maxlength: 64 }))),
      h('div', { class: 'cols' },
        h('label', null, t('이메일 (선택)'), h('input', { name: 'mail', type: 'email' })),
        h('label', null, t('로그인 셸'), shellSelect(m))),
      h('div', { class: 'actions' }, h('button', null, t('만들기'))))));
}

export async function user(uid: string): Promise<void> {
  const m = await load();
  const p = frame.portal;
  const [d, projects] = await Promise.all([account().get(`/users/${encodeURIComponent(uid)}`), projectGroups()]);
  const u = d.user, may = d.may as Record<string, boolean>;
  const reload = () => user(uid);
  const actions = [
    may.reset_password && h('div', { class: 'actions' }, button(t('임시 비밀번호 정하기…'), async () => {
      if (!await dialog(t('임시 비밀번호 정하기'), h('p', null, t('{uid} 의 지금 비밀번호는 쓸 수 없게 되고, 다음 로그인에서 임시 비밀번호를 바꾸게 됩니다.', { uid })), { ok: t('정하기'), danger: true })) return;
      const r = await account().post(`/users/${uid}/reset`);
      replace(main(), pageHead(u.display_name || uid, tabs(m), undefined, { up: { href: `${p}/admin/users/${uid}`, label: t('계정') } }), oneTime(uid, r.password, t('임시 비밀번호를 정했습니다')));
      warn(r);
    }, 'secondary')),
    may.unlock && h('div', { class: 'actions' }, h('button', { class: 'secondary', onclick: async (e: Event) => {
      const r = await act(e.target as HTMLButtonElement, () => account().post(`/users/${uid}/unlock`));
      if (r) { reload(); flash('ok', t('잠금을 풀었습니다.')); warn(r); }
    } }, t('로그인 실패 잠금 풀기')), help(t('이 사이트에서 비밀번호를 여러 번 틀려 걸린 잠금과 Kerberos의 로그인 실패 잠금을 풉니다. 로그인 화면의 잠금은 정해진 시간이 지나면 풀립니다.'))),
    may.set_enabled && h('div', { class: 'actions' }, button(u.disabled ? t('계정 활성화') : t('계정 비활성화…'), async () => {
      if (!u.disabled && !await dialog(t('{uid} 비활성화', { uid }), h('p', null, t('로그인할 수 없게 됩니다. 계정과 파일은 그대로 있고, 언제든 다시 활성화할 수 있습니다.')), { ok: t('비활성화'), danger: true })) return;
      const r = await account().patch(`/users/${uid}`, { enabled: u.disabled });
      reload();
      warn(r);
    }, u.disabled ? 'secondary' : 'secondary danger-text')),
    may.delete_user && h('div', { class: 'actions' }, button(t('계정 지우기…'), async () => {
      if (!await dialog(t('{uid} 지우기', { uid }), h('p', null, t('계정, 개인 그룹, 모든 그룹 소속을 지웁니다. 되돌릴 수 없습니다. 파일은 그대로 남습니다.'), ' ', t('확인하려면 사용자명을 입력하세요:'), ' ', h('code', null, uid)),
        { ok: t('지우기'), danger: true, confirmWith: uid })) return;
      await account().del(`/users/${uid}?confirm=${encodeURIComponent(uid)}`);
      flashNext('ok', t('{uid}을(를) 지웠습니다. 그 계정의 파일(홈 디렉터리, 데이터)은 그대로입니다.', { uid }));
      go(`${p}/admin/users`);
    }, 'secondary danger-text')),
  ].filter(Boolean);
  replace(main(),
    pageHead(u.display_name || uid, tabs(m), undefined, { up: { href: `${p}/admin/users`, label: t('사용자') }, says: h('code', null, uid) }),
    h('div', { class: 'grid' },
      section(t('계정'), h('dl', null,
        h('dt', null, t('이름')), h('dd', null, u.name || '-'), h('dt', null, t('이메일')), h('dd', null, u.mail || '-'),
        h('dt', null, 'UID / GID'), h('dd', null, `${u.uid_number} / ${u.gid_number}`),
        h('dt', null, t('홈')), h('dd', null, h('code', null, u.home)), h('dt', null, t('셸')), h('dd', null, h('code', null, u.login_shell)),
        h('dt', null, t('상태')), h('dd', null, u.disabled ? tag(t('비활성'), 'bad') : !u.complete ? tag(t('불완전'), 'warn') : tag(t('활성'), 'ok')),
        h('dt', null, t('로그인 실패')), h('dd', null, String(u.failed_logins)))),
      section(t('할 수 있는 일'), actions.length ? actions : empty(uid === m.user.uid ? t('자기 계정은 내 계정에서 바꿉니다.') : t('이 계정에 할 수 있는 작업이 없습니다.'))),
      section(t('그룹'),
        h('ul', { class: 'groups' }, u.groups.map((g: string) => h('li', null, groupTag(g, projects)))),
        may.manage_groups && u.groups.length + d.addable_groups.length > 1 && h('div', { class: 'actions' }, button(t('그룹 고르기…'), async () => {
          const { many } = await import('/apps/site/shared/1/many.js');
          const at = `/users/${encodeURIComponent(uid)}/groups`, had = new Set<string>(u.groups);
          const list = many([...new Set<string>([...u.groups, ...d.addable_groups])].sort().map(g => ({ id: g, name: g, fixed: g === uid })), { label: t('그룹'), picked: had });
          if (!await dialog(t('{uid} 의 그룹', { uid }), list.el, { ok: t('저장') })) return;
          await act(null, async () => {
            for (const g of list.picked) if (!had.has(g)) await account().put(`${at}/${g}`, {});
            for (const g of had) if (!list.picked.has(g)) await account().del(`${at}/${g}`);
          });
          reload();
        }, 'secondary')))));
}

// ── requests and invitations ────────────────────────────────────────────

export async function requests(): Promise<void> {
  const m = await load();
  const list = (await account().get('/requests')) as Json[];
  replace(main(),
    pageHead(t('사용 신청'), tabs(m)),
    section({ name: t('대기 중'), n: list.length }, list.length ? list.map(r => h('div', { class: 'item' },
      h('div', { class: 'item-head' }, h('b', null, r.uid), h('span', null, r.name), h('span', { class: 'muted small' }, `${r.mail} · ${when(r.created)}`)),
      h('p', null, r.purpose),
      h('div', { class: 'actions' },
        form({ class: 'inline' }, async (f, b) => {
          const out = await act(b, () => account().post(`/requests/${r.id}/approve`, values(f)));
          if (out) replace(main(), pageHead(t('사용 신청'), tabs(m)), oneTime(out.user.uid, out.password, t('계정을 만들었습니다')),
            h('p', { class: 'actions' }, link(`${frame.portal}/admin/users/${out.user.uid}`, t('계정 보기')), link(`${frame.portal}/admin/requests`, t('다른 신청 보기'))));
          warn(out);
        }, shellSelect(m), h('button', null, t('승인'))),
        h('button', { class: 'secondary', onclick: async (e: Event) => {
          if (await act(e.target as HTMLButtonElement, () => account().post(`/requests/${r.id}/reject`))) void requests();
        } }, t('거절'))))) : empty(t('대기 중인 신청이 없습니다.'))));
}

export async function invites(): Promise<void> {
  const m = await load();
  const list = (await account().get('/invites')) as Json[];
  replace(main(),
    pageHead(t('초대 링크'), tabs(m)),
    section({ name: t('살아 있는 링크'), n: list.length }, list.length ? h('div', { class: 'table-wrap' }, h('table', null,
      h('thead', null, h('tr', null, [t('메모'), t('만든 사람'), t('만든 때'), t('기한'), ''].map(x => h('th', x ? null : { class: 'actions' }, x)))),
      h('tbody', null, list.map(i => h('tr', null, h('td', { class: 'wrap' }, i.note || '-'), h('td', null, person(i.created_by)),
        h('td', null, when(i.created)), h('td', null, when(i.expires)),
        h('td', { class: 'actions' }, h('button', { class: 'secondary', onclick: async (e: Event) => {
          if (await act(e.target as HTMLButtonElement, () => account().post(`/invites/${i.id}/revoke`))) void invites();
        } }, t('거두기')))))))) : empty(t('살아 있는 링크가 없습니다.'))),
    section(t('새 링크'), form({}, async (f, b) => {
      const r = await act(b, () => account().post('/invites', values(f)));
      if (r) {
        replace(main(), pageHead(t('초대 링크'), tabs(m), undefined, { up: { href: `${frame.portal}/admin/invites`, label: t('살아 있는 링크') } }), section(t('링크를 만들었습니다'),
          h('p', null, t('이 링크는 지금 한 번만 보입니다.')), h('p', { class: 'secret' }, h('code', null, r.link)),
          h('div', { class: 'actions' },
            h('button', { type: 'button', class: 'secondary', onclick: () => copyText(r.link) }, t('복사')))));
      }
    }, h('label', null, t('메모 (선택)'), h('input', { name: 'note', maxlength: 120, placeholder: t('누구에게 줄 링크인지') })),
      h('div', { class: 'actions' }, h('button', null, t('링크 만들기'))))));
}
