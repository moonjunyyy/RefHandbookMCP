// What a hand does where several things are picked, one way in every grid and list of them (docs/frame.md §1.7 R34):
//   · a press opens a thing, and picks it — or lets it go — once something is picked;
//   · with Ctrl or ⌘ it is one more, with Shift all from the last one to it: picked where the last one was, let go where it was let go (`ran`);
//   · drawn over several it picks them, from where it began to where it is: the mouse at once, a finger once it has rested on
//     one, or sideways while something is picked. The window goes along at its edges, and Esc takes it back;
//   · what is picked already is carried off (explorer.ts `drag`), not drawn over; and so is the one it began at, when the hand
//     stays over a folder.
// What the things are, how one shows that it is picked and what is done with them is the caller's.

/** The click that ends a drag opens nothing. */
export function quietClick(): void {
  const quiet = (c: Event): void => { c.preventDefault(); c.stopPropagation(); };
  document.addEventListener('click', quiet, { capture: true, once: true });
  window.setTimeout(() => document.removeEventListener('click', quiet, true), 0);
}

/** A run that is taken with Shift goes the way of the one it begins at: picked where that one is, let go where that one was let go. Where all of it
 * stands so already it goes the other way, so a press with Shift is never one that does nothing. */
export function ran(was: ReadonlySet<string>, run: string[], from: string): Set<string> {
  const now = new Set(was);
  let on = was.has(from);
  if (run.every(x => was.has(x) === on)) on = !on;
  for (const x of run) { if (on) now.add(x); else now.delete(x); }
  return now;
}

export interface Picks {
  /** The things, by a selector; they are taken in the order they stand. */
  one: string;
  id(el: HTMLElement): string;
  picked(): ReadonlySet<string>;
  /** The pick is this now; the hand was at `last`. */
  pick(now: Set<string>, last: string): void;
  /** The part of a thing that opens it. Any other control in it — a menu, a link — is its own. */
  opens?: string;
  /** Picking is what the list is for: a press picks though nothing is picked. */
  always?: boolean;
  /** Whether the person has begun to pick, where that is not the same as that something is picked: in a list that comes with all of it picked. */
  begun?(): boolean;
  /** One alone is picked: a press takes it from the other, and nothing is drawn over. */
  single?: boolean;
  /** What is picked is carried off by a drag. */
  carried?: boolean;
  /** One that a mouse carries off at once as long as nothing is picked (a folder among photos), as its row in a tree is. */
  light?(el: HTMLElement): boolean;
  /** One that is not to be picked. */
  fixed?(el: HTMLElement): boolean;
  /** The part where a drag draws at once, a finger's too. */
  grip?: string;
  /** What is picked is kept by the boxes themselves (`ticks`): one that is pressed turns by itself. */
  kept?: 'boxes';
  /** The mouse has ways of its own in this list, but for the grip. */
  mouse?: 'own';
  /** Which are taken between two, when it is not all that stand between them. */
  between?(a: HTMLElement, b: HTMLElement): HTMLElement[];
}

const REST = 380;     // ms a finger rests on one before it picks
const EDGE = 64;      // px from the edge of what scrolls where the drag takes it along
const MARK = '[role=checkbox], input[type=checkbox]';

/** What scrolls under a list: a box it is in, else the page. */
function room(el: HTMLElement): HTMLElement | null {
  for (let x: HTMLElement | null = el; x && x !== document.body; x = x.parentElement) if (/auto|scroll/.test(getComputedStyle(x).overflowY) && x.scrollHeight > x.clientHeight) return x;
  return null;
}

