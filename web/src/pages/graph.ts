// The knowledge graph, drawn (/handbook; refhandbook/graph_api.py; docs/entry-graph.md). It is a map of the topics: a
// mark a topic, as large as it has statements, and one line a pair for all that ties the two (lib/kg-map.ts), as heavy
// as they share. Before anyone points, a topic's strongest ties are drawn; pointed at or pressed, a topic shows all of
// its own and the rest steps back. What a tie is made of (the statements, tags and cards several topics reach) is said
// beside the map when the line is pressed, and drawn as marks when its key in the legend is switched on. A topic pressed
// opens into its statements, a disc with a sector a kind, the open ones inmost. Where things stand is worked out once,
// the same each time; a topic dragged stays where it is put. A scale moves the marks apart and leaves what is drawn its
// size: no name is written over another or over a mark.
// One file, importing no other page: it can become an app of its own without being written again. Its tab beside the
// tree (pages/tree.ts) reads the same graph as a tree.

import { api, button, empty, h, keys, link, main, message, pageHead, replace, title } from '/auth/static/site.js';
import { t } from '../lib/i18n';
import { editButton } from '../lib/kg-edit';
import { DENSE, disc, layOut, part, seed, shortName, tiesOf, viewOf } from '../lib/kg-map';
import type { Disc, Raw, RawLink, Spot, Tie } from '../lib/kg-map';
import { handbookTabs } from '../lib/navigation';
import { nodeSays } from '../lib/kg-node';

const hb = api('/handbook/api/v1');

/** A mark on the map: a topic, or what several topics reach (a layer), at its place in the map's own measure. */
interface Mark extends Raw { x: number; y: number }
type Layer = 'shared' | 'tag' | 'card';

const COLOUR: Record<string, string> = { entry: '--accent', shared: '--warn', tag: '--muted', card: '--ok', open: '--accent', done: '--muted' };
/** The scale's ends: all of it in sight, and a crowded corner pulled apart. */
const SCALES: [number, number] = [.1, 8];
/** How far a mark shrinks and grows with the scale (× its own radius): it stays a mark at both ends. */
const MARK: [number, number] = [.8, 1.5];
/** The letters' size on the screen (px): the same at every scale. A name is at most this wide (px), on two lines. */
const LETTERS = { entry: 13, other: 12 };
const WIDE = 150;
/** The grain of an opened topic's disc: the step from one of its statements to the next, in the map's measure. */
const GRAIN = 11;
/** The kinds of a statement, in the reader's words. */
const KINDS: Record<string, () => string> = {
  directive: () => t('지시'), criterion: () => t('기준'), reading: () => t('풀이'), symbol: () => t('기호'), assumption: () => t('가정'), unknown: () => t('모르는 것'), result: () => t('밖의 결과'),
  object: () => t('정의'), claim: () => t('주장'), approximation: () => t('근사'), parked: () => t('미뤄 둔 것'), plan: () => t('할 일'), document: () => t('문서'),
};
const kindWord = (k: string): string => KINDS[k]?.() ?? k;
const room = (el: HTMLElement) => Math.max(320, Math.floor(window.innerHeight - el.getBoundingClientRect().top - 24));

/** Where the person put a topic by hand: kept in this browser. */
const HAND = 'kg.at';
function handOf(): Record<string, [number, number]> {
  try { return JSON.parse(localStorage.getItem(HAND) ?? '{}') ?? {}; } catch { return {}; }
}
function keepHand(at: Record<string, [number, number]>): void {
  try { localStorage.setItem(HAND, JSON.stringify(at)); } catch { /* a browser that keeps nothing: it stands until the page is left */ }
}

