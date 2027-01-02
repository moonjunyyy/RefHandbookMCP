// Notifications in the settings (/settings#notices, docs/notices.md): this browser turned on or off, and, once there is one that is
// told, which kinds of things the person is told of and every device they said. What there is to be told of is the apps' to
// declare; this page names none of it.

import { ApiError, act, button, empty, flash, h, help, message, replace, section, tag, toggle, when } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { t } from '../i18n/site';
import { can, push, thisOne, turnOff, turnOn } from '../lib/push';
import type { Can } from '../lib/push';

interface Kind { app: string; kind: string; of: string; icon: string; title: string; description: string; on: boolean }
interface Device { id: string; label: string; created: number; seen: number; told: number | null; failed: string; bare: boolean }
interface All { here: boolean; key: string; kinds: Kind[]; devices: Device[] }

const WHY: Record<Exclude<Can, 'yes'>, () => string> = {
  no: () => t('이 브라우저는 알림을 받지 못합니다.'),
  blocked: () => t('이 브라우저가 사이트의 알림을 막아 두었습니다. 브라우저의 사이트 설정에서 알림을 허용으로 바꾼 뒤 이 쪽을 다시 여세요.'),
  phone: () => t('아이폰과 아이패드는 홈 화면에 추가한 사이트에서만 알림을 받습니다. 사파리의 공유 단추에서 ‘홈 화면에 추가’를 고르고, 홈 화면의 아이콘으로 열어 로그인한 뒤 이 설정으로 오세요. iOS 16.4부터 됩니다.'),
};

/** The section, which fills itself; null where the site has no way to tell anybody. */
export async function notices(): Promise<HTMLElement | null> {
  let all = await push.get('').catch(() => null) as All | null;
  if (!all?.here) return null;
  const body = h('div', { class: 'notices' });
  const again = async (): Promise<void> => { all = await push.get('') as All; await draw(); };

  const draw = async (): Promise<void> => {
    const { key, kinds, devices } = all!, mine = await thisOne().catch(() => null), able = can();
    const here = devices.some(d => d.id === mine);
    const on = async (b: HTMLButtonElement): Promise<void> => {
      b.disabled = true;
      try {
        if (await turnOn(key)) { flash('ok', t('이 기기에서 알림을 받습니다.')); await again(); } else await draw();
      } catch (e) {
        flash('error', e instanceof ApiError ? message(e) : t('이 브라우저가 알림을 켜지 못했습니다: {why}', { why: message(e) }));
      } finally { b.disabled = false; }
    };
    const off = async (d: Device, b: HTMLButtonElement): Promise<void> => {
      if (!await act(b, async () => { await push.del(`/devices/${encodeURIComponent(d.id)}`); if (d.id === mine) await turnOff(); return true; })) return;
      flash('ok', t('{device}에서 알림을 껐습니다.', { device: d.label }));
      await again();
    };
    const attempt = async (d: Device, b: HTMLButtonElement): Promise<void> => {
      if (await act(b, async () => { await push.post(`/devices/${encodeURIComponent(d.id)}/try`); return true; })) flash('ok', t('보냈습니다. 몇 초 안에 그 기기에 뜹니다.'));
      await again();
    };
    const device = (d: Device): HTMLElement => h('div', { class: 'item', 'data-device': d.id },
      h('div', { class: 'item-head' }, h('b', null, d.label), d.id === mine && tag(t('이 기기'), 'ok'),
        h('span', { class: 'muted small' }, d.told ? [t('마지막 알림'), ' ', when(d.told)] : [t('등록'), ' ', when(d.created)])),
      d.failed && h('p', { class: 'reason' }, t('마지막으로 보낸 것이 가지 않았습니다: {why}', { why: d.failed })),
      h('div', { class: 'actions' },
        toggle(t('내용 숨기기'), d.bare, async v => { await push.patch(`/devices/${encodeURIComponent(d.id)}`, { bare: v }); d.bare = v; }),
        button(t('시험'), b => attempt(d, b), 'secondary'), button(t('끄기'), b => off(d, b), 'secondary')));
    const row = (name: Child, what: Child, more: Child = h('span')): HTMLElement => h('div', { class: 'value many' }, h('span', { class: 'label' }, name), h('div', null, what), more);
    replace(body, !here && row(t('이 기기'), able === 'yes' ? button(t('알림 받기'), on) : empty(WHY[able]())), devices.length > 0 && [
      row(t('알릴 것'), kinds.map(k => h('div', { class: 'inline-field', 'data-kind': `${k.app}.${k.kind}` },
        toggle(k.title, k.on, async v => { await push.put(`/kinds/${encodeURIComponent(k.app)}/${encodeURIComponent(k.kind)}`, { on: v }); k.on = v; }),
        k.description && help(k.description), k.of !== k.title && h('span', { class: 'muted small' }, k.of)))),
      row([t('받는 기기'), ' ', help(t('내용을 숨기면 몇 건인지만 잠금 화면에 보입니다.'))], devices.map(device))]);
  };
  await draw();
  return Object.assign(section({ name: t('알림'), about: t('사이트를 열어 두지 않아도 이 기기로 알립니다. 무엇을 알릴지는 계정에 남고, 받을지는 기기마다 정합니다.') }, body), { id: 'notices' });
}
