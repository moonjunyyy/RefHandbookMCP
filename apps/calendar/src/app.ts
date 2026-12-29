// The calendar: one page, fetched by whoever opens it (the site loads every app's module at its start).

import { late, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';

export const styles = wears(new URL('./app.css', import.meta.url));

export default app(() => [
  [/^\/calendar\/?$/, async () => (await late(() => import('./calendar'))).calendar()],
], () => [{ at: /^/, id: 'calendar', title: t('캘린더'), steps: [
      { title: t('일정 보기'), text: t('월·주 보기를 바꾸고 내 캘린더와 프로젝트 캘린더를 함께 봅니다.'), target: '.cal-nav' },
      { title: t('일정과 할 일'), text: t('날짜를 누르면 일정을 추가할 수 있습니다. 일정과 할 일은 해당 캘린더에 저장됩니다.'), target: '.cal-grid, .wk-body' }] }]);
