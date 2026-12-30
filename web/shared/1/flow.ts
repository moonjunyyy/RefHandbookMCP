// The ground a flow is drawn on: blocks with arrows between them (the agents' presets, the photos' policy). The background moves by dragging, the wheel and two fingers bring it closer, an
// arrow is drawn from a block's dot to another block. What a block looks like and what it means is its app's: it draws into
// `world` and marks what can be taken hold of — data-step (a block), data-port (a dot an arrow starts from), data-edge (an
// arrow) — and is told what was done.

import { svg } from '/auth/static/site.js';

export interface Bounds { x0: number; y0: number; x1: number; y1: number }
/** What is moved: where it is, where it goes, and (`done`) that it was let go there; `put` false: it was not to be moved after all. */
export interface Hold { x: number; y: number; to(x: number, y: number): void; done?(put: boolean): void }
export interface Doing {
  /** What is drawn, for all of it to be seen; null: nothing. */
  bounds(): Bounds | null;
  /** Pressed: a block, an arrow, or the ground between them. */
  pick(what: { step: string } | { edge: string } | null): void;
  /** Where an arrow drawn by hand from this dot begins. */
  port(step: string, port: string): { x: number; y: number };
  /** An arrow was drawn from a dot (or the end of one that is there taken up, `there`) to a block, or let go over none, at this place of the window. */
  link(from: string, port: string, to: string | null, at: { x: number; y: number }, there: boolean): void;
  /** An arrow that is being drawn is over a block, or over none. */
  aim?(from: string, over: string | null): void;
  /** Take away what is picked (Delete). */
  remove(): void;
  /** A block that is moved by dragging it, where the person lays them out. `touch`: with a finger, which moves the ground too. */
  hold?(step: string, touch: boolean): Hold | null;
}
export interface Ground { el: SVGSVGElement; world: SVGGElement; /** All of it in the window; `always` false: only when some is out of it. */ fit(always?: boolean): void; /** Bring one place into the window. */ show(b: Bounds): void }

export const clip = (text: string, n: number): string => (text.length > n ? text.slice(0, n - 1) + '…' : text);
/** About how wide a text of the drawing is: a letter of ours is as wide as it is high. */
export const textWidth = (text: string): number => [...text].reduce((w, c) => w + (c.charCodeAt(0) > 0x2e80 ? 13 : 7.2), 0);

