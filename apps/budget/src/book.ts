// A book (/budget, docs/budget.md): of a month, of a year or of all there is, what was planned and what was spent, a category a row of two
// bars; what each came to stands under them, row by row, as the notes have it. A line at the top writes. Nothing is kept here: every number is
// the notes' own, and what they say that could not be understood is said, with the way to put it right.

import { button, choice, dialog, empty, flash, fold, folds, frame, go as open, groupHead, h, href, keys, main, menuButton, message, pageHead, primaryLink, ref, replace, section, title } from '/auth/static/site.js';
import type { Child, MenuSection } from '/auth/static/site.js';
import { spanKeys, spans } from '/apps/site/shared/1/spans.js';
import { columnsWord, entry, fields, roleWord } from './entry';
import { t } from './i18n';
import { amounts, budget, count, dateWord, daysLeft, highest, money, monthWord, plus, row, today, whole } from './lib';
import type { Book, Books, Group, Item, Side, Span, Undo, View, Where } from './lib';

const LAST = 'budget.book';  // the one this browser looked at last
const SHOWN = 60;            // rows drawn before the rest are asked for
const PAST = 12;             // months set beside one another
const LIST = 'budget-categories';

export async function book(): Promise<void> {
  title(t('가계부'));
  keys([]);
  if (!frame.uid) { replace(main(), pageHead(t('가계부')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=/budget`, t('로그인')))); return; }
  const q = new URLSearchParams(location.search);
  let at = /^\d{4}-(0[1-9]|1[0-2])$/.test(q.get('at') ?? '') ? q.get('at')! : today().slice(0, 7);
  let span = (['month', 'year', 'all'] as const).find(s => s === q.get('span')) ?? null as Span | null;
  let all: Books = await budget.get(`/books?today=${today()}`);
  let last = '';
  try { last = localStorage.getItem(LAST) ?? ''; } catch { /* off */ }
  const want = q.get('book') ?? '';
  let one: Book | undefined = all.books.find(b => b.id === want) ?? (want ? undefined : all.books.find(b => b.id === last) ?? all.books[0]);
  if (want && !one) {  // one whose notes are not there yet
    const vault = all.vaults.find(v => want.startsWith(`${v.id}/`));
    if (vault) one = { id: want, label: want.slice(vault.id.length + 1), name: want.slice(vault.id.length + 1), vault: vault.id, in: vault.name, shared: vault.shared, folder: want.slice(vault.id.length + 1), months: 0, notes: 0, last: '' };
  }
  if (!one) { begin(); return; }
  let mine: Book = one, view: View, picked: { side: Side; category: string } | null = null, shown = SHOWN, asking = 0;

  const bar = h('div', { class: 'budget-bar' }), told = h('div', { class: 'budget-told' }), bars = h('div', { class: 'budget-bars' }), rows = h('div', { class: 'budget-rows' }), foot = h('div', { class: 'budget-foot' });
  const names = h('datalist', { id: LIST });
  const where = (): Record<string, unknown> => ({ vault: mine.vault, folder: mine.folder, today: today() });
  const line = entry(where, LIST, async (did, n, day) => {
    const month = day.slice(0, 7), away = view.span !== 'all' && !(view.span === 'month' ? month === at : month.slice(0, 4) === at.slice(0, 4));
    if (away) at = month;
    await load();
    done(did, n > 1 ? t('{n}건을 적었습니다.', { n: count(n) }) : t('적었습니다.'));
  });
  replace(main(), pageHead(t('가계부')), h('div', { class: 'budget' }, bar, line.el, names, told, bars, rows, foot));
  keys([{ key: 'n', label: t('적기'), run: () => line.focus() }, { key: 'ArrowLeft', label: t('앞의 달'), run: () => step(-1) }, { key: 'ArrowRight', label: t('다음 달'), run: () => step(1) },
        { key: 'Escape', label: t('모두 보기'), run: () => pick(null), when: () => !!picked }]);

  // ── what is looked at
  function address(): void {
    const p = new URLSearchParams();
    if (mine.id !== all.books[0]?.id) p.set('book', mine.id);
    if (at !== today().slice(0, 7)) p.set('at', at);
    if (view.span !== view.opens) p.set('span', view.span);
    history.replaceState(null, '', p.size ? `/budget?${p}` : '/budget');
    try { localStorage.setItem(LAST, mine.id); } catch { /* off */ }
  }
  async function load(): Promise<void> {
    const n = ++asking, p = new URLSearchParams({ vault: mine.vault, folder: mine.folder, at, today: today(), ...(span ? { span } : {}) });
    const got: View = await budget.get(`/book?${p}`);
    if (n !== asking) return;
    view = got;
    if (picked && !view[picked.side].some(g => g.category === picked!.category)) picked = null;
    address(); draw();
  }
  const again = (): void => void load().catch(e => flash('error', message(e)));
  const step = (n: number): void => { if (view.span === 'all') return; at = plus(at, view.span === 'year' ? 12 * n : n); shown = SHOWN; again(); };
  function pick(p: typeof picked): void {
    picked = p && picked && p.side === picked.side && p.category === picked.category ? null : p;
    shown = SHOWN;
    draw();
    if (picked) rows.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  // ── what was done to the notes, and the way back
  function done(did: Undo, text: string): void {
    flash('ok', text, did.undo.length ? { label: t('되돌리기'), run: () => void budget.post('/undo', { ...where(), undo: did.undo }).then(load).catch(e => flash('error', message(e))) } : undefined);
  }
  async function act(how: () => Promise<Undo>, text: string): Promise<void> {
    try { const did = await how(); await load(); done(did, text); } catch (e) { flash('error', message(e)); again(); }
  }
  const spot = ({ path, line: n, was }: Where): Where => ({ path, line: n, was });

  // ── drawn
  const m = (n: number): string => money(n, view.currency);
  const noteLink = (path: string, words: Child = path.replace(/\.md$/, '')): HTMLElement => ref('note', `${mine.vault}/${path}`, words);

  function draw(): void {
    replace(names, view.categories.map(c => h('option', { value: c })));
    drawBar(); drawTold(); drawBars(); drawRows(); drawFoot();
  }
  function drawBar(): void {
    const NEW = '+';
    const pickBook = all.books.length > 1 || all.vaults.length > 1 ? h('select', { 'aria-label': t('가계부'), class: 'budget-which', onchange: (ev: Event) => {
      const v = (ev.target as HTMLSelectElement).value;
      if (v === NEW) { (ev.target as HTMLSelectElement).value = mine.id; void make(); return; }
      mine = all.books.find(b => b.id === v) ?? mine; span = null; picked = null; again();
    } }, [...all.books, ...(all.books.some(b => b.id === mine.id) ? [] : [mine])].map(b => h('option', { value: b.id, selected: b.id === mine.id }, b.label)), h('option', { value: NEW }, t('새 가계부…'))) : h('span', { class: 'budget-which' }, mine.label);
    const when = view.span === 'all' ? t('지금까지 모두') : view.span === 'year' ? t('{y}년', { y: at.slice(0, 4) }) : monthWord(at);
    const move = (n: number, word: string, sign: string): HTMLElement => h('button', { type: 'button', class: 'secondary budget-step', 'aria-label': word, title: word, onclick: () => step(n) }, sign);
    replace(bar, pickBook,
      h('div', { class: 'budget-when' }, view.span !== 'all' && move(-1, view.span === 'year' ? t('앞의 해') : t('앞의 달'), '‹'), h('strong', { 'aria-live': 'polite' }, when), view.span !== 'all' && move(1, view.span === 'year' ? t('다음 해') : t('다음 달'), '›')),
      choice([['month', t('달')], ['year', t('해')], ['all', t('모두')]], view.span, v => { span = v as Span; again(); }, { 'aria-label': t('얼마 동안'), 'data-row': 'budget-span' }));
  }

  /** What the notes say that could not be read, or that may have been meant otherwise. */
  function drawTold(): void {
    const say = (w: Where, body: Record<string, unknown>, text: string): Promise<void> => act(() => budget.post('/say', { ...where(), ...spot(w), ...body }), text);
    const WHY: Record<string, string> = { amount: t('금액을 읽지 못했습니다'), empty: t('금액이 비었습니다'), day: t('날짜를 읽지 못했습니다'), cancelled: t('취소된 것이라 세지 않았습니다') };
    const lines: HTMLElement[] = [
      ...view.unknown.map(x => h('li', null, h('div', null, noteLink(x.path), ' · ', x.head.filter(Boolean).join(' | ') || t('{n}줄의 표', { n: count(x.rows) })),
        x.broken ? h('div', { class: 'small' }, t('머리글과 그 아래 줄의 칸 수가 달라 표가 되지 않았습니다. 노트에서 고치세요.'))
          : h('div', { class: 'budget-ask' }, t('무엇의 표인지 알 수 없습니다.'), ' ', button(t('계획입니다'), () => say(x, { column: null, role: 'plan' }, t('노트에 적었습니다.')), 'secondary'), button(t('쓴 것입니다'), () => say(x, { column: null, role: 'spent' }, t('노트에 적었습니다.')), 'secondary')))),
      ...view.doubts.map(x => h('li', null, h('div', null, noteLink(x.path)), h('div', { class: 'budget-ask' }, t('{role}의 칸이 확실하지 않습니다. 지금은 {name}입니다.', { role: roleWord(x.role), name: x.columns[0].name || t('{n}번째 칸', { n: x.columns[0].n + 1 }) }), ' ',
        x.columns.map(c => button(c.name || t('{n}번째 칸', { n: c.n + 1 }), () => say(x, { column: c.n, role: x.role }, t('노트에 적었습니다.')), 'secondary'))))),
      ...view.unread.filter(x => x.why !== 'cancelled').map(x => h('li', null, h('div', null, noteLink(x.path), ' · ', x.text), h('div', { class: 'small' }, WHY[x.why], x.counted ? ` ${t('이 달의 것으로 세었습니다.')}` : ''))),
      ...view.sums.map(x => h('li', null, h('div', null, noteLink(x.path)), h('div', { class: 'small' }, t('노트의 합계는 {said}인데, 세면 {counted}입니다.', { said: m(x.said), counted: m(x.counted) }))))];
    const gone = view.unread.filter(x => x.why === 'cancelled').length;
    const quiet = [view.others.length > 0 && t('다른 통화는 더하지 않았습니다: {list}', { list: view.others.map(o => `${money(o.out || o.in, o.currency)}`).join(', ') }),
      view.elsewhere > 0 && t('이 달의 노트에 있는 {n}건은 날짜가 다른 달이라 그 달에 셉니다.', { n: count(view.elsewhere) }),
      gone > 0 && t('취소된 {n}건은 세지 않았습니다.', { n: count(gone) }),
      view.left > 0 && t('내역이 있어, 계획의 표에 적힌 쓴 돈 {n}건은 더하지 않았습니다.', { n: count(view.left) })].filter(Boolean);
    replace(told, lines.length > 0 && fold({ title: t('알아보지 못한 것'), aside: h('span', { class: 'badge' }, count(lines.length)), body: () => h('ul', { class: 'budget-asks' }, lines), open: lines.length < 4 && (view.unknown.length > 0 || view.doubts.length > 0) }),
      quiet.map(x => h('p', { class: 'small muted' }, x)));
  }

  function drawBars(): void {
    const left = view.span === 'month' ? daysLeft(at) : 0, lately = (g: Group) => g.items.slice(0, 3).map(i => ({ name: dateWord(i.day), text: `${i.what || i.category || t('내용 없음')} ${m(i.amount)}` }));
    const side = (s: Side): Child => {
      const groups = view[s];
      if (!groups.length) return null;
      const all_ = whole(groups), sum = row(`${s}:`, s === 'out' ? t('모두') : t('들어온 것 모두'), all_, { currency: view.currency, side: s, left, open: () => pick(null), name: [h('strong', null, s === 'out' ? t('모두') : t('들어온 것 모두')), all_.plan !== null && h('span', { class: 'budget-of small' }, `${m(all_.spent)} / ${m(all_.plan)}`)] });
      const list = groups.map(g => {
        const name = g.category || t('분류 없음'), on = picked?.side === s && picked.category === g.category;
        return row(`${s}:${g.category}`, name, g, { currency: view.currency, side: s, left, more: lately(g), open: () => pick({ side: s, category: g.category }),
          name: h('button', { type: 'button', class: 'budget-name', 'aria-pressed': String(on), onclick: () => pick({ side: s, category: g.category }) }, name) });
      });
      return h('div', { class: 'budget-side', 'data-side': s }, h('div', { class: 'budget-whole' }, spans([sum], { lo: 0, hi: highest([all_]) || 1, marks: [] })), spans(list, amounts(highest(groups))));
    };
    const planned = [...view.out, ...view.in].some(g => g.plan !== null), over = view.out.some(g => g.plan !== null && g.spent > g.plan);
    const nothing = !view.out.length && !view.in.length;
    replace(bars, nothing ? h('div', null, empty(view.span === 'month' ? t('{month}에 적힌 것이 없습니다.', { month: monthWord(at) }) : t('이 동안 적힌 것이 없습니다.')), view.span === 'month' && !view.note.there && h('p', { class: 'actions' }, begun()))
      : [planned && spanKeys([['plan', t('계획')], ['real', t('쓴 돈')], ...(over ? [['over', t('넘긴 돈')] as ['over', string]] : [])]), side('out'), side('in'),
        view.plan_of === 'any' && view.span === 'month' && h('p', { class: 'small muted' }, t('달이 적히지 않은 계획을 이 달에 견주었습니다.'))]);
    for (const li of bars.querySelectorAll<HTMLElement>('.span-row')) li.classList.toggle('sel', !!picked && li.dataset.span === `${picked.side}:${picked.category}`);
  }
  const begun = (): HTMLElement => button(view.months.some(x => x.month < at) ? t('지난달 계획을 이어받아 시작') : t('계획부터 적기'), async () => {
    if (view.months.some(x => x.month < at)) await act(() => budget.post('/month', { ...where(), at }), t('{path} 노트를 만들었습니다.', { path: view.note.path }));
    else askPlan('', null, 'out');
  });

  // ── what is planned for a category
  function askPlan(category: string, plan: number | null, side: Side): void {
    const name = h('input', { type: 'text', value: category, readonly: !!category, required: true, autocomplete: 'off', list: category ? null : LIST });
    const amount = h('input', { type: 'text', inputmode: 'decimal', value: plan === null ? '' : money(plan), autocomplete: 'off' });
    const way = h('select', null, h('option', { value: 'out', selected: side === 'out' }, t('쓸 돈')), h('option', { value: 'in', selected: side === 'in' }, t('들어올 돈')));
    const asked = dialog(category ? t('{name} 의 계획', { name: category }) : t('계획 더하기'), h('div', { class: 'budget-plan' }, h('label', null, t('분류'), name), h('label', null, t('금액'), amount), !category && h('label', null, t('들고 남'), way)), { ok: t('저장') });
    (category ? amount : name).focus();
    void asked.then(async ok => {
      if (!ok || !name.value.trim()) return;
      await act(() => budget.put('/plan', { ...where(), at, span: view.span, category: name.value.trim(), amount: amount.value.trim() || null, side: way.value }), amount.value.trim() ? t('계획을 적었습니다.') : t('계획에서 뺐습니다.'));
    });
  }

  // ── row by row
  function drawRows(): void {
    const g = picked && view[picked.side].find(x => x.category === picked!.category);
    const list = (g ? g.items : [...view.out, ...view.in].flatMap(x => x.items).sort((a, b) => (b.day || b.month).localeCompare(a.day || a.month) || b.path.localeCompare(a.path) || b.line - a.line));
    const mayPlan = view.plan_of !== 'months' && view.plan_of !== 'sum';
    const head = h('div', { class: 'budget-head' }, h('h2', null, g ? g.category || t('분류 없음') : t('내역'), ' ', h('span', { class: 'badge' }, count(list.length))),
      h('span', { class: 'actions' }, g && button(t('모두 보기'), () => pick(null), 'link'), mayPlan && g?.category && button(g.plan === null ? t('계획 적기') : t('계획 고치기'), () => askPlan(g.category, g.plan, picked!.side), 'secondary'), mayPlan && !g && button(t('계획 더하기'), () => askPlan('', null, 'out'), 'secondary')));
    replace(rows, (list.length > 0 || g || view.out.length + view.in.length > 0) && head, list.length > 0 && h('ul', { class: 'budget-items' }, list.slice(0, shown).map(i => item(i, !g))),
      list.length > shown && h('p', { class: 'actions' }, button(t('{n}개 더', { n: count(list.length - shown) }), () => { shown += 4 * SHOWN; drawRows(); }, 'secondary')));
  }
  function item(i: Item, whose: boolean): HTMLElement {
    const li = h('li'), note = href('note', `${mine.vault}/${i.path}`);
    const acts = (): MenuSection[] => [{ title: `${dateWord(i.day)} ${i.what || i.category}`, items: [{ label: t('고치기'), run: edit }, { label: t('지우기'), danger: true, run: () => act(() => budget.post('/off', { ...where(), ...spot(i) }), t('지웠습니다.')) }] },
      { items: note ? [{ label: t('노트에서 보기'), detail: i.path, run: () => open(note) }] : [] }];
    function edit(): void {
      const f = fields(i, LIST);
      const form = h('form', { class: 'budget-edit' }, f.el, h('span', { class: 'actions' }, h('button', { type: 'submit' }, t('저장')), button(t('그만두기'), show, 'secondary')));
      form.addEventListener('submit', ev => { ev.preventDefault(); if (f.ok()) void act(() => budget.patch('/rows', { ...where(), ...spot(i), to: f.value() }), t('고쳤습니다.')); });
      form.addEventListener('keydown', ev => { if (ev.key === 'Escape') { ev.stopPropagation(); show(); } });
      replace(li, form);
      f.amount.focus(); f.amount.select();
    }
    function show(): void {
      replace(li, h('button', { type: 'button', class: 'budget-item', title: t('고치기'), onclick: edit },
        h('span', { class: 'budget-day' }, dateWord(i.day)), h('span', { class: 'budget-what' }, i.what || h('span', { class: 'muted' }, t('내용 없음'))), whose && h('span', { class: 'budget-cat muted small' }, i.category),
        h('span', { class: `budget-sum${i.side === 'in' ? ' in' : ''}` }, i.side === 'in' && i.amount > 0 ? `+${m(i.amount)}` : m(i.amount))), menuButton(acts));
    }
    show();
    return li;
  }

  // ── the other months, and how the notes were read
  function drawFoot(): void {
    const past = view.months.slice(-PAST);
    const each = past.map(x => row(x.month, monthWord(x.month), x, { currency: view.currency, open: () => go(x.month), more: x.in ? [{ name: t('들어온 돈'), text: m(x.in) }] : [],
      name: h('button', { type: 'button', class: 'budget-name', 'aria-current': view.span === 'month' && x.month === at ? 'true' : null, onclick: () => go(x.month) }, monthWord(x.month)) }));
    replace(foot, past.length > 1 && h('div', { class: 'budget-months' }, groupHead(t('달마다')), spans(each, amounts(highest(past)))),
      view.tables.length > 0 && folds([fold({ title: t('읽은 표'), aside: h('span', { class: 'badge' }, count(view.tables.length)), body: () => h('ul', { class: 'budget-asks' }, view.tables.map(x => h('li', null,
        h('div', null, noteLink(x.path), x.over[0] ? ` › ${x.over[0]}` : ''), h('div', { class: 'small muted' }, `${x.kind === 'plan' ? t('계획') : x.side === 'in' ? t('들어온 것') : t('쓴 것')} · ${t('{n}줄', { n: count(x.rows) })} · ${columnsWord(x.columns)}`, x.flipped ? ` · ${t('빼기로 적힌 것이 쓴 돈')}` : '')))) })]),
      h('p', { class: 'small' }, view.span === 'month' && view.note.there ? noteLink(view.note.path, t('{path} 노트 열기', { path: view.note.path.replace(/\.md$/, '') })) : null));
  }
  function go(month: string): void { at = month; span = 'month'; shown = SHOWN; again(); scrollTo({ top: 0 }); }

  // ── one more
  async function make(): Promise<void> {
    const f = starting(all);
    if (!await dialog(t('새 가계부'), f.el, { ok: t('만들기') })) return;
    try { await budget.post('/month', { ...f.value(), today: today(), at: today().slice(0, 7) }); } catch (e) { flash('error', message(e)); return; }
    all = await budget.get(`/books?today=${today()}`);
    const v = f.value(), made = all.books.find(b => b.vault === v.vault && b.folder === v.folder);
    if (made) { mine = made; at = today().slice(0, 7); span = null; picked = null; }
    await load();
  }

  await load();
}

/** Where a new book is to be: a vault, and a folder in it. */
function starting(all: Books): { el: HTMLElement; value(): { vault: string; folder: string } } {
  const vault = h('select', null, all.vaults.map(v => h('option', { value: v.id }, v.name))), folder = h('input', { type: 'text', value: all.folder, required: true, autocomplete: 'off' });
  return { el: h('div', { class: 'budget-plan' }, all.vaults.length > 1 && h('label', null, t('볼트'), vault), h('label', null, t('폴더'), folder)), value: () => ({ vault: vault.value, folder: folder.value.trim().replace(/^\/+|\/+$/g, '') }) };
}

/** Nothing in the notes is a book yet. */
function begin(): void {
  void budget.get(`/books?today=${today()}`).then((all: Books) => {
    if (!all.vaults.length) { replace(main(), pageHead(t('가계부')), section('', h('p', null, t('가계부는 볼트의 노트에 적습니다. 먼저 볼트를 더하세요.')), h('p', { class: 'actions' }, href('app', 'vault') && primaryLink(href('app', 'vault')!, t('노트로 가기'))))); return; }
    const f = starting(all), form = h('form', null, f.el, h('button', { type: 'submit' }, t('시작')));
    form.addEventListener('submit', ev => {
      ev.preventDefault();
      const v = f.value();
      void budget.post('/month', { ...v, today: today(), at: today().slice(0, 7) }).then(() => book()).catch(e => flash('error', message(e)));
    });
    replace(main(), pageHead(t('가계부')), section('', h('p', null, t('한 달에 노트 하나를 두고, 그 안의 표 둘에 계획과 쓴 것을 적습니다. 이미 적어 둔 표가 있는 노트는 저절로 여기에 섭니다.')), form));
  }).catch(e => replace(main(), pageHead(t('가계부')), empty(message(e))));
}