export function picks<T extends HTMLElement>(root: T, o: Picks): T {
  let anchor = '', hand = 'mouse', still = 0;  // `still`: until then a click is the end of a drag
  const all = (): HTMLElement[] => [...root.querySelectorAll<HTMLElement>(o.one)];
  const of = (x: EventTarget | null): HTMLElement | null => { const el = x instanceof Element ? x.closest<HTMLElement>(o.one) : null; return el && root.contains(el) ? el : null; };
  const picking = (): boolean => !!o.always || (o.begun ? o.begun() : o.picked().size > 0);
  const fixed = (el: HTMLElement): boolean => !!o.fixed?.(el);
  /** Whether what was pressed says by itself that it picks: the mark, or the grip around it. */
  const marks = (x: Element): boolean => !!x.closest(MARK) || !!(o.grip && x.closest(o.grip));
  const others = (x: Element, el: HTMLElement): boolean => { const c = x.closest('button, a, select, textarea, summary, input'); return !!c && el.contains(c) && !c.matches(MARK) && !(o.opens && c.closest(o.opens)); };
  const own = (x: Element): boolean => o.mouse === 'own' && hand === 'mouse' && !(o.grip && x.closest(o.grip));
  function between(a: HTMLElement, b: HTMLElement): HTMLElement[] {
    if (o.between) return o.between(a, b);
    const xs = all(), i = xs.indexOf(a), j = xs.indexOf(b);
    return i < 0 || j < 0 ? [b] : xs.slice(Math.min(i, j), Math.max(i, j) + 1);
  }
  /** The pick with these in it, or without them. */
  function taken(from: ReadonlySet<string>, some: HTMLElement[], on: boolean): Set<string> {
    const now = new Set(from);
    for (const x of some) if (!fixed(x)) { if (on) now.add(o.id(x)); else now.delete(o.id(x)); }
    return now;
  }

  root.addEventListener('click', ev => {
    if (ev.isTrusted && performance.now() < still) { ev.preventDefault(); ev.stopImmediatePropagation(); return; }
    const x = ev.target as Element, el = of(x);
    if (!ev.detail) hand = 'key';
    if (!el || fixed(el) || others(x, el)) return;
    if (own(x)) { if (!ev.shiftKey) anchor = o.id(el); return; }  // the list's own way: a run down the boxes begins at the row all the same
    if (o.kept && !ev.shiftKey && x.closest('input')) { anchor = o.id(el); return; }
    const more = ev.ctrlKey || ev.metaKey, through = ev.shiftKey;
    if (!marks(x) && !more && !through && !picking()) return;
    if (!x.closest('input')) ev.preventDefault();  // a box of the browser's own turns by itself, and is set right by who draws it
    ev.stopImmediatePropagation();
    const id = o.id(el), was = new Set(o.picked()), from = anchor, first = through && from ? all().find(y => o.id(y) === from) : undefined;
    if (o.kept && x.closest('input') && !was.delete(id)) was.add(id);  // it has turned by itself already
    anchor = id;
    if (o.single) { o.pick(new Set([id]), id); return; }
    o.pick(first ? ran(was, between(first, el).filter(y => !fixed(y)).map(o.id), from) : taken(was, [el], !was.has(id)), id);
  }, true);

  root.addEventListener('mousedown', ev => { const x = ev.target as Element, el = of(x); if (ev.shiftKey && el && !others(x, el)) ev.preventDefault(); });  // a run of things, not of the words in them

  root.addEventListener('pointerdown', down => {
    hand = down.pointerType; still = 0;
    const x = down.target as Element, finger = hand !== 'mouse', at = of(x);
    if (o.single || down.button !== 0 || !down.isPrimary || (at && others(x, at)) || own(x)) return;
    if (!at && (finger || x.closest('button, a, input, select'))) return;
    const start = at ?? nearest(down.clientX, down.clientY);
    if (!start || fixed(start)) return;
    const grip = !!(o.grip && x.closest(o.grip)), on = !o.picked().has(o.id(start)), carried = !on && !!o.carried && !marks(x);
    if (!finger && (carried || (!picking() && !marks(x) && o.light?.(start)))) return;
    const before = new Set(o.picked()), box = room(root);
    let begun = false, now: HTMLElement | null = null, cx = down.clientX, cy = down.clientY, raf = 0;

    function to(): void {
      const el = of(document.elementFromPoint(cx, cy)) ?? nearest(cx, cy);
      if (!el || el === now) return;
      now = el; anchor = o.id(start!);
      o.pick(taken(before, between(start!, el), on), o.id(el));
    }
    /** At the edge of what scrolls it goes on, the faster the nearer; the hand may rest there. */
    function along(): void {
      raf = 0;
      if (!begun) return;
      const r = box?.getBoundingClientRect(), top = Math.max(0, r?.top ?? 0) + EDGE, low = Math.min(innerHeight, r?.bottom ?? innerHeight) - EDGE;
      const by = cy < top ? (cy - top) / 5 : cy > low ? (cy - low) / 5 : 0;
      if (!by) return;
      (box ?? window).scrollBy(0, Math.max(-28, Math.min(28, by)));
      to();
      raf = requestAnimationFrame(along);
    }
    function begin(): void {
      begun = true;
      window.clearTimeout(timer);
      getSelection()?.removeAllRanges();
      document.body.classList.add('drawing');
      if (finger) navigator.vibrate?.(8);
      to();
    }
    const timer = finger && !grip && !carried ? window.setTimeout(begin, REST) : 0;
    const move = (ev: PointerEvent): void => {
      if (ev.pointerId !== down.pointerId) return;
      cx = ev.clientX; cy = ev.clientY;
      const dx = Math.abs(cx - down.clientX), dy = Math.abs(cy - down.clientY);
      if (!begun) {
        if (!finger || grip) { if (Math.hypot(dx, dy) < 6 || (grip && of(document.elementFromPoint(cx, cy)) === start)) return; begin(); }
        else if (Math.hypot(dx, dy) > 10) { if (picking() && dx > 1.5 * dy) begin(); else { stop(); return; } } else return;
      }
      ev.preventDefault();
      to();
      raf ||= requestAnimationFrame(along);
    };
    const held = (ev: TouchEvent): void => { if (begun) ev.preventDefault(); };                        // the page stays while it draws
    const ours = (ev: Event): void => { if (begun || timer) { ev.preventDefault(); ev.stopImmediatePropagation(); } };  // a long rest picks: it is no call for the menu
    const back = (ev: KeyboardEvent): void => { if (begun && ev.key === 'Escape') { ev.preventDefault(); ev.stopImmediatePropagation(); o.pick(before, anchor); stop(); begun = false; document.addEventListener('pointerup', quiet, { once: true }); } };
    const carry = (): void => { if (!begun) return; stop(); begun = false; o.pick(taken(before, [start!], true), o.id(start!)); };
    function stop(): void {
      window.clearTimeout(timer);
      root.removeEventListener('carried', carry);
      cancelAnimationFrame(raf);
      document.removeEventListener('pointermove', move); document.removeEventListener('pointerup', up); document.removeEventListener('pointercancel', gone);
      document.removeEventListener('keydown', back, true); document.removeEventListener('touchmove', held); root.removeEventListener('contextmenu', ours, true);
      document.body.classList.remove('drawing');
    }
    /** Let go: the press that comes of it is none, a finger's a moment later. */
    const quiet = (): void => { if (finger) still = performance.now() + 350; quietClick(); };
    function end(): void { const was = begun; stop(); begun = false; if (was) quiet(); }
    const up = (ev: PointerEvent): void => { if (ev.pointerId === down.pointerId) end(); };
    const gone = up;
    root.addEventListener('carried', carry);
    document.addEventListener('pointermove', move); document.addEventListener('pointerup', up); document.addEventListener('pointercancel', gone);
    document.addEventListener('keydown', back, true); document.addEventListener('touchmove', held, { passive: false });
    if (finger) root.addEventListener('contextmenu', ours, true);
  });

  /** The one a point beside them belongs to: of the line it is on, the nearest. */
  function nearest(x: number, y: number): HTMLElement | null {
    let best: HTMLElement | null = null, least = Infinity;
    for (const el of all()) {
      const r = el.getBoundingClientRect(), far = 1e4 * Math.max(0, r.top - y, y - r.bottom) + Math.max(0, r.left - x, x - r.right);
      if (far < least) { best = el; least = far; }
    }
    return best;
  }
  if (o.always && !o.single && !o.between) root.style.touchAction = 'pan-y pinch-zoom';  // sideways a finger draws over them
  root.addEventListener('dragstart', ev => { if (of(ev.target)) ev.preventDefault(); });  // the browser's own drag of a picture or a link is not this one
  return root;
}

/** A form's boxes under the same hand: what is picked is what is ticked. `one`: what holds a box each. */
export function ticks<T extends HTMLElement>(root: T, one: string, between?: Picks['between']): T {
  const box = (el: HTMLElement): HTMLInputElement | null => el.querySelector<HTMLInputElement>('input[type=checkbox]'), known = new WeakMap<HTMLElement, string>();
  let n = 0;
  const id = (el: HTMLElement): string => { if (!known.has(el)) known.set(el, String(++n)); return known.get(el)!; };
  const all = (): HTMLElement[] => [...root.querySelectorAll<HTMLElement>(one)];
  return picks(root, { one, id, always: true, kept: 'boxes', between, fixed: el => !box(el) || box(el)!.disabled, picked: () => new Set(all().filter(el => box(el)?.checked).map(id)),
    pick: now => { for (const el of all()) { const b = box(el); if (b && b.checked !== now.has(id(el))) { b.checked = now.has(id(el)); b.dispatchEvent(new Event('change', { bubbles: true })); } } } });
}
