// The knowledge graph read as an outline (/handbook/tree; refhandbook/entry_api.tree_rows; docs/entry-graph.md). The
// store stays a graph: each statement is put under the first one of its topic it rests on. One line a statement, all of
// a height: how it stands (a mark), what it says, how many came of it, and at the end its state and its short name. At the
// top the statements stand by kind, as the sectors of an opened topic do on the drawing. What is over is put away until it
// is asked for; the legend's marks are what is shown, and words typed leave the lines that say them, under what they
// rest on. A line chosen (pressed, or come to with the arrows) is said beside the outline, with the way down to it, and what
// it rests on and what came of it elsewhere are marked where they stand. From there the outline is read again from it: what
// came of it (down), or what it rests on, across topics (up). One file, importing no other page, as the drawing is.

import { api, button, empty, h, keys, main, message, pageHead, replace, select, title } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from './i18n';
import { editButton } from './lib/kg-edit';
import { kindWord, standing, STANDINGS, stateWord } from './lib/kg-words';
import type { Standing } from './lib/kg-words';
import { handbookTabs } from './lib/navigation';
import { nodeSays } from './lib/kg-node';

const hb = api('/handbook/api/v1');

interface Row { id: string; depth: number; name: string; type: string; state: string; head: string; also: string[]; outside: string[]; below: number; seen: boolean; finished: boolean }
/** A line of the outline: a statement, or the head of a kind (no row). `key`: where it stands (a statement met twice is two lines). */
interface Line { key: string; row: Row | null; kind: string; level: number; parent: Line | null; kids: Line[]; code: string; says: string; how: Standing }

/** What a statement is called in its topic: its short name, and the title it was given after it ("E62 자리로 배치하는 …"). */
function named(r: Row): [code: string, given: string] {
  const [first, ...rest] = r.name.split(' ');
  return /^(\S+\/)?[A-Z]+\d+$/.test(first) ? [first, rest.join(' ')] : ['', r.name];
}

