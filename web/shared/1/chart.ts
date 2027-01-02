// A flow of blocks, drawn (docs/blockflow.md): from the top down, one exit of a block that asks at its right. Where each stands
// follows from the arrows, as small as it gets (lay.ts), until the person moves one: then they stand where they were put (`at`), and
// the arrows still go beside one another. What the blocks are, and where their arrows start from, is the service's table (portal/blockflow.py, tables); what stands in one is what
// its values say of themselves.

import { svg } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { reads } from './conditions';
import type { BlockOf, Kit, Line, ParamOf, Where } from './conditions';
import { clip, ground, textWidth, wordOn } from './flow';
import type { Bounds, Ground, Hold } from './flow';
import { t } from './i18n';
import { cells, dropped, guess, kept, lay, stepped, WIDE as W } from './lay';
import type { Box, Cell, Laid, Point, Wire } from './lay';
import { wordsOf } from './words';

/** `at`: its column and row, in a flow that was laid out by hand. */
export interface Block { id: string; kind: string; at?: [number, number]; [name: string]: Json }
export interface Flow { start: string; blocks: Block[] }
export type Way = [string, string][];

export const kindOf = (kit: Kit, b: Block): BlockOf => kit.tables.blocks.find(x => x.id === b.kind)!;
/** The arrows of a block, the one that goes on down last. */
export const exitsOf = (kit: Kit, b: Block): string[] => kindOf(kit, b).exits.map(e => e[0]);
export const onOf = (kit: Kit, b: Block): string => exitsOf(kit, b).at(-1)!;
export const leads = (b: Block, exit: string): string => b[exit] ?? '';
export const lead = (b: Block, exit: string, to: string): void => { b[exit] = to; };
export const blockOf = (flow: Flow, id: string): Block | undefined => flow.blocks.find(b => b.id === id);

/** Whether one can come from a block to another by the arrows. */
export function comes(kit: Kit, flow: Flow, from: string, to: string): boolean {
  const seen = new Set<string>(), todo = [from];
  while (todo.length) {
    const id = todo.pop()!;
    if (id === to) return true;
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const b = blockOf(flow, id);
    if (b) todo.push(...exitsOf(kit, b).map(e => leads(b, e)));
  }
  return false;
}

// ── what a block says ──

/** What is to be filled in for a block as it is now. */
export const params = (kit: Kit, b: Block): ParamOf[] => kindOf(kit, b).params.filter(p => Object.entries(p.only).every(([k, may]) => (may.length ? may.includes(String(b[k] ?? '')) : !!b[k])));
const nothing = (p: ParamOf, v: Json): boolean => (p.type === 'where' ? !(v as Where | undefined)?.of.length : !v);
/** What is still to be filled in for it, in words; '': nothing. */
export const lacks = (kit: Kit, b: Block): string => params(kit, b).find(p => p.empty && nothing(p, b[p.id]))?.empty ?? '';
const hints = (kit: Kit, b: Block): string => params(kit, b).map(p => kit.drawers?.[p.type]?.hint?.(b[p.id]) ?? '').find(Boolean) ?? '';

const LINES = 3;
function linesOf(kit: Kit, b: Block): Line[] {
  const missing = lacks(kit, b) || hints(kit, b), own = kit.tables.own, all = params(kit, b), text = (id: string): string => wordsOf(b[id] ?? '', own, all.find(p => p.id === id)?.type === 'regex');
  if (missing) return [{ text: missing }];
  if (b.kind === 'make') return [{ text: `${b.name} = ${b.how === 'sum' ? text('sum') : text('text')}` }, ...(b.how === 'match' ? [{ text: t('에서 {what}', { what: text('find') }) }] : b.how === 'replace' ? [{ text: `${text('find')} → ${text('with') || '∅'}` }] : [])];
  return all.flatMap(p => {
    if (p.type !== 'where') return kit.drawers?.[p.type]?.lines?.(b[p.id]) ?? (p.type === 'choice' ? [] : [{ text: text(p.id) }]);
    const w = b[p.id] as Where;
    return w.of.slice(0, LINES).map((c, i) => ({ text: (i ? (w.any ? t(' 또는 ') : t(' 그리고 ')) : '').trimStart() + reads(kit, c) + (i === LINES - 1 && w.of.length > LINES ? ` +${w.of.length - LINES}` : '') }));
  });
}
/** A block by a few words, where it is named and not drawn. */
export function nameOf(kit: Kit, b: Block): string {
  const l = lacks(kit, b) || hints(kit, b) ? [] : linesOf(kit, b);
  return !l.length || l[0].end !== undefined ? kindOf(kit, b).label : l[0].text + (l.length > 1 ? ' …' : '');
}

