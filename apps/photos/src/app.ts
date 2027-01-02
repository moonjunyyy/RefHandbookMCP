// The photo folders (docs/photos.md): which there are, and of one its photos, what waits to be put away, and its policy. Each page
// is fetched by whoever opens it: the site loads every app's module at its start, and most people have no photo folder.

import { late, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';

export const styles = wears(new URL('/auth/static/blocks.css', location.origin), new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/photos\/?$/, async () => (await late(() => import('./libraries'))).libraries(ctx)],
  [/^\/photos\/([0-9a-z_]+)\/?$/, async id => (await late(() => import('./browse'))).browse(id, ctx)],
  [/^\/photos\/([0-9a-z_]+)\/sort\/?$/, async id => (await late(() => import('./sort'))).sort(id, ctx)],
  [/^\/photos\/([0-9a-z_]+)\/policy\/?$/, async id => (await late(() => import('./policy'))).policy(id, ctx)],
], () => [{ at: /^\/photos\/[0-9a-z_]+\/policy/, id: 'photos-policy', title: t('정책'), steps: [
      { title: t('순서도로 짭니다'), text: t('사진은 위에서 아래로 지나갑니다. 블록을 누르면 고치고, 화살표의 + 로 새 블록을 넣습니다.'), target: '.chart' },
      { title: t('얼마나 맞는지'), text: t('이미 정리한 사진으로 잰 것입니다. 바꾸면 다시 셉니다.'), target: '.trial' }] }]);
