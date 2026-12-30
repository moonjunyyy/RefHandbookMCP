// The editor of a flow of blocks (docs/blockflow.md): the drawing (chart.ts), and beside it the block that is picked, filled in by
// the service's table. Blocks are put on arrows, joined, taken out and taken back; a variable that comes from a block above can go
// into any text below it, or be asked about. What the flow is for, how it does and where it is kept is the place's: it brings its
// own kinds of value (Kit.drawers), and is told of every change.

import { button, flash, h, help, menu, message, replace } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { blockOf, byHand, chart, comes, exitsOf, inOrder, kindOf, lacks, lead, leads, nameOf, onOf, params, settle } from './chart';
import type { Block, Counted, Flow, Picked, Way } from './chart';
import { catches, conditions, filling, regexHelp, variable, variables } from './conditions';
import type { Kit, ParamOf, Variable, Where } from './conditions';
import { t } from './i18n';
import { caughtBy, renamed } from './words';

export { blockOf, comes, leads, nameOf } from './chart';
export type { Block, Counted, Flow, Way } from './chart';

/** What a block that is being written says of what comes to it: shown under it. `wrong`: it cannot be read, and which block that is about;
 * `known`: what its variables hold in an example. */
export interface Tried { wrong?: string; block?: string; known?: Record<string, string>; el: Child }
export interface Editing {
  kit: Kit;
  flow: Flow;
  counted: () => Counted | null;
  way: () => Way | null;                                    // the way of the one that is followed down it
  note?: (b: Block) => string;                              // a line in a drawn block: how often it was right
  mark?: (b: Block, exit: string) => string;                // by the word of an arrow
  changed: () => void;                                      // the flow says something else, and can be tried
  drawn: () => void;                                        // after a change of what is shown
  tried?: (b: Block, gives: string[]) => Promise<Tried>;    // of the kinds whose table says `tried`
  foot: () => Child;                                        // at the panel's foot, and in it while nothing is picked
}
export interface Editor {
  el: SVGSVGElement; panel: HTMLElement;
  flow(): Flow;
  /** A flow in place of this one: as a change that can be taken back, or — `fresh` — as what there is. */
  set(flow: Flow, fresh?: boolean): void;
  back(): void; canBack(): boolean;
  add(at: HTMLElement): void;
  /** The first block that is not filled in, picked and shown; null: all are. */
  lacking(): string | null;
  /** This block cannot be as it is: marked, and with `show` picked and shown. '': none is. */
  refuse(id: string, show?: boolean): void;
  whole(): boolean;
  /** Whether a block or an arrow is picked, and letting go of it. */
  picked(): boolean; drop(): void;
  /** Whether the blocks stand where the person put them; and laid out by the arrows again. */
  byHand(): boolean; arrange(): void;
  /** Draws the flow anew, for what is said of it; `panel`: and the block beside it, which nobody is writing in. */
  draw(panel?: boolean): void;
}

/** What a block makes known to the ones below it. */
function gives(kit: Kit, b: Block): string[] {
  return params(kit, b).flatMap(p => (p.type === 'where' ? catches(kit.tables, (b[p.id] as Where | undefined)?.of ?? []) : p.type === 'name' ? [String(b[p.id] ?? '')] : p.type === 'regex' ? caughtBy(b[p.id] ?? '').filter(x => !/^\d/.test(x)) : [])).filter(Boolean);
}

