// The books (docs/budget.md): one page.

import { late, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';

export const styles = wears(new URL('/auth/static/spans.css', location.origin), new URL('./app.css', import.meta.url));

export default app(() => [
  [/^\/budget\/?$/, async () => (await late(() => import('./book'))).book()],
], () => [{ at: /^/, id: 'budget', title: t('가계부'), steps: [
      { title: t('노트의 표가 가계부입니다'), text: t('볼트의 노트에서 예산과 쓴 것의 표를 스스로 찾습니다. 칸의 이름과 순서는 마음대로여도 되고, 알아보지 못한 것은 여기에 말합니다.'), target: '.budget-bar' },
      { title: t('적기'), text: t('한 줄로 적거나 은행 · 카드의 내역을 그대로 붙여 넣습니다. 적은 것은 그 달의 노트에 있는 표에 들어갑니다.'), target: '.budget-entry' }] }]);
