// A book in a window as large as it: the pictures of a folder as its pages, one at a time, two beside each other as they lie
// open, or one under another; from left to right or from right to left; and at its end the next one. Whoever opens it says
// where the person was, how this book is read, and keeps both (book.ts).

import { button, choice, h, late, replace, toggle } from '/auth/static/site.js';
import type { Fined } from '/apps/site/shared/1/fineset.js';
import { hold } from '/apps/site/shared/1/hold.js';
import { BACK, FINE, FULL, NEXT, TAKE, filled, icon, isFined, unseen } from '/apps/site/shared/1/whole.js';
import type { Act } from '/apps/site/shared/1/whole.js';
import { t } from './i18n';

export interface Page { name: string; path: string; width: number; height: number }  // 0: not known yet
/** How a book is read. `lay`: 'auto' is two pages where the window is wide enough. `cover`: the first page lies alone.
 * `halve`: a picture of two pages is read as two, where one is shown at a time. */
export interface How { lay: 'auto' | 'one' | 'two' | 'down'; way: 'ltr' | 'rtl'; fit: 'page' | 'width'; cover: boolean; halve: boolean }
export const HOW: How = { lay: 'auto', way: 'ltr', fit: 'page', cover: true, halve: false };
/** `key` names it to whoever opened it; `for`: what else is read this way, a series ('': this book alone). */
export interface Book { key: string; name: string; pages: Page[]; at: number; how: How; for: string }
export interface Desk {
  raw(path: string): string;
  /** A small picture of it, when one is at hand: it stands there until the page has come. */
  small?(path: string): string | undefined;
  /** The page that is open now, each time it is another. */
  at(i: number, book: Book): void;
  how(how: How, book: Book): void;
  /** The book before or after this one, or none. */
  beside(by: 1 | -1, book: Book): { name: string; about: string; face(): HTMLElement; open(): Promise<Book> } | null;
  acts?: Act[];
  shut(): void;
}

const GEAR = 'M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5', SHUT = 'M6 6l12 12M18 6L6 18', FIRST = 'M17 5l-7 7 7 7M7 5v14', LAST = 'M7 5l7 7-7 7M17 5v14';
const PAPER = .7;     // how wide a page is for its height, while nothing has said
const LARGER = 2.5;   // a small picture is made no larger than this many times
const COLUMN = 832;   // px, the widest page of those one under another, unless they are as wide as the window
const wide = (p: Page): boolean => p.width > p.height * 1.05;

interface Leaf { page: number; half?: 'left' | 'right' }

/** What lies open together, in the order it is read: the leaves of each opening. */
export function openings(pages: Page[], two: boolean, { way, cover, halve }: Pick<How, 'way' | 'cover' | 'halve'>): Leaf[][] {
  const out: Leaf[][] = [];
  pages.forEach((p, i) => {
    if (wide(p)) { out.push(...(halve && !two ? (way === 'rtl' ? ['right', 'left'] as const : ['left', 'right'] as const).map(half => [{ page: i, half }]) : [[{ page: i }]])); return; }
    const last = out.at(-1), mate = last?.length === 1 ? last[0].page : -1;
    if (two && mate >= 0 && !wide(pages[mate]) && !(cover && mate === 0)) last!.push({ page: i }); else out.push([{ page: i }]);
  });
  return out;
}

