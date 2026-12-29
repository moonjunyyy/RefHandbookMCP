// The policy drawn as the flow it is (docs/photos.md §3): from the top down, what an answer of "yes" leads to at the right. The
// person does not lay the blocks out: where each stands follows from the arrows, so the picture is in order however it was
// put together. What the blocks are, and where their arrows start from, is the service's (portal/photorules.py BLOCKS).

import { svg } from '/auth/static/site.js';
import { clip, ground, textWidth, wordOn } from '/apps/site/shared/1/flow.js';
import type { Bounds, Ground } from '/apps/site/shared/1/flow.js';
import type { Json } from '/auth/static/site.js';
import { reads } from './conditions';
import type { Tables, Where } from './conditions';
import { t } from './i18n';
import { percent } from './lib';

export interface Rule { kind: string; on: boolean; how: string; if: Where; [option: string]: Json }
export type Ask = { id: string; kind: 'ask'; if: Where; yes: string; no: string };
export type Goes = { id: string; kind: 'folder'; to: string; then: string };
export type Weigh = { id: string; kind: 'weigh'; rules: Rule[]; level: string; unsure: string };
export type Block = Ask | Goes | Weigh;
export interface Flow { start: string; blocks: Block[] }
export interface Trial { n: number; first?: number; shown?: number; fresh?: { first: number; shown: number }; sure?: { score: number; share: number; right: number } | null;
                         arrows?: Record<string, number>; blocks?: Record<string, [number, number]> }

/** The arrows of a block, the one that goes on down last. */
export const EXITS = { ask: ['yes', 'no'], folder: ['then'], weigh: ['unsure'] } as const;
export const onOf = (b: Block): string => EXITS[b.kind].at(-1)!;
export const leads = (b: Block, exit: string): string => (b as unknown as Record<string, string>)[exit] ?? '';
export const lead = (b: Block, exit: string, to: string): void => { (b as unknown as Record<string, string>)[exit] = to; };
export const blockOf = (flow: Flow, id: string): Block | undefined => flow.blocks.find(b => b.id === id);

/** Whether one can come from a block to another by the arrows. */
export function comes(flow: Flow, from: string, to: string): boolean {
  const seen = new Set<string>(), todo = [from];
  while (todo.length) {
    const id = todo.pop()!;
    if (id === to) return true;
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const b = blockOf(flow, id);
    if (b) todo.push(...EXITS[b.kind].map(e => leads(b, e)));
  }
  return false;
}

// ── where each block stands ──

const W = 264, GAP_X = 112, GAP_Y = 62, LINE = 19;
export interface Placed { b: Block; x: number; y: number; h: number; top: number /* of its row */; col: number; row: number; reached: boolean }

/** Rows from the top: a block stands under all that lead to it, but one that a "yes" leads to beside what asks it. */
export function layout(flow: Flow, high: (b: Block) => number): Map<string, Placed> {
  const at = new Map<string, Placed>();
  let row = -1;
  function from(starts: string[], reached: boolean): void {
    const all = new Set<string>(), todo = [...starts];
    while (todo.length) { const id = todo.pop()!; const b = blockOf(flow, id); if (!b || all.has(id) || at.has(id)) continue; all.add(id); todo.push(...EXITS[b.kind].map(e => leads(b, e))); }
    const waits = new Map<string, number>([...all].map(id => [id, 0]));
    for (const id of all) { const b = blockOf(flow, id)!; for (const e of EXITS[b.kind]) { const to = leads(b, e); if (waits.has(to)) waits.set(to, waits.get(to)! + 1); } }
    const col = new Map<string, number>(starts.map(s => [s, 0])), beside = new Map<string, number>();
    const next = [...starts].reverse();
    while (next.length) {
      const id = next.pop()!, b = blockOf(flow, id);
      if (!b || at.has(id)) continue;
      const r = beside.get(id) === row ? row : ++row;
      at.set(id, { b, x: 0, y: 0, h: high(b), top: 0, col: col.get(id) ?? 0, row: r, reached });
      for (const e of [...EXITS[b.kind]].reverse()) {  // what goes on down is put by last: the "yes" is drawn out first
        const to = leads(b, e);
        if (!waits.has(to)) continue;
        const c = col.get(id)! + (e === 'yes' ? 1 : 0);
        col.set(to, Math.min(col.get(to) ?? c, c));
        if (e === 'yes' && waits.get(to) === 1) beside.set(to, r); else beside.delete(to);
        waits.set(to, waits.get(to)! - 1);
        if (!waits.get(to)) next.push(to);
      }
    }
  }
  from([flow.start].filter(Boolean), true);
  const led = new Set(flow.blocks.filter(b => !at.has(b.id)).flatMap(b => EXITS[b.kind].map(e => leads(b, e))));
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

/** A folder as it reads, what each photo fills in by its words: 화면/〈연도〉. */
export const placeWords = (words: string, places: [string, string][]): string => words.replace(/\{([^}]+)\}/g, (_, k) => `〈${places.find(p => p[0] === k)?.[1] ?? k}〉`);
export function ruleWords(tables: Tables, r: Rule): string {
  const k = tables.kinds.find(x => x.id === r.kind)!;
  const [first] = Object.entries(k.options), said = first && ((first[1].choices ?? []) as [string, string][]).find(x => x[0] === String(r[first[0]]))?.[1];
  return r.kind === 'near' && said ? said : r.kind === 'dated' && said ? t('이름의 날짜: {what}', { what: said }) : k.label;
}
/** A block by a few words, where it is named and not drawn. */
export function nameOf(tables: Tables, b: Block): string {
  if (b.kind === 'folder') return b.to ? placeWords(b.to, tables.places) : tables.blocks.find(x => x.id === 'folder')!.label;
  if (b.kind === 'ask' && b.if.of.length) return reads(tables, b.if.of[0]) + (b.if.of.length > 1 ? ' …' : '');
  return tables.blocks.find(x => x.id === b.kind)!.label;
}

