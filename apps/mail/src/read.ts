// One message, read: whose it is, what it says as a page or as plain letters, and its files, each fetched from the mailbox as it is asked for.

import { button, choice, h, help, meta, replace, size, tag, when } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { t } from './i18n';
import { mail, who } from './lib';
import type { FileOf, Message, Person } from './lib';
import { paper } from './paper';

const fileAt = (m: Message, f: FileOf, show = false): string => `/mail/api/v1/messages/${m.id}/files/${f.n}${show ? '?show=1' : ''}`;
const person = (p: Person): Child => (p.name && p.name !== p.address ? [h('b', null, p.name), ' ', h('span', { class: 'muted' }, p.address)] : h('b', null, p.address));

/** Letters with what is an address of the web in them made a link. */
function linked(text: string): Child[] {
  const out: Child[] = [];
  let end = 0;
  for (const m of text.matchAll(/https?:\/\/[^\s<>"'“”‘’]+/g)) {
    const url = m[0].replace(/[).,;:!?\]}>]+$/, '');
    out.push(text.slice(end, m.index), h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, url));
    end = m.index + url.length;
  }
  return [...out, text.slice(end)];
}

const AS = 'mail:as';  // how messages are looked at in this browser: as the pages they were sent as, or their letters alone
const kept = (): string | null => { try { return localStorage.getItem(AS); } catch { return null; } };
const keep = (as: string): void => { try { localStorage.setItem(AS, as); } catch { /* full, or refused: it is asked again */ } };

/** `back`: to the list, where it is not beside this. */
export async function read(id: string, back: () => void): Promise<{ el: HTMLElement; message: Message; clear: () => void }> {
  const m: Message = await mail.get(`/messages/${id}`);
  const made: string[] = [], shown = new Map<string, Promise<string | null>>();  // the files that stand in the page, each fetched once, one after the other
  let last: Promise<unknown> = Promise.resolve();
  const cid = (name: string): Promise<string | null> => {
    const f = m.files.find(x => x.cid === name);
    if (!f) return Promise.resolve(null);
    if (!shown.has(name)) {
      const got = last.then(async () => { const r = await fetch(fileAt(m, f, true), { credentials: 'same-origin' }); if (!r.ok) return null; const u = URL.createObjectURL(await r.blob()); made.push(u); return u; }).catch(() => null);
      last = got;
      shown.set(name, got);
    }
    return shown.get(name)!;
  };
  const said = h('div', { class: 'mail-said' });
  let pictures = false;
  const first = m.page && kept() !== 'text' ? 'page' : 'text';
  const draw = (as: string): void => {
    if (as === 'text') { replace(said, h('div', { class: 'mail-text' }, m.text ? linked(m.text) : h('span', { class: 'muted' }, t('글이 없는 메일입니다.')))); return; }
    const p = paper(m.page, m.subject || t('(제목 없음)'), { pictures, cid });
    replace(said, p.outside > 0 && h('p', { class: 'mail-outside small' }, t('바깥에 있는 그림을 가져오지 않았습니다.'), ' ', button(t('그림 보기'), () => { pictures = true; draw('page'); }, 'link'),
      help(t('메일의 그림을 바깥 서버에서 가져오면, 보낸 쪽은 이 메일을 언제 열었는지 알 수 있습니다.'))), p.el);
  };
  const files = m.files.filter(f => !(f.cid && f.type.startsWith('image/') && m.page.includes(f.cid)));
  const el = h('article', { class: 'mail-one card', 'data-id': m.id },
    h('p', { class: 'mail-back' }, button(t('목록'), back, 'link back-to')),
    h('h2', { tabindex: '-1' }, m.subject || t('(제목 없음)')),
    h('dl', { class: 'mail-head' }, h('dt', null, t('보낸 사람')), h('dd', null, person(m.from)), m.to.length > 0 && [h('dt', null, t('받는 사람')),
      h('dd', null, m.to.length > 3 ? h('details', null, h('summary', null, t('{name} 외 {n}명', { name: who(m.to[0]), n: m.to.length - 1 })), m.to.map(p => h('div', null, person(p)))) : m.to.map((p, i) => [i > 0 && ', ', person(p)]))],
      h('dt', null, t('때')), h('dd', null, when(m.at))),
    h('div', { class: 'mail-bar' }, m.page && choice([['page', t('원래 모양')], ['text', t('글만')]], first, v => { keep(v); draw(v); }, { 'aria-label': t('보는 법') }),
      h('span', { class: 'mail-tags' }, m.rules.map(r => tag(r.name))),
      m.there && h('a', { href: m.there, target: '_blank', rel: 'noopener noreferrer' }, t('메일함에서 열기'))),
    files.length > 0 && h('ul', { class: 'mail-files' }, files.map(f => h('li', null, h('a', { href: fileAt(m, f), download: f.name || 'file' }, f.name || t('이름 없는 파일')), ' ', h('span', { class: 'muted small' }, size(f.size))))),
    said, m.cut && meta(t('긴 메일이라 앞부분만 두었습니다. 나머지는 메일함에 있습니다.')));
  draw(first);
  return { el, message: m, clear: () => { for (const u of made) URL.revokeObjectURL(u); } };
}
