// The photo folders (docs/photos.md): which there are, and of one its photos, what waits to be put away, and its policy. Each page
// is fetched by whoever opens it: the site loads every app's module at its start, and most people have no photo folder.

import { wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';

export const styles = wears(new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/photos\/?$/, async () => (await import('./libraries')).libraries()],
  [/^\/photos\/([0-9a-z_]+)\/?$/, async id => (await import('./browse')).browse(id, ctx)],
  [/^\/photos\/([0-9a-z_]+)\/sort\/?$/, async id => (await import('./sort')).sort(id)],
  [/^\/photos\/([0-9a-z_]+)\/policy\/?$/, async id => (await import('./policy')).policy(id)],
], () => [{ at: /^\/photos\/[0-9a-z_]+\/policy/, id: 'photos-policy', title: t('정책'), steps: [
      { title: t('규칙을 골라 짭니다'), text: t('규칙마다 하나를 봅니다: 모습, 찍은 때와 곳, 이름의 날짜, 내가 정한 조건. 켜고 끄고, 얼마나 중요한지 정합니다.'), target: '.rules' },
      { title: t('얼마나 맞는지'), text: t('이미 정리한 사진을 하나씩 빼서 다시 물어본 결과입니다. 규칙을 바꾸면 바로 다시 셉니다.'), target: '.trial' }] }]);
