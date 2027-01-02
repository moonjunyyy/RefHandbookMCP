// The parts every page is made of, in the terms of parts.css (docs/frame.md §1.2): the header, a page
// head, a section card, buttons that run an action, a switch, a choice, a link, a help mark, a toast,
// a dialog, the services' JSON APIs. Their signatures carry the rules of §5: a page head takes no
// explanation, an action's success shows in place (no "done" message), a change of state is a switch
// and a move is a link.

import { reach } from './reach';
import { Child, h, replace } from './dom';
import { frame, onApps, prefs, savePrefs } from './frame';
import type { Card, Open, Reader } from './frame';
import { lang, locale, t } from './i18n';
import { step } from './place';
import { grip, sortable } from './sort';

export const main = () => document.getElementById('main') as HTMLElement;

// ── the services' APIs ────────────────────────────────────────────────────

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

export type Json = any; // eslint-disable-line @typescript-eslint/no-explicit-any

async function call(method: string, url: string, body?: unknown): Promise<Json> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (method !== 'GET') headers['X-Requested-With'] = 'fetch';
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let r: Response;
  for (let again = 0; ; again++) {
    try {
      r = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body),
                             credentials: 'same-origin' });
      break;
    } catch {
      // a reading that met a dropped connection (a service restarting, a machine that was busy) is asked again, twice
      if (method !== 'GET' || again === 2) throw new ApiError(0, 'network', t('서버에 닿지 않습니다. 잠시 뒤 다시 시도하세요.'));
      await new Promise(go => setTimeout(go, 400 * 4 ** again));
    }
  }
  const text = await r.text();
  let data: Json = null;
  try { data = text ? JSON.parse(text) : null; } catch { /* not JSON: an error page on the way */ }
  if (r.ok) return data;
  if (r.status === 401) {
    location.assign(`${frame.signin}/login?next=${encodeURIComponent(location.pathname + location.search)}`);
  }
  const e = data?.error;  // the services say {error: "why"} (portal/*.py); the handbook says {error: {code, message}}
  const why = typeof e === 'string' ? e : e?.message;
  throw new ApiError(r.status, e?.code ?? 'http', why || t('요청이 실패했습니다 ({status})', { status: r.status }));
}

/** One service's API at its prefix: api('/agents/api/v1').get('/runs'). */
export function api(prefix: string) {
  return {
    get: (path: string) => call('GET', prefix + path),
    post: (path: string, body: unknown = {}) => call('POST', prefix + path, body),
    put: (path: string, body: unknown) => call('PUT', prefix + path, body),
    patch: (path: string, body: unknown) => call('PATCH', prefix + path, body),
    del: (path: string) => call('DELETE', prefix + path),
    options: (path = '') => call('OPTIONS', prefix + path),   // what is answered there: a kind of things says itself so (portal/things.py)
  };
}

export const site = api('/auth/api/v1');
export const agents = api('/agents/api/v1');
/** The account portal's API: under the portal's root, which the frame says (/account). */
export const account = () => api(`${frame.portal}/api/v1`);

export function message(e: unknown): string {
  return e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e);
}

// ── the frame ─────────────────────────────────────────────────────────────

function current(href: string): boolean {
  const path = location.pathname.replace(/\/$/, '') || '/';
  const h = href.replace(/\/$/, '') || '/';
  return h === '/' ? path === '/' : path === h || path.startsWith(h + '/');
}

/** A menu of the header (an app's pages, the person's own): it opens under the pointer as it comes (and stays while
 * the pointer is on it or on its list), with the focus as it comes in, and with a click; Esc and leaving close it. */
function hoverMenu(d: HTMLDetailsElement): HTMLDetailsElement {
  let timer = 0;
  const close = () => { window.clearTimeout(timer); timer = window.setTimeout(() => { d.open = false; }, 120); };
  const open = () => { window.clearTimeout(timer); for (const o of document.querySelectorAll<HTMLDetailsElement>('header nav details[open]')) if (o !== d) o.open = false; d.open = true; };
  // a mouse's coming and going (a finger's tap fires them too, then the summary's click would shut what it opened)
  d.addEventListener('pointerenter', ev => { if (ev.pointerType === 'mouse') open(); });
  d.addEventListener('pointerleave', ev => { if (ev.pointerType === 'mouse') close(); });
  d.addEventListener('focusin', ev => { if ((ev.target as Element).matches(':focus-visible')) open(); });  // the keyboard's focus; a tap focuses too
  d.addEventListener('focusout', ev => { if (!d.contains(ev.relatedTarget as Node | null)) close(); });
  d.addEventListener('keydown', ev => { if (ev.key === 'Escape' && d.open) { d.open = false; (d.querySelector('summary a, summary') as HTMLElement | null)?.focus(); } });
  return d;
}

/** The page's help (guide.ts): one place for it on every page, an item of the person's menu. */
let pageHelp: (() => void) | null = null;
export function setHelp(open: (() => void) | null): void {
  pageHelp = open;
  header();
}

/** The site's chrome on any page — the site's pages and every app alike: the header (the site's name, the apps,
 * the person's menu with the page's help) at the top of the page, made here when the page has none, then
 * filled. An app adds its content and its own controls under it, never a header, links or help of its own. */
export function chrome(): HTMLElement {
  let top = document.getElementById('nav')?.closest('header') as HTMLElement | null;
  if (!top) {
    top = h('header', null, h('a', { class: 'brand', href: '/', id: 'brand' }), h('nav', { id: 'nav' }));
    document.body.prepend(top);
  }
  header();
  reach();
  if (frame.home) document.addEventListener('reader', header);  // the site has said who reads (frame.ts askReader)
  return top;
}

/** The apps' bar: the ones the person put on it (prefs.bar; absent: all they have on), in their order, on one
 * line — what does not fit, and what they left off, is under '⋯' with the bar's editor. `refit` lays it out
 * again when the header's width changes. */
let refit: () => void = () => undefined;
let barWidth = -1;
let barWatch: ResizeObserver | null = null;

function appLink(c: Card): HTMLElement {
  return h('a', { href: c.href, 'aria-current': current(c.href) ? 'page' : null },
    c.icon && h('span', { class: 'app-icon', 'aria-hidden': 'true' }, c.icon), c.title);
}

/** An app's pages, as the site file declares them (its links: each page once). */
const pagesOf = (c: Card) => c.links.filter((l, i, all) => l.href && all.findIndex(x => x.href === l.href) === i);

/** Whether an app has pages besides the one its name opens: they open in a list under it, in the bar and under '⋯' alike. */
const several = (c: Card) => { const p = pagesOf(c); return p.length > 1 && p.some(l => l.href !== c.href); };

