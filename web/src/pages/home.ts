// The main page (/): the person's widgets — the pieces the apps they added offer (docs/frame.md §4),
// at the places and in the sizes they gave them. The first thing on the page is the grid, handled in place
// (docs/apps-vault-calendar.md §8.1, R10·R15): a widget is taken by any part of it that is not a control (with a finger,
// held for a moment) and put down where it is let go: while it is carried the others give way as they will when it
// lands, and go back when it moves on. It stays there, and nothing is packed back up (lib/arrange.ts; a place belongs to
// the window's count of columns) until the person asks for it (빈자리 채우기): then, as at a width never arranged by hand, the
// cells arrange themselves with no gap left as far as their sizes allow, some drawn a size larger to fill one.
// Its corner grip sizes it the same way, to one of the sizes the site declares. A cell is as tall as its size says,
// whatever is in it: what does not fit scrolls inside. Every cell's ⋯ (right-click, Shift+F10) offers its settings (a
// title, the size, what the widget declares: kept with that place), wider and taller, the four directions and taking it
// off; by keyboard a focused cell moves a unit with Alt+←/→/↑/↓, is sized with Shift+Alt and the arrows, and leaves with
// Delete; the grid's menu (right-click on a gap, or m) fills the gaps and returns to the standard layout. Whatever is
// moved, sized, filled, taken off or reset is said aloud (a live region, for a screen reader) and offered back (the toast's
// 되돌리기, Ctrl+Z): the arrangement as it was is kept whole. A layout made by hand belongs to the window's count of columns,
// and the page says so where there is one. A finger lifts the cell it has held (the cell grows a little, the phone gives a
// tick), and the tools of a cell are always in sight where there is no pointer to find them. Under the grid, in the middle,
// are its two tools (none stands above it, and none in it: a cell is the person's): 빈자리 채우기, where a width was arranged
// by hand, and 위젯 고르기 (key w): a sheet of the apps added, found by words, a row per widget — a switch, what it shows, its size, and 하나 더 for another place of a widget that has settings — with the widget
// itself drawn beside the list as the row is pointed at (the preview is the module, not a picture). With no
// app on, the page is one action — add apps — which goes to the store (/apps); the main page itself is never
// the store. Right after signing in it opens the person's start page; a visitor not signed in is sent to the sign-in page.

import { act, button, cellsOf, choicesOf, dialog, flash, frame, go, h, keys, isUnit, main, menu, menuButton, mount, onApps, onMenu, paramsOf, prefs, primaryLink, replace, savePrefs, sizeOf, spanStyle, unmount,
         tag, title, toggle, widgetsOf, LAUNCHER } from '/auth/static/site.js';
import type { Card, MenuSection, Placement, Size, Widget } from '/auth/static/site.js';
import { setOn } from '../lib/added';
import { t } from '../i18n/site';
import { arrange, fill, reading, settle } from '../lib/arrange';
import type { Box } from '../lib/arrange';
import { ruler as measure } from '../lib/ruler';

/** The cells as the person has them: their own arrangement, else each app's launcher as turned on. */
function placements(): Placement[] {
  const on = onApps();
  const own = prefs.home.filter(p => on.some(c => c.id === p.app) && widgetsOf(on.find(c => c.id === p.app)!).some(w => w.id === p.widget));
  return prefs.homeCustomized || prefs.home.length ? own : on.map(c => ({ app: c.id, widget: LAUNCHER }));
}

function resolve(p: Placement): [Card, Widget] | null {
  const c = frame.cards.find(x => x.id === p.app);
  const w = c && widgetsOf(c).find(x => x.id === p.widget);
  return c && w ? [c, w] : null;
}

const sizeWord = (s: Size) => isUnit(s) ? t('아이콘') : `${cellsOf(s).cols}×${cellsOf(s).rows}`;

/** The declared size nearest to a wanted (cols, rows), none wider than `most` — what a dragged corner snaps to. */
function nearest(cols: number, rows: number, most: number): Size {
  const off = (s: Size): number => Math.abs(s.cols - cols) + Math.abs(s.rows - rows);
  return frame.sizes.filter(s => s.cols <= most).reduce((best, s) => off(s) < off(best) ? s : best, frame.sizes[0]);
}

/** The declared size a step (a cell's side) wider or taller than one; from an icon, one cell; null when there is none. */
function stepped(s: Size, cols: number, rows: number): Size | null {
  const g = frame.grid, up = cols + rows > 0;
  const to = isUnit(s) ? (up ? [g, g] : [0, 0]) : [s.cols + cols * g, s.rows + rows * g];
  return frame.sizes.find(x => x.cols === to[0] && x.rows === to[1]) ?? null;
}

