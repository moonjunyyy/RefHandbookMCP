// A flow of blocks, drawn (docs/blockflow.md): from the top down, one exit of a block that asks at its right. The person does not lay
// the blocks out: where each stands follows from the arrows, so the picture is in order however it was put together. What the
// blocks are, and where their arrows start from, is the service's table (portal/blockflow.py, tables); what stands in one is what
// its values say of themselves.

import { svg } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { reads } from './conditions';
import type { BlockOf, Kit, Line, ParamOf, Where } from './conditions';
import { clip, ground, textWidth, wordOn } from './flow';
import type { Bounds, Ground } from './flow';
import { t } from './i18n';
import { wordsOf } from './words';

export interface Block { id: string; kind: string; [name: string]: Json }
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

const W = 264, GAP_X = 112, GAP_Y = 62, LINE = 19;
export interface Placed { b: Block; x: number; y: number; h: number; top: number /* of its row */; col: number; row: number; reached: boolean }

/** Rows from the top: a block stands under all that lead to it, but one that the exit at the side leads to beside it. */
export function layout(kit: Kit, flow: Flow, high: (b: Block) => number): Map<string, Placed> {
  const at = new Map<string, Placed>();
  let row = -1;
  function from(starts: string[], reached: boolean): void {
    const all = new Set<string>(), todo = [...starts];
    while (todo.length) { const id = todo.pop()!; const b = blockOf(flow, id); if (!b || all.has(id) || at.has(id)) continue; all.add(id); todo.push(...exitsOf(kit, b).map(e => leads(b, e))); }
    const waits = new Map<string, number>([...all].map(id => [id, 0]));
    for (const id of all) { const b = blockOf(flow, id)!; for (const e of exitsOf(kit, b)) { const to = leads(b, e); if (waits.has(to)) waits.set(to, waits.get(to)! + 1); } }
    const col = new Map<string, number>(starts.map(s => [s, 0])), beside = new Map<string, number>();
    const next = [...starts].reverse();
    while (next.length) {
      const id = next.pop()!, b = blockOf(flow, id);
      if (!b || at.has(id)) continue;
      const r = beside.get(id) === row ? row : ++row;
      at.set(id, { b, x: 0, y: 0, h: high(b), top: 0, col: col.get(id) ?? 0, row: r, reached });
      for (const e of exitsOf(kit, b).reverse()) {  // what goes on down is put by last: the one at the side is drawn out first
        const to = leads(b, e), beside_ = e === kindOf(kit, b).side;
        if (!waits.has(to)) continue;
        const c = col.get(id)! + (beside_ ? 1 : 0);
        col.set(to, Math.min(col.get(to) ?? c, c));
        if (beside_ && waits.get(to) === 1) beside.set(to, r); else beside.delete(to);
        waits.set(to, waits.get(to)! - 1);
        if (!waits.get(to)) next.push(to);
      }
    }
  }
  from([flow.start].filter(Boolean), true);
  const led = new Set(flow.blocks.filter(b => !at.has(b.id)).flatMap(b => exitsOf(kit, b).map(e => leads(b, e))));
  from(flow.blocks.filter(b => !at.has(b.id) && !led.has(b.id)).map(b => b.id), false);
  from(flow.blocks.filter(b => !at.has(b.id)).map(b => b.id), false);
  const rows: number[] = [];
  for (const p of at.values()) rows[p.row] = Math.max(rows[p.row] ?? 0, p.h);
  const tops: number[] = [];
  rows.forEach((_, i) => { tops[i] = i ? tops[i - 1] + rows[i - 1] + GAP_Y : 0; });
  const apart = [...at.values()].filter(p => !p.reached).reduce((a, p) => Math.min(a, p.row), Infinity);
  for (const p of at.values()) { p.x = p.col * (W + GAP_X); p.top = tops[p.row] + (p.row >= apart ? GAP_Y : 0); p.y = p.top + (rows[p.row] - p.h) / 2; }
  return at;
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

export function chart(kit: Kit, now: () => Showing, act: { pick(what: Picked): void; link(from: string, exit: string, to: string | null): void; remove(): void; add(from: string, exit: string, at: DOMRect): void }, says: Saying = {}): Chart {
  let placed = new Map<string, Placed>();
  const say = (b: Block, exit: string): string => kindOf(kit, b).exits.find(e => e[0] === exit)![1], side = (b: Block, exit: string): boolean => kindOf(kit, b).side === exit;
  const note = (b: Block): string => says.note?.(b) ?? '';
  const high = (b: Block): number => 34 + LINE * (Math.max(1, linesOf(kit, b).length) + (note(b) ? 1 : 0));
  const port = (p: Placed, exit: string): { x: number; y: number } => (side(p.b, exit) ? { x: p.x + W, y: p.y + p.h / 2 } : { x: p.x + W / 2, y: p.y + p.h });

  /** An arrow of straight pieces with round corners, down into a block or into its left side; and where its word goes. */
  function path(a: Placed, exit: string, b: Placed): { d: string; x: number; y: number } {
    const f = port(a, exit), r = 8;
    if (side(a.b, exit)) {
      if (b.x > a.x + W) {
        const y = b.y + b.h / 2, m = b.x - 22;
        return { d: Math.abs(y - f.y) < 2 ? `M${f.x},${f.y} H${b.x}` : `M${f.x},${f.y} H${m - r} Q${m},${f.y} ${m},${f.y + Math.sign(y - f.y) * r} V${y - Math.sign(y - f.y) * r} Q${m},${y} ${m + r},${y} H${b.x}`, x: f.x + 32, y: f.y };
      }
      const m = f.x + 20, top = b.top - 16, x = b.x + W / 2;
      return { d: `M${f.x},${f.y} H${m - r} Q${m},${f.y} ${m},${f.y + r} V${top - r} Q${m},${top} ${m - r},${top} H${x + r} Q${x},${top} ${x},${top + r} V${b.y}`, x: f.x + 32, y: f.y };
    }
    const x = b.x + W / 2, top = b.top - 16, way = Math.sign(x - f.x);
    return { d: way === 0 ? `M${f.x},${f.y} V${b.y}` : `M${f.x},${f.y} V${top - r} Q${f.x},${top} ${f.x + way * r},${top} H${x - way * r} Q${x},${top} ${x},${top + r} V${b.y}`, x: f.x, y: f.y + 16 };
  }

  const plus = (key: string, x: number, y: number): SVGGElement => svg('g', { class: 'chart-add', 'data-act': key, role: 'button', tabindex: 0, 'aria-label': t('여기에 블록 넣기'), transform: `translate(${x},${y})` }, svg('circle', { r: 9 }), svg('path', { d: 'M-4,0 H4 M0,-4 V4' }));

  function arrow(a: Placed, exit: string): SVGGElement | null {
    const { counted, picked, way } = now(), beside = side(a.b, exit), forks = kindOf(kit, a.b).exits.length > 1, to = leads(a.b, exit), b = placed.get(to), key = `${a.b.id}.${exit}`, f = port(a, exit);
    const taken = way?.some(([id, e]) => id === a.b.id && e === exit), part = a.reached && counted?.arrows && counted.n && (counted.arrows[key] || forks) ? share((counted.arrows[key] ?? 0) / counted.n) : '';
    const word = `${say(a.b, exit)}${says.mark?.(a.b, exit) ?? ''}${part && ` ${part}`}`;
    const cls = `flow-edge-g chart-edge${taken ? ' taken' : ''}${picked && 'edge' in picked && picked.edge === key ? ' selected' : ''}${a.reached ? '' : ' apart'}`;
    if (!b) {  // it ends here: said where one asked, else only a place to go on from
      const x = beside ? f.x + (forks ? 74 : 26) : f.x, y = beside ? f.y : f.y + (forks ? 34 : 18);
      const said = counted?.arrows?.[key] ? word : say(a.b, exit);  // none ended here: there is nothing to count
      return svg('g', { class: `${cls} to-end`, 'data-edge': forks ? key : null }, svg('path', { class: 'flow-edge', d: beside ? `M${f.x},${f.y} H${x - 9}` : `M${f.x},${f.y} V${y - 9}` }), forks && wordOn(said, beside ? f.x + Math.max(32, textWidth(said) / 2 + 12) : f.x, beside ? f.y - 18 : f.y + 14), plus(key, x, forks && !beside ? y + 6 : y));
    }
    const g = path(a, exit, b), w = textWidth(word) + 14, x = !beside ? g.x : b.x > f.x ? Math.min(g.x + Math.max(0, w / 2 - 28), (f.x + b.x) / 2) : g.x + Math.max(0, w / 2 - 28);
    return svg('g', { class: cls, 'data-edge': key }, svg('path', { class: 'flow-edge-hit', d: g.d }), svg('path', { class: 'flow-edge', d: g.d, 'marker-end': 'url(#arrow)' }), wordOn(word, x, beside ? g.y - 18 : g.y), plus(key, beside ? f.x + 14 : g.x + w / 2 + 14, beside ? f.y + 16 : g.y));
  }

  function shape(p: Placed): SVGGElement {
    const { b, h } = p, { picked, way, bad } = now(), kind = kindOf(kit, b), six = kind.shape === 'six', room = W - (six ? 44 : 28), left = six ? 22 : 14;
    const lines = linesOf(kit, b), said = note(b), no = !!(lacks(kit, b) || hints(kit, b)), y = (i: number): number => 39 + LINE * i;
    const words = lines.flatMap((l, i) => [svg('text', { x: left + (l.folder ? 22 : 0), y: y(i), class: 'chart-line' }, cut(l.text, room - (l.folder ? 22 : 0) - (l.end !== undefined ? 56 : 0))),
      l.end !== undefined && svg('text', { x: W - 14, y: y(i), class: 'flow-meta', 'text-anchor': 'end' }, l.end), !!l.folder && svg('path', { class: 'chart-folder', d: FOLDER, transform: `translate(${left - 1},${24 + LINE * i})` })]);
    return svg('g', { class: `flow-block chart-block is-${b.kind}${picked && 'step' in picked && picked.step === b.id ? ' selected' : ''}${way?.some(([id]) => id === b.id) ? ' lit' : ''}${no || bad === b.id ? ' incomplete' : ''}${p.reached ? '' : ' apart'}`, transform: `translate(${p.x},${p.y})`, 'data-step': b.id, 'data-shape': kind.shape, tabindex: 0, role: 'button', 'aria-label': `${kind.label}: ${nameOf(kit, b)}` },
      six ? svg('path', { class: 'chart-shape', d: `M14,0 H${W - 14} L${W},${h / 2} L${W - 14},${h} H14 L0,${h / 2} Z` }) : svg('rect', { class: 'chart-shape', width: W, height: h, rx: kind.shape === 'round' ? 18 : 6 }),
      svg('text', { x: left, y: 19, class: 'flow-meta' }, kind.label + (p.reached ? '' : ` · ${t('이어지지 않음')}`)), words, said && svg('text', { x: left, y: y(Math.max(1, lines.length)), class: 'flow-meta chart-gave' }, said),
      exitsOf(kit, b).map(e => { const q = port({ ...p, x: 0, y: 0 }, e); return svg('circle', { class: 'port out', cx: q.x, cy: q.y, r: 5.5, 'data-port': e }); }));
  }

  const bounds = (): Bounds | null => {
      const all = [...placed.values()];
      return all.length ? { x0: Math.min(...all.map(p => p.x)) - 24, y0: -62, x1: Math.max(...all.map(p => p.x + W + (kindOf(kit, p.b).side && !leads(p.b, kindOf(kit, p.b).side) ? 110 : 0))) + 24, y1: Math.max(...all.map(p => p.y + p.h)) + 62 } : null;
  };
  const g: Ground = ground({
    bounds, pick: act.pick, port: (id, exit) => port(placed.get(id)!, exit), link: act.link, remove: act.remove,
  });
  g.el.classList.add('chart');
  const adding = (ev: Event): void => {
    const at = (ev.target as Element).closest('[data-act]'), [id, exit] = at?.getAttribute('data-act')?.split('.') ?? [];
    if (at && (ev.type === 'click' || ['Enter', ' '].includes((ev as KeyboardEvent).key))) { ev.preventDefault(); ev.stopPropagation(); act.add(id, exit, at.getBoundingClientRect()); }
  };
  g.el.addEventListener('click', adding);
  g.el.addEventListener('keydown', adding);

  /** As high as the drawing is, where that is less than the room it may take (blocks.css): and all of it in sight again. */
  let high_ = 0;
  function size(): void {
    const b = bounds(), w = g.el.clientWidth;
    if (!b || !w) return;
    const h = Math.round((b.y1 - b.y0) * Math.min(1, w / (b.x1 - b.x0)));
    if (h === high_) return;
    high_ = h;
    g.el.style.setProperty('--high', `${h}px`);
    g.fit();
  }
  new ResizeObserver(size).observe(g.el);

  function draw(): void {
    const { flow } = now(), had = (document.activeElement as Element | null)?.closest?.('.chart [data-step]')?.getAttribute('data-step');
    placed = layout(kit, flow, high);
    const all = [...placed.values()], first = placed.get(flow.start);
    g.world.replaceChildren(
      ...(first ? [svg('g', { class: 'chart-start' }, svg('path', { class: 'flow-edge', d: `M${first.x + W / 2},-24 V0`, 'marker-end': 'url(#arrow)' }), wordOn(kit.thing, first.x + W / 2, -36), plus('.', first.x + W / 2 + 34, -36))] : []),
      ...all.flatMap(p => exitsOf(kit, p.b).map(e => arrow(p, e))).filter(x => x !== null), ...all.map(shape));
    size();
    if (had) g.world.querySelector<SVGElement>(`[data-step="${had}"]`)?.focus({ preventScroll: true });
  }
  return { el: g.el, draw, fit: () => g.fit(), show(id) { const p = placed.get(id); if (p) g.show({ x0: p.x - 30, y0: p.y - 50, x1: p.x + W + 30, y1: p.y + p.h + 50 }); } };
}
