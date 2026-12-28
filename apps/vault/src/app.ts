// The notes: the vaults, and a vault with a note open.

import { wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';
import { vault } from './vault';

export const styles = wears(new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/vault\/?$/, () => vault(ctx)],
  [/^\/vault\/([a-z0-9]+)\/?(.*)$/, (id, path) => vault(ctx, id, path)],
], () => [{ at: /^/, id: 'vault', title: t('노트'), steps: [
      { title: t('볼트 열기'), text: t('볼트를 고른 뒤 파일 목록이나 검색에서 노트를 엽니다.'), target: '.vault-layout, main' },
      { title: t('편집과 저장'), text: t('편집한 내용은 저장을 눌러 반영합니다. 저장하지 않은 변경이 있으면 다른 페이지로 이동하기 전에 확인합니다.'), target: '.note-body' }] }]);
