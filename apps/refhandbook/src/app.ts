// The connector's pages: the graph and its tree, the approvals, the sandbox, and the agents' runs,
// presets, keys and files.

import { go, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';
import * as agents from './agents';
import { entrusted } from './acts';
import * as approvals from './approvals';
import { presets } from './flows';
import * as sandbox from './sandbox';
import { tree } from './tree';

export const styles = wears(new URL('./parts.css', import.meta.url), new URL('./app.css', import.meta.url));
/** The review panel's expert seat, lent to the site's settings page through parts.ts; fetched when it is drawn. */
export const settings = async (): Promise<HTMLElement | null> => (await import('./review-setting')).settings();

export default app(ctx => [
  [/^\/handbook\/?$/, async () => (await import('./graph')).graph()],  // the drawing is fetched when it is opened: the largest of the pages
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
  [/^\/approvals\/apps\/?$/, entrusted],
  [/^\/approvals\/runs\/([^/]+)\/?$/, approvals.runAsked],
  [/^\/approvals\/records\/?$/, approvals.records],
  [/^\/approvals\/records\/([^/]+)\/([^/]+)\/?$/, approvals.record],
  // the sandbox was among the approvals before it had a menu of its own
  [/^\/approvals\/(?:policies|new-policy|jobs)(?:\/|$)/, async () => {
    const to = location.pathname.replace('/approvals/policies', '/sandbox/containers').replace('/approvals/new-policy', '/sandbox/new-container').replace('/approvals/jobs', '/sandbox/jobs');
    go(to.replace(/^\/sandbox\/containers\/?$/, '/sandbox') + location.search);
  }],
  [/^\/sandbox\/?$/, sandbox.containers],
  [/^\/sandbox\/use\/?$/, async () => (await import('./use')).use()],
  [/^\/sandbox\/containers\/([^/]+)\/?$/, name => sandbox.container(ctx, name)],
  [/^\/sandbox\/new-container\/?$/, () => sandbox.container(ctx)],
  [/^\/sandbox\/images\/?$/, sandbox.images],
  [/^\/sandbox\/units\/?$/, sandbox.units],
  [/^\/sandbox\/units\/([^/]+)\/?$/, name => sandbox.unit(ctx, name)],
  [/^\/sandbox\/new-unit\/?$/, () => sandbox.unit(ctx)],
  [/^\/sandbox\/jobs\/?$/, sandbox.jobs],
  [/^\/sandbox\/jobs\/([^/]+)\/?$/, sandbox.job],
], () => [{ at: /^\/sandbox(?:\/|$)/, id: 'sandbox', title: t('샌드박스'), steps: [
      { title: t('컨테이너 하나'), text: t('이미지 하나를 바닥에 두고, 그 위에 필요한 기능 단위를 골라 쌓습니다. 밖으로 나가는 길과 내 폴더도 여기서 정합니다.'), target: 'main' },
      { title: t('기능 단위'), text: t('컴파일러, Lean, 파이썬 라이브러리처럼 나눠 지어 둔 폴더입니다. 순서 없이 고르고, 서로 어긋나는 둘은 함께 고를 수 없습니다.'), target: '.page-head' }] },
          { at: /^\/agents(?:\/|$)/, id: 'agents', title: t('에이전트'), steps: [
      { title: t('실행 준비'), text: t('키를 등록하고 프리셋에서 모델과 실행 조건을 정합니다. 요청은 승인 화면에서 확인한 뒤 실행됩니다.'), target: 'main' },
      { title: t('진행 확인'), text: t('실행 목록에서 상태와 결과를 열고, 파일 메뉴에서 작업 산출물을 확인합니다.'), target: '#nav' }] }]);
