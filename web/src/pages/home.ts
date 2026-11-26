// The main page (/): the person's widgets — the pieces the apps they added offer (docs/frame.md §4),
// at the places and in the sizes they gave them. The first thing on the page is the grid, handled in place
// (docs/apps-vault-calendar.md §8.1, R10·R15): a widget is moved by dragging its head (a launcher: the cell)
// to a place on the grid — it stays there, what it covers gives way downward, and nothing is packed back up
// (lib/arrange.ts; a place belongs to the window's count of columns, and a width never arranged flows in order) —
// resized by dragging its corner grip (it snaps to one of the sizes the site declares),
// and every cell's ⋯ (right-click, Shift+F10) offers its settings (a title, the size, what the widget declares: kept with that place), the sizes, the four directions and taking it off; by keyboard a
// focused cell moves a unit with Alt+←/→/↑/↓ and leaves with Delete. The grid's last cell, "위젯 고르기" (key w), is the
// one tool, with no row of tools above the grid: a sheet of the apps added, a row per widget — a switch, what it shows, its size, and 하나 더 for another place of a widget that has settings — with the widget
// itself drawn beside the list as the row is pointed at (the preview is the module, not a picture). With no
// app on, the page is one action — add apps — which goes to the store (/apps); the main page itself is never
// the store. Right after signing in it opens the person's start page.

import { act, button, cellsOf, choicesOf, dialog, frame, h, keys, isUnit, main, menuButton, mount, onApps, onMenu, paramsOf, prefs, primaryLink, replace, savePrefs, sizeOf, spanStyle,
         tag, title, toggle, widgetsOf, LAUNCHER } from '/auth/static/site.js';
import type { Card, MenuSection, Placement, Size, Widget } from '/auth/static/site.js';
import { t } from '../lib/i18n';
import { arrange, reading, room, settle } from '../lib/arrange';
import type { Box } from '../lib/arrange';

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

/** The declared size nearest to a wanted (cols, rows) — what a dragged corner snaps to. */
function nearest(cols: number, rows: number): Size {
  return frame.sizes.reduce((best, s) => Math.abs(s.cols - cols) + Math.abs(s.rows - rows) < Math.abs(best.cols - cols) + Math.abs(best.rows - rows) ? s : best, frame.sizes[0]);
}