/** The page of an app a link of the header is: marked when it is the page shown. */
const pageLink = (l: { href: string; label: string }, cls?: string) =>
  h('a', { href: l.href, class: cls ?? null, 'aria-current': current(l.href) && location.pathname.replace(/\/$/, '') === l.href.replace(/\/$/, '') ? 'page' : null }, l.label);

/** The pages of the app the page is one of — the card one of whose pages the page is under (the longest match) — when
 * it has several: what the page's head shows as its tabs, so every page of an app is reached from each of its pages, not
 * only from the header's menu (docs/frame.md §1). From the site file, never a list of the page's own. */
export function appPages(path = location.pathname): { href: string; label: string }[] {
  const norm = (x: string) => x.replace(/\/$/, '') || '/';
  const at = norm(path);
  let best: Card | null = null, len = -1;
  for (const c of frame.cards) for (const l of pagesOf(c)) {
    const n = norm(l.href);
    if (n !== '/' && (at === n || at.startsWith(n + '/')) && n.length > len) { best = c; len = n.length; }
  }
  return best && several(best) ? pagesOf(best).map(l => ({ href: l.href, label: l.label })) : [];
}

function appBar(): HTMLElement {
  const apps = onApps();
  const pinned = prefs.bar ? apps.filter(c => prefs.bar!.includes(c.id)) : apps;
  const items = pinned.map(c => {
    const top = appLink(c);
    const el = several(c)
      ? hoverMenu(h('details', { class: 'nav-menu' }, h('summary', null, top), h('div', null, pagesOf(c).map(l => pageLink(l)))))
      : top;
    return { card: c, el };
  });
  const rest = h('div', null);
  const more = hoverMenu(h('details', { class: 'nav-more' }, h('summary', { title: t('더 보기'), 'aria-label': t('더 보기') }, '⋯'), rest));
  const bar = h('div', { class: 'app-bar' }, items.map(x => x.el), more);
  const fill = () => {
    const shown = new Set(items.filter(x => !x.el.hidden).map(x => x.card.id));
    const off = apps.filter(c => !shown.has(c.id));
    // an app under '⋯' keeps its pages: its name, then the pages besides the one its name opens (the bar's list, here)
    replace(rest, off.map(c => (several(c) ? [appLink(c), pagesOf(c).filter(l => l.href !== c.href).map(l => pageLink(l, 'sub'))] : appLink(c))),
      off.length > 0 && h('hr'),
      h('button', { type: 'button', onclick: () => void editBar() }, t('앱 바 편집…')),
      h('a', { href: '/apps' }, t('앱 가게')));
  };
  refit = fits(bar, items.map(x => x.el), fill);  // from the end: the first apps of the person's order stay on the bar
  fill();
  return bar;
}

/** Lays a bar out in the width it has: of what stands on it, from the end, what does not fit goes; `fill` puts it under '⋯'. */
const fits = (bar: HTMLElement, all: HTMLElement[], fill: () => void) => (): void => {
  for (const x of all) x.hidden = false;
  for (let i = all.length - 1; i >= 0 && bar.scrollWidth > bar.clientWidth + 1; i--) all[i].hidden = true;
  fill();
};

/** Which apps stand on the bar, and in what order: the person's own display (kept in their settings). One list, put in
 * order by carrying its rows (sort.ts): what is over the line stands on the bar, what is under it in '⋯', and the line is
 * carried too. What is let go is kept at once, and the bar behind the sheet shows it. */
async function editBar(): Promise<void> {
  const row = (c: Card): HTMLElement => h('li', { 'data-app': c.id }, grip(c.title),
    h('span', { class: 'app-icon', 'aria-hidden': 'true' }, c.icon), h('span', { class: 'bar-edit-name' }, c.title));
  const line = h('li', { class: 'bar-edit-line' }, grip(t('⋯ 안에 둘 앱')), h('strong', null, t('⋯ 안에 둘 앱')), h('span', { class: 'bar-edit-hint' }, t('여기 아래로 끌어 내리세요')));
  const draw = (): void => {
    const apps = onApps(), on = (c: Card): boolean => !prefs.bar || prefs.bar.includes(c.id);
    replace(list, apps.filter(on).map(row), line, apps.filter(c => !on(c)).map(row));
  };
  const keep = async (): Promise<void> => {
    const shown = onApps().map(c => c.id), all = [...list.children] as HTMLElement[], at = all.indexOf(line);
    const ids = (some: HTMLElement[]): string[] => some.map(x => x.dataset.app!);
    // with nothing in '⋯' every app they have on stands on the bar, one they turn on later too
    const bar = at < all.length - 1 ? ids(all.slice(0, at)) : undefined;
    await savePrefs(() => ({ apps: [...ids(all.filter(x => x !== line)), ...prefs.apps.filter(id => !shown.includes(id))], bar }));
    header();
  };
  let wait = 0;
  const now = async (): Promise<void> => { clearTimeout(wait); wait = 0; if (await act(null, async () => { await keep(); return true; }) === undefined) draw(); };
  const list = sortable(h('ul', { class: 'bar-edit' }), () => { clearTimeout(wait); wait = window.setTimeout(() => void now(), 150); });  // a key held down is kept once
  draw();
  await dialog(t('앱 바 편집'), list, { justClose: true });
  if (wait) await now();
}

/** The header: the site's name (home), the apps' bar — an app with one page is a link, an app with more opens
 * their list under it, the rest under '⋯' — and their name: a menu with what is theirs (the account and its
 * pages, the apps catalog, the settings, the page's help) and the way out. Signed out, only the way in. */
