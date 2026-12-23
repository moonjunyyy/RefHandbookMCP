// The knowledge graph read as a tree (/handbook/tree; refhandbook/entry_api.tree_rows; docs/entry-graph.md). The store
// stays a graph: each node is put under the first node of its topic it rests on, and what else it rests on is written
// on its line (+ in the topic, ↗ in another). A topic is chosen; a node pressed is said beside the tree, and from there
// the tree is read again from it — down (what rests on it) or up (what it rests on, across topics), and what it says
// is edited there (lib/kg-edit.ts). One file, importing no other page, as the drawing is.

import { api, button, empty, h, keys, main, message, pageHead, replace, select, tag, title, toggle } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from '../lib/i18n';
import { editButton } from '../lib/kg-edit';
import { handbookTabs } from '../lib/navigation';

const hb = api('/handbook/api/v1');

/** A state's tag: settled, open, or withdrawn (finished ones are dimmed on their line instead). */
const KIND: Record<string, string> = {
  done: 'ok', established: 'ok', true: 'ok', confirmed: 'ok', on: 'ok', answered: 'ok', mandatory: 'ok',
  active: 'warn', open: 'warn', proposed: 'warn', queued: 'warn', running: 'warn', blocked: 'warn', question: 'warn',
  refuted: 'bad', false: 'bad', stale: 'bad',
};