export function read(first: Book, desk: Desk): void {
  let book = first, now = 0, open: Leaf[][] = [], at = 0;
  const pics = new Map<number, HTMLImageElement>();
  const spread = h('div', { class: 'reader-spread' }), stage = h('div', { class: 'whole-stage' }, spread), down = h('div', { class: 'reader-down', tabindex: '-1' });
  const name = h('b'), about = h('span', { class: 'small' }), count = h('span', { class: 'reader-count' });
  const act = (d: string, label: string, run: () => void): HTMLButtonElement => h('button', { type: 'button', class: 'whole-act', 'aria-label': label, title: label, onclick: run }, icon(d));
  const slider = h('input', { type: 'range', min: 1, step: 1, 'aria-label': t('쪽') });
  const before = act(FIRST, '', () => void other(-1)), after = act(LAST, '', () => void other(1));
  const sheet = h('div', { class: 'reader-how', hidden: true });
  const gear = act(GEAR, t('보는 방법'), () => settings(sheet.hidden));
  gear.setAttribute('aria-expanded', 'false');
  let fine: Fined | null = null;
  const finer = act(FINE, t('보기 다듬기'), () => { settings(false); void refine(!fine?.shown()); });
  finer.setAttribute('aria-expanded', 'false');
  /** How the pages are to look (web/shared/1/fineset.ts): brought when it is asked for, or was asked for the last time. */
  async function refine(on: boolean): Promise<void> {
    if (!fine) {
      const { fined } = await late(() => import('/apps/site/shared/1/fineset.js'));
      if (!d.isConnected) return;
      const seen = (): { img: HTMLImageElement; in: Element | null }[] => { const at = (under() ? down : stage).getBoundingClientRect(); return [...(under() ? down : spread).querySelectorAll<HTMLImageElement>('.leaf img')].filter(img => { const r = img.getBoundingClientRect(); return r.bottom > at.top && r.top < at.bottom && r.right > at.left && r.left < at.right; }).map(img => ({ img, in: img.closest('.leaf') })); };
      fine ??= fined(pages, 'book', seen, () => { const img = pics.get(at); return img?.isConnected ? { img, name: book.pages[at].name } : null; }, now_ => finer.setAttribute('aria-expanded', String(now_)), coming);
      if (!fine.el.isConnected) all.append(fine.el);
    }
    fine.show(on);
    if (!on) d.focus();
  }
  const left = act(BACK, '', () => side(-1)), right = act(NEXT, '', () => side(1));
  left.classList.add('back'); right.classList.add('next');
  const take = h('a', { class: 'whole-act', 'aria-label': t('내려받기'), title: t('내려받기'), download: '' }, icon(TAKE));
  const pages = h('div', { class: 'reader-pages' }, stage, down);
  const all = h('div', { class: 'reader-room' }, pages,  // what fills the screen: a dialog itself may not
    h('div', { class: 'whole-head' }, h('p', null, name, about), finer, gear, desk.acts?.filter(a => a.sign).map(a => act(a.sign, a.label, () => a.run(book.pages[at], () => d.close(), () => turn(1)))), take, document.fullscreenEnabled && act(FULL, t('전체 화면 (F)'), () => filled(all)), act(SHUT, t('닫기'), () => d.close())),
    left, right, h('div', { class: 'reader-foot' }, before, slider, count, after), sheet);
  const d = h('dialog', { class: 'whole reader', 'aria-label': t('책 읽기'), tabindex: '-1', autofocus: true }, all);

  const two = (): boolean => (book.how.lay === 'auto' ? innerWidth >= 700 && innerWidth > innerHeight * 1.1 : book.how.lay === 'two');
  const under = (): boolean => book.how.lay === 'down';
  const rtl = (): boolean => book.how.way === 'rtl' && !under();
  const third = (x: number): -1 | 0 | 1 => (x < innerWidth / 3 ? -1 : x > innerWidth * 2 / 3 ? 1 : 0);
  const held = hold(stage, spread, {
    side: by => { d.classList.add('bare'); return side(by); }, step: by => { if (open[now] || by < 0) turn(by); }, drop: () => d.close(),
    press: x => { const by = held.near() ? 0 : third(x); if (!sheet.hidden) settings(false); else if (fine?.shown()) void refine(false); else if (!by) d.classList.toggle('bare'); else { d.classList.add('bare'); side(by); } },
    twice: x => third(x) === 0 || !sheet.hidden,
    moved: ms => fine?.again(ms),
  });

  // ── the pages ──
  /** A page's picture: one element for as long as it is near, so that one that was fetched ahead is there when it is turned to. */
  function pic(i: number): HTMLImageElement {
    const had = pics.get(i);
    if (had) return had;
    const p = book.pages[i], img = h('img', { alt: p.name, draggable: 'false' });
    img.addEventListener('load', () => {
      if (pics.get(i) !== img) return;  // let go of, or of the book before
      fine?.again();
      const news = Math.abs(img.naturalWidth / img.naturalHeight - p.width / p.height) > .02 || !p.width;  // what the site knew of it was not so, or nothing
      p.width = img.naturalWidth; p.height = img.naturalHeight;
      if (news) { if (under()) (img.closest('.leaf') as HTMLElement | null)?.style.setProperty('--ratio', String(ratio({ page: i }))); else lay(); }
    });
    img.addEventListener('error', () => { if (pics.get(i) === img) { img.replaceWith(unseen(p.name)); pics.delete(i); } });
    img.src = desk.raw(p.path);
    pics.set(i, img);
    return img;
  }
  const ratio = (l: Leaf): number => { const p = book.pages[l.page], r = p.width && p.height ? p.width / p.height : PAPER; return l.half ? r / 2 : r; };
  const leaf = (l: Leaf, img?: HTMLImageElement): HTMLElement => {
    const el = h('div', { class: `leaf${l.half ? ` half ${l.half}` : ''}`, 'data-page': l.page }, img); el.style.setProperty('--ratio', String(ratio(l)));
    const p = book.pages[l.page], small = l.half || Math.max(p.width, p.height) > 8 * Math.min(p.width, p.height) ? undefined : desk.small?.(p.path);
    if (small) el.style.backgroundImage = `url(${small})`;
    return el;
  };

  /** How high an opening is drawn, and the widths of its leaves for a height of one. */
  function laid(here: Leaf[]): { of: number[]; high: number } {
    const of = here.map(ratio), sum = of.reduce((a, b) => a + b, 0), W = stage.clientWidth, H = stage.clientHeight;
    const most = Math.min(...here.map(l => (book.pages[l.page].height || Infinity) * LARGER));
    return { of, high: Math.min(most, W / sum, book.how.fit === 'width' ? Infinity : H) };
  }
  /** The pages that are turned to next, and how wide their pictures will be: drawn by a network before they are looked at (fine.ts). */
  function coming(): { img: HTMLImageElement; width: number }[] {
    if (under()) { const foot = down.getBoundingClientRect().bottom; return [...down.querySelectorAll<HTMLImageElement>('.leaf img')].filter(img => img.getBoundingClientRect().top >= foot).slice(0, 2).map(img => ({ img, width: img.getBoundingClientRect().width })); }
    const next = open[now + 1];
    if (!next) return [];
    const { of, high } = laid(next);
    return next.flatMap((l, k) => { const img = pics.get(l.page); return img ? [{ img, width: of[k] * high * (l.half ? 2 : 1) }] : []; });
  }

  /** Draws the opening where the person is; `end`: they came back to it, and begin at its foot. */
  function draw(end = false): void {
    const here = open[now];
    if (!here) replace(spread, last());
    else {
      const { of, high } = laid(here);
      const near = new Set([now - 1, now, now + 1, now + 2].flatMap(k => open[k]?.map(l => l.page) ?? []));
      for (const [i, img] of pics) if (!near.has(i)) { pics.delete(i); img.removeAttribute('src'); }  // one still on its way is not waited for
      replace(spread, here.map((l, k) => { const el = leaf(l, pic(l.page)); el.style.width = `${of[k] * high}px`; el.style.height = `${high}px`; return el; }));
      for (const i of near) pic(i);
    }
    spread.classList.toggle('rtl', rtl());
    held.fit(end);
    say();
  }
  /** The openings as the book is read now, the person where they were. */
  function lay(): void {
    const half = open[now]?.[0]?.half, ended = open.length > 0 && !open[now];
    open = openings(book.pages, two(), book.how);
    if (ended) { now = open.length; draw(); return; }
    const to = open.findIndex(o => o.some(l => l.page === at && (!half || !l.half || l.half === half)));
    now = to < 0 ? open.findIndex(o => o.some(l => l.page === at)) : to;
    draw();
  }
  /** The words and the slider for where the person is. */
  function say(): void {
    const n = book.pages.length, here = under() ? [{ page: at }] : open[now] ?? [], nos = here.map(l => l.page + 1), done = !under() && !open[now];
    const of = done ? t('끝') : nos.length > 1 ? `${nos[0]}–${nos.at(-1)}` : String(nos[0]);
    count.textContent = `${of} / ${n}`;
    about.textContent = done ? '' : book.pages[at].name;
    take.href = desk.raw(book.pages[at].path); take.download = book.pages[at].name;
    slider.max = String(n); slider.value = String(done ? n : at + 1);
    slider.style.setProperty('--read', `${n > 1 ? 100 * ((done ? n : at + 1) - 1) / (n - 1) : 100}%`);
    const back = rtl() ? right : left, on = rtl() ? left : right;
    for (const [b, label, may] of [[back, t('앞쪽'), now > 0], [on, t('다음 쪽'), !done]] as const) { b.setAttribute('aria-label', label); b.title = label; b.hidden = under() || !may; }
  }
  function go(to: number, end = false): boolean {
    if (to < 0 || to > open.length || to === now) return false;
    now = to;
    if (!open[now]) d.classList.remove('bare');
    else { at = open[now][0].page; desk.at(open[now].at(-1)!.page === book.pages.length - 1 ? book.pages.length - 1 : at, book); }
    draw(end);
    return true;
  }
  function turn(by: 1 | -1): boolean {
    if (by > 0 && !open[now] && desk.beside(1, book)) { void other(1); return true; }  // on from the last page's end: the next book
    return go(now + by, by < 0 && book.how.fit === 'width');
  }
  function side(by: 1 | -1): boolean { return turn(rtl() ? (-by as 1 | -1) : by); }
  /** To a page, by the slider or a key. */
  function to(i: number): void {
    const p = Math.max(0, Math.min(book.pages.length - 1, i));
    if (under()) { const el = down.querySelector<HTMLElement>(`.leaf[data-page="${p}"]`); if (el) down.scrollTop = el.offsetTop; return; }
    go(open.findIndex(o => o.some(l => l.page === p)));
  }

  /** After the last page: what comes next. */
  function last(): HTMLElement {
    const next = desk.beside(1, book);
    return h('div', { class: 'reader-end' }, h('p', null, t('{name} 을(를) 다 읽었습니다.', { name: book.name })),
      next && h('button', { type: 'button', class: 'reader-next', onclick: () => void other(1) }, next.face(), h('span', null, h('span', { class: 'small' }, t('다음')), h('b', null, next.name), h('span', { class: 'small' }, next.about))),
      h('p', { class: 'actions' }, button(t('처음부터'), () => to(0), 'secondary'), button(t('닫기'), () => d.close(), 'secondary')));
  }
  async function other(by: 1 | -1): Promise<void> {
    const b = desk.beside(by, book);
    if (!b) return;
    d.setAttribute('aria-busy', 'true');
    try { show(await b.open()); } finally { d.removeAttribute('aria-busy'); }
    d.focus();
  }

  // ── one under another ──
  let seen: IntersectionObserver | null = null;
  function column(): void {
    seen?.disconnect();
    seen = new IntersectionObserver(all => { for (const e of all) if (e.isIntersecting) { const el = e.target as HTMLElement; seen!.unobserve(el); el.append(pic(Number(el.dataset.page))); } }, { root: down, rootMargin: '150% 0px' });
    down.style.setProperty('--column', book.how.fit === 'width' ? '100%' : `${COLUMN}px`);
    const leaves = book.pages.map((_, i) => leaf({ page: i }));
    replace(down, leaves, last());
    for (const el of leaves) seen.observe(el);
    down.scrollTop = leaves[at]?.offsetTop ?? 0;
    say();
  }
  let asked = 0;
  down.addEventListener('scroll', () => { fine?.again(); asked ||= requestAnimationFrame(() => {
    asked = 0;
    if (!under()) return;
    const all = down.children, line = down.scrollTop + down.clientHeight * .4;
    let lo = 0, hi = book.pages.length - 1;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if ((all[m] as HTMLElement).offsetTop <= line) lo = m; else hi = m - 1; }
    if (down.scrollTop + down.clientHeight > (all[book.pages.length - 1] as HTMLElement).offsetTop + (all[book.pages.length - 1] as HTMLElement).offsetHeight - 4) lo = book.pages.length - 1;
    if (lo !== at) { at = lo; desk.at(at, book); say(); }
  }); }, { passive: true });
  down.addEventListener('click', ev => { if (!(ev.target as Element).closest('button, a')) { if (!sheet.hidden) settings(false); else if (fine?.shown()) void refine(false); else d.classList.toggle('bare'); } });

  // ── the book, and how it is read ──
  function set(change: Partial<How>): void { book.how = { ...book.how, ...change }; desk.how(book.how, book); arrange(); settings(true); }
  function arrange(): void {
    d.classList.toggle('down', under()); d.classList.toggle('rtl', rtl());
    stage.hidden = under(); down.hidden = !under();
    slider.dir = rtl() ? 'rtl' : 'ltr';
    pics.clear();
    if (under()) { open = []; replace(spread); column(); } else { seen?.disconnect(); replace(down); now = Math.max(0, now); lay(); }
  }
  function show(b: Book): void {
    book = b; at = Math.max(0, Math.min(b.pages.length - 1, b.at)); now = 0; open = [];
    name.textContent = b.name;
    for (const [el, by, label] of [[before, -1, (n: string) => t('앞 권: {name}', { name: n })], [after, 1, (n: string) => t('다음 권: {name}', { name: n })]] as const) {
      const o = desk.beside(by, b), said = o ? label(o.name) : '';
      el.classList.toggle('none', !o); el.disabled = !o;
      el.setAttribute('aria-label', said); el.title = said;
    }
    arrange();
    desk.at(at, b);
  }
  function settings(on: boolean): void {
    sheet.hidden = !on;
    if (on && fine?.shown()) fine.show(false);
    gear.setAttribute('aria-expanded', String(on));
    if (!on) return;
    const had = sheet.contains(document.activeElement) ? document.activeElement!.closest<HTMLElement>('[data-row]')?.dataset.row ?? 'switch' : '';
    const { lay: l, way, fit, cover, halve } = book.how, row = (label: string, what: HTMLElement) => h('div', { class: 'reader-row' }, h('span', { class: 'small muted' }, label), what);
    const one = !two() && l !== 'down';
    replace(sheet,
      row(t('펼치기'), choice([['auto', t('자동')], ['one', t('한 쪽')], ['two', t('두 쪽')], ['down', t('아래로')]], l, v => set({ lay: v as How['lay'] }), { 'data-row': 'reader-lay' })),
      l !== 'down' && row(t('넘기는 방향'), choice([['ltr', t('왼쪽부터 →')], ['rtl', t('← 오른쪽부터')]], way, v => set({ way: v as How['way'] }), { 'data-row': 'reader-way' })),
      row(t('크기'), choice([['page', l === 'down' ? t('알맞게') : t('쪽 전체')], ['width', t('폭에 맞춤')]], fit, v => set({ fit: v as How['fit'] }), { 'data-row': 'reader-fit' })),
      !one && l !== 'down' && toggle(t('첫 쪽은 따로 (표지)'), cover, async v => set({ cover: v })),
      one && toggle(t('두 쪽을 한 장에 담은 그림은 나눠 보기'), halve, async v => set({ halve: v })),
      h('p', { class: 'small muted' }, book.for ? t('{name} 의 책은 모두 이렇게 봅니다.', { name: book.for }) : t('이 책은 다음에도 이렇게 봅니다.')),
      h('p', { class: 'small muted' }, t('가운데를 누르면 메뉴가 나타나고 사라집니다.')));
    if (had) sheet.querySelector<HTMLElement>(had === 'switch' ? 'input' : `[data-row="${had}"] [aria-pressed=true]`)?.focus();  // drawn again: the hand stays where it was
  }

  slider.addEventListener('input', () => to(Number(slider.value) - 1));
  slider.addEventListener('change', () => d.focus());
  d.addEventListener('keydown', ev => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    if (ev.key === 'Escape' && fine?.shown()) { ev.preventDefault(); void refine(false); return; }
    if (ev.key === 'Escape' && !sheet.hidden) { ev.preventDefault(); off(); return; }
    const el = ev.target as HTMLElement, k = ev.key.length === 1 ? ev.key.toLowerCase() : ev.key;
    if (el.closest('.reader-how, .room-sheet')) return;
    if ((k === ' ' || k === 'Enter') && el.closest('button, a')) return;
    const page = (by: 1 | -1): void => { if (under()) down.scrollBy({ top: by * down.clientHeight * .85, behavior: 'smooth' }); else if (!held.scroll(by)) turn(by); };
    const line = (by: 1 | -1): void => { if (under()) down.scrollBy({ top: by * 80 }); else if (!held.scroll(by / 4)) turn(by); };
    const keys: Record<string, () => unknown> = { ArrowLeft: () => (under() ? to(at - 1) : side(-1)), ArrowRight: () => (under() ? to(at + 1) : side(1)), ArrowDown: () => line(1), ArrowUp: () => line(-1), ' ': () => page(ev.shiftKey ? -1 : 1), PageDown: () => page(1), PageUp: () => page(-1),
      Home: () => to(0), End: () => to(book.pages.length - 1), '+': () => held.closer(1.5), '=': () => held.closer(1.5), '-': () => held.closer(1 / 1.5), 0: () => held.fit(), i: () => d.classList.toggle('bare'), f: () => document.fullscreenEnabled && filled(all) };
    if (!keys[k]) return;
    ev.preventDefault();
    keys[k]();
  });
  const off = (): void => { settings(false); gear.focus(); };
  d.addEventListener('cancel', ev => { if (fine?.shown()) { ev.preventDefault(); void refine(false); } else if (!sheet.hidden) { ev.preventDefault(); off(); } });  // a phone's way back takes away what lies on top, as Esc does
  d.addEventListener('mouseup', ev => { if (ev.button === 3 || ev.button === 4) { ev.preventDefault(); if (under()) to(at + (ev.button === 3 ? -1 : 1)); else turn(ev.button === 3 ? -1 : 1); } });
  d.addEventListener('mousedown', ev => { if (ev.button === 3 || ev.button === 4) ev.preventDefault(); });
  const resized = (): void => { if (under()) to(at); else if (open.length) lay(); };
  window.addEventListener('resize', resized);
  d.addEventListener('close', () => { window.removeEventListener('resize', resized); held.off(); fine?.off(); seen?.disconnect(); const left_ = [...pics.values()]; pics.clear(); for (const img of left_) img.removeAttribute('src'); d.remove(); desk.shut(); });

  document.body.append(d);
  d.showModal();
  show(first);
  d.focus();  // the keys are the book's, not of what a browser takes for the first thing in it
  if (isFined('book')) void refine(false);
}