export function header(): void {
  const brand = document.getElementById('brand');
  if (brand) {
    brand.textContent = frame.title;
    // on the public host the name is that host's front, and for someone of the site the way back to it
    if (frame.home && brand instanceof HTMLAnchorElement) brand.href = frame.reader ? frame.home : '/';
  }
  const nav = document.getElementById('nav') as HTMLElement | null;
  if (!nav) return;
  const own = frame.cards.filter(c => !c.optional);  // the account: not an app to turn on
  refit = () => undefined;
  replace(nav,
    frame.uid && [
      appBar(),
      hoverMenu(h('details', { class: 'me' },
        h('summary', { title: t('내 메뉴') }, h('code', null, frame.uid)),
        h('div', null,
          own.flatMap(c => [h('a', { href: c.href }, c.title), ...c.links.filter(l => l.href !== c.href).map(l => h('a', { href: l.href }, l.label))]),
          h('a', { href: '/apps' }, t('앱')),
          h('a', { href: '/settings' }, t('설정')),
          heard() && h('button', { type: 'button', onclick: () => void report() }, t('불편 알리기…')),
          pageHelp && h('button', { type: 'button', onclick: () => pageHelp?.() }, t('사용 안내')),
          h('hr'),
          h('a', { href: `${frame.signin}/logout` }, t('로그아웃'))))),
    ],
    !frame.uid && frame.reader && [h('a', { href: frame.home, class: 'back-home' }, h('span', { 'aria-hidden': 'true' }, '← '), t('사이트로')), openBar(), readerMenu(frame.reader)],
    !frame.uid && !frame.reader && [openBar(), frame.home && schemeButton(),
      // from the public host the sign-in is another host's, and no address here is one it could lead back to
      h('a', { href: frame.home ? `${frame.signin}/login` : `${frame.signin}/login?next=${encodeURIComponent(location.pathname)}` }, t('로그인'))]);
  barWidth = -1;
  refit();
  const top = nav.closest('header');
  if (top && typeof ResizeObserver !== 'undefined') {
    barWatch?.disconnect();
    barWatch = new ResizeObserver(() => {  // the width alone: a height that changes with the layout is no reason
      // …to fit it again; what stays under it while a page is scrolled asks how high it is (0: it goes with the page)
      document.documentElement.style.setProperty('--head-h', `${getComputedStyle(top).position === 'sticky' ? Math.round(top.getBoundingClientRect().height) : 0}px`);
      const w = Math.round(top.getBoundingClientRect().width);
      if (w !== barWidth) { barWidth = w; requestAnimationFrame(() => refit()); }
    });
    barWatch.observe(top);
  }
  if (!closing) {
    closing = true;
    document.addEventListener('click', ev => {  // the menu closes when anything else is pressed
      for (const d of nav.querySelectorAll('details[open]')) if (!d.contains(ev.target as Node)) d.removeAttribute('open');
    });
    document.addEventListener('keydown', ev => {  // and with Esc, wherever the focus is (a menu opened by the pointer has none)
      if (ev.key === 'Escape') for (const d of nav.querySelectorAll('details[open]')) d.removeAttribute('open');
    });
  }
}
let closing = false;

/** The person's menu on the public host: their own blog there, and the ways back to the site, where everything else of theirs is. */
function readerMenu(r: Reader): HTMLElement {
  const on = (path: string): string => new URL(path, frame.home).href;
  return hoverMenu(h('details', { class: 'me' },
    h('summary', { title: t('내 메뉴') }, h('code', null, r.uid)),
    h('div', null,
      r.blog && h('a', { href: `/@${encodeURIComponent(r.blog)}` }, t('내 블로그')),
      h('a', { href: on('/blog') }, r.blog ? t('글 쓰기와 편집') : t('내 블로그 만들기')),
      h('hr'),
      h('a', { href: on('/') }, t('사이트로')),
      h('a', { href: on('/settings') }, t('설정')),
      h('hr'),
      h('a', { href: `${frame.signin}/logout` }, t('로그아웃')))));
}

/** What anyone may open, in the header of a page nobody is signed in on: a bar as the apps' is. */
function openBar(): HTMLElement | null {
  if (!frame.open.length) return null;
  // an app that stands here for anyone is, for someone of the site, the one they have there: with what they keep in it
  const open = frame.open.map(o => (frame.reader && o.href.startsWith('/apps/') ? { ...o, href: new URL(o.href, frame.home).href } : o));
  const all = open.map(openLink), rest = h('div', null);
  const more = hoverMenu(h('details', { class: 'nav-more' }, h('summary', { title: t('더 보기'), 'aria-label': t('더 보기') }, '⋯'), rest));
  const bar = h('div', { class: 'app-bar' }, all, more);
  const fill = (): void => { const off = open.filter((_, i) => all[i].hidden); more.hidden = !off.length; replace(rest, off.map(openLink)); };
  const lay = fits(bar, all, fill);
  refit = () => { more.hidden = true; lay(); if (!more.hidden) { lay(); } };  // the '⋯' takes room of its own
  fill();
  return bar;
}
const openLink = (o: Open): HTMLElement => h('a', { href: o.href, 'aria-current': new URL(o.href, location.href).origin === location.origin && onIt(o.href) ? 'page' : null },
  o.icon && h('span', { class: 'app-icon', 'aria-hidden': 'true' }, o.icon), o.title);
/** On the public host every address that is no app's is the front's. */
const onIt = (href: string): boolean => (href === '/' ? !location.pathname.startsWith('/apps/') : current(href));

