// The main page's widget of the books (docs/budget.md): this month by category, the most spent first, as the page draws it.

import { fit, guard, h, items, replace, wears } from '/auth/static/site.js';
import type { WidgetContext } from '/auth/static/site.js';
import { spans } from '/apps/site/shared/1/spans.js';
import { t } from './i18n';
import { amounts, budget, daysLeft, highest, row, today, whole } from './lib';
import type { Books, Group, View } from './lib';

export const styles = wears(new URL('/auth/static/spans.css', location.origin), new URL('./widgets.css', import.meta.url));

const share = (g: Group): number => (g.plan ? g.spent / g.plan : g.spent ? 1 : 0);

export default function widget(host: HTMLElement, ctx: WidgetContext): Promise<() => void> {
  return guard(host, async () => {
    const all: Books = await budget.get(`/books?today=${today()}`), one = all.books.find(b => b.id === ctx.params?.book) ?? all.books[0];
    if (!one) { replace(host, items([], { text: t('아직 가계부가 없습니다.'), href: '/budget', label: t('시작하기') })); return; }
    const at = today().slice(0, 7), to = one.id === all.books[0].id ? '/budget' : `/budget?book=${encodeURIComponent(one.id)}`;
    const v: View = await budget.get(`/book?${new URLSearchParams({ vault: one.vault, folder: one.folder, at, span: 'month', today: today() })}`);
    if (!v.out.length) { replace(host, items([], { text: t('이 달에 적힌 것이 없습니다.'), href: to, label: t('적기') })); return; }
    const room = Math.max(1, Math.floor(fit(ctx) * .4) - 1), left = daysLeft(at), told = { currency: v.currency, left, open: () => { location.assign(to); } };
    const first = [...v.out].sort((a, b) => b.spent - a.spent || share(b) - share(a)).slice(0, room);
    replace(host, h('div', { class: 'budget-widget' }, spans([row(':', t('모두'), whole(v.out), { ...told, name: h('a', { href: to }, one.label) })], { lo: 0, hi: highest([whole(v.out)]) || 1, marks: [] }),
      spans(first.map(g => row(g.category, g.category || t('분류 없음'), g, told)), { ...amounts(highest(first)), marks: [] })),
      v.out.length > first.length && h('a', { class: 'items-more small', href: to }, t('{n}개 더', { n: v.out.length - first.length })));
  });
}