export async function tree(): Promise<void> {
  title(t('지식 트리'));
  const side = h('aside', { class: 'kg-side', 'aria-live': 'polite' });
  const where = h('p', { class: 'kg-meta' });
  const body = h('div', { class: 'kg-rows' });
  const bar = h('div', { class: 'kg-bar' });
  replace(main(), pageHead(t('지식 그래프'), undefined, handbookTabs()), bar,
    h('div', { class: 'kg' }, h('div', { class: 'kg-stage kg-outline' }, where, body), side));

  const seen = await hb.get('/graph');
  const topics = (seen.nodes as Json[]).filter(n => n.type === 'entry')
    .sort((a, b) => String(a.title).localeCompare(String(b.title)));
  if (!topics.length) { replace(main(), pageHead(t('지식 그래프'), undefined, handbookTabs()), empty(t('아직 그릴 것이 없습니다. 주제를 만들면 여기에 보입니다.'))); return; }

  const q = new URLSearchParams(location.search);
  let root = q.get('id') || topics[0].id, dir = q.get('dir') === 'up' ? 'up' : 'down', live = q.get('live') === '1';
  let topic = topics.some(x => x.id === root) ? root : q.get('topic') || '';
  let chosen: HTMLElement | null = null;

  const pick = select('topic', topics.map(x => [x.id, `${String(x.title).split(' · ')[0]} (${x.n ?? 0})`] as [string, string]),
    topic || topics[0].id, async v => { topic = v; await go(v, 'down'); });
  pick.setAttribute('aria-label', t('주제'));
  replace(bar, pick, toggle(t('열린 것만'), live, async on => { live = on; await go(root, dir); }));

  /** The rows as nested lists: a row with rows under it opens and closes; the first level is open. */
  function build(rows: Json[]): HTMLElement {
    const top = h('ul', { class: 'tree' });
    const stack: HTMLElement[] = [top];
    rows.forEach((r, i) => {
      const under = i + 1 < rows.length && rows[i + 1].depth > r.depth;
      const marks = [
        r.also.length > 0 && h('span', { class: 'muted small', title: t('같은 주제에서 더 기대는 것') }, ` +${r.also.join(', ')}`),
        r.outside.length > 0 && h('span', { class: 'muted small', title: t('다른 주제에서 기대는 것') }, ` ↗ ${r.outside.join(', ')}`),
        r.seen && h('span', { class: 'muted small' }, ` ${t('(위에 나옴)')}`),
        r.below > 0 && h('span', { class: 'muted small' }, ` ${t('… 아래 {n}개', { n: r.below })}`),
      ];
      const line = [h('b', null, r.name), ' ', tag(r.state, KIND[r.state] ?? ''), ' ', h('span', { class: 'muted small' }, r.type), ' ', r.head, ...marks];
      let li: HTMLElement;
      if (under) {
        const summary = h('summary', { class: r.finished ? 'done' : '', 'data-id': r.id }, ...line);
        summary.addEventListener('click', () => void choose(r, summary));
        const details = h('details', null, summary, h('ul', { class: 'tree' }));
        (details as HTMLDetailsElement).open = r.depth < 1;
        li = h('li', null, details);
      } else {
        const row = h('button', { type: 'button', class: `kg-row${r.finished ? ' done' : ''}`, 'data-id': r.id }, ...line);
        row.addEventListener('click', () => void choose(r, row));
        li = h('li', null, row);
      }
      stack.length = r.depth + 1;
      stack[r.depth].appendChild(li);
      if (under) stack[r.depth + 1] = li.querySelector('ul') as HTMLElement;
    });
    return top;
  }

  /** The tree read again from `id`: down or up; kept in the address, so a reload or a link reads the same. */
  async function go(id: string, to: string): Promise<void> {
    root = id; dir = to;
    const params = new URLSearchParams({ id, dir });
    if (live) params.set('live', '1');
    if (topic && topic !== id) params.set('topic', topic);
    history.replaceState(null, '', `${location.pathname}?${params}`);
    replace(body, empty(t('읽는 중…')));
    try {
      const got = await hb.get(`/tree?${new URLSearchParams({ id, dir, ...(live ? { live: '1' } : {}), ...(topic && dir === 'down' ? { entry: topic } : {}) })}`);
      const back = got.root.id !== topic && topic ? button(t('주제로'), () => go(topic, 'down'), 'link') : null;
      replace(where, got.root.title, ' · ', dir === 'up' ? t('이것이 기대는 것') : t('이것에 기대는 것'),
        ' · ', t('{n}줄', { n: got.rows.length }), got.cut ? ` · ${t('{n}줄 더 있음', { n: got.cut })}` : '', back && ' · ', back);
      replace(body, got.rows.length ? build(got.rows) : empty(t('이 아래에는 아무것도 없습니다.')));
      body.dataset.rows = String(got.rows.length);
    } catch (e) {
      replace(body, h('p', null, message(e)));
    }
  }

  /** The first line of the tree that is the node `id`, opened to be seen (after an edit the tree is read again). */
  function line(id: string): HTMLElement | undefined {
    const el = body.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"]`);
    for (let d = el?.parentElement?.closest('details'); d; d = d.parentElement?.closest('details')) (d as HTMLDetailsElement).open = true;
    return el ?? undefined;
  }

  /** A node pressed: it is said beside the tree, with the two ways to read the tree again from it. */
  async function choose(r: Json | null, el?: HTMLElement): Promise<void> {
    chosen?.classList.remove('sel');
    chosen = el ?? null;
    chosen?.classList.add('sel');
    if (!r) { replace(side, empty(t('노드를 누르면 여기에 내용이 보입니다'))); return; }
    try {
      const one = await hb.get(`/node?id=${encodeURIComponent(r.id)}`);
      const count = (o: Record<string, number>) => Object.entries(o).map(([k, v]) => `${k} ${v}`).join(' · ') || '—';
      replace(side,
        h('h2', null, one.title),
        h('p', { class: 'kg-meta' }, [one.type, one.state, one.name].filter(Boolean).join(' · ')),
        one.content && one.content !== one.title ? h('pre', { class: 'kg-text' }, one.content + (one.cut ? ' …' : '')) : false,
        h('dl', { class: 'kg-links' }, h('dt', null, t('나가는 연결')), h('dd', null, count(one.out)), h('dt', null, t('들어오는 연결')), h('dd', null, count(one.in))),
        h('div', { class: 'actions' },
          button(t('이것에 기대는 것'), () => go(r.id, 'down'), 'secondary'),
          button(t('이것이 기대는 것'), () => go(r.id, 'up'), 'secondary'),
          editButton(one, async () => { await go(root, dir); await choose(r, line(r.id)); })));
    } catch (e) {
      replace(side, h('p', null, message(e)));
    }
  }

  keys([{ key: 'Escape', label: t('선택 풀기'), run: () => choose(null) }]);
  void choose(null);
  await go(root, dir);
}
