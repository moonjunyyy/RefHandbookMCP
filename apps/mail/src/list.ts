// What was received, the newest first, looked through by words and by the rule that let it in; and the message that is open beside
// it (where there is no room for both, in its place). While a mailbox is being read the list fills by itself.

import { brief, button, choice, empty, flash, frame, h, keys, link, main, message, pageHead, primaryLink, replace, section, title } from '/auth/static/site.js';
import type { AppContext, Child } from '/auth/static/site.js';
import { connect } from './connect';
import { t } from './i18n';
import { dated } from '/apps/site/shared/1/dated.js';
import { follow, mail, n, who } from './lib';
import type { Box, Boxes, Listed, Short } from './lib';
import { read } from './read';

const PAUSE = 250;  // ms of quiet before what is written is looked for

export async function list(id: string, ctx: AppContext): Promise<void> {
  title(t('메일'));
  if (!frame.uid) { replace(main(), pageHead(t('메일')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=${encodeURIComponent('/mail')}`, t('로그인')))); return; }
  const asked = new URLSearchParams(location.search);
  let q = asked.get('q') ?? '', rule = asked.get('rule') ?? '', box = asked.get('box') ?? '', open = id;
  let there: Boxes = await mail.get('/boxes');
  if (!there.boxes.length) { replace(main(), pageHead(t('메일')), connect(there)); return; }
  if (!there.rules) { replace(main(), pageHead(t('메일')), section('', h('p', null, t('메일함을 이었습니다. 받을 문구를 정하면 그것이 든 메일만 들어옵니다.')), h('p', { class: 'actions' }, primaryLink('/mail/rules', t('받을 것 정하기'))))); return; }

  const query = (more: Record<string, string> = {}): string => new URLSearchParams(Object.entries({ q, rule, box, ...more }).filter(x => x[1])).toString();
  const at = (mid = ''): string => `/mail${mid ? `/m/${mid}` : ''}${query() ? `?${query()}` : ''}`;
  let d: Listed = await mail.get(`/messages?${query()}`), all: Short[] = d.messages;

  const said = h('div', { class: 'mail-state' }), rows = h('ul', { class: 'mail-rows' }), foot = h('p', { class: 'actions' }), one = h('div', { class: 'mail-side', 'aria-live': 'polite' }), which = h('div', { class: 'mail-which' });
  const field = h('input', { type: 'search', value: q, placeholder: t('받은 메일에서 찾기'), 'aria-label': t('받은 메일에서 찾기') });
  let quiet = 0, asking = 0, clear = (): void => undefined;
  field.addEventListener('input', () => { clearTimeout(quiet); quiet = window.setTimeout(() => { q = field.value.trim(); void again(); }, PAUSE); });

  const unread = (m: Short): boolean => !m.seen && !m.opened;
  const row = (m: Short): HTMLElement => {
    const names = m.rules.map(r => d.rules.find(x => x.id === r)?.name).filter(Boolean);
    const a = h('a', { href: at(m.id), 'aria-current': m.id === open ? 'true' : null },
      h('span', { class: 'mail-who' }, unread(m) && h('span', { class: 'mail-unread', title: t('안 읽음') }, h('span', { class: 'mail-new', 'aria-hidden': 'true' }), h('span', { class: 'sr-only' }, t('안 읽음'))), who(m.from)),
      h('span', { class: 'mail-line' }, h('span', { class: 'mail-subject' }, m.star && '★ ', m.subject || t('(제목 없음)')), ' ', h('span', { class: 'mail-begins' }, m.begins)),
      h('span', { class: 'mail-more' }, m.files > 0 && h('span', { class: 'badge' }, t('첨부 {n}', { n: m.files })), !rule && d.rules.length > 1 && names.length > 0 && h('span', { class: 'mail-rule' }, names.join(', '))),
      h('time', { class: 'mail-when', datetime: new Date(m.at * 1000).toISOString() }, brief(new Date(m.at * 1000))));
    a.addEventListener('click', ev => { if (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button) return; ev.preventDefault(); ev.stopPropagation(); void show(m.id); });
    return h('li', { class: unread(m) ? 'unread' : null, 'data-id': m.id }, a);
  };
  function draw(): void {
    replace(which, d.rules.length > 1 && choice([['', [t('전체'), ' ', h('span', { class: 'badge' }, n(d.all))]], ...d.rules.map((r): [string, Child] => [r.id, [r.name, ' ', h('span', { class: 'badge' }, n(r.n))]])], rule, v => { rule = v; void again(); }, { 'aria-label': t('받은 까닭'), 'data-row': 'mail-rules' }),
      d.boxes.length > 1 && h('select', { 'aria-label': t('메일함'), onchange: (ev: Event) => { box = (ev.target as HTMLSelectElement).value; void again(); } }, h('option', { value: '' }, t('모든 메일함')), d.boxes.map(b => h('option', { value: b.id, selected: b.id === box }, b.address))));
    const els = all.map(row);
    replace(rows, els);
    dated(rows, els.map((el, i) => ({ el, at: all[i].at })));  // by their day (site-frame U121, R38)
    replace(foot, !all.length ? h('span', { class: 'empty muted' }, q || rule || box ? t('찾는 메일이 없습니다.') : there.boxes.some(b => b.reading) ? t('메일함을 훑고 있습니다. 맞는 메일이 나오는 대로 섭니다.') : t('아직 맞는 메일이 없습니다.')) : d.more && button(t('더 보기'), more, 'secondary'));
  }
  function state(): void {
    const wrong = (b: Box): Child => h('p', { class: `flash ${b.stopped ? 'error' : 'info'}` }, h('b', null, b.address), ' ', b.why, ' ', link(b.state === 'rule' ? '/mail/rules' : '/mail/boxes', b.state === 'rule' ? t('받을 것 편집') : t('메일함 보기')));
    const busy = there.boxes.filter(b => b.reading && b.through < 1);
    replace(said, there.boxes.filter(b => b.why).map(wrong), busy.length > 0 && h('p', { class: 'small muted', role: 'status' }, t('메일함을 훑는 중입니다: {share}', { share: busy.map(b => (there.boxes.length > 1 ? `${b.address} ` : '') + `${Math.floor(b.through * 100)}%`).join(', ') })));
  }
  async function again(): Promise<void> {
    const mine = ++asking;
    try {
      const got: Listed = await mail.get(`/messages?${query()}`);
      if (mine !== asking) return;
      d = got; all = got.messages;
      if (!open) history.replaceState(history.state, '', at());
      draw();
    } catch (e) { if (mine === asking) flash('error', message(e)); }
  }
  async function more(): Promise<void> {
    const got: Listed = await mail.get(`/messages?${query({ before: all[all.length - 1].next })}`);
    d = { ...got }; all = [...all, ...got.messages.filter(x => !all.some(y => y.id === x.id))];
    draw();
  }
  /** Opens one beside the list. `first`: the address is there already. */
  async function show(mid: string, first = false): Promise<void> {
    if (!first && !ctx.move(at(mid))) return;
    open = mid;
    for (const a of rows.querySelectorAll('a')) if (a.closest('li')!.dataset.id === mid) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
    page.classList.toggle('open', !!mid);
    clear();
    if (!mid) { replace(one); title(t('메일')); return; }
    try {
      const got = await read(mid, () => { void show(''); rows.querySelector<HTMLElement>(`[data-id="${mid}"] a`)?.focus(); });
      if (open !== mid) { got.clear(); return; }
      clear = got.clear;
      replace(one, got.el);
      title(got.message.subject || t('(제목 없음)'));
      const m = all.find(x => x.id === mid);
      if (m && unread(m)) { m.opened = true; rows.querySelector(`[data-id="${mid}"]`)?.classList.remove('unread'); rows.querySelector(`[data-id="${mid}"] .mail-unread`)?.remove(); }
      if (!first) got.el.querySelector<HTMLElement>('h2')?.focus({ preventScroll: true });
      if (page.getBoundingClientRect().top < 0) page.scrollIntoView({ block: 'start' });
      rows.querySelector(`[data-id="${mid}"]`)?.scrollIntoView({ block: 'nearest' });
    } catch (e) { if (open === mid) replace(one, h('div', { class: 'card' }, h('p', { class: 'mail-back' }, button(t('목록'), () => { void show(''); }, 'link back-to')), empty(message(e)))); }
  }
  const step = (by: number): void => { const i = all.findIndex(x => x.id === open), to = all[i < 0 ? 0 : i + by]; if (to) void show(to.id); };

  const page = h('div', { class: `mail${id ? ' open' : ''}` }, h('div', { class: 'mail-list' }, h('div', { class: 'mail-tools' }, field, which), said, rows, foot), one);
  replace(main(), pageHead(t('메일')), page);
  keys([{ key: '/', label: t('찾기'), run: () => field.focus() }, { key: 'j', label: t('다음 메일'), run: () => step(1) }, { key: 'k', label: t('이전 메일'), run: () => step(-1) }, { key: 'Escape', label: t('닫기'), run: () => show(''), when: () => !!open }]);
  draw(); state();
  if (id) await show(id, true);
  let had = there.boxes.reduce((x, b) => x + b.n, 0);
  follow(page, () => mail.get('/boxes'), (now: Boxes) => {
    there = now; state();
    const has = now.boxes.reduce((x, b) => x + b.n, 0);
    if (has !== had) { had = has; if (all.length <= 50) void again(); }
    return now.boxes.some(b => b.reading);
  }, there.boxes.some(b => b.reading));
}
