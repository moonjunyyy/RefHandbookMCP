// The projects: the list, one of them, and a way in by its link.

import { wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';
import * as projects from './projects';

export const styles = wears(new URL('./app.css', import.meta.url));

export default app(() => [
  [/^\/projects\/?$/, projects.projects],
  [/^\/projects\/join\/([^/]+)\/?$/, projects.join],
  [/^\/projects\/([^/]+)\/?$/, projects.project],
], () => [{ at: /^/, id: 'projects', title: t('프로젝트'), steps: [
      { title: t('함께 쓰는 공간'), text: t('내 프로젝트를 열거나 새 프로젝트를 만들 수 있습니다. 공유된 가입 링크로 프로젝트에 참여합니다.'), target: 'main' }] }]);