/** Light or dark, for someone with no settings page: kept in this browser (the person's prefs without an account). */
function schemeButton(): HTMLElement {
  const dark = (): boolean => (document.documentElement.dataset.theme ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark';
  const el = h('button', { type: 'button', class: 'link scheme', onclick: () => void savePrefs({ theme: dark() ? 'light' : 'dark' }).then(say) });
  const say = (): void => { el.textContent = dark() ? '☀' : '☾'; el.title = dark() ? t('밝게 보기') : t('어둡게 보기'); el.setAttribute('aria-label', el.title); };
  say();
  return el;
}

export function title(text: string): void {
  document.title = text ? `${text} · ${frame.title}` : frame.title;
}

/** A place one goes to, by its name: a page beside this one, a view of it; `n` of what waits there, its `sign` before the name,
 * `off` where it does not open now (its page says why). */
export interface PageLink { href: string; label: string; n?: number; sign?: Child; off?: boolean }

/** What stands with a page's name (docs/frame.md §1.7 R22), each at its place on every page: `about`, what the page is for,
 * behind the i; `steps`, what moves the name itself (the day before, the day after); `tools`, what is done to the whole of the
 * page, and its ⋯, at the line's end; `up`, the list this is one of; `says`, its id, its state, its numbers. `own`: the pages
 * are this one thing's (a photo folder's: its photos, its policy), so the name is the thing's and not the open page's. */
export interface Head { about?: Child; steps?: Child; tools?: Child; up?: PageLink; says?: Child; own?: boolean }

/** The head of a page, one order everywhere: its name, its pages — those of its app (appPages) unless the page gives its own —,
 * the `views` of what it shows, and what it says of itself with the way back first. A page that needs a sentence to be
 * understood is a page to rename (docs/frame.md §5 R3). */
export function pageHead(heading: Child, tabs?: PageLink[], views?: PageLink[], more: Head = {}): HTMLElement {
  if (typeof heading === 'string') title(heading);
  const at = more.up?.href;
  return h('div', { class: 'page-head', 'data-own': more.own ? '' : null },
    h('div', { class: 'head-line' }, h('h1', null, heading, more.about && [' ', help(more.about)]), more.steps && h('div', { class: 'head-steps' }, more.steps),
      more.tools && h('div', { class: 'head-tools' }, more.tools)),
    pagesRow('tabs', tabs ?? appPages(), at), views && pagesRow('segs', views, at),
    (more.up || more.says) && meta(more.up && h('a', { class: 'back-to', href: more.up.href }, more.up.label), more.up && more.says && ' · ', more.says));
}

/** A row of pages, the current one marked: an app's (`tabs`: words on a line, the current one underlined) or the views of
 * one page of it (`segs`: one tray, the current one raised). None when there is one or none. `at`: the list a page is one of,
 * where its own address does not say it. */
function pagesRow(kind: 'tabs' | 'segs', pages: PageLink[], at?: string): HTMLElement | null {
  if (pages.length < 2) return null;
  const all = pages.map(x => x.href);
  return settle(h('nav', { class: kind }, pages.map(p =>
    h('a', { href: p.href, class: p.off ? 'off' : null, 'aria-current': tabCurrent(p.href, all, at) ? 'page' : null }, p.sign, p.label, p.n !== undefined && count(p.n)))), all.join(' '));
}

/** Which ends of a row that is wider than its place are cut (`data-cut`): parts.css fades them, so it reads as going on. */
function cut(row: HTMLElement): void {
  const left = row.scrollLeft > 1, right = row.scrollLeft + row.clientWidth < row.scrollWidth - 1;
  if (left || right) row.dataset.cut = left && right ? 'both' : left ? 'start' : 'end'; else delete row.dataset.cut;
}
const WIDTHS = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(all => { for (const e of all) cut(e.target as HTMLElement); });

/** Where a row's mark is: of a row that stays, and of one that is drawn again with its page (by its name) — with where
 * it was on its way from, and since when, so that a row drawn again in the middle of it goes on from there. */
const MARKED = new WeakMap<HTMLElement, DOMRect>(), LEFT = new Map<string, { at: DOMRect; from?: DOMRect; since: number }>();
const SLIDE = 180;  // ms

/** Puts the mark of a row (`.tabs`, `.segs`) on the one that is chosen (aria-current, aria-pressed): one mark, which slides
 * there from where it was, since that is what changed. `name`: the row's, when a page draws it anew. Call it again
 * whenever the choice changes; a row that never calls it shows the choice all the same (parts.css). */
export function settle(row: HTMLElement, name = ''): HTMLElement {
  const on = row.querySelector<HTMLElement>(':scope > [aria-current], :scope > [aria-pressed="true"]');
  const mark = row.querySelector<HTMLElement>(':scope > * > .mark') ?? h('span', { class: 'mark', 'aria-hidden': 'true' });
  if (!on) { mark.remove(); return row; }
  on.append(mark);
  const place = () => {
    if (!row.isConnected || !mark.isConnected) return;
    for (const a of mark.getAnimations()) a.cancel();  // measured where it stands, not where it was passing
    const at = row.getBoundingClientRect(), to = mark.getBoundingClientRect();
    if (!MARKED.has(row)) { row.addEventListener('scroll', () => cut(row), { passive: true }); WIDTHS?.observe(row); }
    const now = new DOMRect(to.x - at.x + row.scrollLeft, to.y - at.y, to.width, to.height);  // in the row: the page may have moved
    const left = name ? LEFT.get(name) : undefined, there = !!left && left.at.x === now.x && left.at.y === now.y;
    const late = left && there ? performance.now() - left.since : 0;  // it is already on its way here
    const from = MARKED.get(row) ?? (left && there ? (late < SLIDE ? left.from : undefined) : left?.at);
    const moves = !!from && to.width > 0 && from.width > 0 && (from.x !== now.x || from.y !== now.y);
    MARKED.set(row, now);
    if (name) LEFT.set(name, { at: now, from: moves ? from : undefined, since: performance.now() - late });
    if (moves && from && !matchMedia('(prefers-reduced-motion: reduce)').matches)
      mark.animate([{ transformOrigin: '0 0', transform: `translate(${from.x - now.x}px, ${from.y - now.y}px) scale(${from.width / now.width}, ${from.height / now.height})` },
        { transformOrigin: '0 0', transform: 'none' }], { duration: SLIDE, easing: 'cubic-bezier(.3, .7, .3, 1)' }).currentTime = late;
    if (row.scrollWidth > row.clientWidth) row.scrollLeft = Math.max(0, now.x - (row.clientWidth - now.width) / 2);
    cut(row);
  };
  if (row.isConnected) place(); else requestAnimationFrame(place);
  return row;
}

/** Whether a tab is the current page's: its own path, or the longest tab path the page is under — of a page of a list, `at`, the
 * list's own where that is one of them. */
function tabCurrent(href: string, all: string[], at?: string): boolean {
  const norm = (x: string) => x.replace(/[?#].*$/, '').replace(/\/$/, '');
  const over = (path: string) => all.filter(x => path === norm(x) || path.startsWith(norm(x) + '/')).sort((a, b) => norm(b).length - norm(a).length)[0];
  const here = norm(location.pathname), best = all.find(x => norm(x) === here) ?? (at && over(norm(at))) ?? over(here);
  return best !== undefined && norm(best) === norm(href);
}

/** A list's or a card's head (docs/frame.md §1.7 R23): its name, `n` how many there are, `about` it behind the i, what it `says`
 * besides in small letters; and at the line's end its `tools`: the way to where the rest is, what makes a new one, its ⋯. */
export interface Heading { name: Child; n?: number; about?: Child; says?: Child; tools?: Child }
const isHeading = (x: Child | Heading): x is Heading => !!x && typeof x === 'object' && !Array.isArray(x) && !(x instanceof Node) && 'name' in x;

export function sectionHead(x: Heading): HTMLElement {
  const name = h('h2', null, x.name, x.n !== undefined && count(x.n), x.about && [' ', help(x.about)]);
  return x.tools || x.says ? h('div', { class: 'section-head' }, name, x.says && h('span', { class: 'small muted' }, x.says), x.tools && h('div', { class: 'head-tools' }, x.tools)) : name;
}

/** How many there are of what it stands after: a small number, never brackets in the name. */
export const count = (n: number): HTMLElement => h('span', { class: 'badge' }, n.toLocaleString(locale()));

export function section(heading: Child | Heading, ...body: Child[]): HTMLElement {
  return h('section', { class: 'card section' }, isHeading(heading) ? sectionHead(heading) : heading && h('h2', null, heading), ...body);
}

export function empty(text: string): HTMLElement {
  return h('p', { class: 'empty muted' }, text);
}

/** One line of help, shown when asked for: the only place an explanation lives (§5 R3). */
export function help(text: Child): HTMLElement {
  const words = h('p', null, text);
  const d = h('details', { class: 'help' }, h('summary', { title: t('도움말') }, 'i'), words) as HTMLDetailsElement;
  const away = (ev: Event) => { if (!(ev.target instanceof Node && d.contains(ev.target))) d.open = false; };
  const esc = (ev: Event) => { if ((ev as KeyboardEvent).key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); d.open = false; d.querySelector('summary')?.focus(); } };
  d.addEventListener('toggle', () => {
    for (const [f, fn] of [['pointerdown', away], ['focusin', away], ['keydown', esc]] as const) d.open ? document.addEventListener(f, fn, true) : document.removeEventListener(f, fn, true);
    if (!d.open) return;
    words.style.setProperty('--shift', '0px');
    const r = words.getBoundingClientRect(), edge = document.documentElement.clientWidth - 12;
    if (r.right > edge) words.style.setProperty('--shift', `${Math.max(12 - r.left, edge - r.right)}px`);
    if (r.bottom > innerHeight) words.scrollIntoView({ block: 'nearest' });
  });
  words.addEventListener('click', ev => ev.preventDefault());  // reading it is no press on the label it stands in
  return d;
}

/** What a thing says of itself under its name (its id, its state, its numbers): data, not an explanation. */
export function meta(...children: Child[]): HTMLElement {
  return h('p', { class: 'meta' }, ...children);
}

export function tag(text: Child, kind = ''): HTMLElement {
  return h('span', { class: `tag ${kind}`.trim() }, text);
}

// ── messages ──────────────────────────────────────────────────────────────

let toastTimer: number | undefined;

/** A result from elsewhere than where it was asked (saved, failed), one at a time, gone on its own; with
 * one action when there is one (undo). The result of an action in place is shown in place, not here. */
export function flash(kind: 'ok' | 'error', text: string, action?: { label: string; run: () => void }): void {
  document.querySelector('.toast')?.remove();
  window.clearTimeout(toastTimer);
  const el = h('p', { class: `flash toast ${kind}`, role: kind === 'error' ? 'alert' : 'status' }, text,
    action && h('button', { type: 'button', class: 'link', onclick: () => { action.run(); el.remove(); } }, action.label));
  el.addEventListener('click', ev => { if ((ev.target as HTMLElement).tagName !== 'BUTTON') el.remove(); });
  document.body.appendChild(el);
  toastTimer = window.setTimeout(() => el.remove(), kind === 'error' || action ? 12000 : 4000);
}

let pending: ['ok' | 'error', string] | null = null;

/** A message for the page about to be shown (after go()): the router shows it once that page is drawn. */
export function flashNext(kind: 'ok' | 'error', text: string): void {
  pending = [kind, text];
}

export function showPending(): void {
  if (pending) flash(...pending);
  pending = null;
}

// ── actions ───────────────────────────────────────────────────────────────

/** Where word of what stood in the way is left and read: the app that declares it (the site file's `reports`). */
const heard = (): { post: string; page: string } | undefined => frame.uid ? frame.cards.find(c => c.reports)?.reports : undefined;

/** Say what stood in the way (docs/board.md, "Reports"): the words, and the page they were said on — its place among
 * the site's pages, not what was open in it. `what` is what they saw, to go on from. */
export async function report(what = ''): Promise<void> {
  const to = heard();
  if (!to) return;
  const names = location.pathname.split('/').slice(1), own = names.findIndex(s => !/^[a-z-]+$/.test(s));
  const at = `/${(own < 0 ? names : names.slice(0, own)).join('/')}`;
  const text = h('textarea', { name: 'report', class: 'long', required: true, maxlength: 2000, placeholder: t('무엇을 하려다 어디서 막혔나요?') }, what && `${what}\n`);
  if (!await dialog(t('불편 알리기'), h('div', null, h('label', null, t('내용'), text),
    h('p', { class: 'muted small' }, t('화면의 주소 {at} 이 함께 가고, 나와 관리자만 봅니다.', { at }))), { ok: t('보내기') })) return;
  if (await act(null, () => api(to.post).post('', { text: text.value, at }))) {
    flash('ok', t('알렸습니다. 답은 보드의 제보에 남습니다.'), { label: t('보기'), run: () => go(to.page) });
  }
}

/** Run an action: the button waits while it runs; a refusal is shown; what succeeded shows in place. A fault of the
 * service's own can be told of from where it is shown. */
export async function act<T>(button: HTMLButtonElement | null, fn: () => Promise<T>): Promise<T | undefined> {
  if (button) button.disabled = true;
  try {
    return await fn();
  } catch (e) {
    flash('error', message(e), e instanceof ApiError && e.status >= 500 && heard() ? { label: t('알리기'), run: () => void report(message(e)) } : undefined);
    return undefined;
  } finally {
    if (button) button.disabled = false;
  }
}

/** A button: one verb, and the action it runs (held while it runs). kind: '' | 'secondary' | 'danger' | 'link'. */
export function button(text: string, fn: (b: HTMLButtonElement) => void | Promise<unknown>, kind = ''): HTMLButtonElement {
  const b = h('button', { type: 'button', class: kind || null }, text);
  b.addEventListener('click', () => void act(b, async () => fn(b)));
  return b;
}

/** A switch: on or off, kept at once; it springs back when the keeping fails. */
// A switch (label.switch: toggle() below, and the server pages' own) takes Enter as it takes Space, on every page that
// loads the frame: inside a form Enter would send the form instead (the sign-in's 'remember this device', 2026-12-14).
document.addEventListener('keydown', ev => {
  const el = ev.target;
  if (ev.key !== 'Enter' || ev.isComposing || ev.repeat || !(el instanceof HTMLInputElement) || el.type !== 'checkbox'
      || !el.closest('label.switch') || el.disabled) return;
  ev.preventDefault();
  el.click();
});

// A table of records names each cell's column on the cell (data-label), so a phone shows a row as a card of named values
// (parts.css, ≤560px; docs/frame.md §1.7 R11) — the tables the pages draw and the server's pages' alike, as they appear.
function labelCells(): void {
  for (const table of document.querySelectorAll<HTMLTableElement>('.table-wrap > table:not(.files)')) {
    const names = [...table.querySelectorAll<HTMLElement>('thead th')].map(th => th.dataset.name ?? th.textContent?.trim() ?? '');
    for (const tr of table.querySelectorAll('tbody tr'))
      [...tr.children].forEach((td, i) => { const n = (td as HTMLTableCellElement).colSpan > 1 ? '' : names[i] ?? ''; if (td.getAttribute('data-label') !== n) td.setAttribute('data-label', n); });
  }
}
let labelling = 0;
new MutationObserver(() => { labelling ||= requestAnimationFrame(() => { labelling = 0; labelCells(); }); })
  .observe(document.documentElement, { childList: true, subtree: true });
labelCells();

export function toggle(label: Child, on: boolean, fn: (on: boolean) => Promise<unknown>, attrs: Record<string, unknown> = {}): HTMLLabelElement {
  const input = h('input', { type: 'checkbox', checked: on, ...attrs });
  input.addEventListener('change', () => {
    const want = input.checked;
    input.disabled = true;
    fn(want).catch(e => { input.checked = !want; flash('error', message(e)); }).finally(() => { input.disabled = false; });
  });
  return h('label', { class: 'switch' }, input, label);
}

/** One choice of several, kept at once. */
export function select(name: string, choices: [string, string][], value: string, fn: (v: string) => Promise<unknown>): HTMLSelectElement {
  const el = h('select', { name }, choices.map(([v, label]) => h('option', { value: v, selected: v === value }, label)));
  el.addEventListener('change', () => {
    const was = value;
    value = el.value;
    el.disabled = true;
    fn(el.value).catch(e => { el.value = was; value = was; flash('error', message(e)); }).finally(() => { el.disabled = false; });
  });
  return el;
}

/** One of several, in one tray (a filter, a view, a setting): the chosen one is raised. `attrs`: `data-row` names the row
 * when choosing draws the page again, so that its mark still goes from where it was. */
export function choice(choices: [string, Child][], value: string, fn: (v: string) => void, attrs: Record<string, unknown> = {}): HTMLElement {
  const name = String(attrs['data-row'] ?? attrs['data-look'] ?? '');
  const row = h('div', { class: 'segs', role: 'group', ...attrs }, choices.map(([v, label]) =>
    h('button', { type: 'button', 'aria-pressed': String(v === value), onclick: (ev: Event) => {
      if (v === value) return;
      value = v;
      for (const b of row.children) b.setAttribute('aria-pressed', String(b === ev.currentTarget));
      settle(row, name);
      fn(v);
    } }, label)));
  return settle(row, name);
}

/** A form that, when submitted, runs `fn` with its button held. */
export function form(attrs: Record<string, unknown>, fn: (f: HTMLFormElement, b: HTMLButtonElement | null) => Promise<void>,
                     ...children: Child[]): HTMLFormElement {
  const f = h('form', { ...attrs }, ...children);
  f.addEventListener('submit', ev => {
    ev.preventDefault();
    const b = (ev as SubmitEvent).submitter as HTMLButtonElement | null;
    void fn(f, b);
  });
  return f;
}

/** A question (or a form) in a dialog: true when confirmed. `danger`: the confirming button is the red one;
 * `confirmWith`: a word the person must type (the name of what is being destroyed); `justClose`: the sheet
 * applies as the person goes (switches), so its one button closes it. */
export function dialog(heading: string, body: Child, opts: { ok?: string; cancel?: string; danger?: boolean; confirmWith?: string; justClose?: boolean } = {}): Promise<boolean> {
  return new Promise(resolve => {
    const okBtn = h('button', { type: 'submit', class: opts.danger ? 'danger' : opts.justClose ? 'secondary' : null, disabled: !!opts.confirmWith },
                    opts.ok ?? (opts.justClose ? t('닫기') : t('확인')));
    const typed = opts.confirmWith && h('input', { type: 'text', autocomplete: 'off', 'aria-label': opts.confirmWith,
                                                 oninput: (ev: Event) => { okBtn.disabled = (ev.target as HTMLInputElement).value.trim() !== opts.confirmWith; } });
    const d = h('dialog', null,
      form({ method: 'dialog' }, async () => { d.close('ok'); },
        h('h2', null, heading), body, typed && h('label', null, typed),
        h('div', { class: 'actions' },
          !opts.justClose && h('button', { type: 'button', class: 'secondary', onclick: () => d.close('') }, opts.cancel ?? t('취소')), okBtn)));
    d.addEventListener('close', () => { resolve(d.returnValue === 'ok'); d.remove(); });
    // Esc does not throw away a text being written without asking
    d.addEventListener('cancel', ev => {
      const said = d.querySelector<HTMLDetailsElement>('details.help[open]');
      if (said) { said.open = false; ev.preventDefault(); return; }  // the words opened last close first
      if ([...d.querySelectorAll('textarea')].some(x => x.value.trim() && x.value !== x.defaultValue) && !confirm(t('쓰던 글을 버릴까요?'))) ev.preventDefault();
    });
    // Enter confirms wherever the focus is — a select, a checkbox, a switch, the dialog itself — not only in a text
    // input (the form's implicit submission); a textarea keeps Enter, a button keeps its own; Esc is the dialog's own
    d.addEventListener('keydown', ev => {
      if (ev.key !== 'Enter' || ev.isComposing) return;
      const el = ev.target as HTMLElement;
      if (el.tagName === 'TEXTAREA' || el.tagName === 'BUTTON' || el.tagName === 'A' || el.closest('.menu')) return;
      if (el.closest('form') !== d.firstElementChild) return;  // a form of its own inside the sheet (a line to add): its Enter is its own
      ev.preventDefault();
      if (!okBtn.disabled) okBtn.click();
    });
    document.body.appendChild(d);
    d.showModal();
    // a question with no field: the confirming button has the focus, so Enter confirms (and Esc cancels)
    if (!d.querySelector('input, select, textarea') && !okBtn.disabled) okBtn.focus();
  });
}

// ── the page's keys (docs/frame.md §5 R14): declared once, run from one place, shown with ? ──────────

export interface Key { key: string; label: string; run: () => void | Promise<unknown>; when?: () => boolean }
let pageKeys: Key[] = [];
let keysInstalled = false;

/** Where typing happens: a letter there is text, not a shortcut (a box or a radio takes no text: its page's keys stay). */
function typing(el: EventTarget | null): boolean {
  const e = el as HTMLElement | null;
  if (e instanceof HTMLInputElement) return !['checkbox', 'radio', 'button', 'submit', 'reset'].includes(e.type);
  return !!e && (['TEXTAREA', 'SELECT'].includes(e.tagName) || e.isContentEditable);
}

/** The page's shortcuts: `key` as KeyboardEvent.key ('t', '/', 'ArrowLeft', 'Escape'; 'Shift+?'-style modifiers
 * as 'Alt+ArrowLeft'); a letter is not taken while typing, Escape and the arrows with Alt are. Called by a page when
 * it draws; the next page replaces the set. ? (Shift+/) shows the list. */
export function keys(list: Key[]): void {
  pageKeys = list;
  if (keysInstalled) return;
  keysInstalled = true;
  document.addEventListener('keydown', ev => {
    if (ev.defaultPrevented || ev.isComposing || document.querySelector('dialog[open]') || openMenu || openPeek) return;
    const combo = `${ev.altKey ? 'Alt+' : ''}${ev.ctrlKey || ev.metaKey ? 'Ctrl+' : ''}${ev.key}`;
    // a page that declared no keys has none to list (or keeps a list of its own: the equations')
    if (ev.key === '?' && pageKeys.length && !typing(ev.target)) { ev.preventDefault(); void keysDialog(); return; }
    const hit = pageKeys.find(k => k.key === combo && (!k.when || k.when()));
    if (!hit) return;
    if (typing(ev.target) && !(ev.key === 'Escape' || ev.altKey || ev.ctrlKey || ev.metaKey)) return;
    ev.preventDefault();
    void act(null, async () => hit.run());
  });
}

const KEY_WORDS: Record<string, string> = { ArrowLeft: '←', ArrowRight: '→', ArrowUp: '↑', ArrowDown: '↓', Escape: 'Esc', ' ': 'Space' };

/** The list of the page's keys, as declared — nothing is written here that the page did not declare. */
export function keysDialog(): Promise<boolean> {
  const word = (k: string) => k.split('+').map(p => KEY_WORDS[p] ?? p).join(' + ');
  const rows = pageKeys.filter(k => !k.when || k.when()).map(k => h('li', null, h('kbd', null, word(k.key)), h('span', null, k.label)));
  return dialog(t('이 페이지의 키'), h('ul', { class: 'keys' }, rows, h('li', null, h('kbd', null, '?'), h('span', null, t('이 목록')))), { justClose: true });
}

// ── the menu: an object's actions, at its place (docs/frame.md §5 R10) ────

export interface MenuItem { label: Child; detail?: Child; run: () => void | Promise<unknown>; danger?: boolean; disabled?: boolean; kbd?: string }
export interface MenuSection { title?: string; items: MenuItem[] }
export type MenuAt = { x: number; y: number } | HTMLElement;

let openMenu: HTMLElement | null = null;

export function closeMenu(): void {
  openMenu?.remove();
  openMenu = null;
}

/** Where a popup goes: under the pointer, or under the element it belongs to; never off the screen. */
function placeAt(el: HTMLElement, at: MenuAt): void {
  const r = at instanceof HTMLElement ? at.getBoundingClientRect() : null;
  const pt = at instanceof HTMLElement ? { x: 0, y: 0 } : at;
  let x = r ? r.left : pt.x, y = r ? r.bottom + 4 : pt.y;
  const w = el.offsetWidth, hgt = el.offsetHeight;
  if (x + w > innerWidth - 8) x = Math.max(8, (r ? r.right : pt.x) - w);
  if (y + hgt > innerHeight - 8) y = Math.max(8, (r ? r.top - 4 : pt.y) - hgt);
  el.style.left = `${x}px`;
  el.style.top = `${y}px`;
}

/** The actions of a thing, where it is: a list under the pointer (a right-click), or under its ⋯ button.
 * One line per item — a bold keyword and a dim detail; ↑↓ move, Enter runs, Esc and a click outside close;
 * the focus goes back to where it came from. A menu with one item is still a menu: the place is the point. */
export function menu(at: MenuAt, sections: MenuSection[], opts: { label?: string } = {}): HTMLElement {
  closeMenu();
  const back = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const el = h('div', { class: 'menu', role: 'menu', 'aria-label': opts.label ?? t('메뉴') },
    sections.filter(s => s.items.length).map((s, i) => [
      i > 0 && h('hr'),
      s.title && h('div', { class: 'menu-title' }, s.title),
      s.items.map(it => h('button', { type: 'button', role: 'menuitem', class: `menu-item${it.danger ? ' danger' : ''}`, disabled: it.disabled || null,
                                      onclick: () => { done(); void act(null, async () => it.run()); } },
        h('strong', null, it.label), it.detail && h('span', { class: 'detail' }, it.detail), it.kbd && h('kbd', null, it.kbd))),
    ]));
  const done = () => { if (openMenu === el) { el.remove(); openMenu = null; back?.focus(); } };
  const items = () => Array.from(el.querySelectorAll<HTMLButtonElement>('.menu-item:not(:disabled)'));
  el.addEventListener('keydown', ev => {
    const list = items();
    const i = list.indexOf(document.activeElement as HTMLButtonElement);
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); list[(i + (ev.key === 'ArrowDown' ? 1 : list.length - 1)) % list.length]?.focus(); }
    else if (ev.key === 'Home') { ev.preventDefault(); list[0]?.focus(); }
    else if (ev.key === 'End') { ev.preventDefault(); list[list.length - 1]?.focus(); }
    else if (ev.key === 'Escape' || ev.key === 'Tab') { ev.preventDefault(); done(); }
  });
  document.body.appendChild(el);
  openMenu = el;
  placeAt(el, at);
  const outside = (ev: Event) => { if (!el.contains(ev.target as Node)) { done(); off(); } };
  const off = () => { document.removeEventListener('pointerdown', outside, true); window.removeEventListener('resize', done); window.removeEventListener('scroll', scrolled, true); };
  const scrolled = (ev: Event) => { if (!(ev.target instanceof HTMLInputElement)) done(); };  // a field goes back to its first letters as it is left: the page stays
  setTimeout(() => { if (openMenu === el) { document.addEventListener('pointerdown', outside, true); window.addEventListener('resize', done); window.addEventListener('scroll', scrolled, true); } });
  items()[0]?.focus();
  return el;
}

