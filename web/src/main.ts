// The site's shell (docs/frame.md §1.8, docs/site.md "APIs and pages"): nginx answers every page of the site with it. It
// draws the header, its own pages (the main page, the store, the settings) and, at every path an app declared, that app's
// module — whoever built it. The frame is what the sign-in serves (/auth/static/site.js, docs/frame.md); the sign-in and
// Claude's consent are server pages of their own.

import { anew, button, chrome, closeMenu, closePeek, drawPage, frame, h, had, header, keys, landed, leaves, load, main, mayLeave, message, mountPage, MOVED, NotBrought, pageAt, pageHead, replace, returned, section, showPending, stays, step } from '/auth/static/site.js';
import type { Leave } from '/auth/static/site.js';
import { t } from './i18n/site';
import { app } from '/apps/site/shared/1/app.js';
import { app as appPage, apps } from './pages/apps';
import { home } from './pages/home';
import { offer, offers, tryOut } from './pages/offers';
import { settings } from './pages/settings';

const own = app(() => [
  [/^\/$/, home],
  [/^\/apps\/?$/, apps],
  [/^\/app\/([a-z0-9-]+)\/?$/, appPage],
  [/^\/apps\/offers\/?$/, offers],
  [/^\/apps\/offers\/([a-z0-9-]+)\/?$/, offer],
  [/^\/settings\/?$/, settings],
], () => [{ at: /^\/$/, id: 'home', title: t('홈'), steps: [
      { title: t('내 작업 공간'), text: t('앱을 추가하면 홈에 실행기가 생깁니다. 위젯 고르기에서 일정·노트 같은 내용을 바로 올릴 수 있습니다.'), target: '.widgets, .empty-home' },
      { title: t('배치와 크기'), text: t('위젯 제목을 끌어 원하는 자리에 놓습니다 — 놓은 곳에 그대로 서고, 빈 줄도 그대로 남습니다. 크기는 오른쪽 아래 모서리나 ⋯ 메뉴로 바꿉니다. 키보드에서는 위젯에 초점을 두고 Alt+방향키로 한 칸씩 옮깁니다.'), target: '.widget' },
      { title: t('위젯 고르기'), text: t('w 키나 아래 + 위젯 고르기로 위젯을 올립니다. 빈 곳을 오른쪽 클릭하면 위젯 고르기와 빈자리 채우기를 고를 수 있습니다.'), target: '.add-widget, .empty-home' }] },
          { at: /^\/apps\/?$/, id: 'apps', title: t('앱'), steps: [
      { title: t('앱 찾기'), text: t('검색과 갈래로 앱을 찾고 이름을 눌러 기능과 연결 주소를 확인합니다.'), target: '.catalog' },
      { title: t('내 앱에 추가'), text: t('추가한 앱은 상단 메뉴와 홈에 나타납니다. 앱의 ⋯ 메뉴에서 정보를 열거나 뺄 수 있습니다.'), target: '.my-apps, .store' }] },
          { at: /^\/settings/, id: 'settings', title: t('설정'), steps: [
      { title: t('나에게 맞게'), text: t('밝음·어두움과 언어, 시작 페이지를 고릅니다. 변경은 계정에 저장됩니다.'), target: '.settings-controls' },
      { title: t('색과 배경'), text: t('모양에서 팔레트·글꼴·모서리와 배경 효과를 고릅니다. 색상 편집기는 밝음과 어두움의 배경·글자·상태 색을 각각 편집하고 저장 전 미리 보여줍니다.'), target: '#palette-editor' }] }]);

let accepted = location.href;       // where the person is: the address of the page drawn last
let leave: Leave | null = null;     // how to leave it
let drawing = false;

const TRIED = /^\/apps\/([a-z0-9-]+)\/~(\d+)\//;  // a version of an app nobody has taken yet (docs/apps.md)
/** Whether the shell draws a path: an app's page, or its own. */
const drawn = (path: string): boolean => pageAt(path) !== null || /^\/(?:apps|settings)?\/?$|^\/app\/[a-z0-9-]+\/?$|^\/apps\/offers(?:\/[a-z0-9-]+)?\/?$/.test(path) || TRIED.test(path);

