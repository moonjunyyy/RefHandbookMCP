// The public board (docs/board.md): the administrators' notices, what people share with each other — an agents'
// preset or a sandbox layer, each a copy that whoever takes it makes their own (a preset's keys never travel: its
// blocks run on the taker's own keys of the same providers; a layer is built again in the taker's sandbox, under
// their policy) — the projects one has not joined yet, and what stands in the way of using the site (reports.ts). The
// tray of kinds narrows it to one kind, the search to some words. Nothing else is posted: no comment, no post of one's own besides a share (docs/board.md "What is not
// here"). The kinds and the limits are the board's (GET / says them); the projects are the account service's.
//
// It is a list to look through: a line a thing, its title and whose and when; what it holds opens under it (the frame's
// fold). The one opened last stays in the address (?open=<id>), so that a link leads to it open: the main page's widget's do.

import { seeker, account, act, ago, api, button, choice, dialog, empty, flash, fold, folds, go, h, help, href, link, main, message, meta, pageHead, parts, person, replace, report, section, tag, title, when } from '/auth/static/site.js';
import type { Child, Json, MenuSection } from '/auth/static/site.js';
import { n_, t } from './i18n';
import { dated } from '/apps/site/shared/1/dated.js';
import { reports } from './reports';
import type { Line } from './reports';
import { writing } from './lib/writing';

const board = api('/board/api/v1');
const P = '/board';
const ALL = '';
const NOTICES = 'notice';
const PROJECTS = 'project';
const REPORTS = 'report';
const FEW = 5;  // of each, on the page of them all; the rest are on its own
/** What each kind of share is called. Where one opens is its app's to say (href), as is what a copy holds and what a project is (parts). */
const KIND: Record<string, string> = { preset: n_('프리셋'), layer: n_('기능 단위') };
const kindName = (k: string) => t(KIND[k] ?? k);

interface Board { me: { uid: string; admin: boolean }; kinds: string[]; limits: { title: number; about: number; notice: number };
                  shares: Json[]; notices: Json[]; release?: { version: string; versions: string[]; title: string; body: string; limit: number } | null }

/** The words a search looks in. */
const words = (...parts: unknown[]) => parts.filter(Boolean).join(' ').toLowerCase();

