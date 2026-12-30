// The main page's widget of the mail (docs/mail.md): what was received, the newest first, unread ones pointed out.

import { brief, fit, guard, items, replace } from '/auth/static/site.js';
import type { WidgetContext } from '/auth/static/site.js';
import { t } from './i18n';
import { mail, who } from './lib';
import type { Listed } from './lib';

export default function widget(host: HTMLElement, ctx: WidgetContext): Promise<() => void> {
  return guard(host, async () => {
    const most = Math.max(2, Math.floor(fit(ctx) / 2)), d: Listed = await mail.get(`/messages?many=${most}`);  // two lines each
    replace(host, items(d.messages.map(m => ({ text: m.subject || t('(제목 없음)'), href: `/mail/m/${m.id}`, sub: who(m.from), aside: brief(new Date(m.at * 1000)), state: m.seen || m.opened ? undefined : 'next' as const })),
      d.boxes.length ? t('받은 메일이 없습니다.') : { text: t('이어 둔 메일함이 없습니다.'), href: '/mail', label: t('메일함 잇기') }, { href: '/mail', n: d.all - d.messages.length }));
  });
}
