// The page of today (docs/today.md), fetched by whoever opens it.

import { late, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';

export const styles = wears(new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/today\/?$/, async () => (await late(() => import('./page'))).today(ctx)],
], () => [{ at: /^/, id: 'today', title: t('오늘'), steps: [
      { title: t('하루를 한 쪽에서'), text: t('잡힌 시간, 할 것, 그날의 노트가 함께 섭니다. 앱을 끄면 그 앱의 것은 빠집니다.'), target: 'main' },
      { title: t('다른 날로'), text: t('화살표 키나 주의 막대로 날을 옮깁니다. t 는 오늘입니다.'), target: '.today-head' }] }]);