/** The rows as lines under one another; the top ones by their kind when there are several. */
function linesOf(rows: Row[], byKind: boolean): Line[] {
  const top: Line[] = [], path: Line[] = [];
  for (const r of rows) {
    const [code, given] = named(r), parent = r.depth ? path[r.depth - 1] ?? null : null;
    const line: Line = { key: `${parent?.key ?? ''}/${r.id}`, row: r, kind: r.type, level: r.depth, parent, kids: [], code, says: given || r.head.replace(/^["“'‘]+/, '') || code, how: standing(r.state, r.finished) };
    (parent ? parent.kids : top).push(line);
    path[r.depth] = line; path.length = r.depth + 1;
  }
  const kinds = [...new Set(top.map(l => l.kind))];
  if (!byKind || kinds.length < 2) return top;
  const deeper = (l: Line): void => { l.level++; l.kids.forEach(deeper); };
  const first = Object.keys(STANDINGS);  // what is open stands first in its kind, as it stands inmost on the drawing
  return kinds.map(kind => {
    const head: Line = { key: `kind:${kind}`, row: null, kind, level: 0, parent: null, kids: top.filter(l => l.kind === kind).sort((a, b) => first.indexOf(a.how) - first.indexOf(b.how)), code: '', says: kindWord(kind), how: 'open' };
    for (const l of head.kids) { l.parent = head; deeper(l); }
    return head;
  });
}
const every = (ls: Line[]): Line[] => ls.flatMap(l => [l, ...every(l.kids)]);

export async function tree(): Promise<void> {
  title(t('지식 트리'));
  const side = h('aside', { class: 'kg-side', 'aria-live': 'polite' });
  const where = h('div', { class: 'kg-where' });
  const body = h('div', { class: 'kg-rows workspace', role: 'tree', 'aria-label': t('지식 트리') });
  const bar = h('div', { class: 'kg-bar' }), legend = h('div', { class: 'kg-legend toggles', role: 'group', 'aria-label': t('보일 것') });
  const stage = h('div', { class: 'kg-stage kg-outline' }, where, body);
  replace(main(), pageHead(t('트리'), undefined, handbookTabs()), bar, legend, h('div', { class: 'kg' }, stage, side));

  const seen = await hb.get('/graph');
  const topics = (seen.nodes as Json[]).filter(n => n.type === 'entry')
    .sort((a, b) => String(a.title).localeCompare(String(b.title)));
  if (!topics.length) { replace(main(), pageHead(t('트리'), undefined, handbookTabs()), empty(t('아직 그릴 것이 없습니다. 주제를 만들면 여기에 보입니다.'))); return; }

  const q = new URLSearchParams(location.search);
  let root = q.get('id') || topics[0].id, dir = q.get('dir') === 'up' ? 'up' : 'down';
  let topic = topics.some(x => x.id === root) ? root : q.get('topic') || '';
  let lines: Line[] = [], shown = new Set<Standing>(), words = '', chosen: Line | null = null;
  const open = new Set<string>();  // the lines opened, by key

  const pick = select('topic', topics.map(x => [x.id, `${String(x.title).split(' · ')[0]} (${x.n ?? 0})`] as [string, string]),
    topic || topics[0].id, async v => { topic = v; await go(v, 'down'); });
  pick.setAttribute('aria-label', t('주제'));
  const find = h('input', { type: 'search', class: 'kg-find', placeholder: t('줄에서 찾기'), 'aria-label': t('줄에서 찾기'), autocomplete: 'off', oninput: () => { words = find.value.trim().toLowerCase(); draw(); } });
  const all = (on: boolean) => (): void => { open.clear(); for (const l of every(lines)) if (l.kids.length && (on || !l.row)) open.add(l.key); draw(); };
  replace(bar, pick, find, h('span', { class: 'kg-keys' }, button(t('모두 펼치기'), all(true), 'link'), button(t('모두 접기'), all(false), 'link')));

  // ── what is seen ──
  /** The lines to draw: those shown and asked for, each under all it stands under. */
  function visible(): Line[] {
    const said = (l: Line): boolean => !words || `${l.code} ${l.says} ${l.row?.head ?? ''}`.toLowerCase().includes(words);
    const keep = new Map<Line, boolean>();
    const kept = (l: Line): boolean => {
      const below = l.kids.map(kept).some(Boolean), me = !!l.row && shown.has(l.how) && said(l);
      keep.set(l, below || me);
      return below || me;
    };
    lines.forEach(kept);
    const out: Line[] = [];
    const walk = (l: Line): void => { if (!keep.get(l)) return; out.push(l); if (words || open.has(l.key)) l.kids.forEach(walk); };
    lines.forEach(walk);
    return out;
  }
  /** The words looked for, marked where a line says them. */
  function saying(s: string): (string | HTMLElement)[] {
    const at = words ? s.toLowerCase().indexOf(words) : -1;
    return at < 0 ? [s] : [s.slice(0, at), h('mark', null, s.slice(at, at + words.length)), s.slice(at + words.length)];
  }

  function draw(focus = false): void {
    const now = visible();
    const row = chosen?.row, rests = new Set(row ? [...(chosen!.parent?.row ? [chosen!.parent.row.name] : []), ...row.also] : []);
    const nears = now.includes(chosen!) ? chosen : now[0];  // Tab comes to one line: the chosen one, else the first
    replace(body, now.length ? now.map(l => {
      const kids = l.kids.length, opened = kids > 0 && (!!words || open.has(l.key)), r = l.row;
      const near = r && row && r !== row && (rests.has(r.name) ? t('근거') : (r.also.includes(row.name) || l.parent?.row === row) ? t('나온 것') : '');
      const live = !r && l.kids.filter(x => x.how === 'open').length;
      return h('div', { class: `kg-line${r ? '' : ' kg-kind-head'}${l === chosen ? ' sel' : ''}${near ? ' near' : ''}${l.how === 'over' ? ' over' : ''}`, role: 'treeitem', 'data-id': r?.id, 'data-key': l.key, style: `--level: ${l.level}`,
                        'aria-level': l.level + 1, 'aria-expanded': kids ? String(opened) : undefined, 'aria-selected': String(l === chosen), tabindex: l === nears ? 0 : -1, title: r ? l.says : undefined },
        h('span', { class: `kg-twist${kids ? opened ? ' open' : '' : ' leaf'}`, 'aria-hidden': 'true' }),
        r && h('span', { class: `kg-dot ${l.how}`, 'aria-hidden': 'true' }),
        r && l.parent?.row ? h('span', { class: 'kg-kind' }, kindWord(l.kind)) : null,
        h('span', { class: 'kg-said' }, saying(l.says)),
        kids > 0 && h('span', { class: 'kg-n', title: r ? t('여기서 나온 것 {n}개', { n: kids }) : undefined }, String(kids)),
        live ? h('span', { class: 'kg-n live' }, t('열림 {n}', { n: live })) : null,
        r && r.seen && h('span', { class: 'muted small' }, t('(위에 나옴)')),
        r && r.below > 0 && h('span', { class: 'muted small' }, t('… 아래 {n}개', { n: r.below })),
        h('span', { class: 'kg-end' }, near && h('span', { class: 'kg-near' }, near), r && h('span', { class: 'kg-state' }, stateWord(r.state)), l.code && h('code', null, saying(l.code))));
    }) : empty(words ? t('그런 줄이 없습니다.') : t('이 아래에는 아무것도 없습니다.')));
    body.dataset.rows = String(now.length);
    if (focus) at(chosen)?.focus({ preventScroll: true });
  }
  const at = (l: Line | null): HTMLElement | null => l && body.querySelector<HTMLElement>(`[data-key="${CSS.escape(l.key)}"]`);
  const lineOf = (el: Element | null): Line | undefined => { const k = (el?.closest('[data-key]') as HTMLElement | null)?.dataset.key; return k === undefined ? undefined : every(lines).find(l => l.key === k); };

  /** The legend is the switch: each way of standing, how many stand so, shown or put away. */
  function drawLegend(): void {
    const of = every(lines).filter(l => l.row && !l.row.seen);
    replace(legend, (Object.keys(STANDINGS) as Standing[]).map(s => {
      const n = of.filter(l => l.how === s).length;
      return n > 0 && h('button', { type: 'button', class: 'kg-show', 'aria-pressed': String(shown.has(s)), onclick: () => { if (shown.has(s)) shown.delete(s); else shown.add(s); drawLegend(); draw(); } },
        h('span', { class: `kg-dot ${s}`, 'aria-hidden': 'true' }), h('span', { class: 'kg-show-word' }, STANDINGS[s]()), h('span', { class: 'kg-n' }, String(n)));
    }));
  }

  // ── reading ──
  /** The outline read again from `id`: down or up; kept in the address, so a reload or a link reads the same. */
  async function go(id: string, to: string): Promise<void> {
    const same = id === root && to === dir && lines.length > 0;  // read again after an edit: as it stood
    root = id; dir = to;
    const params = new URLSearchParams({ id, dir });
    if (topic && topic !== id) params.set('topic', topic);
    history.replaceState(history.state, '', `${location.pathname}?${params}`);
    if (!same) replace(body, empty(t('읽는 중…')));
    try {
      const got = await hb.get(`/tree?${new URLSearchParams({ id, dir, ...(topic && dir === 'down' ? { entry: topic } : {}) })}`);
      lines = linesOf(got.rows, dir === 'down');
      const whole = got.root.id === topic || !topic;
      where.hidden = whole && !got.cut;
      replace(where, !whole && button(t('주제로'), () => go(topic, 'down'), 'link back-to'),
        !whole && h('span', { class: 'kg-from' }, dir === 'up' ? t('「{title}」의 근거를 거슬러', { title: got.root.title }) : t('「{title}」에서 나온 것', { title: got.root.title })),
        got.cut > 0 && h('span', { class: 'muted small' }, t('{n}줄 더 있음', { n: got.cut })));
      if (!same) {
        // what is over is put away, unless there is nothing else; a reading from one statement is short, and opened whole
        shown = new Set((Object.keys(STANDINGS) as Standing[]).filter(s => s !== 'over' || !whole));
        if (!every(lines).some(l => l.row && shown.has(l.how))) shown.add('over');
        open.clear();
        for (const l of every(lines)) if (l.kids.length && (!l.row || !whole)) open.add(l.key);
        chosen = null; words = find.value = '';
        void tell(null);
        stage.scrollTop = 0;
      }
      drawLegend(); draw();
    } catch (e) {
      replace(body, h('p', null, message(e)));
    }
  }

  let asked = 0;
  /** Say a line beside the outline: the way down to it, what it says and how it is known, and the ways to read on from it. */
  async function tell(l: Line | null): Promise<void> {
    const turn = ++asked;
    if (!l?.row) { replace(side, empty(t('줄을 누르면 여기에 내용이 보입니다.'))); return; }
    const up: Line[] = [];
    for (let p = l.parent; p; p = p.parent) up.unshift(p);
    const r = l.row;
    try {
      const one = await hb.get(`/node?id=${encodeURIComponent(r.id)}`);
      if (turn !== asked) return;  // another line was come to meanwhile
      replace(side,
        up.length > 0 && h('nav', { class: 'kg-path', 'aria-label': t('여기까지') }, up.map(p => [p.row ? button(p.code || p.says, () => choose(p, true), 'link') : h('span', null, p.says), h('span', { 'aria-hidden': 'true' }, '›')])),
        nodeSays(one),
        h('div', { class: 'actions' },
          button(t('여기서 나온 것만'), () => go(r.id, 'down'), 'secondary'),
          button(t('근거를 거슬러'), () => go(r.id, 'up'), 'secondary'),
          editButton(one, async () => {
            await go(root, dir);
            const again = every(lines).find(x => x.key === l.key) ?? every(lines).find(x => x.row?.id === r.id);
            if (again) choose(again, true);
          })));
    } catch (e) {
      if (turn === asked) replace(side, h('p', null, message(e)));
    }
  }
  let later = 0;
  /** Choose a line; `show`: open what it stands under, and bring it into sight. It is said once the arrows come to rest. */
  function choose(l: Line | null, show = false, rest = 0): void {
    chosen = l;
    if (l && show) for (let p = l.parent; p; p = p.parent) open.add(p.key);
    if (l && show && !shown.has(l.how)) { shown.add(l.how); drawLegend(); }
    draw(!!l);
    at(l)?.scrollIntoView({ block: 'nearest' });
    clearTimeout(later);
    if (rest) later = window.setTimeout(() => void tell(l), rest); else void tell(l);
  }
  const toggle = (l: Line, on = !open.has(l.key)): void => { if (on) open.add(l.key); else open.delete(l.key); draw(document.activeElement?.closest('.kg-rows') === body); };

  body.addEventListener('click', ev => {
    const l = lineOf(ev.target as Element);
    if (!l) return;
    if ((ev.target as Element).closest('.kg-twist') || !l.row) { chosen = l.row ? chosen : l; toggle(l); return; }
    const first = l.row.seen && every(lines).find(x => x.row?.id === l.row!.id && !x.row.seen);
    if (first) { choose(first, true); return; }  // said once above: there
    if (l.kids.length && l !== chosen) open.add(l.key); else if (l === chosen && l.kids.length) toggle(l);
    choose(l);
  });
  body.addEventListener('keydown', ev => {
    if (ev.altKey || ev.ctrlKey || ev.metaKey) return;
    const l = lineOf(ev.target as Element), now = visible(), i = l ? now.indexOf(l) : -1;
    if (!l || i < 0) return;
    const to = (x: Line | undefined): void => { if (x) choose(x, false, 160); };
    const opened = open.has(l.key) || !!words;
    const by: Record<string, () => void> = {
      ArrowDown: () => to(now[i + 1]), ArrowUp: () => to(now[i - 1]), Home: () => to(now[0]), End: () => to(now[now.length - 1]),
      ArrowRight: () => { if (l.kids.length && !opened) toggle(l, true); else if (l.kids.length) to(now[i + 1]); },
      ArrowLeft: () => { if (l.kids.length && opened && !words) toggle(l, false); else to(l.parent ?? undefined); },
      Enter: () => { if (l.kids.length) toggle(l); choose(l); }, ' ': () => { if (l.kids.length) toggle(l); },
    };
    const act = by[ev.key];
    if (act) { ev.preventDefault(); ev.stopPropagation(); act(); }
  });

  // the outline is as tall as the window leaves it, and scrolls inside: what is said stays beside it
  const fit = (): void => { stage.style.setProperty('--room', `${Math.max(280, Math.floor(window.innerHeight - stage.getBoundingClientRect().top - scrollY - 24))}px`); };
  addEventListener('resize', fit);

  keys([{ key: '/', label: t('줄에서 찾기'), run: () => find.focus() }, { key: 'Escape', label: t('선택 풀기'), run: () => { if (words) { words = find.value = ''; draw(); } else choose(null); } }]);
  await go(root, dir);
  fit();
}
