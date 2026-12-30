// Phrases, as many as one likes in one field: each becomes a piece of it with Enter or a comma, and a list that is pasted becomes
// all of its lines. They are kept as the service has them, a line each (portal/mailrules.py `phrases`).

import { h, replace } from '/auth/static/site.js';
import type { Filling } from '/apps/site/shared/1/conditions.js';
import { t } from './i18n';

const LONGEST = 100, MOST = 50;  // as the service takes them (portal/mailrules.py)
export const cut = (text: string): string[] => [...new Set(text.split(/[\n\r,]/).map(x => x.replace(/\s+/g, ' ').trim().slice(0, LONGEST)).filter(Boolean))];

export function phrases(o: Filling): HTMLElement {
  let all = String(o.now ?? '').split('\n').filter(Boolean);
  const chips = h('span', { class: 'phrases-in' });
  const input = h('input', { type: 'text', 'aria-label': t('{name}: 문구 더하기', { name: o.label }), maxlength: 2000, autocomplete: 'off', autocapitalize: 'off', enterkeyhint: 'done' });
  const el = h('div', { class: 'phrases' }, chips, input);
  const draw = (): void => {
    replace(chips, all.map(p => h('button', { type: 'button', class: 'chip', 'data-phrase': p, 'aria-label': t('{name} 빼기', { name: p }), onclick: () => { all = all.filter(x => x !== p); draw(); say(); input.focus(); } }, p, h('span', { 'aria-hidden': 'true' }, '×'))));
    input.placeholder = all.length ? t('문구 더하기') : t('세미나, 마감, 회의실 …');
  };
  const say = (): void => o.put(all.join('\n'));
  /** What is written becomes pieces: all of it, or all but what comes after its last comma. */
  const take = (all_ = true): void => {
    const at = all_ ? input.value.length : input.value.lastIndexOf(',') + 1, some = cut(input.value.slice(0, at));
    input.value = input.value.slice(at).trimStart();
    if (some.some(x => !all.includes(x))) { all = [...new Set([...all, ...some])].slice(0, MOST); draw(); say(); }
  };
  input.addEventListener('keydown', ev => {
    if (ev.isComposing) return;
    if (ev.key === 'Enter') { ev.preventDefault(); ev.stopPropagation(); take(); }
    else if (ev.key === 'Backspace' && !input.value && all.length) { all = all.slice(0, -1); draw(); say(); }
  });
  input.addEventListener('input', ev => { if (!(ev as InputEvent).isComposing && input.value.includes(',')) take(false); });
  input.addEventListener('paste', ev => {
    const text = ev.clipboardData?.getData('text') ?? '';
    if (/[\n\r]/.test(text.trim())) { ev.preventDefault(); all = [...new Set([...all, ...cut(text)])].slice(0, MOST); draw(); say(); }
  });
  input.addEventListener('blur', () => take());
  el.addEventListener('click', ev => { if (ev.target === el || ev.target === chips) input.focus(); });
  draw();
  return el;
}
