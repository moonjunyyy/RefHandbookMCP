// What stands in the way of using the site, on the board (docs/board.md, "Reports"): one list, whoever left it — a person
// (불편 알리기, on any page), a model in its work, the service that counts what it sees fail — the open ones first, the ones
// met most before the rest. Who left one reads it and its answer; an administrator reads all, and answers.

import { act, api, choice, dialog, empty, h, menuButton, num, replace, section, tag, when } from '/auth/static/site.js';
import type { Json, MenuSection } from '/auth/static/site.js';
import { n_, t } from '../lib/i18n';
import { userRef } from '../lib/refs';

const board = api('/board/api/v1');
/** The states, each its word and its mark; the first two are open. */
const STATE: Record<string, [string, string]> = { open: [n_('새 제보'), 'warn'], doing: [n_('보는 중'), ''], done: [n_('답함'), 'ok'], aside: [n_('두기로 함'), ''] };
const OPEN = ['open', 'doing'];
const SOURCE: Record<string, string> = { person: n_('사람'), model: n_('모델'), service: n_('자동 집계') };
const MISSING = 'no such command in the container: ';

/** What was said; what the service counted is said in the reader's words where it has them. */
const words = (r: Json): string => r.source === 'service' && r.text.startsWith(MISSING) ? t('컨테이너에 없는 명령: {name}', { name: r.text.slice(MISSING.length) }) : r.text;

export async function reports(host: HTMLElement, match: (text: string) => boolean): Promise<void> {
  const d = await board.get('/reports');
  let which = 'open';
  const again = () => reports(host, match);
  const list = h('div');
  const draw = (): void => {
    const some = (d.reports as Json[]).filter(r => OPEN.includes(r.state) === (which === 'open') && match(`${r.text} ${r.at} ${r.answer}`.toLowerCase()));
    replace(list, some.length ? h('div', { class: 'reports' }, some.map(r => row(r, d, again)))
      : empty(which === 'open' ? t('열린 제보가 없습니다.') : t('답한 제보가 없습니다.')));
  };
  draw();
  replace(host, section(t('제보'), choice([['open', t('열린 것')], ['done', t('답한 것')]], which, v => { which = v; draw(); }, { 'aria-label': t('제보의 상태') }), list));
}

function row(r: Json, d: Json, again: () => Promise<void>): HTMLElement {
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
  return h('article', { class: 'report', 'data-report': r.id, 'data-state': r.state },
    h('div', { class: 'item-head' }, tag(t(label), kind), h('span', { class: 'muted small' }, t(SOURCE[r.source] ?? r.source)),
      r.n > 1 && h('span', { class: 'small' }, d.me.admin && r.people > 1 ? t('{people}명이 {n}번', { people: num(r.people), n: num(r.n) }) : t('{n}번', { n: num(r.n) })),
      r.at && h('code', { class: 'small' }, r.at), h('span', { class: 'muted small' }, when(r.last)),
      d.me.admin && r.by.length > 0 && h('span', { class: 'small' }, r.by.map((u: string, i: number) => [i ? ', ' : '', userRef(u)])),
      menuButton(menu, t('제보 메뉴'))),
    h('p', { class: 'report-text' }, words(r)),
    r.answer && h('p', { class: 'report-answer' }, r.answer));
}