/** Why a line is among the found when its title does not say: the words around the first match. */
function hit(q: string, title: string, within: string): Child {
  const plain = within.replace(/[#*`>|_\s]+/g, ' ').trim(), at = q && !title.toLowerCase().includes(q) ? plain.toLowerCase().indexOf(q) : -1;
  if (at < 0) return null;
  const from = Math.max(0, at - 24), to = Math.min(plain.length, at + q.length + 60);
  return [from > 0 && '…', plain.slice(from, at), h('b', null, plain.slice(at, at + q.length)), plain.slice(at + q.length, to), to < plain.length && '…'];
}

export async function boardPage(): Promise<void> {
  title(t('공개 보드'));
  const params = new URLSearchParams(location.search);
  const [d, lent, projects] = await Promise.all([
    board.get('/') as Promise<Board>,
    parts('projects'),
    account().get('/projects').then((r: Json) => (r.projects as Json[]).filter(p => !p.member && !p.archived), (e: unknown) => e as Error),
  ]);
  const reload = () => boardPage();
  let view = params.get('view') ?? ALL, opened = params.get('open') ?? '';
  if (![ALL, NOTICES, PROJECTS, REPORTS, ...d.kinds].includes(view)) view = ALL;

  const search = h('input', { type: 'search', value: params.get('q') ?? '', placeholder: t('보드에서 찾기'), 'aria-label': t('보드에서 찾기'),
                              oninput: () => { draw(); remember(); } });
  const kinds = choice([[ALL, t('전체')], [NOTICES, t('공지')], ...d.kinds.map(k => [k, kindName(k)] as [string, string]), ...(lent ? [[PROJECTS, t('프로젝트')] as [string, string]] : []), [REPORTS, t('제보')]],
                       view, v => { view = v; draw(); remember(); }, { 'aria-label': t('보드의 갈래') });
  const body = h('div');

  function remember(): void {
    const q = new URLSearchParams();
    if (search.value) q.set('q', search.value);
    if (view) q.set('view', view);
    if (opened) q.set('open', opened);
    history.replaceState(history.state, '', q.toString() ? `${P}?${q}` : P);
  }

  const sought = () => search.value.trim().toLowerCase();
  const found = (text: string) => seeker(search.value)?.(text) ?? true;
  const showing = (which: string) => view === ALL || view === which;
  /** A line of the board: the frame's; which one is open is in the address. */
  const line: Line = ({ id, within, ...one }, attrs) => fold({ ...one, hint: hit(sought(), one.title, within), open: opened === id,
    toggled: on => { if (on) opened = id; else if (opened === id) opened = ''; remember(); } }, attrs);
  /** The lines of a list; where it is the one shown (not a few in the overview), by the day each was last changed, the pinned
   * ones apart (site-frame U121, R38). */
  const list = (lines: HTMLElement[], times?: { at: number; label?: string }[]): HTMLElement => {
    const el = folds(lines, view === ALL ? FEW : undefined);
    if (view !== ALL && times) dated(el, lines.map((x, i) => ({ el: x, ...times[i] })));
    return el;
  };

  const project = (p: Json): HTMLElement => line({ id: `p:${p.cn}`, title: p.title, within: p.description ?? '', aside: t('구성원 {n}명', { n: p.members.length }),
    marks: [!p.listed && tag(t('숨김')), p.requested && tag(t('신청 중'), 'warn')], body: () => lent!.about(p) }, { 'data-project': p.cn });

  function draw(): void {
    if (view === REPORTS) { reports(body, found, line).catch(e => replace(body, empty(message(e)))); return; }
    const notices = d.notices.filter(n => found(words(n.title, n.body)));
    const shares = d.shares.filter(s => showing(s.kind) && found(words(s.title, s.about, s.name, s.author, kindName(s.kind))));
    // whoever administers the site is told of every project; what stands in nobody else's list is under a heading of its own
    const sorted = Array.isArray(projects) ? projects.filter(p => found(words(p.title, p.description, p.cn))) : null;
    const open = sorted ? sorted.filter(p => p.listed) : projects, kept = sorted?.filter(p => !p.listed) ?? [];
    const narrowed = !!search.value.trim();
    replace(body,
      showing(NOTICES) && (notices.length || view === NOTICES) && section({ name: t('공지'), n: notices.length },
        notices.length ? list(notices.map(n => noticeLine(n, d, line, reload)), notices.map(n => ({ at: n.updated, label: n.pinned ? t('고정') : undefined })))
          : empty(narrowed ? t('찾는 공지가 없습니다.') : t('공지가 없습니다.'))),
      (view === ALL || d.kinds.includes(view)) && section({ name: view === ALL ? t('공유') : kindName(view), n: shares.length },
        shares.length ? list(shares.map(s => shareLine(s, d, line, reload)), shares.map(s => ({ at: s.updated })))
          : empty(narrowed ? t('찾는 공유가 없습니다.') : t('아직 공유된 것이 없습니다. 내 프리셋이나 기능 단위를 공유해 보세요.'))),
      lent && showing(PROJECTS) && (view === PROJECTS || !Array.isArray(open) || open.length > 0) && section({ name: t('들어갈 수 있는 프로젝트'), n: Array.isArray(open) ? open.length : undefined },
        !Array.isArray(open) ? empty(message(open))
          : open.length ? list(open.map(project))
            : empty(narrowed ? t('찾는 프로젝트가 없습니다.') : t('들어갈 수 있는 다른 프로젝트가 없습니다.'))),
      lent && showing(PROJECTS) && kept.length > 0 && section({ name: t('관리자에게만 보이는 프로젝트'), n: kept.length, about: t('목록에서 숨긴 프로젝트입니다. 다른 사람에게는 구성원이 아니면 보이지 않습니다.') }, list(kept.map(project))));
  }

  draw();
  replace(main(), pageHead(t('공개 보드'), undefined, undefined, { tools: [
      d.me.admin && button(t('공지 쓰기…'), () => noticeDialog(d, null, reload), 'secondary'), button(t('불편 알리기…'), async () => { await report(); if (view === REPORTS) draw(); }, 'secondary'),
      button(t('공유하기…'), () => shareDialog(d, reload))] }),
    d.release && releaseRow(d, reload), search, kinds, body);
  if (opened) body.querySelector('details[open]')?.closest('.fold')?.scrollIntoView({ block: 'nearest' });
}

/** A version just deployed brings its notice (refhandbook/releases/<version>.md): the administrator's draft, until it
 * is posted or it is said that it is not to be. */
function releaseRow(d: Board, reload: () => void): HTMLElement {
  const r = d.release!;
  const several = (r.versions ?? []).length > 1;  // a deploy that went past versions: their notices gathered into one (U100)
  return h('div', { class: 'card release' }, h('b', null, several
    ? t('{low}–{high} 공지 {n}개가 하나로 준비되어 있습니다', { low: r.versions[0], high: r.version, n: r.versions.length })
    : t('{version} 공지가 준비되어 있습니다', { version: r.version })),
    h('div', { class: 'actions' }, button(t('읽고 올리기…'), () => noticeDialog(d, { title: r.title, body: r.body, release: r.version, limit: r.limit }, reload)),
      button(t('올리지 않기'), async () => { await board.post(`/releases/${r.version}/pass`, {}); reload(); }, 'link')));
}

// ── notices ─────────────────────────────────────────────────────────────

/** A notice is markdown, rendered without HTML (the notes' renderer, which comes when the first one is opened). */
async function noticeText(n: Json): Promise<Child[]> {
  const { renderer } = await import('/apps/site/shared/1/markdown.js');
  const text = h('div', { class: 'note-body' });
  text.innerHTML = renderer({ note: () => null, raw: p => p })(n.body);  // markdown-it, html: false
  return [text, meta(when(n.updated))];
}

function noticeLine(n: Json, d: Board, line: Line, reload: () => void): HTMLElement {
  const menu = (): MenuSection[] => [{ title: n.title, items: [
    { label: t('편집…'), run: () => noticeDialog(d, n, reload) },
    { label: n.pinned ? t('고정 풀기') : t('맨 위에 고정'), run: async () => { await board.patch(`/notices/${n.id}`, { pinned: !n.pinned }); reload(); } },
    { label: t('지우기…'), danger: true, run: async () => {
      if (await dialog(t('{title} 지우기', { title: n.title }), h('p', null, t('공지를 지웁니다. 되돌릴 수 없습니다.')), { ok: t('지우기'), danger: true })) {
        await board.del(`/notices/${n.id}`);
        reload();
      }
    } }] }];
  return line({ id: n.id, title: n.title, within: n.body, marks: n.pinned && tag(t('고정'), 'ok'), aside: ago(n.updated * 1000),
                body: () => noticeText(n), menu: d.me.admin ? menu : undefined }, { class: 'notice', 'data-notice': n.id });
}

async function noticeDialog(d: Board, n: Json | null, reload: () => void): Promise<void> {
  const head = h('input', { name: 'title', required: true, maxlength: d.limits.title, value: n?.title ?? '', autocomplete: 'off' });
  // a release's notice may hold a notice for each version it gathers; one already posted keeps what it holds
  const most = n?.limit ?? Math.max(d.limits.notice, (n?.body ?? '').length);
  const text = h('textarea', { id: 'notice-body', name: 'body', required: true, rows: 8, maxlength: most }, n?.body ?? '');
  const pin = h('input', { type: 'checkbox', name: 'pinned', checked: !!n?.pinned });
  const ok = await dialog(n?.id ? t('공지 편집') : t('공지 쓰기'), h('div', null,
    h('label', null, t('제목'), head),
    h('label', { for: 'notice-body' }, t('내용'), help(t('마크다운으로 씁니다. HTML 은 글자 그대로 보입니다.'))), writing(text),
    h('label', { class: 'check' }, pin, ' ', t('맨 위에 고정'))), { ok: n?.id ? t('저장') : t('올리기') });
  if (!ok) return;
  const v = { title: head.value, body: text.value, pinned: pin.checked, ...(n?.release ? { release: n.release } : {}) };
  const id = n?.id;
  if (await act(null, () => id ? board.patch(`/notices/${id}`, v) : board.post('/notices', v))) reload();
  else await noticeDialog(d, { ...n, ...v }, reload);  // it did not go: what was written is still there to send
}

// ── shares ──────────────────────────────────────────────────────────────

function shareLine(s: Json, d: Board, line: Line, reload: () => void): HTMLElement {
  const mine = s.author === d.me.uid;
  const menu = (): MenuSection[] => [{ title: s.title, items: [
    ...(mine ? [{ label: t('다시 공유…'), detail: t('지금의 내 {kind}로 새 판을 올립니다', { kind: kindName(s.kind) }), run: () => shareDialog(d, reload, s) }] : []),
    ...(d.me.admin ? [s.hidden ? { label: t('다시 보이기'), run: async () => { await board.post(`/shares/${s.id}/show`); reload(); } }
                               : { label: t('숨기기…'), run: () => hideDialog(s, d, reload) }] : []),
    { label: t('내리기…'), danger: true, run: async () => {
      if (await dialog(t('{title} 내리기', { title: s.title }), h('p', null, t('보드에서 지웁니다. 이미 가져간 사람의 것은 그대로 남습니다.')),
                       { ok: t('내리기'), danger: true })) {
        await board.del(`/shares/${s.id}`);
        reload();
      }
    } }] }];
  /** What it carries, drawn by the app it belongs to; then taking it, or, one's own, the way to it. */
  const body = async (): Promise<Child[]> => {
    const [full, lent] = await Promise.all([board.get(`/shares/${s.id}`), parts('refhandbook')]);
    const own = mine && href(s.kind, s.name);
    return [
      full.about && h('p', { class: 'desc' }, full.about),
      s.hidden && h('p', { class: 'reason' }, t('숨김: {why}', { why: s.hidden_why })),
      lent?.shared(full.kind, full.payload),
      meta(person(s.author), ' · ', t('판 {n}', { n: s.version }), ' · ', t('{n}번 가져감', { n: s.imports }), ' · ', when(s.updated)),
      h('p', { class: 'actions' }, mine ? own && link(own, t('내 {kind} 열기', { kind: kindName(s.kind) })) : button(t('가져오기…'), () => takeDialog(full, reload)))];
  };
  return line({ id: s.id, title: s.title, within: s.about ?? '', body, menu: mine || d.me.admin ? menu : undefined,
                marks: [mine && tag(t('내 공유'), 'ok'), s.hidden && tag(t('숨겨 둠'), 'bad')],
                aside: [kindName(s.kind), s.author, ago(s.updated * 1000)].join(' · ') },
              { class: 'share', 'data-share': s.id, 'data-hidden': s.hidden ? 'true' : null });  // not .hidden: that class hides
}

async function takeDialog(s: Json, reload: () => void): Promise<void> {
  const name = h('input', { name: 'as', required: true, value: s.name, autocomplete: 'off', spellcheck: false });
  const providers = [...new Set(((s.payload?.flow?.steps ?? []) as Json[]).map(x => x.provider))].join(', ');
  const ok = await dialog(t('{title} 가져오기', { title: s.title }), h('div', null,
    h('label', null, t('내 {kind}의 이름', { kind: kindName(s.kind) }), name),
    help(s.kind === 'preset' ? t('블록마다 내 {providers} 키로 돌아갑니다 — 키는 공유되지 않습니다.', { providers })
      : t('같은 이미지 위의 내 컨테이너에서 다시 짓습니다.'))), { ok: t('가져오기') });
  if (!ok) return;
  const r = await act(null, () => board.post(`/shares/${s.id}/import`, { as: name.value.trim() }));
  if (!r) return;
  const home = href(r.kind, r.name);
  flash('ok', t('내 {kind} {name}(으)로 가져왔습니다.', { kind: kindName(r.kind), name: r.name }), home ? { label: t('열기'), run: () => go(home) } : undefined);
  reload();
}

async function shareDialog(d: Board, reload: () => void, again?: Json): Promise<void> {
  const mine = await board.get('/mine') as Record<string, Json[]>;
  const kind = h('select', { name: 'kind', disabled: !!again }, d.kinds.map(k => h('option', { value: k, selected: k === (again?.kind ?? d.kinds[0]) }, kindName(k))));
  const item = h('select', { name: 'name', required: true, disabled: !!again });
  const blocked = h('div');
  const head = h('input', { name: 'title', maxlength: d.limits.title, value: again?.title ?? '', autocomplete: 'off' });
  const about = h('textarea', { name: 'about', rows: 2, maxlength: d.limits.about }, again?.about ?? '');
  function fill(): void {
    const list = mine[kind.value] ?? [];
    const free = list.filter(x => !x.why);
    replace(item, free.length ? free.map(x => h('option', { value: x.name, selected: x.name === again?.name }, x.title && x.title !== x.name ? `${x.title} (${x.name})` : x.name))
      : h('option', { value: '' }, t('공유할 수 있는 {kind}가 없습니다', { kind: kindName(kind.value) })));
    if (again && !free.some(x => x.name === again.name)) item.append(h('option', { value: again.name, selected: true }, again.name));
    replace(blocked, list.length > free.length && h('ul', { class: 'plain small muted' },
      list.filter(x => x.why).map(x => h('li', null, h('code', null, x.name), ' — ', x.why))));
    pick();
  }
  function pick(): void {
    head.placeholder = (mine[kind.value] ?? []).find(x => x.name === item.value)?.title ?? '';
  }
  kind.addEventListener('change', fill);
  item.addEventListener('change', pick);
  fill();
  const ok = await dialog(again ? t('{title} 다시 공유', { title: again.title }) : t('공유하기'), h('div', null,
    h('div', { class: 'cols' }, h('label', null, t('무엇을'), kind), h('label', null, t('내 것 중에'), item)),
    blocked,
    h('label', null, t('제목'), help(t('비우면 그 이름 그대로입니다.')), head),
    h('label', null, t('한 줄 설명'), about),
    help(t('지금의 모습이 복사되어 올라갑니다 — 나중에 고친 것은 다시 공유해야 보입니다. API 키와 실행 기록은 함께 가지 않습니다.'))),
    { ok: again ? t('다시 공유') : t('공유') });
  if (!ok || !item.value) return;
  if (await act(null, () => board.post('/shares', { kind: kind.value, name: item.value, title: head.value, about: about.value }))) reload();
}

async function hideDialog(s: Json, d: Board, reload: () => void): Promise<void> {
  const why = h('input', { name: 'why', required: true, maxlength: d.limits.about, autocomplete: 'off' });
  const ok = await dialog(t('{title} 숨기기', { title: s.title }), h('div', null,
    h('label', null, t('까닭'), help(t('올린 사람에게 이 까닭이 보입니다. 다른 사람에게는 공유가 보이지 않습니다.')), why)),
    { ok: t('숨기기'), danger: true });
  if (ok && await act(null, () => board.post(`/shares/${s.id}/hide`, { why: why.value }))) reload();
}