// ── where each block stands ──

const LINE = 19;
interface Placed { b: Block; x: number; y: number; h: number; reached: boolean }

export const byHand = (flow: Flow): boolean => flow.blocks.some(b => b.at);
const sided = (kit: Kit, b: Block, exit: string): boolean => kindOf(kit, b).side === exit;
/** The arrows as lay.ts takes them; `room`: what stands by the start of one. */
const wiresOf = (kit: Kit, flow: Flow, room: (b: Block, exit: string) => number): Wire[] => flow.blocks.flatMap(b => {
  const down = exitsOf(kit, b).filter(e => !sided(kit, b, e));
  return exitsOf(kit, b).map(e => ({ key: `${b.id}.${e}`, from: b.id, to: leads(b, e), side: sided(kit, b, e), foot: sided(kit, b, e) ? 0 : (down.indexOf(e) - (down.length - 1) / 2) * 64, room: room(b, e) }));
});
/** Blocks and arrows as they are before anything is written in them: a picture is laid out by these, so it stays while one writes. */
const plain = (kit: Kit, flow: Flow): [Box[], Wire[]] => [flow.blocks.map(b => ({ id: b.id, h: kindOf(kit, b).shape === 'six' ? 72 : 53, mark: b.id === flow.start ? MARK : 0 })), wiresOf(kit, flow, (b, e) => (sided(kit, b, e) ? 92 : DOWN))];
const DOWN = 30, MARK = 52;  // under a block, the word of its arrow; above the first, that it begins there

/** The blocks in the order one comes to them. */
export function inOrder(kit: Kit, flow: Flow): Block[] {
  const at = guess(...plain(kit, flow), flow.start);
  return [...at].sort(([, a], [, b]) => a.row - b.row || a.col - b.col).map(([id]) => blockOf(flow, id)!);
}
/** Every block of a flow that was laid out by hand given its cell, those that came since too. */
export function settle(kit: Kit, flow: Flow, at = byHand(flow) ? kept(...plain(kit, flow), given(flow)) : null): void {
  for (const b of flow.blocks) { const c = at?.get(b.id); if (c) b.at = [c.col, c.row]; else delete b.at; }
}
const given = (flow: Flow): Map<string, Cell> => new Map(flow.blocks.filter(b => b.at).map(b => [b.id, { col: b.at![0], row: b.at![1] }]));

/** Straight pieces with round corners. */
function round(p: Point[]): string {
  let d = `M${p[0].x},${p[0].y}`;
  for (let i = 1; i < p.length - 1; i++) {
    const [a, b, c] = [p[i - 1], p[i], p[i + 1]], one = Math.hypot(b.x - a.x, b.y - a.y), two = Math.hypot(c.x - b.x, c.y - b.y), r = Math.min(8, one / 2, two / 2);
    if (r > .5) d += ` L${b.x + (a.x - b.x) * r / one},${b.y + (a.y - b.y) * r / one} Q${b.x},${b.y} ${b.x + (c.x - b.x) * r / two},${b.y + (c.y - b.y) * r / two}`;
  }
  return `${d} L${p.at(-1)!.x},${p.at(-1)!.y}`;
}

// ── what is drawn of it ──

