// The to-dos: one page.

import { late, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';

export const styles = wears(new URL('/auth/static/spans.css', location.origin), new URL('./parts.css', import.meta.url), new URL('./app.css', import.meta.url));

export default app(() => [
  [/^\/todo\/?$/, async () => (await late(() => import('./todo'))).todo()],
], () => [{ at: /^/, id: 'todo', title: t('할 일'), steps: [
      { title: t('볼 것 고르기'), text: t('오늘은 오늘 하기로 한 것과 밀린 것입니다. 날짜가 없는 것은 언젠가에 모입니다. 할 일을 끌어 다른 보기에 놓으면 그 날로 옮겨집니다.'), target: '.todo-nav' },
      { title: t('할 날과 기한'), text: t('할 일을 누르면 옆에서 할 날, 기한, 메모, 하위 항목을 적고 캘린더에 시간을 잡습니다.'), target: '.todo-main' }] }]);