/** A thing that has a menu: the right-click, and Shift+F10 (or the menu key) while it has the focus, open the
 * same one. `build` says what the menu holds now; null for nothing. */
export function onMenu(el: HTMLElement, build: () => MenuSection[] | null, opts: { label?: string } = {}): HTMLElement {
  el.addEventListener('contextmenu', ev => {
    const sections = build();
    if (!sections) return;
    ev.preventDefault();
    ev.stopPropagation();
    menu({ x: ev.clientX, y: ev.clientY }, sections, opts);
  });
  el.addEventListener('keydown', ev => {
    if ((ev.shiftKey && ev.key === 'F10') || ev.key === 'ContextMenu') {
      const sections = build();
      if (!sections) return;
      ev.preventDefault();
      ev.stopPropagation();
      menu(el, sections, opts);
    }
  });
  return el;
}

/** The ⋯ button of a row or a head: the same menu, under it. */
export function menuButton(build: () => MenuSection[], label: string = t('더 보기')): HTMLButtonElement {
  const b = h('button', { type: 'button', class: 'more', 'aria-label': label, title: label, 'aria-haspopup': 'menu',
                          onclick: (ev: MouseEvent) => { ev.stopPropagation(); menu(b, build(), { label }); } }, '⋯');
  return b;
}