const FOLDER = 'M2 5.5h5l1.6 1.8H16v8H2z';
/** As much of a text as goes on a line of a block. */
const cut = (text: string, room: number): string => { if (textWidth(text) <= room) return text; let n = text.length; while (n > 1 && textWidth(text.slice(0, n)) > room - 12) n--; return clip(text, n + 1); };

export type Picked = { step: string } | { edge: string } | null;
export interface Chart { el: SVGSVGElement; draw(): void; fit(): void; show(id: string): void }
export interface Showing { flow: Flow; trial: Trial; picked: Picked; way: [string, string][] | null; bad: string }

export function chart(tables: Tables, now: () => Showing, act: { pick(what: Picked): void; link(from: string, exit: string, to: string | null): void; remove(): void; add(from: string, exit: string, at: DOMRect): void }): Chart {
  let placed = new Map<string, Placed>();
  const say = (kind: string, exit: string): string => tables.blocks.find(b => b.id === kind)!.exits.find(e => e[0] === exit)![1];
  const lines = (b: Block): number => (b.kind === 'ask' ? Math.max(1, Math.min(3, b.if.of.length)) : b.kind === 'folder' ? 1 : Math.max(1, b.rules.filter(r => r.on).length));
  const gave = (b: Block): string => { const x = now().trial.blocks?.[b.id], n = now().trial.n; return b.kind !== 'ask' && x && n ? t('{share} 를 정하고 {right} 맞음', { share: percent(x[0] / n), right: percent(x[1] / x[0]) }) : ''; };
  const high = (b: Block): number => 34 + LINE * (lines(b) + (gave(b) ? 1 : 0));
  const port = (p: Placed, exit: string): { x: number; y: number } => (exit === 'yes' ? { x: p.x + W, y: p.y + p.h / 2 } : { x: p.x + W / 2, y: p.y + p.h });

  /** An arrow of straight pieces with round corners, down into a block or into its left side; and where its word goes. */
  function path(a: Placed, exit: string, b: Placed): { d: string; x: number; y: number } {
    const f = port(a, exit), r = 8;
    if (exit === 'yes') {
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
    const { trial, picked, way } = now(), to = leads(a.b, exit), b = placed.get(to), key = `${a.b.id}.${exit}`, f = port(a, exit);
    const taken = way?.some(([id, e]) => id === a.b.id && e === exit), share = a.reached && trial.arrows && trial.n && (trial.arrows[key] || a.b.kind === 'ask') ? percent((trial.arrows[key] ?? 0) / trial.n) : '';
    const level = a.b.kind === 'weigh' && Number(a.b.level) > 0 ? ` (<${percent(Number(a.b.level))})` : '';
    const word = `${say(a.b.kind, exit)}${level}${share && ` ${share}`}`;
    const cls = `flow-edge-g chart-edge${taken ? ' taken' : ''}${picked && 'edge' in picked && picked.edge === key ? ' selected' : ''}${a.reached ? '' : ' apart'}`;
    if (!b) {  // it ends here: said where one asked, else only a place to go on from
      const side = exit === 'yes', ask = a.b.kind === 'ask', x = side ? f.x + (ask ? 74 : 26) : f.x, y = side ? f.y : f.y + (ask ? 34 : 18);
      return svg('g', { class: `${cls} to-end`, 'data-edge': ask ? key : null }, svg('path', { class: 'flow-edge', d: side ? `M${f.x},${f.y} H${x - 9}` : `M${f.x},${f.y} V${y - 9}` }), ask && wordOn(word, side ? f.x + 32 : f.x, side ? f.y - 18 : f.y + 14), plus(key, x, ask && !side ? y + 6 : y));
    }
    const g = path(a, exit, b), w = textWidth(word) + 14, x = exit === 'yes' ? Math.min(g.x + Math.max(0, w / 2 - 28), b.x - 40) : g.x;
    return svg('g', { class: cls, 'data-edge': key }, svg('path', { class: 'flow-edge-hit', d: g.d }), svg('path', { class: 'flow-edge', d: g.d, 'marker-end': 'url(#arrow)' }), wordOn(word, x, exit === 'yes' ? g.y - 18 : g.y), plus(key, exit === 'yes' ? f.x + 14 : g.x + w / 2 + 14, exit === 'yes' ? f.y + 16 : g.y));
  }

  function shape(p: Placed): SVGGElement {
    const { b, h } = p, { picked, way, bad } = now(), kind = tables.blocks.find(x => x.id === b.kind)!, room = W - (b.kind === 'ask' ? 44 : 28), left = b.kind === 'ask' ? 22 : 14;
    const line = (i: number, ...what: (SVGElement | string | false | null)[]): SVGElement => svg('text', { x: left, y: 39 + LINE * i, class: 'chart-line' }, ...what);
    const words = b.kind === 'ask' ? (b.if.of.length ? b.if.of.slice(0, 3).map((c, i) => line(i, cut((i ? (b.if.any ? t(' 또는 ') : t(' 그리고 ')) : '').trimStart() + reads(tables, c) + (i === 2 && b.if.of.length > 3 ? ` +${b.if.of.length - 3}` : ''), room))) : [line(0, t('조건을 적으세요'))])
      : b.kind === 'folder' ? [svg('text', { x: left + 22, y: 39, class: 'chart-line' }, cut(b.to ? placeWords(b.to, tables.places) : t('폴더를 고르세요'), room - 22)), svg('path', { class: 'chart-folder', d: FOLDER, transform: `translate(${left - 1},24)` })]
        : (b.rules.some(r => r.on) ? b.rules.filter(r => r.on).flatMap((r, i) => [line(i, cut(ruleWords(tables, r) + (r.if.of.length ? ' *' : ''), room - 56)), svg('text', { x: W - 14, y: 39 + LINE * i, class: 'flow-meta', 'text-anchor': 'end' }, tables.how.find(x => x[0] === r.how)![1])]) : [line(0, t('규칙을 더하세요'))]);
    const lit = way?.some(([id]) => id === b.id), said = gave(b), no = !(b.kind === 'ask' ? b.if.of.length : b.kind === 'folder' ? b.to : b.rules.some(r => r.on));
    return svg('g', { class: `flow-block chart-block is-${b.kind}${picked && 'step' in picked && picked.step === b.id ? ' selected' : ''}${lit ? ' lit' : ''}${no || bad === b.id ? ' incomplete' : ''}${p.reached ? '' : ' apart'}`, transform: `translate(${p.x},${p.y})`, 'data-step': b.id, tabindex: 0, role: 'button', 'aria-label': `${kind.label}: ${nameOf(tables, b)}` },
      b.kind === 'ask' ? svg('path', { class: 'chart-shape', d: `M14,0 H${W - 14} L${W},${h / 2} L${W - 14},${h} H14 L0,${h / 2} Z` }) : svg('rect', { class: 'chart-shape', width: W, height: h, rx: b.kind === 'folder' ? 18 : 6 }),
      svg('text', { x: left, y: 19, class: 'flow-meta' }, kind.label + (p.reached ? '' : ` · ${t('이어지지 않음')}`)), words, said && svg('text', { x: left, y: 39 + LINE * lines(b), class: 'flow-meta chart-gave' }, said),
      EXITS[b.kind].map(e => { const q = port({ ...p, x: 0, y: 0 }, e); return svg('circle', { class: 'port out', cx: q.x, cy: q.y, r: 5.5, 'data-port': e }); }));
  }

  const bounds = (): Bounds | null => {
      const all = [...placed.values()];
      return all.length ? { x0: Math.min(...all.map(p => p.x)) - 24, y0: -62, x1: Math.max(...all.map(p => p.x + W + (p.b.kind === 'ask' && !p.b.yes ? 90 : 0))) + 24, y1: Math.max(...all.map(p => p.y + p.h)) + 62 } : null;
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

  /** As high as the drawing is, where that is less than the room it may take (app.css): and all of it in sight again. */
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
    placed = layout(flow, high);
    const all = [...placed.values()], first = placed.get(flow.start);
    g.world.replaceChildren(
      ...(first ? [svg('g', { class: 'chart-start' }, svg('path', { class: 'flow-edge', d: `M${first.x + W / 2},-24 V0`, 'marker-end': 'url(#arrow)' }), wordOn(t('사진'), first.x + W / 2, -36), plus('.', first.x + W / 2 + 34, -36))] : []),
      ...all.flatMap(p => EXITS[p.b.kind].map(e => arrow(p, e))).filter(x => x !== null), ...all.map(shape));
    size();
    if (had) g.world.querySelector<SVGElement>(`[data-step="${had}"]`)?.focus({ preventScroll: true });
  }
  return { el: g.el, draw, fit: () => g.fit(), show(id) { const p = placed.get(id); if (p) g.show({ x0: p.x - 30, y0: p.y - 50, x1: p.x + W + 30, y1: p.y + p.h + 50 }); } };
}