export function editor(o: Editing): Editor {
  const { kit } = o, { tables } = kit;
  let flow = structuredClone(o.flow), picked: Picked = null, bad = '';
  const past: { flow: string; of: string }[] = [];  // what it was before each change, to go back to
  const samples = new Map<string, Record<string, string>>();  // of the blocks tried: what is known there, in an example
  const panel = h('div', { class: 'flow-panel blocks-panel' });

  const drawn = chart(kit, () => ({ flow, counted: o.counted(), picked, way: o.way(), bad }), {
    pick(what) { picked = what; draw(); if (what && 'step' in what && innerWidth <= 760) panel.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); },
    link(from, exit, to) {
      const b = blockOf(flow, from);
      if (!b || to === from) return;
      if (comes(kit, flow, to, from)) { flash('error', t('화살표가 왔던 블록으로 돌아갑니다. 한 방향으로만 지나갑니다.')); return; }
      change(() => lead(b, exit, to));
    },
    remove: takeOut,
    may: (from, to) => !comes(kit, flow, to, from),
    place: at => change(() => settle(kit, flow, at), '', false),  // it says what it said
    add: (from, exit, at) => menu({ x: at.right, y: at.bottom }, [{ title: t('여기에 넣을 블록'), items: kinds(from, exit) }]),
  }, { note: o.note, mark: o.mark });
  const kinds = (from: string, exit: string): { label: string; run: () => void }[] => tables.blocks.map(x => ({ label: x.label, run: () => { put(x.id, from, exit); } }));

  // ── changing it ──
  /** A change of the flow, taken back by one step; several of the same thing (`of`: letters typed into one field) are one.
   * `then` false: whoever asks says when it can be tried. */
  function change(run: () => void, of = '', then = true): void {
    const was = JSON.stringify(flow);
    run();
    if (byHand(flow)) settle(kit, flow);
    if (JSON.stringify(flow) === was) return;
    if (!of || past.at(-1)?.of !== of) past.push({ flow: was, of });
    bad = '';
    if (of) { drawn.draw(); o.drawn(); } else draw();
    if (then) o.changed();
  }
  function back(): void {
    const p = past.pop();
    if (!p) return;
    flow = JSON.parse(p.flow);
    bad = '';
    if (picked && 'step' in picked && !blockOf(flow, picked.step)) picked = null;
    draw(); o.changed();
  }
  const fresh = (): string => { let n = flow.blocks.length + 1; while (blockOf(flow, `b${n}`)) n++; return `b${n}`; };
  /** A new block on an arrow: what the arrow led to follows it. */
  function put(kind: string, from: string, exit: string): string {
    const id = fresh(), b = blockOf(flow, from), then = b ? leads(b, exit) : flow.start, table = tables.blocks.find(x => x.id === kind)!;
    const one: Block = { id, kind, ...Object.fromEntries(table.params.map(p => [p.id, structuredClone(p.plain)])), ...Object.fromEntries(table.exits.map(([e]) => [e, ''])) };
    lead(one, table.exits.at(-1)![0], then);
    change(() => { flow.blocks.push(one); if (b) lead(b, exit, id); else flow.start = id; picked = { step: id }; });
    drawn.show(id);
    panel.querySelector<HTMLElement>('input, select, button')?.focus({ preventScroll: true });
    return id;
  }
  /** Takes the picked block out — what led to it leads to what follows it — or the picked arrow. */
  function takeOut(): void {
    if (!picked) return;
    const what = picked;
    picked = null;
    change(() => {
      if ('edge' in what) { const [from, exit] = what.edge.split('.'), b = blockOf(flow, from); if (b) lead(b, exit, ''); return; }
      const gone = blockOf(flow, what.step)!, then = leads(gone, onOf(kit, gone));
      flow.blocks = flow.blocks.filter(b => b !== gone);
      for (const b of flow.blocks) for (const e of exitsOf(kit, b)) if (leads(b, e) === gone.id) lead(b, e, then);
      if (flow.start === gone.id) flow.start = then;
    });
  }

  // ── the variables ──
  /** What the blocks above one make known, the nearest first. */
  function above(b: Block): string[] {
    const out: string[] = [], seen = new Set([b.id]), todo = [b.id];
    while (todo.length) {
      const id = todo.shift()!;
      for (const x of flow.blocks) if (!seen.has(x.id) && exitsOf(kit, x).some(e => leads(x, e) === id)) { seen.add(x.id); todo.push(x.id); out.push(...gives(kit, x)); }
    }
    return [...new Set(out)];
  }
  const known = (b: Block): Variable[] => variables(tables, above(b), samples.get(b.id));
  /** A variable has another name: in every text below that has it, unless another block gives that name too. */
  function rename(b: Block, from: string, to: string): void {
    if (!from || !to || flow.blocks.some(x => x !== b && gives(kit, x).includes(from))) return;
    const isRegex = (c: Json): boolean => [...tables.fields, tables.value].find(f => f.id === c.field)?.ops.find(x => x.id === c.op)?.value === 'regex';
    const go = (v: Json, regex = false): Json => (typeof v === 'string' ? renamed(v, from, to, regex) : Array.isArray(v) ? v.map(x => go(x)) : v && typeof v === 'object'
      ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, k === 'what' && x === from ? to : go(x, k === 'value' && isRegex(v))])) : v);
    for (const x of flow.blocks) if (x !== b) for (const p of kindOf(kit, x).params) if (p.type !== 'name' && p.type !== 'choice') x[p.id] = go(x[p.id], p.type === 'regex');
  }

  // ── what is picked ──
  function goesTo(b: Block, exit: string, words: string): HTMLElement {
    const now = leads(b, exit), may = inOrder(kit, flow).filter(x => x !== b && !comes(kit, flow, x.id, b.id));
    const el = h('select', { onchange: () => {
      const v = el.value;
      if (v.startsWith('+')) { const was = now; const one = put(v.slice(1), b.id, exit); if (!was) picked = { step: one }; } else change(() => lead(b, exit, v));
    } }, h('option', { value: '', selected: !now }, t('끝')), may.map(x => h('option', { value: x.id, selected: x.id === now }, nameOf(kit, x))),
      h('optgroup', { label: t('새 블록') }, tables.blocks.map(x => h('option', { value: `+${x.id}` }, x.label))));
    return h('label', { class: 'goes' }, h('span', null, words), el);
  }

  let turn = 0, soon = 0, unread = false;  // `unread`: it was written on, and nobody has said yet that it can be read
  /** What the block says of what comes to it, asked when it has been quiet; and once it can be read, the change is told. */
  function look(b: Block, found: HTMLElement, changed = false): void {
    window.clearTimeout(soon);
    const mine = ++turn;
    unread = changed;
    if (lacks(kit, b)) { replace(found); return; }
    soon = window.setTimeout(async () => {
      try {
        const r = await o.tried!(b, gives(kit, b));
        if (mine !== turn) return;
        unread = false;
        if (r.known) samples.set(b.id, r.known);
        if (r.wrong) { bad = r.block || b.id; drawn.draw(); replace(found, h('p', { class: 'small bad' }, bad !== b.id && blockOf(flow, bad) ? `${nameOf(kit, blockOf(flow, bad)!)}: ` : '', r.wrong)); return; }
        if (bad === b.id) { bad = ''; drawn.draw(); }
        replace(found, r.el);
        if (changed) o.changed();
      } catch (e) { if (mine === turn) replace(found, h('p', { class: 'small bad' }, message(e))); }
    }, 300);
  }

  function fill(b: Block, p: ParamOf, tell: () => void): Child {
    const now = b[p.id] ?? p.plain, typed = ['text', 'regex', 'sum', 'where'].includes(p.type) || kindOf(kit, b).tried;
    const set = (v: Json, typing = false): void => {
      const was = b[p.id];
      if (p.type === 'choice') { change(() => { b[p.id] = v; }); return; }  // what else is asked may be another
      change(() => { b[p.id] = v; if (p.type === 'name') rename(b, was, v); }, typed || typing ? `${b.id}.${p.id}` : '', !typed);
      if (typed) tell();
    };
    const mine = (): Variable[] => { const own = p.more ? caughtBy(b[p.more] ?? '') : [], all = known(b); return [...own.map(id => ({ ...variable(tables, id), sample: samples.get(b.id)?.[id] })), ...all.filter(v => !own.includes(v.id))]; };
    if (p.type === 'where') return conditions(kit, (now as Where).of.length ? now : { any: false, of: [{ field: tables.fields[0].id, op: tables.fields[0].ops[0].id, value: '' }] }, set, { live: true, known: () => known(b), sample: x => samples.get(b.id)?.[x] });
    const field = filling(kit, p.type, { now, label: p.label, known: mine, put: set, live: true, choices: p.choices });
    if (p.type === 'choice') return h('label', { class: 'goes' }, h('span', null, p.label), field);
    return h('div', { class: 'fill', 'data-param': p.id }, !kit.drawers?.[p.type]?.bare && h('span', { class: 'fill-name' }, p.label, p.about && help(p.about), p.type === 'regex' && regexHelp()), field);
  }

  function drawPanel(): void {
    const b = picked && 'step' in picked ? blockOf(flow, picked.step) : null, asks = !!b && kindOf(kit, b).tried && !!o.tried, waited = unread;
    window.clearTimeout(soon);
    turn++; unread = false;  // what was asked of the block before is nobody's now
    if (waited && !asks) o.changed();
    if (picked && 'edge' in picked) {
      const [from, exit] = picked.edge.split('.'), a = blockOf(flow, from);
      if (a) { replace(panel, h('h3', null, t('화살표')), h('p', { class: 'small muted' }, nameOf(kit, a)), h('div', { class: 'exits' }, goesTo(a, exit, `${kindOf(kit, a).exits.find(e => e[0] === exit)![1]} →`))); return; }
    }
    if (!b) {
      replace(panel, o.foot(), h('p', { class: 'small muted' }, t('블록을 누르면 여기서 고칩니다. 누른 뒤 끌면(키보드로는 Alt+방향키) 자리가 바뀝니다. 블록의 점이나 화살표 끝을 다른 블록으로 끌면 이어지고, 점을 빈 곳에 놓거나 화살표의 + 를 누르면 새 블록을 넣습니다.')));
      return;
    }
    const kind = kindOf(kit, b), found = h('div', { class: 'found', 'aria-live': 'polite' }), exits = kind.exits.map(e => e[0]);
    const tell = (): void => { if (asks) look(b, found, true); else o.changed(); };
    const after = (p: ParamOf): boolean => Object.keys(p.only).some(k => exits.includes(k));  // what is asked because an arrow leads on stands by it
    if (asks) look(b, found, waited);
    replace(panel, h('h3', null, kind.label, help(kind.about)), params(kit, b).filter(p => !after(p)).map(p => fill(b, p, tell)), found,
      h('div', { class: 'exits' }, kind.exits.map(([e, words]) => goesTo(b, e, `${words} →`)), params(kit, b).filter(after).map(p => fill(b, p, tell))),
      h('p', { class: 'actions' }, flow.start !== b.id && !comes(kit, flow, b.id, flow.start) && button(t('여기서 시작'), () => change(() => { const was = flow.start; flow.start = b.id; if (!leads(b, onOf(kit, b))) lead(b, onOf(kit, b), was); }), 'secondary'), button(t('블록 빼기'), takeOut, 'secondary')),
      h('div', { class: 'blocks-foot' }, o.foot()));
  }
  function draw(): void { drawn.draw(); drawPanel(); o.drawn(); }

  function refuse(id: string, show = false): void {
    bad = id;
    if (show && blockOf(flow, id)) { picked = { step: id }; draw(); drawn.show(id); } else drawn.draw();
  }
  return {
    el: drawn.el, panel, flow: () => flow, back, canBack: () => past.length > 0, refuse,
    byHand: () => byHand(flow), arrange: () => { change(() => { for (const b of flow.blocks) delete b.at; }, '', false); drawn.fit(); },
    picked: () => picked !== null, drop() { picked = null; draw(); }, draw(whole = false) { if (whole) draw(); else { drawn.draw(); o.drawn(); } },
    set(next, isFresh = false) {
      if (isFresh) { flow = structuredClone(next); bad = ''; if (picked && 'step' in picked && !blockOf(flow, picked.step)) picked = null; draw(); return; }
      change(() => { flow = structuredClone(next); picked = null; });
      drawn.fit();
    },
    add: at => menu(at, [{ items: kinds('', '') }]),
    lacking() { const no = flow.blocks.find(b => lacks(kit, b)); if (no) refuse(no.id, true); return no ? lacks(kit, no) : null; },
    whole: () => !bad && !unread && !flow.blocks.some(b => lacks(kit, b)),
  };
}
