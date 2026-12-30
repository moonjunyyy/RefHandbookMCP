// What is received: phrases, as many as one likes, and where they are to be found. A message comes in when one of these holds. They
// can be tried on the newest mail there is before they are kept: what they would take, and what they would pass by.

import { api, brief, button, empty, flash, frame, go, h, href, main, pageHead, primaryLink, replace, section, tag, title } from '/auth/static/site.js';
import type { AppContext, Child } from '/auth/static/site.js';
import { conditions } from '/apps/site/shared/1/conditions.js';
import type { Kit, Where } from '/apps/site/shared/1/conditions.js';
import { t } from './i18n';
import { mail, n, who } from './lib';
import type { Boxes, Person, Rule, Rules } from './lib';
import { phrases } from './phrases';

interface Went { subject: string; from: Person; at: number; rules: string[] }
interface Trial { seen: number; took: Went[]; passed: Went[]; since: string }
const FEW = 12;  // of each, before the rest is asked for
const fresh = (): Rule => ({ id: Math.random().toString(36).slice(2, 10).padEnd(6, '0'), name: '', if: { any: false, of: [{ field: 'any', op: 'some', value: '' }] } });

export async function rules(ctx: AppContext): Promise<void> {
  title(t('받을 것'));
  if (!frame.uid) { replace(main(), pageHead(t('받을 것')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=${encodeURIComponent('/mail/rules')}`, t('로그인')))); return; }
  const [d, there] = await Promise.all([mail.get('/rules') as Promise<Rules>, mail.get('/boxes') as Promise<Boxes>]);
  if (!there.boxes.length) { replace(main(), pageHead(t('받을 것')), section('', empty(t('먼저 메일함을 이으세요.')), h('p', { class: 'actions' }, primaryLink('/mail/boxes', t('메일함 잇기'))))); return; }
  const kit: Kit = { tables: d.tables, thing: t('메일'), drawers: { words: { fill: phrases, words: v => String(v).split('\n').join(', ') } } };
  const written = new Map<string, Where>();  // of each rule: what is filled in; a row half written is not asked with
  let all: Rule[] = d.rules.length ? d.rules : [fresh()], kept = said(all), counts = new Map(d.rules.map(r => [r.id, r.n ?? 0]));
  function said(some: Rule[]): string { return JSON.stringify(some.map(r => [r.name, written.get(r.id) ?? r.if])); }
  const whole = (): Rule[] => all.map(r => ({ id: r.id, name: r.name, if: written.get(r.id) ?? r.if })).filter(r => r.if.of.some(c => c.value) || all.length > 1 || d.rules.length > 0);

  const list = h('div', { class: 'mail-rules' }), trial = h('div', { class: 'mail-trial', 'aria-live': 'polite' });
  const save = button(t('저장'), async () => {
    const first = !d.rules.length, now: Rules = await mail.put('/rules', { rules: whole() });
    d.rules = all = now.rules; counts = new Map(now.rules.map(r => [r.id, r.n ?? 0])); written.clear(); kept = said(all);
    flash('ok', t('저장했습니다. 메일함을 이것으로 다시 훑습니다.'));
    if (first) go('/mail'); else { draw(); changed(); }
  });
  function changed(): void { save.disabled = said(all) === kept; }

  const one = (r: Rule): HTMLElement => {
    const name = h('input', { type: 'text', class: 'mail-rule-name', value: r.name, maxlength: 40, placeholder: t('이름 (비우면 문구로)'), 'aria-label': t('이름'), oninput: () => { r.name = name.value; changed(); } });
    return h('article', { class: 'card mail-rule-card', 'data-rule': r.id }, h('div', { class: 'mail-rule-head' }, name, counts.has(r.id) && h('span', { class: 'small muted' }, t('{n}통', { n: n(counts.get(r.id)!) })),
      (all.length > 1 || d.rules.length > 0) && button(t('빼기'), () => { all = all.filter(x => x !== r); written.delete(r.id); draw(); changed(); }, 'link')),
      conditions(kit, written.get(r.id)?.of.length ? written.get(r.id)! : r.if, w => { written.set(r.id, w); changed(); }, { live: true }));
  };
  function draw(): void {
    replace(list, all.map(one), !all.length && empty(t('받을 것이 없으면 아무 메일도 받지 않습니다.')),
      h('p', { class: 'actions' }, all.length < d.most && button(t('받을 것 추가'), () => { all.push(fresh()); draw(); changed(); list.querySelector<HTMLElement>('.mail-rule-card:last-of-type .phrases input')?.focus(); }, 'secondary')));
  }

  const lines = (some: Went[], rule: (id: string) => string): HTMLElement => {
    const ul = h('ul', { class: 'mail-went' }), fill = (most: number): void => replace(ul, some.slice(0, most).map(x => h('li', null, h('span', { class: 'mail-who' }, who(x.from)), h('span', { class: 'mail-subject' }, x.subject || t('(제목 없음)')), h('span', { class: 'mail-more' }, all.length > 1 && x.rules.map(id => tag(rule(id)))), h('time', { class: 'mail-when' }, brief(new Date(x.at * 1000))))),
      some.length > most && h('li', null, button(t('{n}통 더', { n: n(some.length - most) }), () => fill(some.length), 'link')));
    fill(FEW);
    return ul;
  };
  const tryIt = button(t('지금 메일로 해 보기'), async () => {
    const sent = whole();
    if (!sent.length) { flash('error', t('문구를 하나는 적으세요.')); return; }
    replace(trial, h('p', { class: 'small muted', role: 'status' }, t('메일함의 새 메일을 읽어 보는 중입니다…')));
    try {
      const got: Trial = await mail.post('/rules/try', { rules: sent });
      const called = (id: string): string => { const r = sent.find(x => x.id === id); return r?.name || r?.if.of.map(c => c.value.split('\n')[0]).join(', ') || ''; };
      const col = (words: string, some: Went[], none: string): Child => h('div', { class: 'card mail-col' }, h('h2', null, words, ' ', h('span', { class: 'badge' }, n(some.length))), some.length ? lines(some, called) : empty(none));
      replace(trial, h('p', { class: 'small muted' }, t('가장 새로운 메일 {n}통으로 해 본 것입니다. 아직 아무것도 받지 않았습니다.', { n: n(got.seen) })),
        h('div', { class: 'mail-cols' }, col(t('받습니다'), got.took, t('맞는 메일이 없습니다.')), col(t('지나칩니다'), got.passed, t('지나치는 메일이 없습니다.'))));
    } catch (e) { replace(trial); throw e; }
  }, 'secondary');

  replace(main(), pageHead(t('받을 것'), undefined, undefined, { about: [t('이 가운데 하나라도 맞는 메일만 이 사이트로 옵니다'), '. ', t('문구가 들어 있는지는 이 사이트가 직접 봅니다. 큰 글자와 작은 글자는 같게 보고, 줄이 바뀌어도 이어진 것으로 봅니다. 맞지 않는 메일은 아무것도 남기지 않습니다. 받을 것을 바꾸면 메일함을 처음부터 다시 훑어, 새로 맞는 것을 받고 더는 맞지 않는 것을 지웁니다.')] }),
    list, h('div', { class: 'actions mail-do' }, save, tryIt), trial, await models());
  draw(); changed();
  ctx.guard(list, () => said(all) !== kept);
}

/** Whether a model of theirs may read what is received, and where that is said. */
async function models(): Promise<Child> {
  const to = href('trust');
  const said = await api('/auth/api/v1').get('/acting').catch(() => null);
  if (!to || !said) return null;
  const on = (said.apps?.mail?.read ?? said.usual?.read) === 'yes';
  return h('p', { class: 'small muted mail-models' }, on ? t('이어 둔 모델(Claude 등)도 여기로 받은 메일을 읽을 수 있습니다. 받지 않은 메일은 볼 수 없습니다.') : t('이어 둔 모델은 여기로 받은 메일을 읽지 못합니다.'), ' ', h('a', { href: to }, t('바꾸기')));
}
