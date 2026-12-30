// What stands in the way of using the site, on the board (docs/board.md, "Reports"): one list, whoever left it — a person
// (불편 알리기, on any page), a model in its work, the service that counts what it sees fail — the open ones first, the ones
// met most before the rest. Who left one reads it and its answer; an administrator reads all, and answers.

import { act, ago, api, choice, count, dialog, empty, folds, h, meta, num, person, replace, section, tag, when } from '/auth/static/site.js';
import type { Child, Fold, Json, MenuSection } from '/auth/static/site.js';
import { n_, t } from './i18n';

const board = api('/board/api/v1');
/** The states, each its word and its mark; the first two are open. */
const STATE: Record<string, [string, string]> = { open: [n_('새 제보'), 'warn'], doing: [n_('보는 중'), ''], done: [n_('답함'), 'ok'], aside: [n_('두기로 함'), ''] };
const OPEN = ['open', 'doing'];
const PLAIN = ['open', 'done'];  // what a line of the open ones, or of the answered, is unless it says otherwise
const SOURCE: Record<string, string> = { person: n_('사람'), model: n_('모델'), service: n_('자동 집계') };
const MISSING = 'no such command in the container: ';

/** What was said; what the service counted is said in the reader's words where it has them. */
const words = (r: Json): string => r.source === 'service' && r.text.startsWith(MISSING) ? t('컨테이너에 없는 명령: {name}', { name: r.text.slice(MISSING.length) }) : r.text;

/** A line of the board (board.ts): the frame's fold, with its id in the address and what a search looks in besides the title. */
export type Line = (one: Fold & { id: string; within: string }, attrs: Record<string, unknown>) => HTMLElement;

export async function reports(host: HTMLElement, match: (text: string) => boolean, line: Line): Promise<void> {
  const d = await board.get('/reports');
  let which = 'open';
  const again = () => reports(host, match, line);
  const list = h('div');
  const draw = (): void => {
    const some = (d.reports as Json[]).filter(r => OPEN.includes(r.state) === (which === 'open') && match(`${r.text} ${r.at} ${r.answer}`.toLowerCase()));
    replace(list, some.length ? folds(some.map(r => row(r, d, line, again)))
      : empty(which === 'open' ? t('열린 제보가 없습니다.') : t('답한 제보가 없습니다.')));
  };
  draw();
  replace(host, section(t('제보'), choice([['open', [t('열린 것'), count(d.reports.filter((r: Json) => OPEN.includes(r.state)).length)]], ['done', [t('답한 것'), count(d.reports.filter((r: Json) => !OPEN.includes(r.state)).length)]]], which, v => { which = v; draw(); }, { 'aria-label': t('제보의 상태') }), list));
}

function row(r: Json, d: Json, line: Line, again: () => Promise<void>): HTMLElement {
  const settle = (state: string, answer?: string) => act(null, async () => { await board.patch(`/reports/${r.id}`, { state, answer }); await again(); });
  const answer = async (): Promise<void> => {
    const state = h('select', { name: 'state' }, Object.entries(STATE).map(([v, [label]]) => h('option', { value: v, selected: v === (r.state === 'open' ? 'done' : r.state) }, t(label))));
    const text = h('textarea', { name: 'answer', class: 'long', maxlength: d.limits.answer }, r.answer);
    if (await dialog(t('제보에 답하기'), h('div', null, h('p', { class: 'report-text' }, words(r)), h('label', null, t('상태'), state), h('label', null, t('답'), text)), { ok: t('저장') })) await settle(state.value, text.value);
  };
  const menu = (): MenuSection[] => [{ items: [
    ...(d.me.admin ? [{ label: t('답하기…'), run: answer }, { label: t('보는 중으로'), run: () => settle('doing'), disabled: r.state === 'doing' }] : []),
    { label: d.me.admin ? t('지우기') : t('거두기'), danger: true, run: () => act(null, async () => { await board.del(`/reports/${r.id}`); await again(); }) } ] }];
  const [label, kind] = STATE[r.state] ?? [r.state, ''];
  const [title, ...rest] = words(r).split('\n');
  const met = d.me.admin && r.people > 1 ? t('{people}명이 {n}번', { people: num(r.people), n: num(r.n) }) : t('{n}번', { n: num(r.n) });
  const body = (): Child[] => [
    rest.join('').trim() && h('p', { class: 'report-text' }, rest.join('\n').trim()),
    r.answer && h('p', { class: 'report-answer' }, r.answer),
    meta(t(SOURCE[r.source] ?? r.source), r.at && [' · ', h('code', null, r.at)], ' · ', when(r.last),
      d.me.admin && r.by.length > 0 && [' · ', r.by.map((u: string, i: number) => [i ? ', ' : '', person(u)])])];
  return line({ id: r.id, title, within: `${words(r)} ${r.answer}`, marks: !PLAIN.includes(r.state) && tag(t(label), kind), body, menu,
                aside: [r.n > 1 && met, t(SOURCE[r.source] ?? r.source), ago(r.last * 1000)].filter(Boolean).join(' · ') },
              { class: 'report', 'data-report': r.id, 'data-state': r.state });
}
