// A mailbox is connected: its address, and the password its service makes for this alone. The server is known by the end of the
// address, or picked (an address of one's own school or company may well be a Gmail), or written down.

import { act, dayKey, dialog, flash, form, go, h, help, replace, section } from '/auth/static/site.js';
import { t } from './i18n';
import { mail } from './lib';
import type { Box, Boxes, Service } from './lib';

const OTHER = 'other';
export const AGO: [number, () => string][] = [[7, () => t('지난 일주일')], [30, () => t('지난 한 달')], [90, () => t('지난 석 달')], [365, () => t('지난 한 해')], [0, () => t('있는 것 모두')]];
export const dayOf = (ago: number): string => (ago ? dayKey(new Date(Date.now() - ago * 864e5)) : '1990-01-01');

export function connect(there: Boxes, done: () => void = () => go('/mail/rules')): HTMLElement {
  let picked = '';  // the service the person chose; '': the one the address says
  const address = h('input', { type: 'email', name: 'address', required: true, autocomplete: 'email', placeholder: 'me@gmail.com' });
  const password = h('input', { type: 'password', name: 'password', required: true, autocomplete: 'new-password' });
  const host = h('input', { type: 'text', name: 'host', autocapitalize: 'off', spellcheck: 'false', placeholder: 'imap.example.com' }), login = h('input', { type: 'text', name: 'login', autocapitalize: 'off', spellcheck: 'false', autocomplete: 'off' });
  const port = h('select', { name: 'port' }, h('option', { value: '993' }, '993 (TLS)'), h('option', { value: '143' }, '143 (STARTTLS)'));
  const since = h('select', { name: 'since' }, AGO.map(([d, words]) => h('option', { value: String(d), selected: d === there.ago }, words())));
  const which = h('select', { name: 'service' }, there.services.map(s => h('option', { value: s.id }, s.name)), h('option', { value: OTHER }, t('다른 메일 (IMAP)')));
  const about = h('div', { class: 'mail-about', 'aria-live': 'polite' }), server = h('div', { class: 'fields' }, h('label', null, t('IMAP 서버'), host), h('label', null, t('포트'), port), h('label', null, t('로그인 이름'), login));
  const ends = (): string => address.value.trim().toLowerCase().split('@')[1] ?? '';
  function draw(): void {
    const told = /.\../.test(ends()), by = there.services.find(x => x.domains.includes(ends()));
    which.value = picked || by?.id || (!told && there.services[0]?.id) || OTHER;  // before there is an address, the first is as good
    const s = there.services.find(x => x.id === which.value);
    server.hidden = which.value !== OTHER;
    host.required = !server.hidden;
    login.placeholder = address.value.trim();
    replace(about, s ? h('p', { class: 'small' }, s.about, ' ', h('a', { href: s.password, target: '_blank', rel: 'noopener noreferrer' }, t('앱 비밀번호 만들러 가기 ↗')))
      : which.value === OTHER && h('p', { class: 'small' }, t('메일 서비스의 도움말에서 IMAP 서버 주소를 찾아 적으세요. 앱 비밀번호를 만들 수 있으면 그것을 넣으세요.')));
  }
  address.addEventListener('input', draw);
  which.addEventListener('change', () => { picked = which.value; draw(); });
  const f = form({ class: 'mail-connect' }, async (_, b) => { await act(b, async () => {
    const own = which.value === OTHER, s = there.services.find(x => x.id === which.value);
    const box: Box = await mail.post('/boxes', { address: address.value.trim(), password: password.value, since: dayOf(Number(since.value)), host: own ? host.value.trim() : s?.host, port: own ? Number(port.value) : s?.port, ...(own && login.value.trim() && { login: login.value.trim() }) });
    password.value = '';
    flash('ok', t('{address} 을(를) 이었습니다.', { address: box.address }));
    done();
  }); },
    h('div', { class: 'fields' }, h('label', null, t('메일 주소'), address), h('label', null, t('메일 서비스'), which)), server, about,
    h('div', { class: 'fields' }, h('label', null, t('앱 비밀번호'), password), h('label', null, t('언제부터의 메일을'), since)),
    h('p', { class: 'actions' }, h('button', { type: 'submit' }, t('잇기')), help(t('비밀번호는 잠가서 두고 다시 보여 주지 않습니다. 이 사이트는 메일을 읽기만 합니다. 보내거나, 지우거나, 읽음으로 바꾸는 일은 없습니다.'))));
  draw();
  return section(there.boxes.length ? t('메일함 더 잇기') : t('메일함 잇기'), f);
}

/** Another password for a mailbox that is connected. */
export async function password(b: Box, services: Service[], after: () => void): Promise<void> {
  const s = services.find(x => x.host === b.host), field = h('input', { type: 'password', autocomplete: 'new-password', 'aria-label': t('앱 비밀번호') });
  if (await dialog(t('비밀번호 바꾸기'), [h('p', { class: 'small' }, b.address), h('label', null, t('앱 비밀번호'), field), s && h('p', { class: 'small' }, h('a', { href: s.password, target: '_blank', rel: 'noopener noreferrer' }, t('앱 비밀번호 만들러 가기 ↗')))], { ok: t('바꾸기') }))
    await act(null, async () => { await mail.patch(`/boxes/${b.id}`, { password: field.value }); after(); });
}
