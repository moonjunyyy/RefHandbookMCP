// The connector's pages: the graph and its tree, the agents' runs, presets, keys and files, and the approvals.

import { app } from '../lib/app';
import { t } from '../lib/i18n';
import * as agents from '../pages/agents';
import * as approvals from '../pages/approvals';
import { presets } from '../pages/flows';
import { graph } from '../pages/graph';
import { tree } from '../pages/tree';

export default app(() => [
  [/^\/handbook\/?$/, graph],
  [/^\/handbook\/tree\/?$/, tree],
  [/^\/agents\/?$/, agents.runs],
  [/^\/agents\/runs\/([^/]+)\/?$/, agents.run],
  [/^\/agents\/presets(?:\/([^/]+))?\/?$/, presets],
  // the flows were a page of their own before every preset was one
  [/^\/agents\/flows(?:\/([^/]+))?\/?$/, async (name?: string) => {
    history.replaceState(null, '', `/agents/presets${name ? '/' + name : ''}${location.search}`);
    return presets(name);
  }],
  [/^\/agents\/keys\/?$/, agents.keys],
  [/^\/agents\/files(?:\/([0-9a-z]+))?\/?$/, agents.files],
  [/^\/approvals\/?$/, approvals.waiting],
  [/^\/approvals\/runs\/([^/]+)\/?$/, approvals.runAsked],
  [/^\/approvals\/policies\/?$/, approvals.policies],
  [/^\/approvals\/policies\/([^/]+)\/?$/, approvals.policy],
  [/^\/approvals\/new-policy\/?$/, () => approvals.policy()],
  [/^\/approvals\/records\/?$/, approvals.records],
  [/^\/approvals\/records\/([^/]+)\/([^/]+)\/?$/, approvals.record],
  [/^\/approvals\/jobs\/?$/, approvals.jobs],
  [/^\/approvals\/jobs\/([^/]+)\/?$/, approvals.job],
], () => [{ at: /^\/agents(?:\/|$)/, id: 'agents', title: t('에이전트'), steps: [
      { title: t('실행 준비'), text: t('키를 등록하고 프리셋에서 모델과 실행 조건을 정합니다. 요청은 승인 화면에서 확인한 뒤 실행됩니다.'), target: 'main' },
      { title: t('진행 확인'), text: t('실행 목록에서 상태와 결과를 열고, 파일 메뉴에서 작업 산출물을 확인합니다.'), target: '#nav' }] }]);
