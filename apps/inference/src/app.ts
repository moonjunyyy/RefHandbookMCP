// The chat, as the site's shell sees it (docs/frame.md §1.8): one page, a conversation of the person's at each address
// (docs/inference.md).

import { wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { chat } from './chat';
import { t } from './i18n';

export const styles = wears(new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/chat\/?$/, () => chat(ctx)],
  [/^\/chat\/([0-9a-z]+)\/?$/, (id: string) => chat(ctx, id)],
], () => [{ at: /^\/chat(?:\/|$)/, id: 'chat', title: t('대화'), steps: [
      { title: t('대화 목록'), text: t('대화는 계정에 남습니다. 이름을 누르면 그 대화로 가고, 오른쪽 단추로 이름을 바꾸거나 지웁니다.'), target: '.chat-side' },
      { title: t('답하는 모델'), text: t('머리에서 답하는 모델을 고릅니다: 이 사이트의 모델, 또는 에이전트에 등록한 내 API 키의 모델. 키의 모델은 내 핸드북을 찾아 쓸 수 있고, 그 답은 실행이 끝나면 한 번에 옵니다.'), target: '.chat-model' },
      { title: t('보내기와 멈추기'), text: t('답은 쓰이는 대로 보입니다. 멈추기(또는 Esc)로 끊으면 받은 데까지 남습니다. 설정에서 시스템 지시와, 답하는 모델에 가는 값을 정합니다: 이 사이트의 모델은 온도 같은 수, 키의 모델은 실행의 한도와 (Gemini) 안전 설정.'), target: '.chat-compose' }] }]);
