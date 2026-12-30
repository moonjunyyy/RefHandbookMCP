// A day on one page (/today, ?d=<day> for another than today): what waits for the person's word over it, the hours taken beside
// what there is to do, the day's note under them. The pieces are the apps' (pieces.ts); here are the day, the ways to others,
// and where the pieces stand. A page left open past midnight goes on to the new day.

import { button, dayKey, frame, h, keys, locale, main, pageHead, primaryLink, replace } from '/auth/static/site.js';
import type { AppContext } from '/auth/static/site.js';
import { t } from './i18n';
import { pieces } from './pieces';

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const dateOf = (day: string): Date => new Date(`${day}T00:00`);

export async function today(ctx: AppContext): Promise<void> {
  if (!frame.uid) {
    replace(main(), pageHead(t('오늘')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=/today`, t('로그인'))));
    return;
  }
  const asked = new URLSearchParams(location.search).get('d') ?? '', now = dayKey(new Date());
  const day = DAY.test(asked) && !Number.isNaN(dateOf(asked).getTime()) ? asked : now;
  const go = (to: string): void => ctx.go(to === dayKey(new Date()) ? '/today' : `/today?d=${to}`);
  const by = (n: number): void => { const d = dateOf(day); d.setDate(d.getDate() + n); go(dayKey(d)); };
  const step = (n: number, word: string, sign: string): HTMLElement => { const b = button(sign, () => by(n), 'link'); b.title = word; b.setAttribute('aria-label', word); return b; };
  const said = dateOf(day).toLocaleDateString(locale(), { ...(day.slice(0, 4) === now.slice(0, 4) ? {} : { year: 'numeric' }), month: 'long', day: 'numeric', weekday: 'long' });
  const numbers = h('div', { class: 'today-says' }), place = (name: string): HTMLElement => h('div', { class: `today-${name}` });
  const first = place('first'), top = place('top'), hours = place('main'), side = place('side'), foot = place('foot');
  replace(main(), pageHead(day === now ? t('오늘') : said, []),
    h('div', { class: 'today-head' }, h('div', { class: 'today-nav' }, step(-1, t('전날'), '‹'), step(1, t('다음 날'), '›'), day !== now && button(t('오늘로'), () => go(now), 'secondary'),
      day === now && h('span', { class: 'today-date' }, said)), numbers),
    first, top, h('div', { class: 'today-both' }, hours, side), foot);
  keys([{ key: 'ArrowLeft', label: t('전날'), run: () => by(-1) }, { key: 'ArrowRight', label: t('다음 날'), run: () => by(1) }, { key: 't', label: t('오늘로'), run: () => go(now) }]);
  await pieces(day, now, { first, top, main: hours, side, foot }, numbers, { small: false, go });
  const over = (): void => {
    if (!numbers.isConnected) { document.removeEventListener('visibilitychange', over); return; }
    if (document.visibilityState === 'visible' && !asked && dayKey(new Date()) !== now) { document.removeEventListener('visibilitychange', over); go(dayKey(new Date())); }
  };
  document.addEventListener('visibilitychange', over);
}
