// The connector's widget on the main page: what waits for the person's word, answered in the cell (waiting.ts).

import { guard, h, wears } from '/auth/static/site.js';
import { t } from './i18n';
import { waiting } from './waiting';

export const styles = wears(new URL('./parts.css', import.meta.url));

export default function widget(host: HTMLElement): Promise<() => void> {
  return guard(host, async () => { await waiting(host, { small: true, says: () => undefined }, h('p', { class: 'items-none muted small' }, t('기다리는 것이 없습니다.'))); });
}