export const arrowDefs = (): SVGDefsElement => svg('defs', null, svg('marker', { id: 'arrow', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' },
  svg('path', { d: 'M0,0 L10,5 L0,10 z', class: 'flow-arrowhead' })));

/** A word on an arrow, its middle at (x, y). */
export function wordOn(text: string, x: number, y: number, round = true): SVGGElement {
  const w = textWidth(text) + 14;
  return svg('g', { class: 'flow-label', transform: `translate(${x - w / 2},${y - 11})` }, svg('rect', { width: w, height: 22, rx: round ? 11 : 4 }), svg('text', { x: 7, y: 15 }, text));
}

export function ground(o: Doing): Ground {
  const view = { x: 0, y: 0, k: 1 };
  const el = svg('svg', { class: 'flow-canvas', tabindex: 0 }), world = svg('g');
  el.append(arrowDefs(), world);
  const put = (): void => world.setAttribute('transform', `translate(${view.x},${view.y}) scale(${view.k})`);
  put();

  function fit(always = true): void {
    const b = o.bounds(), r = el.getBoundingClientRect();
    if (!b || !r.width) return;
    const inside = b.x0 * view.k + view.x >= 0 && b.y0 * view.k + view.y >= 0 && b.x1 * view.k + view.x <= r.width && b.y1 * view.k + view.y <= r.height;
    if (inside && !always) return;
    view.k = Math.min(1, r.width / (b.x1 - b.x0), r.height / (b.y1 - b.y0));
    view.x = (r.width - (b.x1 - b.x0) * view.k) / 2 - b.x0 * view.k;
    view.y = (r.height - (b.y1 - b.y0) * view.k) / 2 - b.y0 * view.k;
    put();
  }
  function show(b: Bounds): void {
    const r = el.getBoundingClientRect(), near = (a: number, z: number, at: number, room: number): number => { const from = a * view.k + at, to = z * view.k + at; return from < 0 ? -from : to > room ? Math.max(room - to, -from) : 0; };
    view.x += near(b.x0, b.x1, view.x, r.width); view.y += near(b.y0, b.y1, view.y, r.height);
    put();
  }
  /** Closer or further, what is under (cx, cy) staying there. */
  function zoom(to: number, cx: number, cy: number): void {
    const r = el.getBoundingClientRect(), mx = cx - r.left, my = cy - r.top, k = Math.min(2, Math.max(.3, to));
    view.x = mx - (mx - view.x) * (k / view.k); view.y = my - (my - view.y) * (k / view.k); view.k = k;
    put();
  }

  const at = (ev: PointerEvent): { x: number; y: number } => { const r = el.getBoundingClientRect(); return { x: (ev.clientX - r.left - view.x) / view.k, y: (ev.clientY - r.top - view.y) / view.k }; };
  let drag: { kind: 'move'; hold: Hold; dx: number; dy: number; x: number; y: number; off: boolean } | { kind: 'link'; from: string; port: string; a: { x: number; y: number }; line: SVGPathElement; there: boolean; x: number; y: number; off: boolean } | { kind: 'pan'; x: number; y: number; vx: number; vy: number; tap: string | null /* the block a finger is on */ } | null = null;
  const down = new Map<number, { x: number; y: number }>();
  let apart = 0;
  const over = (ev: PointerEvent): string | null => document.elementFromPoint(ev.clientX, ev.clientY)?.closest('[data-step]')?.getAttribute('data-step') ?? null;
  /** It is let go of with nothing done. */
  const drop = (): void => { if (drag?.kind === 'link') { drag.line.remove(); o.aim?.(drag.from, null); } else if (drag?.kind === 'move' && drag.off) drag.hold.done?.(false); drag = null; };
  const pan = (ev: PointerEvent, tap: string | null = null): void => { drag = { kind: 'pan', x: ev.clientX, y: ev.clientY, vx: view.x, vy: view.y, tap }; el.classList.add('panning'); };

  el.addEventListener('pointerdown', ev => {
    const target = ev.target as Element, step = target.closest('[data-step]')?.getAttribute('data-step'), edge = target.closest('[data-edge]')?.getAttribute('data-edge'), port = target.getAttribute('data-port'), end = target.getAttribute('data-end');
    if (ev.button || target.closest('[data-act]')) return;  // a button of the drawing's own
    el.setPointerCapture(ev.pointerId);
    down.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (down.size === 2) {  // two fingers: closer
      drop();
      const [a, b] = [...down.values()];
      apart = Math.hypot(a.x - b.x, a.y - b.y);
      return;
    }
    const draws = (from: string, exit: string, there: boolean): void => { drag = { kind: 'link', from, port: exit, a: o.port(from, exit), line: svg('path', { class: 'flow-edge drawing' }), there, x: ev.clientX, y: ev.clientY, off: false }; };
    if (step != null && port && port !== 'in') draws(step, port, false);
    else if (end != null) { const [from, exit] = end.split('.'); o.pick({ edge: end }); draws(from, exit, true); }
    else if (step != null) {
      const p = at(ev), touch = ev.pointerType === 'touch', hold = o.hold?.(step, touch) ?? null;
      if (!hold && touch) { pan(ev, step); return; }  // picked when the finger leaves it where it came
      if (hold) drag = { kind: 'move', hold, dx: p.x - hold.x, dy: p.y - hold.y, x: ev.clientX, y: ev.clientY, off: false }; else pan(ev);
      o.pick({ step });
    } else if (edge != null) o.pick({ edge });
    else pan(ev);
  });
  el.addEventListener('pointermove', ev => {
    const was = down.get(ev.pointerId);
    if (was) { was.x = ev.clientX; was.y = ev.clientY; }
    if (down.size === 2) {
      const [a, b] = [...down.values()], now = Math.hypot(a.x - b.x, a.y - b.y);
      if (apart) zoom(view.k * now / apart, (a.x + b.x) / 2, (a.y + b.y) / 2);
      apart = now;
      return;
    }
    if (!drag) return;
    const p = at(ev);
    if (drag.kind !== 'pan' && !drag.off) {  // a press that trembles moves nothing
      if (Math.hypot(ev.clientX - drag.x, ev.clientY - drag.y) < 4) return;
      drag.off = true;
      if (drag.kind === 'link') world.append(drag.line);
    }
    if (drag.kind === 'move') drag.hold.to(Math.round(p.x - drag.dx), Math.round(p.y - drag.dy));
    else if (drag.kind === 'link') { drag.line.setAttribute('d', `M${drag.a.x},${drag.a.y} L${p.x},${p.y}`); o.aim?.(drag.from, over(ev)); }
    else { view.x = drag.vx + ev.clientX - drag.x; view.y = drag.vy + ev.clientY - drag.y; put(); }
  });
  const up = (ev: PointerEvent): void => {
    down.delete(ev.pointerId);
    const was = drag;
    drag = null;
    el.classList.remove('panning');
    if (was?.kind === 'link') {
      was.line.remove();
      o.aim?.(was.from, null);
      if (ev.type === 'pointerup' && was.off) o.link(was.from, was.port, over(ev), { x: ev.clientX, y: ev.clientY }, was.there);
    } else if (was?.kind === 'move') { if (was.off) was.hold.done?.(ev.type === 'pointerup'); }
    else if (was?.kind === 'pan' && was.tap !== null) { if (ev.type === 'pointerup' && Math.hypot(ev.clientX - was.x, ev.clientY - was.y) < 8) o.pick({ step: was.tap }); }
    else if (was?.kind === 'pan' && Math.hypot(ev.clientX - was.x, ev.clientY - was.y) < 4 && !(ev.target as Element).closest('[data-step], [data-edge]') && !document.elementFromPoint(ev.clientX, ev.clientY)?.closest('[data-step], [data-edge]')) o.pick(null);
  };
  el.addEventListener('pointerup', up);
  el.addEventListener('pointercancel', up);
  el.addEventListener('wheel', ev => { ev.preventDefault(); zoom(view.k * (ev.deltaY < 0 ? 1.1 : 1 / 1.1), ev.clientX, ev.clientY); }, { passive: false });
  el.addEventListener('keydown', ev => {
    if (ev.key === 'Delete' || ev.key === 'Backspace') { ev.preventDefault(); o.remove(); return; }
    const step = (ev.target as Element).closest('[data-step]')?.getAttribute('data-step');
    if (step != null && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); o.pick({ step }); }
  });
  // once it has its size, and whenever that changes (a narrow window, a turned phone)
  let width = 0;
  new ResizeObserver(() => { const w = el.getBoundingClientRect().width; if (w && Math.abs(w - width) > 1) { width = w; fit(); } }).observe(el);
  return { el, world, fit, show };
}
