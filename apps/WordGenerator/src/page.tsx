// 글타래, as the site's shell sees it (RefHandbookMCP docs/frame.md §1.8): a module whose default export draws the app's
// page into the element it is given. The site gives the header, the look, the parts' styles, the messages, the dialogs, the
// page's keys, the guide and the person's store; the app brings what is its own — the words and what is done with them.
import { createRoot } from 'react-dom/client';
import { guide } from '/auth/static/site.js';
import type { AppContext, Leave } from '/auth/static/site.js';
import App from './App';

export default async function page(host: HTMLElement, ctx: AppContext): Promise<Leave> {
  await ctx.style('app.css');
  const el = document.createElement('div');
  el.className = 'wordgen';
  host.replaceChildren(el);
  const root = createRoot(el);
  root.render(<App store={ctx.store} base={ctx.base} />);
  const close = guide('wordgen:1', '글타래', [
    { title: '키워드 만들기', text: '조합 방식과 개수를 고르고 키워드 뽑기를 누릅니다. 고정한 단어는 다시 뽑아도 남습니다.', target: '.wordgen .wg-result' },
    { title: '저장하고 이어 쓰기', text: '결과를 복사하거나 보관함에 저장하고, 소설 집필실에서 글을 이어 씁니다. 모두 계정에 남아 다른 기기에서도 이어집니다.', target: '.wordgen .page-head .chips' },
  ]);
  return () => { close(); ctx.store.flush(); root.unmount(); };
}
