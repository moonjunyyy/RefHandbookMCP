// A post an administrator blocks (docs/blocking.md; the service's side is portal/blocks.py): the question they are asked before
// they do, and what its writer reads. What it is for and how long it may last are the service's to say (Blocks).

import { act, dialog, form, h, help, meta, section, values, when } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from './i18n';

/** What a block is made of. `open`: it may stand until an administrator ends it. */
export interface Blocks { kinds: { id: string; title: string; open: boolean }[]; days: number; text: number; guide: string }
/** One that stands. `until`: 0, no end; `by`: for the administrators alone. */
export interface Block { kind: string; title: string; why: string; at: number; until: number; answer?: string | null; answered?: number | null; by?: string }

/** What falls under each, where the site says it to all; `at`: '' where it does not. */
const guide = (at: string): HTMLElement | '' => at && h('a', { href: at, target: '_blank', rel: 'noopener' }, t('무엇이 해당하는지 보기'));

/** Until when, in words. */
export const until = (b: Block): string => (b.until ? t('{day}까지', { day: when(b.until) }) : t('관리자가 풀 때까지'));

/** What an administrator says of a block before it stands; null: not after all. `note`: what comes of it here. */
export async function askBlock(title: string, b: Blocks, note: string): Promise<Json | null> {
  const days = h('select', { name: 'days' }) as HTMLSelectElement;
  const kind = h('select', { name: 'kind', onchange: () => fit() }, b.kinds.map(k => h('option', { value: k.id }, k.title))) as HTMLSelectElement;
  const why = h('textarea', { name: 'why', rows: 3, required: true, maxlength: b.text }) as HTMLTextAreaElement;
  function fit(): void {
    const open = b.kinds.find(k => k.id === kind.value)?.open;
    days.replaceChildren(...[7, 14, b.days].map(n => h('option', { value: n, selected: n === b.days }, t('{n}일', { n }))), ...(open ? [h('option', { value: 0 }, t('풀 때까지'))] : []));
  }
  fit();
  const ok = await dialog(t('{title} 막기', { title }), h('div', null, h('p', null, note),
    h('label', null, t('무엇 때문에'), kind), b.guide && h('p', { class: 'small' }, guide(b.guide)),
    h('label', null, t('까닭'), help(t('올린 사람이 이대로 읽습니다. 무엇이 문제이고 어떻게 고치면 되는지 적어 주세요.')), why),
    h('label', null, t('얼마 동안'), help(t('지나면 저절로 풀립니다. 그 전에도 언제든 풀 수 있습니다.')), days)), { ok: t('막기'), danger: true });
  return ok ? { kind: kind.value, why: why.value, days: Number(days.value) } : null;
}

/** A block, for whom it concerns: for what, why, until when, and what was answered. They may answer: the last word stands. `at`: the site's words on it (guide). */
export function blockNote(b: Block, note: string, at: string, send: (text: string) => Promise<unknown>): HTMLElement {
  const el = section({ name: t('관리자가 막아 두었습니다'), about: note }, h('p', null, h('b', null, b.title), ': ', b.why),
    b.answer && h('p', null, t('남긴 답: {text}', { text: b.answer })),
    meta(until(b), b.answered && [' · ', t('{when}에 답함', { when: when(b.answered) })], at && [' · ', guide(at)]),
    form({ class: 'row' }, async (f, b_) => { await act(b_, () => send(String(values(f).text))); },
      h('input', { name: 'text', required: true, maxlength: 500, autocomplete: 'off', 'aria-label': t('관리자에게 할 말'), placeholder: t('고친 것이나 다른 생각을 관리자에게') }),
      h('button', { class: 'secondary' }, b.answer ? t('다시 답하기') : t('답하기'))));
  el.dataset.block = b.kind;
  return el;
}
