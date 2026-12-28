// The account, and its administration, under the portal's root (the frame says where).

import { frame } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from '../i18n/account';
import * as account from '../pages/account';

const at = (rest: string) => new RegExp(`^${frame.portal.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}${rest}/?$`);

export default app(() => [
  [at(''), account.mine],
  [at('/admin/users'), account.users],
  [at('/admin/users/new'), account.newUser],
  [at('/admin/users/([^/]+)'), account.user],
  [at('/admin/requests'), account.requests],
  [at('/admin/invites'), account.invites],
], () => [{ at: at(''), id: 'account', title: t('계정'), steps: [
      { title: t('내 계정'), text: t('프로필과 비밀번호를 관리합니다. 앱과 모양 설정은 내 메뉴의 설정에서 바꿀 수 있습니다.'), target: 'main' }] }]);
