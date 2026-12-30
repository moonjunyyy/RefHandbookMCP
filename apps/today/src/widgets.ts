// The day in a cell of the main page: the pieces of the page of today, one under another (pieces.ts), so that the two say the same.

import { dayKey, guard, h, href, link, locale, replace, wears } from '/auth/static/site.js';
import type { WidgetContext } from '/auth/static/site.js';
import { pieces } from './pieces';

export const styles = wears(new URL('./widgets.css', import.meta.url));

export default function widget(host: HTMLElement, ctx: WidgetContext): Promise<() => void> {
  return guard(host, async () => {
    const now = dayKey(new Date()), numbers = h('div'), hosts = { first: h('div'), top: h('div'), main: h('div'), side: h('div') };
    const page = (day: string): string => href('today', day)!;
    await pieces(now, now, hosts, numbers, { small: true, go: day => ctx.go(page(day)) });
    replace(host, h('div', { class: 'widget-top' }, link(page(now), new Date().toLocaleDateString(locale(), { month: 'long', day: 'numeric', weekday: 'long' })), numbers),
      hosts.first, hosts.top, h('div', { class: 'today-cell' }, hosts.main, hosts.side));
  });
}