// ── a line that opens ──────────────────────────────────────────────────────

/** A thing in a list to be looked through (docs/frame.md §5 R15): its title, and at the end of the line what tells it from
 * the others (whose, when). What it holds is drawn under it when it is asked for, the first time, and not before.
 * `marks`: tags after the title; `hint`: words under it, when the title alone does not say why it is in the list;
 * `menu`: its ⋯, by the right-click too; `toggled` is told when it opens and closes. */
export interface Fold { title: string; marks?: Child; aside?: Child; hint?: Child; body: () => Child | Promise<Child>;
                        menu?: () => MenuSection[]; open?: boolean; toggled?: (open: boolean) => void }

export function fold(one: Fold, attrs: Record<string, unknown> = {}): HTMLElement {
  const body = h('div', { class: 'fold-body' });
  let drawn = false;
  const draw = async (): Promise<void> => {
    if (drawn) return;
    drawn = true;
    try { replace(body, await one.body()); }
    catch (e) { drawn = false; replace(body, h('p', { class: 'flash error' }, message(e))); }  // closed and opened again, it is asked again
  };
  const lid = h('details', { open: !!one.open }, h('summary', null,
    h('span', { class: 'fold-head' }, h('span', { class: 'fold-title', title: one.title }, one.title), one.marks),
    one.aside && h('span', { class: 'fold-aside' }, one.aside), one.hint && h('span', { class: 'fold-hint' }, one.hint)), body);
  lid.addEventListener('toggle', () => { if (lid.open) void draw(); one.toggled?.(lid.open); });
  if (one.open) void draw();
  if (one.menu) onMenu(lid.querySelector('summary')!, one.menu, { label: one.title });
  return h('article', { ...attrs, class: `fold ${attrs.class ?? ''}`.trim() }, lid, one.menu && menuButton(one.menu, t('{title} 메뉴', { title: one.title })));
}

