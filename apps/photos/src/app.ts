// The photo folders (docs/photos.md): which there are, and of one its photos, what waits to be put away, and its policy. Each page
// is fetched by whoever opens it: the site loads every app's module at its start, and most people have no photo folder.

import { wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';

export const styles = wears(new URL('/auth/static/blocks.css', location.origin), new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/photos\/?$/, async () => (await import('./libraries')).libraries()],
  [/^\/photos\/([0-9a-z_]+)\/?$/, async id => (await import('./browse')).browse(id, ctx)],
  [/^\/photos\/([0-9a-z_]+)\/sort\/?$/, async id => (await import('./sort')).sort(id)],
  [/^\/photos\/([0-9a-z_]+)\/policy\/?$/, async id => (await import('./policy')).policy(id, ctx)],
], () => [{ at: /^\/photos\/[0-9a-z_]+\/policy/, id: 'photos-policy', title: t('정책'), steps: [
      { title: t('순서도로 짭니다'), text: t('사진은 위에서 아래로 지나갑니다. 블록마다 조건을 묻거나, 폴더를 정하거나, 폴더들을 견줍니다. 블록을 누르면 고치고, 화살표의 + 로 새 블록을 넣습니다.'), target: '.chart' },
      { title: t('얼마나 맞는지'), text: t('이미 정리한 사진을 하나씩 빼서 다시 물어본 결과입니다. 순서도를 바꾸면 바로 다시 셉니다.'), target: '.trial' }] }]);
