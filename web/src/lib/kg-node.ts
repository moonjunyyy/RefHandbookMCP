// What a node of the knowledge graph says, beside the drawing and beside the tree alike (pages/graph.ts, pages/tree.ts):
// its words and how it is known, and its links — each number of them opens the nodes it counts, each a link to read the
// tree from there (site-frame U56).

import { h, link } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { t } from '../i18n/refhandbook';
import { kindWord, linkWord, stateWord } from './kg-words';
import { jobRef, withJobs } from './refs';

/** A linked node: a topic or a statement is read from in the tree, a job by its output; the rest say their names. */
function named(x: Json): Child {
  if (x.reads) return link(`/handbook/tree?id=${encodeURIComponent(x.id)}`, x.title);
  return x.type === 'job' ? jobRef(x.id, x.title) : x.title;
}

/** The links one way: how many of each type, opening into the nodes; what a statement rests on first. */
function links(count: Record<string, number>, list: Json[], way: 'out' | 'in'): Child {
  const types = Object.entries(count).sort(([a], [b]) => Number(b === 'basis') - Number(a === 'basis'));
  return types.length ? types.map(([type, n]) => {
    const some = list.filter(x => x.link === type);
    return some.length ? h('details', { class: 'kg-linked' }, h('summary', null, `${linkWord(type, way)} ${n}`),
      h('ul', { class: 'plain' }, some.map(x => h('li', null, named(x))), n > some.length && h('li', { class: 'muted' }, t('{n}개 더', { n: n - some.length }))))
      : h('span', null, `${linkWord(type, way)} ${n} `);
  }) : '—';
}

export function nodeSays(one: Json, ...more: Child[]): Child[] {
  return [
    h('h2', null, one.title),
    h('p', { class: 'kg-meta' }, [kindWord(one.type), one.state && stateWord(one.state), one.name].filter(Boolean).join(' · '), more),
    one.content && one.content !== one.title && h('pre', { class: 'kg-text' }, withJobs(one.content), one.cut && ' …'),
    one.evidence && h('details', { class: 'kg-linked' }, h('summary', null, t('근거')), h('pre', { class: 'kg-text' }, withJobs(one.evidence))),
    h('dl', { class: 'kg-links' }, h('dt', null, t('나가는 연결')), h('dd', null, links(one.out, one.leaves ?? [], 'out')),
      h('dt', null, t('들어오는 연결')), h('dd', null, links(one.in, one.reaches ?? [], 'in'))),
  ];
}
