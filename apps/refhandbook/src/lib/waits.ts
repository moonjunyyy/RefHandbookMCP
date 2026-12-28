// What the approvals' pages share: their views, and a thing that waits with the answers to it.

import { button, h, replace, tag } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { t } from '../i18n';

export const VIEWS = (): { href: string; label: string }[] => [
  { href: '/approvals', label: t('기다리는 것') }, { href: '/approvals/apps', label: t('앱 맡기기') }, { href: '/approvals/records', label: t('기능 기록') }];

/** One thing that waits: what it is and what deciding it does, and the answers. Decided, it says so where it stood. `more`: a
 * third answer beside yes and no, which is a yes to more than this one. */
export function waits(head: Child, body: Child, yes: string, decide: (approve: boolean) => Promise<Json>, more?: { label: string; first: () => Promise<unknown> }): HTMLElement {
  const acts = h('div', { class: 'actions' });
  const el = h('div', { class: 'item' }, h('div', { class: 'item-head' }, head), body, acts);
  const answer = (approve: boolean, first?: () => Promise<unknown>) => async () => {
    await first?.();
    const d = await decide(approve);
    replace(acts, tag(approve ? t('승인함') : t('거절함'), approve ? 'ok' : ''), typeof d?.told === 'string' && h('span', { class: 'small' }, d.told));
    el.classList.add('decided');
  };
  replace(acts, button(yes, answer(true)), more && button(more.label, answer(true, more.first), 'secondary'), button(t('거절'), answer(false), 'secondary'));
  return el;
}