/** Draws the page of the address. False: the document goes, and what it is to be stands as it was kept. */
async function render(before = ''): Promise<boolean> {
  drawing = true;
  try { leave?.(); } catch (e) { console.warn('leave', before, e); }
  leave = null;
  leaves();
  // what the page had put over itself goes with it: a menu, a card, a sheet whose link was followed
  closeMenu(); closePeek();
  for (const d of document.querySelectorAll<HTMLDialogElement>('dialog[open]')) d.close();
  keys([]);  // a page declares its own keys as it draws (docs/frame.md §5 R14); none carry over
  const path = location.pathname;
  const page = pageAt(path);
  // signed out, the site says nothing of its apps, and so not whose page this is: the sign-in, and back here
  if (!page && !frame.uid && !drawn(path)) { location.assign(`${frame.signin}/login?next=${encodeURIComponent(path + location.search)}`); return false; }
  const host = main();
  const tried = !page || page.app === TRIED.exec(path)?.[1] ? TRIED.exec(path) : null;
  try {
    // the site was published anew since this window was opened: the address is loaded as a document, which brings all of one
    // publication. Nobody loses what they wrote: a page is asked whether it may be left before it is (`mayLeave`)
    if (before && (await Promise.all([anew('/'), page && !tried && anew(page.module)])).some(Boolean)) { location.reload(); return false; }
    leave = tried ? await tryOut(tried[1], tried[2], path) : page ? await mountPage(host, page, path)
      : await drawPage(own, host, 'site', path);
    showPending();
    had('/');
    if (page && !tried) had(page.module);
  } catch (e) {
    // published in that very moment, or the answer came too late: what the window has and what the page asks for do not fit.
    // The same way out; there `before` is empty, so it is done once
    if (before && e instanceof NotBrought) { location.reload(); return false; }  // (not `assign`: to an address with a # it only scrolls)
    replace(host, pageHead(t('문제가 생겼습니다')), section('', h('p', null, message(e)), h('p', { class: 'actions' }, button(t('다시 시도'), async () => { await render(path); }))));
  } finally {
    drawing = false;
  }
  header();  // the page marked in it is another, and the apps the person has on may have changed on this one
  return true;
}

/** A press on a link to a page of the site: the shell draws it here, no document is loaded. While a page is still being
 * drawn the browser goes there as it would — the page that comes late has no document to draw over. */
function press(ev: MouseEvent): void {
  if (ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey || drawing) return;
  const a = (ev.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null;
  if (!a || a.origin !== location.origin || a.hasAttribute('download') || (a.target && a.target !== '_self') || !drawn(a.pathname)) return;
  if (a.hash && a.pathname === location.pathname && a.search === location.search) return;  // a place on this page
  ev.preventDefault();
  if (!mayLeave()) return;
  const before = accepted;
  step(a.href);
  accepted = location.href;
  void render(before).then(there => { if (there) settle(''); });
}
/** Where the window stands on a page that was drawn: where it was, for who comes back to it; else at its top — but it stays as it is on a
 * page that was there already, or whose address says a place in it. */
function settle(before: string): void {
  const same = (x: string) => x.split('#')[0];
  if (!returned() && !location.hash && same(before) !== same(location.href)) window.scrollTo(0, 0);
}

async function start(): Promise<void> {
  await load();
  chrome();
  document.addEventListener('click', press);
  history.scrollRestoration = 'manual';  // the page is not there yet when the browser would do it
  window.addEventListener('popstate', ev => {
    if (!mayLeave()) { stays(accepted); return; }
    if (ev.isTrusted) landed(true);  // else it is the site's own `go`, which said so
    const before = accepted;
    accepted = location.href;
    void render(before).then(there => { if (there) settle(before); });
  });
  document.addEventListener(MOVED, () => { accepted = location.href; });
  landed();
  if (await render()) settle(accepted);
  told();
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') told(); });
}

/** Where this browser is told of things (docs/notices.md), what is settled is put away when the site is looked at. Nobody else
 * fetches any of it. */
function told(): void {
  if (!frame.uid) return;
  void navigator.serviceWorker?.getRegistration(`${frame.signin}/static/`).then(async reg => { if (reg) await (await import('./lib/push')).keep(); }).catch(() => { /* the next look */ });
}

void start();