/** The lines of a list: the first `few`, and the rest at a press (never one alone: it takes no more room than the word for
 * it). One that is open is never among the rest. */
export function folds(lines: HTMLElement[], few = lines.length): HTMLElement {
  const shown = Math.max(few, lines.map(x => x.querySelector('details')?.open).lastIndexOf(true) + 1), rest = lines.length - shown;
  const list = h('div', { class: 'folds' }, rest > 1 ? lines.slice(0, shown) : lines);
  if (rest > 1) list.append(h('p', { class: 'folds-more' }, button(t('{n}개 더', { n: rest }), () => { replace(list, lines); lines[shown].querySelector('summary')?.focus(); }, 'link')));
  return list;
}

// ── the peek: a thing's card, at its place ────────────────────────────────

let openPeek: { el: HTMLElement; close: () => void } | null = null;

export function closePeek(): void {
  openPeek?.close();
}

/** A small card where a thing is: the thing at a glance, or the one line that makes a new one — between its
 * line in a list and its dialog or page. Not modal, one at a time: Esc closes it and gives the focus back; a
 * press, a wheel or a touch-move outside it closes it, and so does the focus going elsewhere; a menu opened
 * from inside belongs to it. The page's keys rest while it is open. Placed as a menu is; on a narrow screen
 * parts.css lays it across the bottom edge. */