export async function graph(): Promise<void> {
  title(t('지식 그래프'));
  const canvas = h('canvas', { class: 'kg-canvas', role: 'img', 'aria-label': t('지식 그래프'), tabindex: '0' }) as HTMLCanvasElement;
  const side = h('aside', { class: 'kg-side', 'aria-live': 'polite' });
  const legend = h('div', { class: 'kg-legend', role: 'group', 'aria-label': t('함께 그릴 것') });
  const tools = h('div', { class: 'kg-tools', role: 'group', 'aria-label': t('보기 크기') });
  const stage = h('div', { class: 'kg-stage' }, canvas, tools);
  replace(main(), pageHead(t('지식 그래프'), undefined, handbookTabs()), legend, h('div', { class: 'kg' }, stage, side));

  const seen = await hb.get('/graph') as { nodes: Raw[]; links: RawLink[] };
  if (!seen.nodes.length) { replace(main(), pageHead(t('지식 그래프'), undefined, handbookTabs()), empty(t('아직 그릴 것이 없습니다. 주제를 만들면 여기에 보입니다.'))); return; }

  const ctx = canvas.getContext('2d')!;
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const ties = tiesOf(seen.nodes, seen.links);
  const tied = new Set(ties.flatMap(k => [k.a, k.b]));
  const all = seen.nodes.filter(n => n.type === 'entry');
  // a topic with nothing in it that nothing reaches is no place on the map: it is listed under it
  const bare = all.filter(n => !n.n && !tied.has(n.id));
  const topics: Mark[] = all.filter(n => !bare.includes(n)).map(n => { const [x, y] = seed(n.id); return { ...n, x, y }; });
  const at = new Map<string, Mark>(topics.map(n => [n.id, n]));
  const raw = new Map(seen.nodes.map(n => [n.id, n]));
  /** What several topics reach, by layer, each with the topics that reach it; what one topic alone has joins nothing. */
  const joins = new Map<string, string[]>();
  for (const l of seen.links) if (at.has(l.s) && !at.has(l.t) && raw.get(l.t)?.type !== 'entry') { const by = joins.get(l.t) ?? []; if (!by.includes(l.s)) joins.set(l.t, [...by, l.s]); }
  const layerOf = (n: Raw): Layer => n.shared || n.type === 'row' ? 'shared' : n.type as Layer;
  const several = (k: Layer): Raw[] => seen.nodes.filter(n => n.type !== 'entry' && layerOf(n) === k && (joins.get(n.id)?.length ?? 0) > 1);

  const on = new Set<Layer>();
  let extra: Mark[] = [];       // the marks of the layers switched on
  let hand = handOf();
  let view = { scale: 1, tx: 0, ty: 0 };
  let selected: string | null = null, hover: string | null = null, over: Tie | null = null, chosen: Tie | null = null;
  let opened: { id: string; rows: Map<string, Raw>; disc: Disc; links: RawLink[]; was: Map<string, [number, number]> } | null = null;

  // ── where things stand ──
  const radius = (n: Raw): number => n.type === 'entry' ? 6 + Math.min(16, Math.sqrt(n.n ?? 0) * .55) : 4.5;
  const mark = (n: Raw): number => radius(n) * Math.max(MARK[0], Math.min(MARK[1], Math.sqrt(view.scale)));
  /** A topic's name as it is written: its own part of the title, on at most two lines. */
  const lines = new Map<string, string[]>();
  function linesOf(n: Raw): string[] {
    const known = lines.get(n.id);
    if (known) return known;
    ctx.font = font(true);
    const words = shortName(n.title).split(' '), out: string[] = [''];
    for (const w of words) {
      const next = out[out.length - 1] ? `${out[out.length - 1]} ${w}` : w;
      if (ctx.measureText(next).width <= WIDE || !out[out.length - 1]) out[out.length - 1] = next; else out.push(w);
    }
    const two = out.slice(0, 2).map((s, i) => {
      let cut = s;
      while (ctx.measureText(cut).width > WIDE * 1.15 && cut.length > 4) cut = cut.slice(0, -1);
      return cut !== s || (i === 1 && out.length > 2) ? `${cut.trimEnd()}…` : s;
    });
    lines.set(n.id, two);
    return two;
  }
  const font = (topic: boolean): string => `${topic ? '600 ' : ''}${topic ? LETTERS.entry : LETTERS.other}px ${family}`;
  const wideOf = (n: Raw): number => { ctx.font = font(true); return Math.max(...linesOf(n).map(s => ctx.measureText(s).width)); };
  /** The room a topic wants on the screen: its mark, its name under it, and a little about both. A window too small for
   * every name (a phone) is laid out by the marks alone: the names that fit are written, the rest as it is scaled up. */
  let tight = false;
  function spot(n: Mark): Spot {
    const r = radius(n) + 3;
    if (tight) return { id: n.id, x: n.x, y: n.y, fixed: !!hand[n.id], left: r + 7, right: r + 7, up: r + 5, down: r + 12 };
    const half = Math.max(r, wideOf(n) / 2 + 7);
    return { id: n.id, x: n.x, y: n.y, fixed: !!hand[n.id], left: half, right: half, up: r + 3, down: r + linesOf(n).length * (LETTERS.entry + 3) + 7 };
  }
  const size = (): [number, number] => [stage.clientWidth, stage.clientHeight];
  function layout(): void {
    for (const n of topics) [n.x, n.y] = hand[n.id] ?? seed(n.id);
    const [w, hgt] = size();
    tight = false;
    tight = topics.map(spot).reduce((s, p) => s + (p.left + p.right) * (p.up + p.down), 0) > DENSE * w * hgt;
    const spots = topics.map(spot);
    view = layOut(spots, ties, ...size());
    spots.forEach((s, i) => { topics[i].x = s.x; topics[i].y = s.y; });
    layers();
  }
  /** The marks of the layers: each in the middle of the topics that reach it, a little apart from the others. */
  function layers(): void {
    extra = [...on].flatMap(several).map(n => {
      const by = joins.get(n.id)!.flatMap(i => at.get(i) ?? []), [sx, sy] = seed(n.id);
      return { ...n, x: by.reduce((s, m) => s + m.x, 0) / by.length + sx * .08, y: by.reduce((s, m) => s + m.y, 0) / by.length + sy * .08 };
    });
    const own = (n: Mark, r: number, fixed = false): Spot => ({ id: n.id, x: n.x, y: n.y, fixed, left: r, right: r, up: r, down: r });
    const spots = [...extra.map(n => own(n, 6.5)), ...topics.map(n => own(n, radius(n) + 4, true))];
    part(spots, view.scale, 60);
    extra.forEach((n, i) => { n.x = spots[i].x; n.y = spots[i].y; });
  }
  const fitted = (): typeof view => {
    const spots = topics.map(spot);
    if (opened) { const d = opened.disc.r; const c = at.get(opened.id)!; spots.push({ id: '', x: c.x - d, y: c.y - d, left: 0, right: 0, up: 0, down: 0 }, { id: '', x: c.x + d, y: c.y + d, left: 0, right: 0, up: 0, down: 0 }); }
    return viewOf(spots, ...size());
  };

  // ── moving: a view or a place that changes is gone to, not jumped to ──
  let moving = 0;
  function goTo(to: { view?: typeof view; at?: Map<string, [number, number]> }, ms = 260): void {
    const from = { ...view }, places = [...(to.at ?? [])].map(([id, p]) => [at.get(id)!, at.get(id)!.x, at.get(id)!.y, p] as const), turn = ++moving;
    const set = (k: number): void => {
      if (to.view) view = { scale: from.scale * (to.view.scale / from.scale) ** k, tx: from.tx + (to.view.tx - from.tx) * k, ty: from.ty + (to.view.ty - from.ty) * k };
      for (const [n, x, y, p] of places) { n.x = x + (p[0] - x) * k; n.y = y + (p[1] - y) * k; }
      if (places.length) layers();
      draw();
    };
    if (still.matches) { set(1); return; }
    const start = performance.now();
    const tick = (now: number): void => {
      if (turn !== moving || !canvas.isConnected) return;
      const k = Math.min(1, Math.max(0, now - start) / ms);
      set(1 - (1 - k) ** 3);
      if (k < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  // ── the drawing ──
  const style = getComputedStyle(canvas);
  const family = style.fontFamily || 'system-ui, sans-serif';
  const css = (name: string): string => style.getPropertyValue(name).trim() || style.color;
  /** How much of a statement's name is written: more of it as the scale gives it room. */
  const letters = (): number => Math.round(Math.max(14, Math.min(64, 22 * view.scale + 6)));
  /** The names written in the last drawing, each with its box on the screen (from the drawing's middle). */
  let written: { id: string; text: string; box: [number, number, number, number]; px: number }[] = [];
  /** The topic the map is read from now: the one pointed at, or the one chosen. */
  const focus = (): string | null => hover && at.has(hover) ? hover : selected && at.has(selected) ? selected : null;
  /** A statement's place on the map: in its topic's disc. */
  const inDisc = (id: string): [number, number] | null => { const p = opened?.disc.at.get(id), c = opened && at.get(opened.id); return p && c ? [c.x + p[0], c.y + p[1]] : null; };

  function draw(): void {
    const ratio = window.devicePixelRatio || 1, w = canvas.width / ratio, hgt = canvas.height / ratio;
    const { scale, tx, ty } = view, P = (n: { x: number; y: number }): [number, number] => [n.x * scale, n.y * scale];
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, hgt);
    ctx.translate(w / 2 + tx, hgt / 2 + ty);  // the scale is applied to the places below, not to the pen
    const c = { text: css('--text'), card: css('--card'), accent: css('--accent'), line: css('--line') };
    const from = focus(), near = new Set<string>();
    const look = over ?? chosen;
    if (from) { near.add(from); for (const k of ties) if (k.a === from) near.add(k.b); else if (k.b === from) near.add(k.a); }
    else if (look) { near.add(look.a); near.add(look.b); }
    const dim = near.size > 0, faded = (id: string): number => !dim || near.has(id) ? 1 : .28;

    // the ties: the main ones, and all of the topic the map is read from
    ctx.lineCap = 'round';
    for (const k of ties) {
      const mine = from ? k.a === from || k.b === from : k === look;
      if (!k.main && !mine) continue;
      const [ax, ay] = P(at.get(k.a)!), [bx, by] = P(at.get(k.b)!);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by);
      ctx.strokeStyle = mine ? c.accent : c.text;
      ctx.globalAlpha = mine ? (opened ? .3 : .85) : dim ? .06 : .16 + Math.min(.3, k.strength * .03);
      ctx.lineWidth = Math.min(9, 1 + Math.log2(1 + k.strength) * 1.3);
      ctx.stroke();
    }
    // the layers' marks and what they join
    for (const n of extra) {
      const by = joins.get(n.id)!, lit = n.id === hover || n.id === selected, mine = lit || (from !== null && by.includes(from));
      const [x, y] = P(n);
      ctx.strokeStyle = lit ? c.accent : c.text; ctx.lineWidth = lit ? 1.6 : .8; ctx.globalAlpha = lit ? .9 : mine ? .35 : dim ? .04 : .12;
      for (const i of by) { const o = at.get(i); if (o) { ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(...P(o)); ctx.stroke(); } }
      ctx.globalAlpha = !dim || mine ? 1 : .25;
      ctx.beginPath(); ctx.arc(x, y, mark(n), 0, Math.PI * 2); ctx.fillStyle = css(COLOUR[layerOf(n)]); ctx.fill();
    }
    ctx.globalAlpha = 1;
    // the topics; the one opened is a disc of its statements
    for (const n of topics) {
      const [x, y] = P(n), r = mark(n);
      if (opened?.id === n.id) {
        ctx.beginPath(); ctx.arc(x, y, opened.disc.r * scale, 0, Math.PI * 2); ctx.fillStyle = c.card; ctx.fill();
        ctx.strokeStyle = c.accent; ctx.lineWidth = 1.5; ctx.stroke();
        continue;
      }
      ctx.globalAlpha = faded(n.id);
      ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fillStyle = c.accent; ctx.fill();
      if (n.id === selected) { ctx.lineWidth = 2.5; ctx.strokeStyle = c.text; ctx.stroke(); }
    }
    ctx.globalAlpha = 1;
    written = [];
    const names: { id: string; text: string[]; x: number; y: number; topic: boolean; must: boolean; alpha: number }[] = [];
    if (opened) drawDisc(P(at.get(opened.id)!), names);
    // the names: the pointed-at and the chosen first, then what it is tied to, then the larger; one that would lie over
    // a name already written, or over another topic's mark, is left out until there is room
    const rank = (n: Raw): number => n.id === hover || n.id === selected ? 0 : near.has(n.id) ? 1 : 2;
    for (const n of [...topics].sort((a, b) => rank(a) - rank(b) || (b.n ?? 0) - (a.n ?? 0))) {
      if (opened?.id === n.id) continue;
      const [x, y] = P(n);
      names.push({ id: n.id, text: linesOf(n), x, y: y + mark(n) + LETTERS.entry + 3, topic: true, must: rank(n) === 0, alpha: faded(n.id) });
    }
    for (const n of extra) if (n.id === hover || n.id === selected || (scale > 2.2 && !dim)) {
      const [x, y] = P(n);
      names.push({ id: n.id, text: [cut(n.title)], x, y: y + mark(n) + LETTERS.other + 1, topic: false, must: n.id === hover || n.id === selected, alpha: 1 });
    }
    ctx.textAlign = 'center'; ctx.lineJoin = 'round';
    const discAt = opened && P(at.get(opened.id)!);
    for (const n of names.sort((a, b) => Number(b.must) - Number(a.must))) {
      ctx.font = font(n.topic);
      const px = n.topic ? LETTERS.entry : LETTERS.other, half = Math.max(...n.text.map(s => ctx.measureText(s).width)) / 2;
      const box: [number, number, number, number] = [n.x - half, n.y - px, n.x + half, n.y + (n.text.length - 1) * (px + 3) + 3];
      const hits = written.some(o => box[0] < o.box[2] && o.box[0] < box[2] && box[1] < o.box[3] && o.box[1] < box[3])
        || (n.topic && !n.must && topics.some(o => { if (o.id === n.id || o.id === opened?.id) return false; const [ox, oy] = P(o), r = mark(o); return ox + r > box[0] && ox - r < box[2] && oy + r > box[1] && oy - r < box[3]; }))
        || (n.topic && !!discAt && Math.hypot(Math.max(box[0], Math.min(box[2], discAt[0])) - discAt[0], Math.max(box[1], Math.min(box[3], discAt[1])) - discAt[1]) < opened!.disc.r * scale);
      if (hits && !(n.must && !written.length)) continue;
      ctx.globalAlpha = n.alpha;
      n.text.forEach((s, i) => {
        const y = n.y + i * (px + 3);
        ctx.strokeStyle = c.card; ctx.lineWidth = 4; ctx.strokeText(s, n.x, y);  // the ground about the letters, so a line under them does not cross them
        ctx.fillStyle = c.text; ctx.fillText(s, n.x, y);
      });
      written.push({ id: n.id, text: n.text.join(' '), box, px });
    }
    ctx.globalAlpha = 1;
  }
  const cut = (whole: string): string => {
    const most = letters(), space = whole.lastIndexOf(' ', most - 1);  // cut between words where it has a space past its middle
    return whole.length > most ? `${whole.slice(0, space >= most / 2 ? space : most - 1)}…` : whole;
  };

  /** The opened topic: its statements, a sector a kind with the kind's name and count about it, and what the one
   * pointed at rests on and carries. */
  function drawDisc([cx, cy]: [number, number], names: { id: string; text: string[]; x: number; y: number; topic: boolean; must: boolean; alpha: number }[]): void {
    const o = opened!, { scale } = view, R = o.disc.r * scale;
    const one = hover && o.rows.has(hover) ? hover : selected && o.rows.has(selected) ? selected : null;
    const lit = new Set<string>(one ? [one] : []);
    const put = (id: string): [number, number] => { const p = o.disc.at.get(id)!; return [cx + p[0] * scale, cy + p[1] * scale]; };
    if (o.disc.kinds.length > 1) for (const k of o.disc.kinds) {
      ctx.beginPath(); ctx.moveTo(cx + Math.cos(k.from) * GRAIN * 1.5 * scale, cy + Math.sin(k.from) * GRAIN * 1.5 * scale); ctx.lineTo(cx + Math.cos(k.from) * R, cy + Math.sin(k.from) * R);
      ctx.strokeStyle = css('--line'); ctx.lineWidth = 1; ctx.stroke();
    }
    if (one) for (const l of o.links) if (l.kind === 'basis' && (l.s === one || l.t === one) && o.disc.at.has(l.s) && o.disc.at.has(l.t)) {
      lit.add(l.s); lit.add(l.t);
      ctx.beginPath(); ctx.moveTo(...put(l.s)); ctx.lineTo(...put(l.t)); ctx.strokeStyle = css('--accent'); ctx.lineWidth = 1.5; ctx.stroke();
    }
    const r = Math.max(1.8, Math.min(7, GRAIN * scale * .34));
    const open = css(COLOUR.open), done = css(COLOUR.done), text = css('--text');
    for (const [id, n] of o.rows) {
      const [x, y] = put(id);
      ctx.globalAlpha = one && !lit.has(id) ? .35 : n.done ? .55 : 1;
      ctx.beginPath(); ctx.arc(x, y, id === one ? r * 1.5 : r, 0, Math.PI * 2); ctx.fillStyle = n.done ? done : open; ctx.fill();
      if (id === selected) { ctx.lineWidth = 2; ctx.strokeStyle = text; ctx.stroke(); }
    }
    ctx.globalAlpha = 1;
    if (one) for (const id of lit) { const [x, y] = put(id); names.push({ id, text: [cut(o.rows.get(id)!.title)], x, y: y - r - 5, topic: false, must: id === one, alpha: 1 }); }
    else if (GRAIN * scale > 34) for (const [id, n] of o.rows) { const [x, y] = put(id); names.push({ id, text: [cut(n.title)], x, y: y + r + LETTERS.other + 1, topic: false, must: false, alpha: 1 }); }
    for (const k of o.disc.kinds) {
      const a = (k.from + k.to) / 2, x = cx + Math.cos(a) * (R + 12), y = cy + Math.sin(a) * (R + 12), label = `${kindWord(k.kind)} ${k.n}`;
      ctx.font = font(false);
      names.push({ id: `kind:${k.kind}`, text: [label], x: x + Math.cos(a) * ctx.measureText(label).width / 2, y: y + 4 + Math.sin(a) * 6, topic: false, must: false, alpha: 1 });
    }
  }
  function sized(): void {
    if (!canvas.isConnected) { window.removeEventListener('resize', sized); return; }
    const ratio = window.devicePixelRatio || 1, height = room(stage);
    stage.style.height = side.style.maxHeight = `${height}px`;
    canvas.width = Math.floor(stage.clientWidth * ratio);
    canvas.height = Math.floor(height * ratio);
    view = fitted();
    draw();
  }

  // ── what is pointed at and pressed ──
  const mid = (ev: { clientX: number; clientY: number }): [number, number] => { const b = canvas.getBoundingClientRect(); return [ev.clientX - b.left - b.width / 2, ev.clientY - b.top - b.height / 2]; };
  /** What is under a place on the screen (from the drawing's middle): a statement, a layer's mark or a topic (the nearest). */
  function under(sx: number, sy: number, finger = false): string | null {
    const { scale, tx, ty } = view, x = sx - tx, y = sy - ty, reach = finger ? 14 : 5;
    let best: string | null = null, least = Infinity;
    const ask = (id: string, px: number, py: number, r: number): void => { const d = Math.hypot(px - x, py - y) - r; if (d < reach && d < least) { least = d; best = id; } };
    if (opened) for (const id of opened.disc.at.keys()) { const [px, py] = inDisc(id)!; ask(id, px * scale, py * scale, 3); }
    for (const n of extra) ask(n.id, n.x * scale, n.y * scale, mark(n));
    for (const n of topics) if (n.id !== opened?.id) ask(n.id, n.x * scale, n.y * scale, mark(n));
    if (best) return best;
    for (const l of written) if (at.has(l.id) && l.box[0] <= x && x <= l.box[2] && l.box[1] <= y && y <= l.box[3]) return l.id;  // its name is the topic too
    const c = opened && at.get(opened.id);
    return c && Math.hypot(c.x * scale - x, c.y * scale - y) < opened!.disc.r * scale ? opened!.id : null;
  }
  /** The tie under a place, of those drawn. */
  function line(sx: number, sy: number, finger = false): Tie | null {
    const { scale, tx, ty } = view, x = sx - tx, y = sy - ty, from = focus();
    let best: Tie | null = null, least = finger ? 12 : 6;
    for (const k of ties) {
      if (!k.main && k.a !== from && k.b !== from) continue;
      const a = at.get(k.a)!, b = at.get(k.b)!, ax = a.x * scale, ay = a.y * scale, dx = b.x * scale - ax, dy = b.y * scale - ay;
      const u = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1))), d = Math.hypot(ax + u * dx - x, ay + u * dy - y);
      if (d < least) { least = d; best = k; }
    }
    return best;
  }
  function zoom(by: number, sx = 0, sy = 0): void {
    moving++;
    const next = Math.max(SCALES[0], Math.min(SCALES[1], view.scale * by)), k = next / view.scale;
    view = { scale: next, tx: sx - (sx - view.tx) * k, ty: sy - (sy - view.ty) * k };
    draw();
  }
  const fit = (): void => goTo({ view: fitted() });
  let drag: { id: string | null; from: [number, number]; last: [number, number]; moved: boolean } | null = null;
  const fingers = new Map<number, [number, number]>();
  canvas.addEventListener('pointerdown', ev => {
    canvas.setPointerCapture(ev.pointerId);
    const p = mid(ev);
    fingers.set(ev.pointerId, p);
    if (fingers.size > 1) { drag = null; return; }
    moving++;
    const id = under(...p, ev.pointerType === 'touch');
    drag = { id: id && at.has(id) && id !== opened?.id ? id : null, from: p, last: p, moved: false };
  });
  canvas.addEventListener('pointermove', ev => {
    const p = mid(ev), was = fingers.get(ev.pointerId);
    if (was && fingers.size === 2) {  // two fingers: the map is held by both
      const other = [...fingers].find(([id]) => id !== ev.pointerId)![1], gap = (q: [number, number]): number => Math.hypot(q[0] - other[0], q[1] - other[1]) || 1;
      view.tx += (p[0] - was[0]) / 2; view.ty += (p[1] - was[1]) / 2;
      fingers.set(ev.pointerId, p);
      zoom(gap(p) / gap(was), (p[0] + other[0]) / 2, (p[1] + other[1]) / 2);
      return;
    }
    if (was) fingers.set(ev.pointerId, p);
    if (!drag) {
      const id = under(...p), k = id ? null : line(...p);
      if (id !== hover || k !== over) { hover = id; over = k; canvas.style.cursor = id || k ? 'pointer' : 'grab'; draw(); }
      return;
    }
    if (Math.hypot(p[0] - drag.from[0], p[1] - drag.from[1]) > 4) drag.moved = true;
    if (!drag.moved) return;
    const dx = p[0] - drag.last[0], dy = p[1] - drag.last[1];
    drag.last = p;
    if (drag.id) { const n = at.get(drag.id)!; n.x += dx / view.scale; n.y += dy / view.scale; if (extra.length) layers(); } else { view.tx += dx; view.ty += dy; }
    draw();
  });
  const let_ = (ev: PointerEvent): void => {
    fingers.delete(ev.pointerId);
    const d = drag;
    drag = null;
    if (!d || ev.type === 'pointercancel') return;
    if (d.moved) { if (d.id && !opened) { const n = at.get(d.id)!; hand = { ...hand, [d.id]: [Math.round(n.x), Math.round(n.y)] }; keepHand(hand); handled(); } return; }  // it stays where it is put
    const finger = ev.pointerType === 'touch', id = under(...d.from, finger), k = id ? null : line(...d.from, finger);
    void (k ? pickTie(k) : pick(id));
  };
  canvas.addEventListener('pointerup', let_);
  canvas.addEventListener('pointercancel', let_);
  canvas.addEventListener('pointerleave', () => { if (!drag && (hover || over)) { hover = null; over = null; draw(); } });
  canvas.addEventListener('wheel', ev => { ev.preventDefault(); zoom(Math.exp(-Math.max(-120, Math.min(120, ev.deltaMode ? ev.deltaY * 30 : ev.deltaY)) * .0015), ...mid(ev)); }, { passive: false });

  /** Open a topic into its statements: the others give it the room of its disc, along the way they stand from it. */
  async function open(id: string): Promise<void> {
    const got = await hb.get(`/graph/entry?id=${encodeURIComponent(id)}`) as { nodes: Raw[]; links: RawLink[] };
    if (selected !== id) return;
    if (opened) shut(false);
    const rows = got.nodes.filter(n => n.type === 'row'), d = disc(rows, GRAIN), c = at.get(id)!;
    if (!rows.length) return;
    const was = new Map(topics.map(n => [n.id, [n.x, n.y] as [number, number]]));
    opened = { id, rows: new Map(rows.map(n => [n.id, n])), disc: d, links: got.links, was };
    const [w, hgt] = size(), scale = Math.min(1.6, Math.min(w - 150, hgt - 70) / (2 * d.r)), R = d.r * scale + 26;
    const about = topics.filter(n => n.id !== id).map(n => {  // nearer together than they were, so more of them stay in sight
      const s = spot(n), dx = n.x - c.x, dy = n.y - c.y, far = Math.hypot(dx, dy) || 1, off = d.r + 60 / scale + far * .3;
      return { ...s, fixed: false, x: c.x + dx / far * off, y: c.y + dy / far * off };
    });
    part([{ id: '', x: c.x, y: c.y, fixed: true, left: R, right: R, up: R, down: R }, ...about], scale, 60);
    goTo({ view: { scale, tx: -c.x * scale, ty: -c.y * scale }, at: new Map(about.map(s => [s.id, [s.x, s.y]])) });
    inside.hidden = false;
  }
  function shut(move = true): void {
    if (!opened) return;
    const { was } = opened;
    opened = null;
    inside.hidden = true;
    if (!move) { for (const [id, p] of was) [at.get(id)!.x, at.get(id)!.y] = p; return; }
    const spots = topics.map(n => ({ ...spot(n), x: was.get(n.id)![0], y: was.get(n.id)![1] }));
    goTo({ view: viewOf(spots, ...size()), at: was });
  }

  /** A node pressed: it is said beside the map; a topic also opens into its statements, or closes. */
  async function pick(id: string | null): Promise<void> {
    chosen = null;
    if (id && id === opened?.id) { selected = null; shut(); index(); return; }
    if (!id) { selected = null; if (opened) shut(); draw(); index(); return; }
    selected = id;
    draw();
    try {
      await Promise.all([at.has(id) ? open(id) : undefined, say(id)]);
    } catch (e) {
      replace(side, back(), h('p', null, message(e)));
    }
  }
  /** A tie pressed: what the two topics share, each a way to it. */
  async function pickTie(k: Tie): Promise<void> {
    selected = null; chosen = k;
    draw();
    const name = (id: string) => button(shortName(at.get(id)!.title), () => pick(id), 'link');
    const list = (what: string, ids: string[]) => ids.length > 0 && [h('h3', null, `${what} ${ids.length}`),
      h('ul', { class: 'kg-topics' }, ids.map(i => h('li', null, button(raw.get(i)?.title ?? i, () => pick(i), 'link'))))];
    replace(side, back(), h('h2', null, name(k.a), ' ↔ ', name(k.b)),
      k.route && h('p', { class: 'muted' }, t('한 주제가 다른 주제로 바로 이어집니다.')),
      list(t('함께 닿는 행'), k.rows), list(t('함께 가진 태그'), k.tags));
  }

  // ── beside the map ──
  const back = () => h('p', { class: 'kg-back' }, button(t('주제 목록'), () => pick(null), 'link'));
  /** What a node says, beside the map, with its edit (a topic's title and question, a statement's text). */
  async function say(id: string): Promise<void> {
    const one = await hb.get(`/node?id=${encodeURIComponent(id)}`);
    if (selected !== id) return;
    const n = at.get(id) ?? opened?.rows.get(id) ?? raw.get(id);
    replace(side, back(),
      nodeSays(one, n?.type === 'entry' && [' · ', link(`/handbook/tree?id=${encodeURIComponent(id)}`, t('행 {n}개', { n: String(n.n ?? 0) }))]),
      h('div', { class: 'actions' }, editButton(one, async now => {
        if (n) {  // a topic is drawn by its title; a statement keeps the name it is drawn with here, and takes its new first words
          const was = n.title.indexOf(' · '), named = String(now.title ?? n.title), is = named.indexOf(' · ');
          n.title = n.type === 'entry' || was < 0 || is < 0 ? named : `${n.title.slice(0, was)} · ${named.slice(is + 3)}`;
          lines.delete(n.id);
        }
        draw();
        try { await say(id); } catch (e) { replace(side, back(), h('p', null, message(e))); }
      })));
  }
  /** Nothing chosen: every topic by name, the largest first, narrowed as it is typed; pointed at here, it is shown there. */
  const find = h('input', { type: 'search', class: 'kg-find', placeholder: t('주제 찾기'), 'aria-label': t('주제 찾기'), autocomplete: 'off' });
  const row = (n: Raw) => h('li', { onmouseenter: () => { hover = n.id; draw(); }, onmouseleave: () => { hover = null; draw(); }, onfocusin: () => { hover = n.id; draw(); }, onfocusout: () => { hover = null; draw(); } },
    button(shortName(n.title), () => pick(n.id), 'link'), h('span', { class: 'muted small' }, String(n.n ?? 0)));
  const found = h('ul', { class: 'kg-topics' });
  function narrow(): void {
    const q = find.value.trim().toLowerCase(), some = [...topics].filter(n => n.title.toLowerCase().includes(q)).sort((a, b) => (b.n ?? 0) - (a.n ?? 0));
    replace(found, some.length ? some.map(row) : h('li', { class: 'muted' }, t('그런 주제가 없습니다.')));
  }
  find.addEventListener('input', narrow);
  find.addEventListener('keydown', ev => { if (ev.key === 'Enter') found.querySelector('button')?.click(); });
  function index(): void {
    narrow();
    replace(side, find, found, bare.length > 0 && h('details', { class: 'kg-linked' }, h('summary', null, t('비어 있는 주제 {n}개', { n: bare.length })),
      h('ul', null, bare.map(n => h('li', null, link(`/handbook/tree?id=${encodeURIComponent(n.id)}`, n.title))))));
  }

  // the legend says what the marks are, and switches on what several topics reach
  const key = (k: string, label: string) => [h('span', { class: 'dot', style: `--ev: var(${COLOUR[k]})`, 'aria-hidden': 'true' }), label];
  const inside = h('span', { class: 'kg-keys', hidden: true }, h('span', { class: 'kg-key' }, key('open', t('열린 행'))), h('span', { class: 'kg-key' }, key('done', t('끝난 행'))));
  replace(legend, h('span', { class: 'kg-key', title: t('클수록 행이 많고, 선이 굵을수록 함께 닿는 것이 많습니다.') }, key('entry', t('주제'))),
    ([['shared', t('여러 주제가 닿는 행')], ['tag', t('태그')], ['card', t('카드')]] as const).map(([k, label]) => {
      const n = several(k).length;
      const b = h('button', { type: 'button', class: 'chip', style: `--ev: var(${COLOUR[k]})`, 'aria-pressed': 'false', disabled: !n, onclick: () => {
        on.has(k) ? on.delete(k) : on.add(k);
        b.setAttribute('aria-pressed', String(on.has(k)));
        layers();
        draw();
      } }, h('span', { class: 'dot', 'aria-hidden': 'true' }), label, h('span', { class: 'muted small' }, String(n)));
      return b;
    }), inside);
  const tool = (label: string, name: string, fn: () => void) => { const b = button(label, fn, 'link'); b.title = name; b.setAttribute('aria-label', name); return b; };
  const anew = tool('↺', t('옮긴 자리 되돌리기'), () => { hand = {}; keepHand(hand); if (opened) { selected = null; shut(false); index(); } layout(); handled(); draw(); });
  /** The way back to the map as it is worked out, while something was put elsewhere by hand. */
  function handled(): void { anew.hidden = !Object.keys(hand).length; }
  replace(tools, tool('−', t('축소'), () => zoom(1 / 1.25)), tool('+', t('확대'), () => zoom(1.25)), tool('⌂', t('전체 보기'), fit), anew);
  keys([
    { key: '-', label: t('축소'), run: () => zoom(1 / 1.25) },
    { key: '+', label: t('확대'), run: () => zoom(1.25) },
    { key: '0', label: t('전체 보기'), run: fit },
    { key: '/', label: t('주제 찾기'), run: async () => { await pick(null); find.focus(); } },
    { key: 'Escape', label: t('선택 풀기'), run: () => pick(null) },
  ]);

  stage.style.height = `${room(stage)}px`;
  layout();
  handled();
  sized();
  index();
  window.addEventListener('resize', sized);
  canvas.dataset.nodes = String(topics.length);
  // what a test (and a reader of the page's state) can ask without reading pixels
  const place = (id: string): { x: number; y: number } | undefined => at.get(id) ?? extra.find(n => n.id === id) ?? (inDisc(id) ? { x: inDisc(id)![0], y: inDisc(id)![1] } : undefined);
  (canvas as unknown as { graph: unknown }).graph = {
    nodes: () => [...topics, ...extra, ...(opened?.rows.values() ?? [])].map(n => ({ id: n.id, type: n.type, title: n.title, ...place(n.id)! })),
    ties: () => ties.map(k => ({ a: k.a, b: k.b, strength: k.strength, main: k.main, rows: k.rows.length, tags: k.tags.length })), bare: () => bare.map(n => n.id),
    opened: () => opened && { id: opened.id, r: opened.disc.r * view.scale, kinds: opened.disc.kinds }, scale: () => view.scale, letters, written: () => written,
    mark: (id: string) => { const n = at.get(id); return n ? mark(n) : 0; },
    point: (id: string) => { const n = place(id), b = canvas.getBoundingClientRect(); return n ? [b.left + b.width / 2 + view.tx + n.x * view.scale, b.top + b.height / 2 + view.ty + n.y * view.scale] : null; } };
}