const FOLDER = 'M2 5.5h5l1.6 1.8H16v8H2z';
/** As much of a text as goes on a line of a block. */
const cut = (text: string, room: number): string => { if (textWidth(text) <= room) return text; let n = text.length; while (n > 1 && textWidth(text.slice(0, n)) > room - 12) n--; return clip(text, n + 1); };

export type Picked = { step: string } | { edge: string } | null;
export interface Chart { el: SVGSVGElement; draw(): void; fit(): void; show(id: string): void }
/** How many went by each arrow ("b1.yes") of how many. */
export interface Counted { n: number; arrows?: Record<string, number> }
export interface Showing { flow: Flow; counted: Counted | null; picked: Picked; way: Way | null; bad: string }
/** What the place says beside the blocks' own words: a line in a block, and by the word of an arrow. */
export interface Saying { note?: (b: Block) => string; mark?: (b: Block, exit: string) => string }
const share = (x: number): string => `${Math.round(x * 100)}%`;

export function chart(kit: Kit, now: () => Showing, act: { pick(what: Picked): void; link(from: string, exit: string, to: string): void; remove(): void; add(from: string, exit: string, at: { right: number; bottom: number }): void; may(from: string, to: string): boolean; place(at: Map<string, Cell>): void }, says: Saying = {}): Chart {
  let placed = new Map<string, Placed>(), laid: Laid = { at: new Map(), ways: new Map(), crossings: 0, w: 0, h: 0, cols: [], rows: [] }, stands = new Map<string, Cell>();
  const say = (b: Block, exit: string): string => kindOf(kit, b).exits.find(e => e[0] === exit)![1], side = (b: Block, exit: string): boolean => sided(kit, b, exit), forked = (b: Block): boolean => kindOf(kit, b).exits.length > 1;
  const note = (b: Block): string => says.note?.(b) ?? '';
  const high = (b: Block): number => 34 + LINE * (Math.max(1, linesOf(kit, b).length) + (note(b) ? 1 : 0));
  /** How far from a block at whose side nothing follows the place is where something can. */
  const out = (b: Block, exit: string): number => Math.max(74, textWidth(wordOf(b, exit)) + 35);
  const foot = new Map<string, number>();
  const port = (p: Placed, exit: string): { x: number; y: number } => (side(p.b, exit) ? { x: p.x + W, y: p.y + p.h / 2 } : { x: p.x + W / 2 + (foot.get(`${p.b.id}.${exit}`) ?? 0), y: p.y + p.h });

  // ── where they stand ──
  const known = new Map<string, Map<string, Cell>>();  // the pictures found for the flows that were here: one step back shows what was there
  let last: Map<string, Cell> | null = null, slim: boolean | null = null;
  /** The cells of a flow nobody laid out by hand. A block more or less is worked into the picture there is, unless one made anew is much better. */
  function found(flow: Flow): Map<string, Cell> {
    const [boxes, wires] = plain(kit, flow), key = JSON.stringify([slim, flow.start, boxes.map(b => [b.id, b.h]), wires.map(w => w.to)]), was = known.get(key);
    if (was) return (last = was);
    const page = slim ? { w: 340, h: 520 } : { w: 820, h: 560 }, tries = Math.round(Math.min(900, Math.max(150, 12000 / (wires.length + 1)))), old = last && flow.blocks.some(b => last!.has(b.id)) ? last : null;
    const first = guess(boxes, wires, flow.start), from = (at: Map<string, Cell>, n: number): ReturnType<typeof cells> => cells(boxes, wires, at, flow.start, page, n);
    let best = from(first, old || slim ? tries / 2 : tries);
    if (slim) { const one = from(new Map([...first].sort(([, a], [, b]) => a.row - b.row || a.col - b.col).map(([id], row) => [id, { col: 0, row }])), tries / 2); if (one.worth < best.worth) best = one; }  // one under another
    if (old) { const near = from(kept(boxes, wires, old), tries / 2); if (near.worth < best.worth * 1.12) best = near; }
    known.set(key, best.at);
    return (last = best.at);
  }
  function stand(at: Map<string, Cell>): void {
    const { flow } = now(), here = flow.blocks.filter(b => at.has(b.id)), boxes = here.map(b => ({ id: b.id, h: high(b), mark: b.id === flow.start ? MARK : 0 }));
    const wires = wiresOf(kit, { ...flow, blocks: here }, (b, e) => (side(b, e) ? Math.max(textWidth(wordOf(b, e)) + 28, leads(b, e) ? 0 : (forked(b) ? out(b, e) : 26) + 12) : DOWN));
    const reached = new Set<string>(), todo = [flow.start];
    while (todo.length) { const id = todo.pop()!, b = reached.has(id) ? undefined : blockOf(flow, id); if (b) { reached.add(id); todo.push(...exitsOf(kit, b).map(e => leads(b, e))); } }
    foot.clear();
    for (const w of wires) foot.set(w.key, w.foot);
    stands = at;
    laid = lay(boxes, wires, at, boxes.length > 24 ? 2 : 3);
    placed = new Map(boxes.map(({ id, h }) => [id, { b: blockOf(flow, id)!, ...laid.at.get(id)!, h, reached: reached.has(id) }]));
  }

  const plus = (key: string, x: number, y: number): SVGGElement => svg('g', { class: 'chart-add', 'data-act': key, role: 'button', tabindex: 0, 'aria-label': t('여기에 블록 넣기'), transform: `translate(${x},${y})` }, svg('circle', { r: 9 }), svg('path', { d: 'M-4,0 H4 M0,-4 V4' }));

  /** What stands on an arrow: its word, what the place says of it, and how many of all went by it. */
  function wordOf(b: Block, exit: string, counts = true): string {
    const { counted } = now(), n = counted?.arrows?.[`${b.id}.${exit}`], part = counts && counted?.arrows && counted.n && (n || forked(b)) ? ` ${share((n ?? 0) / counted.n)}` : '';
    return `${say(b, exit)}${says.mark?.(b, exit) ?? ''}${part}`;
  }
  function arrow(a: Placed, exit: string): SVGGElement | null {
    const { counted, picked, way } = now(), beside = side(a.b, exit), forks = forked(a.b), key = `${a.b.id}.${exit}`, f = port(a, exit), pts = laid.ways.get(key);
    const taken = way?.some(([id, e]) => id === a.b.id && e === exit), word = wordOf(a.b, exit, a.reached), wide = (w: string): number => textWidth(w) + 14;
    const cls = `flow-edge-g chart-edge${taken ? ' taken' : ''}${picked && 'edge' in picked && picked.edge === key ? ' selected' : ''}${a.reached ? '' : ' apart'}`;
    const middle = (w: string): number => f.x + (beside ? 7 + wide(w) / 2 : Math.max(0, wide(w) / 2 - 28)), y = beside ? f.y - 18 : f.y + 16;
    if (!pts) {  // it ends here: said where one asked, else only a place to go on from
      const said = counted?.arrows?.[key] ? word : say(a.b, exit), x = beside ? f.x + (forks ? out(a.b, exit) : 26) : f.x;  // none ended here: there is nothing to count
      return svg('g', { class: `${cls} to-end`, 'data-edge': forks ? key : null }, svg('path', { class: 'flow-edge', d: beside ? `M${f.x},${f.y} H${x - 9}` : `M${f.x},${f.y} V${f.y + 9}` }), forks && wordOn(said, middle(said), y), plus(key, !beside && forks ? middle(said) + wide(said) / 2 + 14 : x, beside ? f.y : f.y + (forks ? 16 : 18)));
    }
    const d = round(pts), end = pts.at(-1)!;
    return svg('g', { class: cls, 'data-edge': key }, svg('path', { class: 'flow-edge-under', d }), svg('path', { class: 'flow-edge-hit', d }), svg('path', { class: 'flow-edge', d, 'marker-end': 'url(#arrow)' }), svg('circle', { class: 'flow-end', cx: end.x, cy: end.y, r: 13, 'data-end': key }),
      wordOn(word, middle(word), y), plus(key, beside ? f.x + 14 : middle(word) + wide(word) / 2 + 14, beside ? f.y + 16 : y));
  }

  function shape(p: Placed): SVGGElement {
    const { b, h } = p, { picked, way, bad } = now(), kind = kindOf(kit, b), six = kind.shape === 'six', room = W - (six ? 44 : 28), left = six ? 22 : 14;
    const lines = linesOf(kit, b), said = note(b), no = !!(lacks(kit, b) || hints(kit, b)), y = (i: number): number => 39 + LINE * i;
    const words = lines.flatMap((l, i) => [svg('text', { x: left + (l.folder ? 22 : 0), y: y(i), class: 'chart-line' }, cut(l.text, room - (l.folder ? 22 : 0) - (l.end !== undefined ? 56 : 0))),
      l.end !== undefined && svg('text', { x: W - 14, y: y(i), class: 'flow-meta', 'text-anchor': 'end' }, l.end), !!l.folder && svg('path', { class: 'chart-folder', d: FOLDER, transform: `translate(${left - 1},${24 + LINE * i})` })]);
    return svg('g', { class: `flow-block chart-block is-${b.kind}${picked && 'step' in picked && picked.step === b.id ? ' selected' : ''}${way?.some(([id]) => id === b.id) ? ' lit' : ''}${no || bad === b.id ? ' incomplete' : ''}${p.reached ? '' : ' apart'}`, transform: `translate(${p.x},${p.y})`, 'data-step': b.id, 'data-shape': kind.shape, tabindex: 0, role: 'button', 'aria-label': `${kind.label}: ${nameOf(kit, b)}` },
      six ? svg('path', { class: 'chart-shape', d: `M14,0 H${W - 14} L${W},${h / 2} L${W - 14},${h} H14 L0,${h / 2} Z` }) : svg('rect', { class: 'chart-shape', width: W, height: h, rx: kind.shape === 'round' ? 18 : 6 }),
      svg('text', { x: left, y: 19, class: 'flow-meta' }, kind.label + (p.reached ? '' : ` · ${t('이어지지 않음')}`)), words, said && svg('text', { x: left, y: y(Math.max(1, lines.length)), class: 'flow-meta chart-gave' }, said),
      exitsOf(kit, b).map(e => { const q = port({ ...p, x: 0, y: 0 }, e); return [svg('circle', { class: 'port out', cx: q.x, cy: q.y, r: 5.5 }), svg('circle', { class: 'port-hit', cx: q.x, cy: q.y, r: 13, 'data-port': e })]; }));
  }

  // ── moved by hand ──
  let lifted: { id: string; x: number; y: number } | null = null;
  /** A block that is taken up: under the pointer it goes along, and the others make room where it would stand. A finger moves the ground, unless the block was picked before. */
  function hold(id: string, touch: boolean): Hold | null {
    const { picked } = now(), p = placed.get(id), was = laid, from = stands;
    if (!p || placed.size < 2 || (touch && !(picked && 'step' in picked && picked.step === id))) return null;
    let next = from;
    return { x: p.x, y: p.y,
      to(x, y) {
        next = dropped(was, from, id, x + W / 2, y + p.h / 2);
        lifted = { id, x, y };
        stand(next);
        paint();
      },
      done(put) {
        lifted = null;
        if (put && !same(next, from)) act.place(next); else draw();
      } };
  }
  const same = (a: Map<string, Cell>, b: Map<string, Cell>): boolean => [...a].every(([id, c]) => { const o = b.get(id)!; return o.col === c.col && o.row === c.row; });

  const bounds = (): Bounds | null => (placed.size ? { x0: -20, y0: -8, x1: laid.w + 20, y1: laid.h + 12 } : null);
  const g: Ground = ground({
    bounds, pick: act.pick, port: (id, exit) => port(placed.get(id)!, exit), remove: act.remove, hold,
    link(from, exit, to, at, there) { if (to) act.link(from, exit, to); else if (!there) act.add(from, exit, { right: at.x, bottom: at.y }); },  // over none: a block that is not there yet
    aim(from, over) {
      for (const el of g.world.querySelectorAll('.aim, .no-aim')) el.classList.remove('aim', 'no-aim');
      if (over && over !== from) g.world.querySelector(`[data-step="${over}"]`)?.classList.add(act.may(from, over) ? 'aim' : 'no-aim');
    },
  });
  g.el.classList.add('chart');
  const adding = (ev: Event): void => {
    const at = (ev.target as Element).closest('[data-act]'), [id, exit] = at?.getAttribute('data-act')?.split('.') ?? [];
    if (at && (ev.type === 'click' || ['Enter', ' '].includes((ev as KeyboardEvent).key))) { ev.preventDefault(); ev.stopPropagation(); act.add(id, exit, at.getBoundingClientRect()); }
  };
  g.el.addEventListener('click', adding);
  g.el.addEventListener('keydown', adding);
  g.el.addEventListener('keydown', ev => {
    const [dc, dr] = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key] ?? [0, 0], id = (ev.target as Element).closest('[data-step]')?.getAttribute('data-step');
    if (!ev.altKey || !id || !(dc || dr)) return;
    ev.preventDefault();
    const next = stepped(stands, id, dc, dr);
    if (!same(next, stands)) act.place(next);
  });

  /** As high as the drawing is, where that is less than the room it may take (blocks.css): and all of it in sight again. */
  let high_ = 0;
  function size(): void {
    const b = bounds(), w = g.el.clientWidth;
    if (!b || !w || lifted) return;
    if (slim !== w < 560) { slim = w < 560; if (!byHand(now().flow)) { draw(); return; } }  // a narrow page has another picture
    const h = Math.round((b.y1 - b.y0) * Math.min(1, w / (b.x1 - b.x0)));
    if (h === high_) return;
    high_ = h;
    g.el.style.setProperty('--high', `${h}px`);
    g.fit();
  }
  new ResizeObserver(size).observe(g.el);

  function draw(): void {
    const { flow } = now();
    slim ??= (g.el.clientWidth || innerWidth) < 560;
    stand(byHand(flow) ? kept(...plain(kit, flow), given(flow)) : found(flow));
    paint();
    size();
  }
  function paint(): void {
    const { flow } = now(), had = (document.activeElement as Element | null)?.closest?.('.chart [data-step]')?.getAttribute('data-step');
    const all = [...placed.values()], first = placed.get(flow.start), up = lifted && placed.get(lifted.id);
    g.world.replaceChildren(
      ...(first ? [svg('g', { class: 'chart-start' }, svg('path', { class: 'flow-edge', d: `M${first.x + W / 2},${first.y - 24} V${first.y}`, 'marker-end': 'url(#arrow)' }), wordOn(kit.thing, first.x + W / 2, first.y - 36), plus('.', first.x + W / 2 + textWidth(kit.thing) / 2 + 21, first.y - 36))] : []),
      ...all.flatMap(p => exitsOf(kit, p.b).map(e => arrow(p, e))).filter(x => x !== null), ...all.filter(p => p !== up).map(shape),
      ...(up ? [svg('rect', { class: 'chart-place', x: up.x, y: up.y, width: W, height: up.h, rx: 6 }), shape({ ...up, x: lifted!.x, y: lifted!.y })] : []));
    if (up) g.world.lastElementChild!.classList.add('lifted');
    if (had) g.world.querySelector<SVGElement>(`[data-step="${had}"]`)?.focus({ preventScroll: true });
  }
  return { el: g.el, draw, fit: () => g.fit(), show(id) { const p = placed.get(id); if (p) g.show({ x0: p.x - 30, y0: p.y - 50, x1: p.x + W + 30, y1: p.y + p.h + 50 }); } };
}