export async function home(): Promise<void> {
  const params = new URLSearchParams(location.search);
  if (params.has('start')) {  // just signed in: their start page, if they chose one of the site's
    history.replaceState(history.state, '', '/');
    if (frame.uid && prefs.start.startsWith('/') && !prefs.start.startsWith('//') && prefs.start !== '/') {
      location.replace(prefs.start);
      return;
    }
  }
  if (!frame.uid) {  // signed out: a page with one sign-in link is the sign-in page's work — go there (it has the request link too)
    location.replace(`${frame.signin}/login?next=/`);
    return;
  }
  title('');
  if (!onApps().length) {  // nothing on yet: the one thing to do, which is in the store
    const offered = frame.cards.filter(c => c.optional && !prefs.apps.includes(c.id)).slice(0, 4);
    const starter = (c: Card): HTMLElement => {
      const b = button(t('켜기'), async () => {
        await setOn(c, true);
        await home();
      }, 'secondary');
      b.setAttribute('aria-label', t('{app} 켜기', { app: c.title }));
      return h('li', { class: 'starter' }, h('span', { class: 'app-icon', 'aria-hidden': 'true' }, c.icon || c.title.slice(0, 1)),
        h('span', { class: 'starter-text' }, h('strong', null, c.title), c.description && h('span', { class: 'small' }, c.description)), b);
    };
    replace(main(), h('div', { class: 'empty-home' },
      h('h2', null, t('아직 올려 둔 앱이 없습니다')),
      h('p', { class: 'empty-note' }, t('홈은 추가한 앱의 위젯이 모이는 곳입니다. 앱을 켜면 바로 이 자리에 올라오고, 위치와 크기는 나중에 끌어서 바꿀 수 있습니다.')),
      offered.length > 0 && h('ul', { class: 'starters', 'aria-label': t('바로 켤 수 있는 앱') }, offered.map(starter)),
      primaryLink('/apps', t('앱 추가'))));
    keys([]);
    return;
  }
  const grid = h('div', { class: 'widgets' });
  const { el: ruler, columns } = measure();
  /** The live region for what is done to the arrangement (a screen reader hears it; nothing is shown), and the note under the grid. */
  const said = h('div', { class: 'sr-only', role: 'status', 'aria-live': 'polite', 'aria-atomic': 'true' });
  let saying = 0;
  const widthsNote = h('p', { class: 'widths-note muted small', hidden: true });
  /** The unit columns the window gives: the ruler's columns, each frame.grid units wide. */
  const units = (): number => columns() * frame.grid;
  /** A cell at its box: where it starts and how far it reaches, in units. */
  const stand = (el: HTMLElement, b: Box): void => { el.style.gridColumn = `${b.col} / span ${b.w}`; el.style.gridRow = `${b.row} / span ${b.h}`; };
  /** The cells that can be drawn (their turn in the list, their size) and where each stands at this width. */
  function laid(list: Placement[] = placements()): { shown: { p: Placement; i: number; c: Card; w: Widget; size: Size }[]; boxes: Box[]; n: number } {
    const n = units();
    const shown = list.flatMap((p, i) => { const r = resolve(p); return r ? [{ p, i, c: r[0], w: r[1], size: sizeOf(p.size ?? r[1].size) }] : []; });
    // a launcher has no more to show in a larger cell: the others may fill a gap
    const boxes = arranged(list) ? arrange(shown.map(x => x.size), shown.map(x => x.p.at?.[n]), n)
      : fill(shown.map(x => ({ cols: x.size.cols, rows: x.size.rows, grows: x.w.id !== LAUNCHER })), n, frame.grid, frame.sizes);
    // each is drawn at the size it stands at; one narrowed to the window keeps its own
    return { shown: shown.map((x, k) => ({ ...x, size: boxes[k].w === Math.min(x.size.cols, n) && boxes[k].h === x.size.rows ? x.size
      : frame.sizes.find(s => s.cols === boxes[k].w && s.rows === boxes[k].h) ?? x.size })), boxes, n };
  }
  /** Whether the person has put anything at this width by hand: then every cell keeps its place. */
  function arranged(list: Placement[]): boolean { const n = units(); return list.some(p => p.at?.[n]); }
  /** A cell on the grid: its turn in the list, its box, and what it draws (the same of both: the element is kept). */
  interface Held { i: number; b: Box; key: string }
  const held = new Map<HTMLElement, Held>();

  /** Give the cells their boxes; one that goes elsewhere slides there from where it is seen. */
  function slide(els: readonly (HTMLElement | null)[], boxes: readonly Box[], put: () => void = () => els.forEach((el, k) => { if (el) stand(el, boxes[k]); })): void {
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const was = els.map(el => el?.isConnected ? el.getBoundingClientRect() : null);
    for (const el of els) for (const a of el?.getAnimations() ?? []) a.cancel();
    put();
    if (still) return;
    els.forEach((el, k) => {
      const from = was[k], to = el?.getBoundingClientRect();
      if (!el || !from || !to || (Math.abs(from.x - to.x) < 1 && Math.abs(from.y - to.y) < 1)) return;
      el.animate([{ transform: `translate(${from.x - to.x}px, ${from.y - to.y}px)` }, { transform: 'none' }], { duration: 180, easing: 'cubic-bezier(.3, .7, .3, 1)' });
    });
  }

  // where a carried cell would stand
  const outline = h('div', { class: 'widget-drop', 'aria-hidden': 'true' });

  /** Carry a cell (or its corner) with the pointer until it is let go: the others stand as they will then. `ev` is where
   * it was taken. Esc puts everything back. */
  function carry(el: HTMLElement, ev: PointerEvent, what: 'move' | 'size'): void {
    const { shown, boxes: start, n } = laid();
    const els = shown.map(x => [...held].find(([, h]) => h.i === x.i)?.[0] ?? null);
    const k = els.indexOf(el);
    if (k < 0) return;
    const style = getComputedStyle(grid);
    const gap = parseFloat(style.columnGap) || 0;
    const right = (grid.clientWidth + gap) / n, down = parseFloat(style.gridAutoRows) + gap;  // from one unit to the next
    const low = Math.max(0, ...start.filter((_, m) => m !== k).map(b => b.row + b.h - 1)) + 1;
    const from = { x: ev.clientX, y: ev.clientY + scrollY };
    let at = { x: ev.clientX, y: ev.clientY };
    let want: Size = shown[k].size;
    let now = start;
    let seen = '';
    getSelection()?.removeAllRanges();
    document.body.classList.add('arranging');
    el.classList.add(what === 'move' ? 'carried' : 'resizing');
    grid.classList.add('arranging');
    grid.style.setProperty('--right', `${right}px`); grid.style.setProperty('--down', `${down}px`);

    const draw1 = (): void => {
      const dx = at.x - from.x, dy = at.y + scrollY - from.y;
      const b = { ...start[k] };
      if (what === 'move') {
        el.style.transform = `translate(${dx}px, ${dy}px)`;
        b.col = Math.max(1, Math.min(b.col + Math.round(dx / right), n - b.w + 1));
        b.row = Math.max(1, Math.min(b.row + Math.round(dy / down), low));
      } else {
        // its left edge stays: it grows as far as the grid goes to the right. One not drawn wider or narrower keeps the
        // width it has, which can be more than this window shows
        const own = shown[k].size.cols, aside = Math.abs(dx) < right / 2;
        want = nearest(aside ? own : b.w + dx / right, b.h + dy / down, aside ? own : n - b.col + 1);
        if (aside && want.cols !== own) want = frame.sizes.find(s => s.cols === own && s.rows === want.rows) ?? want;
        b.w = Math.min(want.cols, n); b.h = want.rows;
      }
      const key = [b.col, b.row, b.w, b.h, want.id].join();
      if (key === seen) return;
      seen = key;
      now = start.map(x => ({ ...x }));
      now[k] = b;
      settle(now, k);
      if (what === 'size') { stand(el, b); el.dataset.size = want.id; el.dataset.sizing = sizeWord(want); }
      else { stand(outline, b); if (outline.parentElement !== grid) grid.appendChild(outline); }
      slide(els.map((x, m) => m === k ? null : x), now);
    };
    // near an edge of the window the page goes on under the pointer
    let frameId = 0;
    const edge = (): void => {
      const by = at.y < 72 ? at.y - 72 : at.y > innerHeight - 72 ? at.y - innerHeight + 72 : 0;
      if (by) { scrollBy(0, by / 5); draw1(); }
      frameId = requestAnimationFrame(edge);
    };
    const move = (e: PointerEvent): void => { if (e.pointerId === ev.pointerId) { at = { x: e.clientX, y: e.clientY }; draw1(); } };
    const hold = (e: Event): void => e.preventDefault();  // a finger that carries does not scroll, nor open the browser's menu
    const key = (e: KeyboardEvent): void => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); end(false); } };
    const up = (e: PointerEvent): void => { if (e.pointerId === ev.pointerId) end(e.type === 'pointerup'); };
    const end = (keepIt: boolean): void => {
      cancelAnimationFrame(frameId);
      for (const [t, f, o] of on) removeEventListener(t, f as EventListener, o);
      addEventListener('click', stop, { capture: true, once: true });  // the press that carried it is no click on what is in it
      setTimeout(() => removeEventListener('click', stop, true));
      document.body.classList.remove('arranging'); grid.classList.remove('arranging');
      const changed = keepIt && (what === 'size' ? want.id !== shown[k].size.id : now[k].col !== start[k].col || now[k].row !== start[k].row);
      const b = now[k], p = shown[k].p;
      const back = (): void => slide(els, start, () => {
        els.forEach((x, m) => { if (x) stand(x, start[m]); });
        el.style.transform = ''; el.dataset.size = shown[k].size.id; delete el.dataset.sizing;
        el.classList.remove('carried', 'resizing'); outline.remove();
      });
      if (!changed) { back(); return; }
      if (what === 'move') slide(els, now, () => { els.forEach((x, m) => { if (x) stand(x, now[m]); }); el.style.transform = ''; el.classList.remove('carried'); outline.remove(); });
      void act(null, () => what === 'move' ? undoable(t('옮겼습니다.'), () => put(shown[k].i, x => { x.col = b.col; x.row = b.row; }), true)
                           : undoable(t('크기를 바꿨습니다.'), () => put(shown[k].i, () => undefined, { ...p, size: want.id }), true))
        .then(done => { if (done === undefined || !el.isConnected) return; if (el.dataset.sizing) back(); }, back);
    };
    const stop = (e: Event): void => { e.preventDefault(); e.stopPropagation(); };
    const on: [string, unknown, AddEventListenerOptions][] = [['pointermove', move, {}], ['pointerup', up, {}], ['pointercancel', up, {}], ['keydown', key, { capture: true }],
      ['touchmove', hold, { passive: false }], ['contextmenu', hold, { capture: true }]];
    for (const [t, f, o] of on) addEventListener(t, f as EventListener, o);
    frameId = requestAnimationFrame(edge);
    draw1();
  }
  /** What in a cell is its own to press, type in or select: a cell is not taken by it. */
  const OWN = 'a, button, input, select, textarea, label, summary, [contenteditable], .note-body, .widget-grip';
  /** A press on a cell takes it: a mouse once it has gone a little way, a finger once it has stayed a moment. */
  function takes(el: HTMLElement, ev: PointerEvent): void {
    const on = ev.target as Element;
    if (ev.button !== 0 || !ev.isPrimary) return;
    const own = on.closest(OWN);
    if (own && el.contains(own) && el.dataset.widget !== LAUNCHER) return;  // a launcher is nothing but its link: it is taken by it
    const finger = ev.pointerType !== 'mouse';
    const start = (): void => { off(); navigator.vibrate?.(15); carry(el, ev, 'move'); };
    const go = (e: PointerEvent): void => {
      if (e.pointerId !== ev.pointerId || Math.hypot(e.clientX - ev.clientX, e.clientY - ev.clientY) < (finger ? 10 : 5)) return;
      if (finger) off(); else start();  // a finger that goes at once scrolls
    };
    const timer = finger ? window.setTimeout(start, 320) : 0;
    const lift = finger ? window.setTimeout(() => el.classList.add('lifting'), 120) : 0;  // the cell answers the finger before it is taken
    const off = (): void => { clearTimeout(timer); clearTimeout(lift); el.classList.remove('lifting'); removeEventListener('pointermove', go); removeEventListener('pointerup', off); removeEventListener('pointercancel', off); };
    addEventListener('pointermove', go); addEventListener('pointerup', off); addEventListener('pointercancel', off);
  }

  function cell(c: Card, w: Widget, i = -1, p?: Placement, b?: Box, size: Size = sizeOf(p?.size ?? w.size)): HTMLElement {
    const el = h('article', { class: 'widget card', style: spanStyle(size.id), 'data-app': c.id, 'data-widget': w.id, 'data-size': size.id,
                              tabindex: i >= 0 ? 0 : null, 'aria-label': `${c.title} · ${p?.title || w.title}`,
                              'aria-keyshortcuts': i >= 0 ? 'Alt+ArrowLeft Alt+ArrowRight Alt+ArrowUp Alt+ArrowDown Shift+Alt+ArrowLeft Shift+Alt+ArrowRight Shift+Alt+ArrowUp Shift+Alt+ArrowDown Delete Shift+F10' : null,
                              'aria-describedby': i >= 0 ? 'home-hint' : null });
    void mount(el, c, w, size, p);  // the module draws as much as the cell's size holds
    if (i < 0 || !b) return el;
    const me = (): Held => held.get(el)!;
    const sections = (): MenuSection[] => {
      const { i, b } = me();
      const { cols, rows } = size, n = units();
      return [
        { title: `${c.title} · ${p?.title || w.title}`, items: [{ label: t('설정…'), run: () => settings(i) }] },
        { items: [
          { label: t('넓게'), kbd: 'Shift+Alt+→', run: () => grow(i, 1, 0), disabled: !stepped(size, 1, 0) || cols >= n },
          { label: t('좁게'), kbd: 'Shift+Alt+←', run: () => grow(i, -1, 0), disabled: !stepped(size, -1, 0) },
          { label: t('길게'), kbd: 'Shift+Alt+↓', run: () => grow(i, 0, 1), disabled: !stepped(size, 0, 1) },
          { label: t('짧게'), kbd: 'Shift+Alt+↑', run: () => grow(i, 0, -1), disabled: !stepped(size, 0, -1) },
          { label: t('아이콘으로'), run: () => resize(i, frame.sizes.find(isUnit) ?? size), disabled: cols * rows === 1 } ] },
        { items: [
          { label: t('왼쪽으로'), kbd: 'Alt+←', run: () => shift(i, -1, 0), disabled: b.col <= 1 },
          { label: t('오른쪽으로'), kbd: 'Alt+→', run: () => shift(i, 1, 0), disabled: b.col + b.w - 1 >= n },
          { label: t('위로'), kbd: 'Alt+↑', run: () => shift(i, 0, -1), disabled: b.row <= 1 },
          { label: t('아래로'), kbd: 'Alt+↓', run: () => shift(i, 0, 1) },
          { label: t('빈자리 채우기'), run: pack },
          { label: t('빼기'), kbd: 'Delete', run: () => remove(i), danger: true } ] }];
    };
    el.addEventListener('pointerdown', ev => takes(el, ev));
    el.addEventListener('keydown', ev => {
      if (ev.target !== el) return;  // a key inside the widget's own content is its own
      const by: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
      if (ev.altKey && by[ev.key]) { ev.preventDefault(); void act(null, () => (ev.shiftKey ? grow : shift)(me().i, by[ev.key][0], by[ev.key][1])); }
      if (ev.key === 'Delete') { ev.preventDefault(); void act(null, () => remove(me().i)); }  // not Backspace: it is too near a mistake
    });
    onMenu(el, sections);
    el.appendChild(h('div', { class: 'widget-tools' }, menuButton(sections)));
    // the grip: the corner carried, the cell takes the nearest declared size; let go, it is kept
    el.appendChild(h('div', { class: 'widget-grip', title: t('크기'), 'aria-hidden': 'true',
      onpointerdown: (ev: PointerEvent) => { if (ev.button === 0) { ev.preventDefault(); ev.stopPropagation(); carry(el, ev, 'size'); } } }));
    return el;
  }

  async function keep(next: Placement[] | (() => Placement[]), focus?: number): Promise<void> {
    await savePrefs(() => ({ home: typeof next === 'function' ? next() : next, homeCustomized: true }));
    draw();
    // the cell of that turn in the list, else (it is gone) the last one
    if (focus !== undefined) ([...held].find(([, x]) => x.i === focus)?.[0] ?? grid.lastElementChild as HTMLElement | null)?.focus();
  }
  /** Put the cell i where `to` says, at this width (as `as`, when it is changed with it: a size). It stays there
   * and what it covers gives way downward (lib/arrange.ts settle); it is never off the grid nor more than a row
   * below everything else. Every cell's place at this width is kept, and the list takes the reading order of the
   * places — the order a width never arranged flows in. */
  function put(i: number, to: (b: Box) => void, as?: Placement): Promise<void> {
    const list = placements();
    const { shown, boxes, n } = laid(list);
    const k = shown.findIndex(x => x.i === i);
    if (k < 0) return Promise.resolve();
    const b = boxes[k];
    const sized = !!as && as.size !== shown[k].p.size;  // given a size: its own at every width, none it was drawn at to fill a gap
    if (sized) { const s = sizeOf(as.size ?? shown[k].w.size); b.w = Math.min(s.cols, n); b.h = s.rows; }
    to(b);
    b.col = Math.max(1, Math.min(b.col, n - b.w + 1));
    b.row = Math.max(1, Math.min(b.row, Math.max(0, ...boxes.filter(x => x !== b).map(x => x.row + x.h - 1)) + 1));
    settle(boxes, k);
    const next = list.slice();
    shown.forEach((x, m) => {
      const { col, row, w, h } = boxes[m], me = x.i === i && as ? as : x.p, own = sizeOf(me.size ?? x.w.size);
      const others = Object.fromEntries(Object.entries(x.p.at ?? {}).map(([at, v]) => [at, x.i === i && sized ? v.slice(0, 2) : v])) as Placement['at'];
      next[x.i] = { ...me, at: { ...others, [n]: w === Math.min(own.cols, n) && h === own.rows ? [col, row] : [col, row, w, h] } };
    });
    const order = reading(boxes).map(m => shown[m].i);
    const turn = [...order, ...list.map((_, m) => m).filter(m => !order.includes(m))];  // a cell that cannot be drawn now keeps a turn after the rest
    return keep(turn.map(m => next[m]), turn.indexOf(i));
  }
  /** The arrangement as it is kept now, whole: what 되돌리기 puts back (not the cells as they flow, which would keep a layout never made). */
  const snapshot = () => ({ home: JSON.parse(JSON.stringify(prefs.home)) as Placement[], homeCustomized: !!prefs.homeCustomized });
  /** What a screen reader is told, politely and once: the region is emptied first, so that the same words said twice are heard twice. */
  const say = (text: string): void => {
    said.textContent = '';
    clearTimeout(saying);
    saying = window.setTimeout(() => { said.textContent = text; saying = window.setTimeout(() => { said.textContent = ''; }, 6000); }, 60);
  };
  /** Where the focused cell stands, in words: its name, column and row, its size and how many there are. */
  function where(): string {
    const el = document.activeElement as HTMLElement | null, at = el && held.get(el);
    if (!el || !at) return '';
    return t('{name}, {col}열 {row}행, {size}, 전체 {n}칸', { name: el.getAttribute('aria-label') ?? '', col: at.b.col, row: at.b.row, size: sizeWord(sizeOf(el.dataset.size)), n: held.size });
  }
  /** What the last change can be undone by (the toast's 되돌리기 and Ctrl+Z), or nothing. */
  let undo: (() => void) | null = null;
  /** Do a change to the arrangement, offer it back and say it: the layout is kept as it was before, whole. */
  async function undoable(text: string, did: () => Promise<unknown>, place = false): Promise<void> {
    const before = snapshot();
    await did();
    const back = (): void => {
      undo = null;
      document.querySelector('.toast')?.remove();
      void act(null, async () => { await savePrefs(() => before); draw(); say(t('되돌렸습니다.')); });
    };
    undo = back;
    say(place ? where() : text);
    flash('ok', text, { label: t('되돌리기'), run: back });
  }
  const shift = (i: number, cols: number, rows: number) => undoable(t('옮겼습니다.'), () => put(i, b => { b.col += cols; b.row += rows; }), true);
  /** Keep an arrangement that takes something away, and offer the one before it. */
  const instead = (next: Placement[], said: string, focus?: number): Promise<void> => undoable(said, () => keep(next, focus));
  /** Back to the standard layout: each app's launcher as turned on, in the order the apps stand. */
  const reset = (): Promise<void> => undoable(t('기본 배치로 되돌렸습니다.'), async () => {
    await savePrefs(() => ({ home: [], homeCustomized: false }));
    draw();
    (grid.firstElementChild as HTMLElement | null)?.focus();
  });
  /** Whether the person has an arrangement of their own, which the standard layout would replace. */
  const customized = (): boolean => !!prefs.homeCustomized || prefs.home.length > 0;
  const remove = (i: number) => instead(placements().filter((_, k) => k !== i), t('위젯을 뺐습니다.'), i);
  /** Fill the gaps: the cells arrange themselves again at this width, from the reading order they stand in. */
  function pack(): Promise<void> {
    const n = units();
    return instead(placements().map(p => { const { [n]: _, ...at } = p.at ?? {}; return { ...p, at }; }), t('빈자리를 채웠습니다.'));
  }
  /** A cell's size (or its settings with it): it grows where it stands and what it covers gives way, and this width is
   * then one arranged by hand. Settings alone move nothing. */
  const change = (i: number, as: Placement, said = t('위젯을 바꿨습니다.')) => {
    const { shown } = laid(), now = shown.find(x => x.i === i), sized = !!now && as.size !== undefined && as.size !== now.size.id;
    return undoable(said, () => sized ? put(i, () => undefined, as) : keep(placements().map((p, k) => (k === i ? { ...as, size: p.size } : p)), i), sized);
  };
  const resize = (i: number, s: Size) => change(i, { ...placements()[i], size: s.id }, t('크기를 바꿨습니다.'));
  /** A step wider or taller (a cell's side; from an icon, one cell). */
  const grow = (i: number, cols: number, rows: number): Promise<void> => {
    const now = laid().shown.find(x => x.i === i), s = now && stepped(now.size, cols, rows);
    return s ? resize(i, s) : Promise.resolve();
  };

  /** A place's own settings: its title, its size, and what the widget declares — each a choice, the person's
   * own objects read when this opens. Kept with the place; a setting left at the widget's own is not kept. */
  async function settings(i: number): Promise<void> {
    const p = placements()[i];
    const r = p && resolve(p);
    if (!r) return;
    const [c, w] = r;
    const now = paramsOf(w, p), drawnAt = laid().shown.find(x => x.i === i)?.size ?? sizeOf(p.size ?? w.size);
    const name = h('input', { type: 'text', name: 'title', maxlength: 60, value: p.title ?? '', placeholder: w.title });
    const size = h('select', { name: 'size' }, frame.sizes.map(s => h('option', { value: s.id, selected: s.id === drawnAt.id }, sizeWord(s))));
    // a field whose choices cannot be read stays a text field: the dialog still opens, the other settings still keep
    const fields = await Promise.all((w.params ?? []).map(async d => {
      try {
        const opts = await choicesOf(d);
        return [d, h('select', { name: d.id }, opts.map(o => h('option', { value: o.value, selected: o.value === now[d.id] }, o.label)))] as const;
      } catch {
        return [d, h('input', { type: 'text', name: d.id, value: now[d.id] ?? d.default ?? '', placeholder: t('목록을 읽지 못했습니다') })] as const;
      }
    }));
    const body = h('div', { class: 'fields' }, h('label', null, t('제목'), name), h('label', null, t('크기'), size),
      fields.map(([d, field]) => h('label', null, d.label, field)),
      button(t('기본값으로'), async () => {
        name.value = '';
        size.value = sizeOf(w.size).id;
        for (const [d, field] of fields) field.value = d.default ?? '';
      }, 'link'));
    // the place is known by what it was, not by where in the list: the list may have changed while this was open
    const same = (q: Placement | undefined) => !!q && q.app === p.app && q.widget === p.widget && q.title === p.title
      && JSON.stringify(q.params ?? {}) === JSON.stringify(p.params ?? {});
    if (!await dialog(`${c.title} · ${w.title}`, body, { ok: t('저장') })) return;
    const kept: Record<string, string> = {};
    for (const [d, field] of fields) if (field.value !== d.default) kept[d.id] = field.value;
    const own = name.value.trim();
    const list = placements();
    const at = same(list[i]) ? i : list.findIndex(same);
    if (at < 0) { flash('error', t('설정하던 위젯이 이미 없습니다.')); return; }
    const q = list[at];
    const next: Placement = { app: q.app, widget: q.widget, size: size.value };
    if (own) next.title = own;
    if (Object.keys(kept).length) next.params = kept;
    if (q.at) next.at = q.at;
    await change(at, next);
  }

  /** The sheet of widgets (R12): by app, each a row — a switch, the title, what it shows, its size — kept as
   * it is switched; a widget switched on goes to the end of the grid. The row pointed at (hover, focus) is
   * drawn beside the list, by its own module (R16). */
  async function pick(): Promise<void> {
    const isOn = (c: Card, w: Widget) => placements().some(p => p.app === c.id && p.widget === w.id);
    // what is pointed at: the words in a small status line (read out), the cell drawn beside it is only to be seen
    const status = h('p', { class: 'pick-preview-title small muted', 'aria-live': 'polite' });
    const sample = h('div', { class: 'pick-sample', 'aria-hidden': 'true' });
    const preview = h('div', { class: 'pick-preview' }, status, sample);
    let timer = 0;
    let shown = '';
    const show = (c: Card, w: Widget) => {
      const key = `${c.id}/${w.id}`;
      if (key === shown) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        shown = key;
        const s = sizeOf(w.size);
        status.textContent = `${w.id === LAUNCHER ? c.title : `${c.title} · ${w.title}`} ${sizeWord(s)}`;
        const el = cell(c, w);
        el.style.setProperty('--rows', String(cellsOf(s).rows));
        el.classList.add(cellsOf(s).cols > 1 ? 'wide' : 'narrow');
        replace(sample, el);
      }, 150);
    };
    const groups: { box: HTMLElement; rows: HTMLElement[] }[] = [];
    const list = h('div', { class: 'pick-list' });
    for (const c of onApps()) {
      const rowsOf: HTMLElement[] = [];
      const box = h('div', { class: 'pick-group' },
        h('h3', null, c.icon && h('span', { class: 'app-icon', 'aria-hidden': 'true' }, c.icon), c.title));
      for (const w of widgetsOf(c)) {
        // another place of a widget that has settings: the count placed, and 하나 더
        const more = h('span', { class: 'pick-more' });
        let row: HTMLElement | null = null;
        const fill = () => {
          const n = placements().filter(p => p.app === c.id && p.widget === w.id).length;
          const box2 = row?.querySelector('input[type=checkbox]') as HTMLInputElement | null;
          if (box2) box2.checked = n > 0;  // one of several switched off leaves the switch on
          replace(more, n > 1 && tag(`×${n}`), n > 0 && (w.params ?? []).length > 0
            && button(t('하나 더'), async () => { await keep(() => [...placements(), { app: c.id, widget: w.id }]); fill(); }, 'link'));
        };
        const name = w.id === LAUNCHER ? t('바로가기') : w.title;
        const desc = w.id === LAUNCHER ? t('앱의 이름과 링크') : w.description;
        row = h('div', { class: 'pick-row', 'data-app': c.id, 'data-widget': w.id,
                         'data-find': `${c.title} ${name} ${desc ?? ''}`.toLowerCase(),
                         onmouseenter: () => show(c, w), onfocusin: () => show(c, w), onclick: () => show(c, w) },
          toggle('', isOn(c, w), async on => {
            await keep(() => {
              const now = placements();
              if (on) return [...now, { app: c.id, widget: w.id }];
              // switched off: the last of its places goes, the others stay
              let at = -1;
              now.forEach((p, i) => { if (p.app === c.id && p.widget === w.id) at = i; });
              return now.filter((_, i) => i !== at);
            });
            fill();
          }, { 'aria-label': `${c.title} · ${w.title}` }),
          h('div', { class: 'pick-text' },
            h('span', { class: 'pick-title' }, name),
            h('span', { class: 'pick-desc muted small' }, desc)),
          more, tag(sizeWord(sizeOf(w.size)), 'size'));
        fill();
        rowsOf.push(row);
        box.append(row);
      }
      groups.push({ box, rows: rowsOf });
      list.append(box);
    }
    const none = h('p', { class: 'empty-note small', hidden: true }, t('찾는 위젯이 없습니다.'));
    const find = h('input', { type: 'search', class: 'pick-search', autocomplete: 'off', 'aria-label': t('위젯 찾기'), placeholder: t('위젯 찾기'),
      // Enter here must not close the sheet
      onkeydown: (ev: KeyboardEvent) => { if (ev.key === 'Enter') { ev.preventDefault(); ev.stopPropagation(); } },
      oninput: () => {
        const q = (find as HTMLInputElement).value.trim().toLowerCase();
        let seen = 0;
        for (const g of groups) {
          let any = false;
          for (const r of g.rows) { const hit = !q || (r.dataset.find ?? '').includes(q); r.hidden = !hit; if (hit) any = true; }
          g.box.hidden = !any;
          if (any) seen++;
        }
        none.hidden = seen > 0;
      } });
    const foot = h('p', { class: 'pick-foot small' }, t('찾는 앱이 없나요?'), ' ',
      button(t('앱 더 찾기'), () => { (foot.closest('dialog') as HTMLDialogElement | null)?.close(''); go('/apps'); }, 'link'));
    list.append(none);
    await dialog(t('위젯 고르기'), h('div', { class: 'pick-wrap' }, find, h('div', { class: 'pick-body' }, list, preview), foot), { justClose: true });
  }

  // what is done to the grid as a whole is under it (what a cell does is in its ⋯)
  const closing = button(t('빈자리 채우기'), pack, 'link');
  const foot = h('div', { class: 'home-foot' }, closing, h('a', { class: 'link', href: '/settings#home' }, t('칸 수와 높이')),
    h('button', { type: 'button', class: 'link add-widget', 'aria-keyshortcuts': 'w', onclick: () => void pick() },
      h('span', { class: 'add-mark', 'aria-hidden': 'true' }, '+'), t('위젯 고르기…')));

  /** The grid has the window's columns (the ruler's), each of them frame.grid units wide; a cell never asks for more
   * units than that: the sizes are the site's, the columns the window's. Every cell stands at its box (laid()). */
  const nothing = h('p', { class: 'empty-note add-hint', hidden: true }, t('올려 둔 위젯이 없습니다. 아래 + 위젯 고르기에서 앱의 내용을 이 자리에 올릴 수 있습니다.'));
  let drawn = 0;  // the unit columns the grid was last drawn for
  function draw(): void {
    const { shown, boxes, n } = laid();
    drawn = n;
    nothing.hidden = shown.length > 0;
    grid.style.gridTemplateColumns = `repeat(${n}, minmax(0, 1fr))`;
    grid.style.setProperty('--units', String(frame.grid));
    closing.hidden = !arranged(placements());  // while they arrange themselves there is no gap to fill
    // a cell that draws the same keeps its element: what it shows is not asked for again because another was moved
    const old = [...held];
    const els = shown.map((x, k) => {
      const key = JSON.stringify([x.p.app, x.p.widget, x.size.id, x.p.title ?? '', x.p.params ?? {}]);
      const at = old.findIndex(([, o]) => o.key === key);
      const el = at < 0 ? cell(x.c, x.w, x.i, x.p, boxes[k], x.size) : old.splice(at, 1)[0][0];
      held.set(el, { i: x.i, b: boxes[k], key });
      return el;
    });
    for (const [el] of old) { held.delete(el); unmount(el); }  // a cell no longer drawn lets go of its observers and its widget's timers
    const read = reading(boxes).map(k => els[k]);  // Tab goes through them as they are seen
    slide(els, boxes, () => {
      els.forEach((el, k) => stand(el, boxes[k]));
      if (read.length !== grid.children.length || read.some((el, k) => grid.children[k] !== el)) replace(grid, read);
    });
    // a layout made by hand is kept for the count of columns the window gives: where there is one, say so (elsewhere the cells
    // arrange themselves); and where the window has room for fewer than were chosen, why there are not so many
    const at = columns(), want = prefs.look.columns ?? 0, own = arranged(placements());
    widthsNote.hidden = !own && want <= at;
    replace(widthsNote, want > at && t('{want}칸을 골랐지만 이 창에는 {n}칸까지 들어갑니다.', { want, n: at }), want > at && own && ' ', own && t('이 배치는 지금 화면 폭({n}칸)에만 적용됩니다. 폭이 달라지면 따로 배치합니다.', { n: at }));
  }
  /** A window that gives another count of columns has places of its own: the grid is drawn again for it. */
  const fitColumns = (): void => { if (units() !== drawn) draw(); };

  /** The grid's own menu: another widget, the gaps, the standard layout — and what the layouts belong to. */
  const gridSections = (): MenuSection[] => [{ title: t('배치는 화면 폭(지금 {n}칸)마다 따로 저장됩니다', { n: columns() }), items: [
    { label: t('위젯 고르기…'), kbd: 'w', run: pick },
    { label: t('빈자리 채우기'), run: pack, disabled: !arranged(placements()) },
    { label: t('칸 수와 높이'), run: () => go('/settings#home') },
    { label: t('기본 배치로'), run: reset, disabled: !customized(), danger: true }] }];
  keys([
    { key: 'w', label: t('위젯 고르기'), run: pick },
    { key: 'm', label: t('배치 메뉴'), run: () => { menu(foot.lastElementChild as HTMLElement, gridSections(), { label: t('홈') }); } },
    { key: 'Ctrl+z', label: t('되돌리기'), when: () => !!undo && !document.activeElement?.matches('input, textarea, select, [contenteditable]'), run: () => undo?.() }]);
  replace(main(), h('h1', { class: 'sr-only' }, t('홈')),
    h('p', { id: 'home-hint', class: 'sr-only' }, t('위젯에서: Alt+방향키는 옮기고, Shift+Alt+방향키는 크기를 바꾸고, Delete는 빼고, Shift+F10은 메뉴를 열고, Ctrl+Z는 되돌립니다. m은 배치 메뉴입니다.')),
    said, grid, nothing, foot, widthsNote, ruler);
  grid.addEventListener('dragstart', ev => ev.preventDefault());  // a link or a picture in a cell is carried with the cell
  grid.addEventListener('contextmenu', ev => {
    if (ev.target !== grid) return;
    ev.preventDefault();
    menu({ x: ev.clientX, y: ev.clientY }, gridSections(), { label: t('홈') });
  });
  draw();
  new ResizeObserver(fitColumns).observe(ruler);  // the ruler's width is the grid's: only a change of its columns moves a cell
}

export { placements };
