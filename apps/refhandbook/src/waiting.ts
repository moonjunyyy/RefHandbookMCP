// What waits for the person's word, where they are anyway: on the page of today (parts.ts) and in a cell of the main page
// (widgets.ts). What a model wants to do in the apps and what it asked are answered here; what takes more reading — a wider
// permission, a rule, a run with its keys and limits — is a line that leads to the approvals. It is read over /agents/api, and
// the word is given over /approvals/api, which asks a remembered device for the password first (docs/agents.md §9): what was
// typed until then is kept by the tab.

import { act, agents, api, button, dialog, h, link, replace, tag, when } from '/auth/static/site.js';
import type { Child, DayContext, Json } from '/auth/static/site.js';
import { t } from './i18n';
import { actWaits } from './acts';
import { kindWord } from './lib/records';

const channel = api('/approvals/api/v1');
const FEW = 1;  // of what a model asked, those that stand open over a day: the rest are a press away
const draft = (id: number): string => `ask:${id}`;
const typed = { get: (id: number): string => { try { return sessionStorage.getItem(draft(id)) ?? ''; } catch { return ''; } },
                put: (id: number, v: string): void => { try { if (v) sessionStorage.setItem(draft(id), v); else sessionStorage.removeItem(draft(id)); } catch { /* storage may be off */ } } };

export interface Ask { id: number; text: string; asked: number }

/** What a model asked, each with a box for the answer: the first `open` of them stand, the rest are folded. `redo` draws what is left. */
export function asked(asks: Ask[], redo: () => Promise<unknown>, open = asks.length): Child {
  const settle = async (ids: number[], answer: string, b: HTMLButtonElement | null): Promise<void> => {
    if (!await act(b, async () => { await channel.post('/asks', { ids, answer }); return true; })) return;
    ids.forEach(id => typed.put(id, ''));
    await redo();
  };
  const one = (x: Ask): HTMLElement => {
    const say = h('textarea', { name: 'answer', rows: 1, maxlength: 2000, 'aria-label': t('답'), placeholder: t('답을 적으면 물어본 대화로 갑니다'), oninput: () => typed.put(x.id, say.value) }, typed.get(x.id));
    return h('div', { class: 'item asked', 'data-ask': x.id }, h('div', { class: 'item-head' }, h('b', null, t('모델이 물어본 것')), h('span', { class: 'muted small' }, when(x.asked))),
      h('p', { class: 'asked-text' }, x.text), h('div', { class: 'asked-say' }, say,
        button(t('답하기'), async b => { if (say.value.trim()) await settle([x.id], say.value.trim(), b); else say.focus(); }),
        button(t('치우기'), b => settle([x.id], '', b), 'secondary')));
  };
  const all = async (b: HTMLButtonElement): Promise<void> => {
    if (await dialog(t('물어본 것 치우기'), h('p', null, t('{n}개를 답 없이 치웁니다. 모델에게는 알리지 않습니다.', { n: asks.length })), { ok: t('모두 치우기') })) await settle(asks.map(x => x.id), '', b);
  };
  return [asks.slice(0, open).map(one),
    asks.length > open && h('details', { class: 'asked-more' }, h('summary', null, t('물어본 것 {n}개 더', { n: asks.length - open })), asks.slice(open).map(one)),
    asks.length > 1 && h('p', { class: 'actions' }, button(t('물어본 것 모두 치우기…'), all, 'link'))];
}

/** Draw what waits into `host`; nothing where nothing does, but `none` when it is said. */
export async function waiting(host: HTMLElement, d: Pick<DayContext, 'says' | 'small'>, none: Child = null): Promise<() => Promise<unknown>> {
  const draw = async (): Promise<void> => {
    const w = await agents.get('/waiting'), asks = w.asks as Ask[];
    const others: [string, string, Child][] = [
      ...w.runs.map((r: Json): [string, string, Child] => [`/approvals/runs/${encodeURIComponent(r.id)}`, r.title || r.id, t('모델이 요청한 실행')]),
      ...w.grants.map((g: Json): [string, string, Child] => ['/approvals', `${kindWord(g.kind)} ${g.name}`, t('넓어지는 권한')]),
      ...w.rules.map((r: Json): [string, string, Child] => ['/approvals', r.message || r.id, t('제안된 규칙')])];
    const n = w.acts.length + asks.length + others.length;
    d.says(n ? [{ n, label: t('기다리는 것'), tone: 'warn' }] : []);
    if (!n) { replace(host, none); return; }
    replace(host,
      !d.small && h('div', { class: 'day-head' }, h('h2', null, t('답을 기다리는 것 {n}개', { n })), h('span', { class: 'day-more small' }, link('/approvals', t('승인에서 보기')))),
      w.acts.map(actWaits),
      asked(asks, draw, FEW),
      others.length > 0 && h('ul', { class: 'waits-more' }, others.map(([to, name, what]) => h('li', null, link(to, name), ' ', tag(what)))));
  };
  await draw();
  return draw;
}