export function peek(at: MenuAt, body: Child, opts: { label: string; onClose?: () => void }): { el: HTMLElement; close: () => void } {
  closePeek();
  closeMenu();
  const back = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const el = h('div', { class: 'peek', role: 'dialog', 'aria-label': opts.label, tabindex: '-1' }, body);
  const mine = (n: EventTarget | null) => n instanceof Node && (el.contains(n) || (n instanceof Element && !!n.closest('.menu')));
  let open = true;
  const close = (refocus = false) => {
    if (!open) return;
    open = false;
    document.removeEventListener('pointerdown', away, true);
    document.removeEventListener('wheel', away, true);
    document.removeEventListener('touchmove', away, true);
    document.removeEventListener('keydown', key, true);
    window.removeEventListener('resize', again);
    el.remove();
    if (openPeek === handle) openPeek = null;
    opts.onClose?.();
    if (refocus && back?.isConnected) back.focus();
  };
  const away = (ev: Event) => { if (!mine(ev.target)) close(); };
  const key = (ev: KeyboardEvent) => {
    if (ev.key !== 'Escape' || openMenu || document.querySelector('dialog[open]')) return;
    ev.preventDefault(); ev.stopPropagation(); close(true);
  };
  const again = () => { if (at instanceof HTMLElement && !at.isConnected) close(); else placeAt(el, at); };
  const handle = { el, close: () => close() };
  el.addEventListener('focusout', ev => { const to = ev.relatedTarget; if (to instanceof Element && !mine(to) && !to.closest('dialog')) close(); });
  document.body.appendChild(el);
  placeAt(el, at);
  openPeek = handle;
  setTimeout(() => {
    if (!open) return;
    document.addEventListener('pointerdown', away, true);
    document.addEventListener('wheel', away, { capture: true, passive: true });
    document.addEventListener('touchmove', away, { capture: true, passive: true });
    window.addEventListener('resize', again);
  });
  document.addEventListener('keydown', key, true);
  (el.querySelector<HTMLElement>('input:not([hidden]), select:not([hidden]), textarea, button') ?? el).focus();
  return handle;
}

// ── moving about ──────────────────────────────────────────────────────────

/** Go to a page of the site without a reload: the shell draws it (web/src/main.ts). */
export function go(path: string): void {
  step(path);
  window.dispatchEvent(new PopStateEvent('popstate'));
}

/** A move: a link. Every link to a page of the site goes without a reload, the header's and an app's own alike: the
 * shell takes the press (web/src/main.ts), so a plain `a` is as good. */
export function link(href: string, ...children: Child[]): HTMLAnchorElement {
  return h('a', { href }, ...children);
}

/** What makes a new one of a list, on a page of its own: it stands in the list's head as the buttons there do. */
export function newLink(href: string, text: string): HTMLAnchorElement {
  const a = link(href, text);
  a.className = 'button secondary';
  return a;
}

/** The first thing to do on a page that has nothing yet: the one link that looks like a button. */
export function primaryLink(href: string, text: string): HTMLAnchorElement {
  const a = link(href, text);
  a.className = 'primary';
  return a;
}

export { lang, prefs };
