// The mailboxes: how far each was read and what stands in the way, which of its folders and from which day on, and its going.

import { act, ago, button, dialog, empty, frame, go, h, help, main, menuButton, meter, pageHead, primaryLink, replace, tag, title } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { many } from '/apps/site/shared/1/many.js';
import { AGO, connect, dayOf, password } from './connect';
import { t } from './i18n';
import { follow, mail, n } from './lib';
import type { Box, Boxes } from './lib';

const SPECIAL: Record<string, () => string> = { all: () => t('전체'), sent: () => t('보낸 메일'), drafts: () => t('임시 보관'), junk: () => t('스팸'), trash: () => t('휴지통'), archive: () => t('보관') };

export async function boxes(): Promise<void> {
  title(t('메일함'));
  if (!frame.uid) { replace(main(), pageHead(t('메일함')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=${encodeURIComponent('/mail/boxes')}`, t('로그인')))); return; }
  let d: Boxes = await mail.get('/boxes');
  const list = h('div', { class: 'mail-boxes' }), more = h('div');
  const again = async (): Promise<void> => { d = await mail.get('/boxes'); draw(); };

  async function folders(b: Box): Promise<void> {
    await act(null, async () => {
      const all = (await mail.get(`/boxes/${b.id}/folders`)).folders as { id: string; name: string; special: string }[];
      const pick = many(all.map(f => ({ id: f.id, name: f.name, note: SPECIAL[f.special] && h('span', { class: 'small muted' }, SPECIAL[f.special]()) })), { label: t('폴더'), find: t('폴더 찾기'), picked: b.folders.map(f => f.id) });
      if (await dialog(t('훑을 폴더'), [h('p', { class: 'small' }, b.address, ' ', help(t('Gmail 의 전체보관함처럼 모든 메일이 든 폴더가 있으면 그것 하나로 됩니다. 스팸과 휴지통은 거기 들지 않습니다.'))), pick.el], { ok: t('저장') })) { await mail.patch(`/boxes/${b.id}`, { folders: [...pick.picked] }); await again(); }
    });
  }
  async function since(b: Box): Promise<void> {
    const day = h('input', { type: 'date', value: b.since, 'aria-label': t('이날부터의 메일을') });
    if (await dialog(t('언제부터의 메일을'), [h('p', { class: 'small' }, b.address), day, h('p', { class: 'chips' }, AGO.map(([x, words]) => h('button', { type: 'button', class: 'chip', onclick: () => { day.value = dayOf(x); } }, words())))], { ok: t('저장') }))
      await act(null, async () => { await mail.patch(`/boxes/${b.id}`, { since: day.value }); await again(); });
  }
  async function gone(b: Box): Promise<void> {
    if (!await dialog(t('{address} 연결 끊기', { address: b.address }), h('p', null, t('여기에 받아 둔 메일 {n}통과 비밀번호가 지워집니다. 메일함에 있는 메일은 그대로입니다.', { n: n(b.n) })), { ok: t('끊기'), danger: true })) return;
    await act(null, async () => { await mail.del(`/boxes/${b.id}`); await again(); });
  }

  const card = (b: Box): HTMLElement => {
    const state: Child = b.paused ? tag(t('쉬는 중')) : b.stopped ? tag(t('멈춤'), 'bad') : b.state === 'away' || b.state === 'odd' ? tag(t('닿지 않음'), 'warn') : b.reading && b.through < 1 ? tag(t('훑는 중')) : null;
    const mend = { refused: () => button(t('비밀번호 다시 넣기…'), () => password(b, d.services, again)), sealed: () => button(t('비밀번호 다시 넣기…'), () => password(b, d.services, again)), folder: () => button(t('폴더 고르기…'), () => folders(b)), rule: () => button(t('받을 것 고치기'), () => go('/mail/rules')) }[b.state];
    return h('article', { class: 'card mail-box', 'data-id': b.id },
      h('div', { class: 'item-head' }, h('h2', null, b.address), b.service && h('span', { class: 'muted small' }, b.service), state),
      h('p', { class: 'small muted' }, [t('받은 메일 {n}통', { n: n(b.n) }), t('{day}부터', { day: b.since === '1990-01-01' ? t('처음') : b.since }), b.folders.map(f => f.name).join(', '), b.ok > 0 && t('마지막 확인 {when}', { when: ago(b.ok * 1000) })].filter(Boolean).map((x, i) => [i > 0 && ' · ', x])),
      b.why && h('p', { class: b.stopped ? 'mail-why bad' : 'mail-why' }, b.why, b.said && h('span', { class: 'small muted' }, ' ', b.said)),
      b.reading && b.through < 1 && h('div', { class: 'mail-through' }, meter(b.through, 1, t('{share} 훑음', { share: `${Math.floor(b.through * 100)}%` })), h('span', { class: 'small muted' }, `${Math.floor(b.through * 100)}%`)),
      h('div', { class: 'actions' }, mend?.(), !b.paused && !b.stopped && button(t('지금 확인'), async () => { await mail.post(`/boxes/${b.id}/now`); await new Promise(x => setTimeout(x, 1200)); await again(); }, 'secondary'),
        b.paused && button(t('다시 받기'), async () => { await mail.patch(`/boxes/${b.id}`, { paused: false }); await again(); }),
        menuButton(() => [{ items: [{ label: t('폴더 고르기…'), run: () => folders(b) }, { label: t('언제부터의 메일을…'), run: () => since(b) }, { label: t('비밀번호 바꾸기…'), run: () => password(b, d.services, again) },
          !b.paused && { label: t('잠시 쉬기'), run: async () => { await mail.patch(`/boxes/${b.id}`, { paused: true }); await again(); } }, { label: t('연결 끊기…'), danger: true, run: () => gone(b) }].filter(x => !!x) }], t('{address} 의 메뉴', { address: b.address }))));
  };
  function draw(): void {
    replace(list, d.boxes.map(card), d.boxes.length > 0 && !d.rules && h('p', { class: 'flash info' }, t('아직 받을 것이 없어 아무 메일도 받지 않습니다.'), ' ', h('a', { href: '/mail/rules' }, t('받을 것 정하기'))));
  }
  replace(more, d.boxes.length < d.most ? connect(d, () => { if (d.rules) void boxes(); else go('/mail/rules'); }) : empty(t('메일함은 {n}개까지 이을 수 있습니다.', { n: d.most })));
  replace(main(), pageHead(t('메일함')), list, more);
  draw();
  follow(list, () => mail.get('/boxes'), (now: Boxes) => { d = now; if (!document.querySelector('dialog[open], .menu')) draw(); return now.boxes.some(b => b.reading); });
}
