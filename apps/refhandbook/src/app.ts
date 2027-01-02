// The connector's pages: the graph and its tree, the approvals, the sandbox, and the agents' runs,
// presets, keys and files.

import { go, late, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { t } from './i18n';

export const styles = wears(new URL('./parts.css', import.meta.url), new URL('./app.css', import.meta.url));

// each page is fetched when it is opened: the site reads this file at its start, whoever looks at whatever
const agents = () => late(() => import('./agents')), approvals = () => late(() => import('./approvals')), sandbox = () => late(() => import('./sandbox'));
const presets = async (name?: string) => (await late(() => import('./flows'))).presets(name);

export default app(ctx => [
  [/^\/handbook\/?$/, async () => (await late(() => import('./graph'))).graph()],
  [/^\/handbook\/tree\/?$/, async () => (await late(() => import('./tree'))).tree()],
  [/^\/agents\/?$/, async () => (await agents()).runs()],
  [/^\/agents\/runs\/([^/]+)\/?$/, async (id: string) => (await agents()).run(id)],
  [/^\/agents\/presets(?:\/([^/]+))?\/?$/, presets],
  // the flows were a page of their own before every preset was one
  [/^\/agents\/flows(?:\/([^/]+))?\/?$/, async (name?: string) => {
    history.replaceState(history.state, '', `/agents/presets${name ? '/' + name : ''}${location.search}`);
    return presets(name);
  }],
  [/^\/agents\/keys\/?$/, async () => (await agents()).keys()],
  [/^\/agents\/files(?:\/([0-9a-z]+))?\/?$/, async (id?: string) => (await agents()).files(id)],
  [/^\/approvals\/?$/, async () => (await approvals()).waiting()],
  [/^\/approvals\/apps\/?$/, async () => (await late(() => import('./acts'))).entrusted()],
  [/^\/approvals\/runs\/([^/]+)\/?$/, async (id: string) => (await approvals()).runAsked(id)],
  [/^\/approvals\/records\/?$/, async () => (await approvals()).records()],
  [/^\/approvals\/records\/([^/]+)\/([^/]+)\/?$/, async (kind: string, name: string) => (await approvals()).record(kind, name)],
  // the sandbox was among the approvals before it had a menu of its own
  [/^\/approvals\/(?:policies|new-policy|jobs)(?:\/|$)/, async () => {
    const to = location.pathname.replace('/approvals/policies', '/sandbox/containers').replace('/approvals/new-policy', '/sandbox/new-container').replace('/approvals/jobs', '/sandbox/jobs');
    go(to.replace(/^\/sandbox\/containers\/?$/, '/sandbox') + location.search);
  }],
  [/^\/sandbox\/?$/, async () => (await sandbox()).containers()],
  [/^\/sandbox\/use\/?$/, async () => (await late(() => import('./use'))).use()],
  [/^\/sandbox\/containers\/([^/]+)\/?$/, async (name: string) => (await sandbox()).container(ctx, name)],
  [/^\/sandbox\/new-container\/?$/, async () => (await sandbox()).container(ctx)],
  [/^\/sandbox\/images\/?$/, async () => (await sandbox()).images()],
  [/^\/sandbox\/units\/?$/, async () => (await sandbox()).units()],
  [/^\/sandbox\/units\/([^/]+)\/?$/, async (name: string) => (await sandbox()).unit(ctx, name)],
  [/^\/sandbox\/new-unit\/?$/, async () => (await sandbox()).unit(ctx)],
  [/^\/sandbox\/jobs\/?$/, async () => (await sandbox()).jobs()],
  [/^\/sandbox\/jobs\/([^/]+)\/?$/, async (id: string) => (await sandbox()).job(id)],
], () => [{ at: /^\/sandbox(?:\/|$)/, id: 'sandbox', title: t('샌드박스'), steps: [
      { title: t('컨테이너 하나'), text: t('이미지 하나를 바닥에 두고, 그 위에 필요한 기능 단위를 골라 쌓습니다. 밖으로 나가는 길과 내 폴더도 여기서 정합니다.'), target: 'main' },
      { title: t('기능 단위'), text: t('컴파일러, Lean, 파이썬 라이브러리처럼 나눠 지어 둔 폴더입니다. 순서 없이 고르고, 서로 어긋나는 둘은 함께 고를 수 없습니다.'), target: '.page-head' }] },
          { at: /^\/agents(?:\/|$)/, id: 'agents', title: t('에이전트'), steps: [
      { title: t('실행 준비'), text: t('키를 등록하고 프리셋에서 모델과 실행 조건을 정합니다. 요청은 승인 화면에서 확인한 뒤 실행됩니다.'), target: 'main' },
      { title: t('진행 확인'), text: t('실행 목록에서 상태와 결과를 열고, 파일 메뉴에서 작업 산출물을 확인합니다.'), target: '#nav' }] }]);