export async function home(): Promise<void> {
  const params = new URLSearchParams(location.search);
  if (params.has('start')) {  // just signed in: their start page, if they chose one of the site's
    history.replaceState(null, '', '/');
    if (frame.uid && prefs.start.startsWith('/') && !prefs.start.startsWith('//') && prefs.start !== '/') {
      location.replace(prefs.start);
      return;
    }
  }
  title('');
  if (!frame.uid) {
    replace(main(),
      h('div', { class: 'page-head' }, h('h1', null, frame.title)),
      h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=/`, t('로그인'))));  // signed out: the way in, nothing else
    keys([]);
    return;
  }
  if (!onApps().length) {  // nothing on yet: the one thing to do, which is in the store
    replace(main(), h('div', { class: 'empty-home' }, primaryLink('/apps', t('앱 추가'))));
    keys([]);
    return;
  }
  const grid = h('div', { class: 'widgets' });
  // the grid's columns are asked of a ruler beside it (the same columns with nothing in them): a cell wider than the
  // grid makes columns of its own, so the grid itself cannot say how many the window gives it
  const ruler = h('div', { class: 'widgets-ruler', 'aria-hidden': 'true' });
  const columns = (): number => getComputedStyle(ruler).gridTemplateColumns.split(' ').filter(s => s.endsWith('px')).length || 1;

  /** The unit columns the window gives: the ruler's columns, each frame.grid units wide. */
  const units = (): number => columns() * frame.grid;
  /** A cell at its box: where it starts and how far it reaches, in units. */
  const stand = (el: HTMLElement, b: Box): void => { el.style.gridColumn = `${b.col} / span ${b.w}`; el.style.gridRow = `${b.row} / span ${b.h}`; };
  /** The cells that can be drawn (their turn in the list, their size) and where each stands at this width. */
  function laid(list: Placement[] = placements()): { shown: { p: Placement; i: number; c: Card; w: Widget; size: Size }[]; boxes: Box[]; n: number } {
    const n = units();
    const shown = list.flatMap((p, i) => { const r = resolve(p); return r ? [{ p, i, c: r[0], w: r[1], size: sizeOf(p.size ?? r[1].size) }] : []; });
    return { shown, boxes: arrange(shown.map(x => x.size), shown.map(x => x.p.at?.[n]), n), n };
  }
  /** Whether the person has put anything at this width: then every cell keeps its place, and a size grows in place. */
  const arranged = (list: Placement[]): boolean => { const n = units(); return list.some(p => p.at?.[n]); };
  /** The unit under a point of the page: the columns are even; the rows are as tall as their cells made them. */
  function unitAt(x: number, y: number): [number, number] {
    const r = grid.getBoundingClientRect();
    const style = getComputedStyle(grid);
    const gap = parseFloat(style.columnGap) || 0;
    const n = units();
    const col = Math.floor((x - r.left + gap / 2) / ((r.width - gap * (n - 1)) / n + gap)) + 1;
    let row = 1;
    let top = r.top - gap / 2;
    for (const tall of style.gridTemplateRows.split(' ').map(parseFloat).filter(v => !Number.isNaN(v))) {
      if (y < top + tall + gap) break;
      top += tall + gap;
      row++;
    }
    return [col, row];
  }
  // a drag in flight: which cell, and the unit of it the pointer holds; the outline is where it would stand
  let grab: { i: number; dx: number; dy: number; w: number; h: number } | null = null;
  const outline = h('div', { class: 'widget-drop', 'aria-hidden': 'true' });
  const target = (ev: DragEvent): Box | null => {
    if (!grab) return null;
    const [col, row] = unitAt(ev.clientX, ev.clientY);
    return { col: Math.max(1, Math.min(col - grab.dx, units() - grab.w + 1)), row: Math.max(1, row - grab.dy), w: grab.w, h: grab.h };
  };
  grid.addEventListener('dragover', ev => {
    const b = target(ev);
    if (!b) return;
    ev.preventDefault();
    stand(outline, b);
    if (outline.parentElement !== grid) grid.appendChild(outline);
  });
  grid.addEventListener('dragleave', ev => { if (!(ev.relatedTarget instanceof Node) || !grid.contains(ev.relatedTarget)) outline.remove(); });
  grid.addEventListener('drop', ev => {
    const b = target(ev);
    const held = grab;
    outline.remove();
    if (!b || !held) return;
    ev.preventDefault();
    void act(null, () => put(held.i, at => { at.col = b.col; at.row = b.row; }));
  });

  function cell(c: Card, w: Widget, i = -1, p?: Placement, b?: Box): HTMLElement {
    const size = sizeOf(p?.size ?? w.size);
    const el = h('article', { class: 'widget card', style: spanStyle(size.id), 'data-app': c.id, 'data-widget': w.id, 'data-size': size.id,
                              tabindex: i >= 0 ? 0 : null, 'aria-label': `${c.title} · ${p?.title || w.title}` });
    void mount(el, c, w, size, p);  // the module draws as much as the cell's size holds
    if (i < 0 || !b) return el;
    stand(el, b);
    const sections = (): MenuSection[] => [
      { title: `${c.title} · ${p?.title || w.title}`, items: [{ label: t('설정'), run: () => settings(i) }] },
      { items: frame.sizes.map(s => ({ label: sizeWord(s), detail: s.id === size.id ? t('지금') : undefined, disabled: s.id === size.id,
                                                                      run: () => resize(i, s) })) },
      { items: [
        { label: t('왼쪽으로'), kbd: 'Alt+←', run: () => shift(i, -1, 0), disabled: b.col <= 1 },
        { label: t('오른쪽으로'), kbd: 'Alt+→', run: () => shift(i, 1, 0), disabled: b.col + b.w - 1 >= units() },
        { label: t('위로'), kbd: 'Alt+↑', run: () => shift(i, 0, -1), disabled: b.row <= 1 },
        { label: t('아래로'), kbd: 'Alt+↓', run: () => shift(i, 0, 1) },
        { label: t('빼기'), kbd: 'Del', run: () => remove(i), danger: true } ] }];
    // the handle: the head of a widget, the whole cell of a launcher
    const handle = w.id === LAUNCHER ? el : (el.querySelector('.widget-head') as HTMLElement | null) ?? el;
    handle.setAttribute('draggable', 'true');
    handle.classList.add('handle');
    handle.addEventListener('dragstart', ev => {
      ev.dataTransfer?.setData('text/plain', String(i));
      ev.dataTransfer!.effectAllowed = 'move';
      el.classList.add('dragging');
      const [col, row] = unitAt(ev.clientX, ev.clientY);  // the unit of the cell the pointer holds goes where the pointer goes
      grab = { i, dx: Math.max(0, Math.min(col - b.col, b.w - 1)), dy: Math.max(0, Math.min(row - b.row, b.h - 1)), w: b.w, h: b.h };
    });
    handle.addEventListener('dragend', () => { el.classList.remove('dragging'); grab = null; outline.remove(); });
    el.addEventListener('keydown', ev => {
      if (ev.target !== el) return;  // a key inside the widget's own content is its own
      const by: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
      if (ev.altKey && by[ev.key]) { ev.preventDefault(); void act(null, () => shift(i, by[ev.key][0], by[ev.key][1])); }
      if (ev.key === 'Delete' || ev.key === 'Backspace') { ev.preventDefault(); void act(null, () => remove(i)); }
    });
    onMenu(el, sections);
    el.appendChild(h('div', { class: 'widget-tools' }, menuButton(sections)));
    // the grip: dragged, the cell takes the nearest declared size; let go, it is kept
    const grip = h('div', { class: 'widget-grip', title: t('크기'), 'aria-hidden': 'true' });
    grip.addEventListener('pointerdown', ev => {
      ev.preventDefault();
      grip.setPointerCapture(ev.pointerId);
      const r0 = el.getBoundingClientRect();
      const gap = parseFloat(getComputedStyle(grid).gap) || 0;
      const shown = Math.min(size.cols, columns() * frame.grid);  // a cell wider than the grid is drawn as wide as the grid
      const unitW = (r0.width - gap * (shown - 1)) / shown;
      const least = (parseFloat(getComputedStyle(grid).getPropertyValue('--cell')) - gap * (frame.grid - 1)) / frame.grid || 1;  // a unit row's least height (parts.css .widgets)
      const unitH = Math.max(least, (r0.height - gap * (size.rows - 1)) / size.rows);
      const maxCols = Math.max(1, Math.round((grid.clientWidth + gap) / (unitW + gap)));
      let want: Size = size;
      const at = (e: PointerEvent) => {
        const cols = Math.min(maxCols, Math.max(1, Math.round((e.clientX - r0.left + gap / 2) / (unitW + gap))));
        const rows = Math.max(1, Math.round((e.clientY - r0.top + gap / 2) / (unitH + gap)));
        return nearest(Math.min(cols, Math.max(...frame.sizes.map(s => s.cols))), Math.min(rows, Math.max(...frame.sizes.map(s => s.rows))));
      };
      // while it is dragged the cell grows from where it stands (never past the grid's last column)
      const onMove = (e: PointerEvent) => {
        want = at(e);
        stand(el, { col: b.col, row: b.row, w: Math.min(want.cols, units() - b.col + 1), h: want.rows });
        el.dataset.size = want.id;
        el.classList.add('resizing');
      };
      const back = () => { stand(el, b); el.dataset.size = size.id; };
      const onUp = (e: PointerEvent) => {
        grip.removeEventListener('pointermove', onMove); grip.removeEventListener('pointerup', onUp); grip.removeEventListener('pointercancel', onUp);
        el.classList.remove('resizing');
        if (e.type !== 'pointercancel' && want.id !== size.id) void act(null, async () => {
          try { await resize(i, want); }
          finally { back(); }  // kept: the grid was drawn again and this cell is gone; not kept: as it was
        });
        else back();
      };
      grip.addEventListener('pointermove', onMove); grip.addEventListener('pointerup', onUp); grip.addEventListener('pointercancel', onUp);
    });
    el.appendChild(grip);
    return el;
  }

  async function keep(next: Placement[] | (() => Placement[]), focus?: number): Promise<void> {
    await savePrefs(() => ({ home: typeof next === 'function' ? next() : next, homeCustomized: true }));
    draw();
    if (focus !== undefined) (grid.children[Math.min(focus, grid.children.length - 1)] as HTMLElement | undefined)?.focus();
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
    if (as) { const s = sizeOf(as.size ?? shown[k].w.size); b.w = Math.min(s.cols, n); b.h = s.rows; }
    to(b);
    b.col = Math.max(1, Math.min(b.col, n - b.w + 1));
    b.row = Math.max(1, Math.min(b.row, Math.max(0, ...boxes.filter(x => x !== b).map(x => x.row + x.h - 1)) + 1));
    settle(boxes, k);
    const next = list.slice();
    shown.forEach((x, m) => { next[x.i] = { ...(x.i === i && as ? as : x.p), at: { ...x.p.at, [n]: [boxes[m].col, boxes[m].row] } }; });
    const order = reading(boxes).map(m => shown[m].i);
    const turn = [...order, ...list.map((_, m) => m).filter(m => !order.includes(m))];  // a cell that cannot be drawn now keeps a turn after the rest
    return keep(turn.map(m => next[m]), turn.indexOf(i));
  }
  const shift = (i: number, cols: number, rows: number) => put(i, b => { b.col += cols; b.row += rows; });
  const remove = (i: number) => keep(placements().filter((_, k) => k !== i), i);
  /** A cell's size (or its settings with it). Where the person has put things at this width it grows where it
   * stands and what it covers gives way; where they have not, the cells flow as they did. */
  const change = (i: number, as: Placement) => arranged(placements()) ? put(i, () => undefined, as) : keep(placements().map((p, k) => (k === i ? as : p)), i);
  const resize = (i: number, s: Size) => change(i, { ...placements()[i], size: s.id });

  /** A place's own settings: its title, its size, and what the widget declares — each a choice, the person's
   * own objects read when this opens. Kept with the place; a setting left at the widget's own is not kept. */
  async function settings(i: number): Promise<void> {
    const p = placements()[i];
    const r = p && resolve(p);
    if (!r) return;
    const [c, w] = r;
    const now = paramsOf(w, p);
    const name = h('input', { type: 'text', name: 'title', maxlength: 60, value: p.title ?? '', placeholder: w.title });
    const size = h('select', { name: 'size' }, frame.sizes.map(s => h('option', { value: s.id, selected: s.id === sizeOf(p.size ?? w.size).id }, sizeWord(s))));
    const fields = await Promise.all((w.params ?? []).map(async d =>
      [d, h('select', { name: d.id }, (await choicesOf(d)).map(o => h('option', { value: o.value, selected: o.value === now[d.id] }, o.label)))] as const));
    const body = h('div', { class: 'fields' }, h('label', null, t('제목'), name), h('label', null, t('크기'), size),
      fields.map(([d, field]) => h('label', null, d.label, field)));
    if (!await dialog(`${c.title} · ${w.title}`, body, { ok: t('저장') })) return;
    const kept: Record<string, string> = {};
    for (const [d, field] of fields) if (field.value !== d.default) kept[d.id] = field.value;
    const own = name.value.trim();
    const q = placements()[i];
    const next: Placement = { app: q.app, widget: q.widget, size: size.value };
    if (own) next.title = own;
    if (Object.keys(kept).length) next.params = kept;
    if (q.at) next.at = q.at;
    await change(i, next);
  }

  /** The sheet of widgets (R12): by app, each a row — a switch, the title, what it shows, its size — kept as
   * it is switched; a widget switched on goes to the end of the grid. The row pointed at (hover, focus) is
   * drawn beside the list, by its own module (R16). */
  async function pick(): Promise<void> {
    const isOn = (c: Card, w: Widget) => placements().some(p => p.app === c.id && p.widget === w.id);
    const preview = h('div', { class: 'pick-preview', 'aria-live': 'polite' });
    let timer = 0;
    let shown = '';
    const show = (c: Card, w: Widget) => {
      const key = `${c.id}/${w.id}`;
      if (key === shown) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        shown = key;
        const s = sizeOf(w.size);
        replace(preview, h('p', { class: 'pick-preview-title small muted' }, w.id === LAUNCHER ? c.title : `${c.title} · ${w.title}`, ' ', sizeWord(s)),
          cell(c, w));
        (preview.lastElementChild as HTMLElement).style.minHeight = `${cellsOf(s).rows * 120}px`;
        (preview.lastElementChild as HTMLElement).classList.add(cellsOf(s).cols > 1 ? 'wide' : 'narrow');
      }, 150);
    };
    const rows = onApps().map(c => h('div', { class: 'pick-group' },
      h('h3', null, c.icon && h('span', { class: 'app-icon', 'aria-hidden': 'true' }, c.icon), c.title),
      widgetsOf(c).map(w => {
        // another place of a widget that has settings: the count placed, and 하나 더
        const more = h('span', { class: 'pick-more' });
        const fill = () => {
          const n = placements().filter(p => p.app === c.id && p.widget === w.id).length;
          replace(more, n > 1 && tag(`×${n}`), n > 0 && (w.params ?? []).length > 0
            && button(t('하나 더'), async () => { await keep(() => [...placements(), { app: c.id, widget: w.id }]); fill(); }, 'link'));
        };
        fill();
        const row = h('div', { class: 'pick-row', 'data-app': c.id, 'data-widget': w.id,
                               onmouseenter: () => show(c, w), onfocusin: () => show(c, w) },
          toggle('', isOn(c, w), async on => {
            await keep(() => on ? [...placements(), { app: c.id, widget: w.id }] : placements().filter(p => !(p.app === c.id && p.widget === w.id)));
            fill();
          }, { 'aria-label': `${c.title} · ${w.title}` }),
          h('div', { class: 'pick-text' },
            h('span', { class: 'pick-title' }, w.id === LAUNCHER ? t('바로가기') : w.title),
            h('span', { class: 'pick-desc muted small' }, w.id === LAUNCHER ? t('앱의 이름과 링크') : w.description)),
          more, tag(sizeWord(sizeOf(w.size)), 'size'));
        return row;
      })));
    await dialog(t('위젯 고르기'), h('div', { class: 'pick-wrap' }, h('div', { class: 'pick-list' }, rows), preview), { justClose: true });
  }

  // the grid's last cell is the way to more widgets: no row of tools above the grid (what the cells do is in their ⋯)
  const more = h('button', { type: 'button', class: 'add-widget', 'aria-keyshortcuts': 'w', onclick: () => void pick() },
    h('span', { class: 'add-mark', 'aria-hidden': 'true' }, '+'), t('위젯 고르기'));

  /** The grid has the window's columns (the ruler's), each of them frame.grid units wide; a cell never asks for more
   * units than that: the sizes are the site's, the columns the window's. Every cell stands at its box (laid()), and
   * the way to more widgets takes the first free room, as the last cell of a flow did. */
  let drawn = 0;  // the unit columns the grid was last drawn for
  function draw(): void {
    const { shown, boxes, n } = laid();
    drawn = n;
    grid.style.gridTemplateColumns = `repeat(${n}, minmax(0, 1fr))`;
    grid.style.setProperty('--units', String(frame.grid));
    const [col, row] = room(boxes, 1, 1, n);
    more.style.gridColumn = String(col);
    more.style.gridRow = String(row);
    replace(grid, shown.map((x, k) => cell(x.c, x.w, x.i, x.p, boxes[k])), more);
  }
  /** A window that gives another count of columns has places of its own: the grid is drawn again for it. */
  const fitColumns = (): void => { if (units() !== drawn) draw(); };

  keys([{ key: 'w', label: t('위젯 고르기'), run: pick }]);
  replace(main(), grid, ruler);
  draw();
  new ResizeObserver(fitColumns).observe(ruler);  // the ruler's width is the grid's: only a change of its columns moves a cell
}

export { placements };
