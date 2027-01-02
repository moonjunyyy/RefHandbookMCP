// How one's blog looks, and what stands at its head (docs/blog.md): its name, address and words, its links, its two pictures,
// and of the site's look what it takes for itself — the colour, the corners, the fonts. Whoever reads it sees it so; a
// blog that takes nothing is seen as its reader has the site.

import { act, button, choice, flash, form, frame, h, help, lookTokens, main, normalizeHex, pageHead, prefs, previewFonts, replace, section, select } from '/auth/static/site.js';
import type { FontKind, LookChoice, LookPrefs } from '/auth/static/site.js';
import { pick } from '/apps/site/shared/1/upload.js';
import { at, blog, called, name, postsPage } from './blog';
import type { BlogOf, Mine } from './blog';
import { t } from './i18n';

const OWN = ['palette', 'accent', 'corner', 'type', 'heading', 'mono'] as const;  // what of the look a blog may have (portal/blog.py LOOKS)

/** The colours a colour of one's own becomes, light and dark, as the site works them out for a person (color.ts): kept with the blog. */
const tones = (look: LookPrefs): { light: Record<string, string>; dark: Record<string, string> } => { const { light, dark } = lookTokens(frame.look, look); return { light, dark }; };

export async function lookPage(): Promise<void> {
  const d = await blog.get('/posts') as Mine;
  if (!d.blog) { history.replaceState(history.state, '', '/blog'); return postsPage(); }
  let b = d.blog;
  const body = h('div', { class: 'settings-controls' });
  let last: Promise<void> = Promise.resolve();
  /** Keeps a change, once the ones before it are kept, and draws what they changed; what it was stays when the site says no.
   * `change` is asked then: of two made one right after the other, the second is a change of what the first left. */
  const keep = (change: () => Record<string, unknown>, focus?: string): Promise<void> => {
    const mine: Promise<void> = last.catch(() => undefined).then(async () => { b = await blog.put('/blog', change()) as BlogOf; if (last === mine) draw(focus); });
    return last = mine;
  };
  const keepLook = (change: Partial<LookPrefs>, focus?: string): void => void act(null, () => keep(() => {
    const look = Object.fromEntries(Object.entries({ ...b.look, ...change }).filter(([, v]) => v)) as LookPrefs;
    return { look, tones: look.accent ? tones(look) : undefined };
  }, focus));

  function words(): HTMLElement {
    const c = called(d.address, d.limits, b);
    const links = h('div', { class: 'blog-links' });
    const line = (x: { label: string; url: string }): HTMLElement => {
      const el = h('div', { class: 'inline-field' }, h('input', { name: 'label', placeholder: t('이름'), 'aria-label': t('링크 이름'), maxlength: 40, value: x.label }),
        h('input', { name: 'url', inputmode: 'url', placeholder: 'https://…', 'aria-label': t('링크 주소'), maxlength: 300, value: x.url }), button(t('빼기'), () => { el.remove(); more(); }, 'link'));
      return el;
    };
    const add = button(t('링크 추가'), () => { links.append(line({ label: '', url: '' })); more(); links.querySelector<HTMLElement>('.inline-field:last-child input')?.focus(); }, 'secondary');
    const more = (): void => { add.hidden = links.children.length >= d.limits.links; };
    links.append(...b.links.map(line));
    more();
    const said = (): Record<string, unknown> => ({ ...c.said(), links: [...links.children].map(x => Object.fromEntries([...x.querySelectorAll('input')].map(i => [i.name, i.value]))) });
    return section(t('이름과 소개'), form({ class: 'blog-make' }, async (_, sent) => { await act(sent, async () => { const now = said(); await keep(() => now); flash('ok', t('저장했습니다.')); }); },
      ...c.fields, h('div', { class: 'label' }, h('span', null, t('링크')), links, add), h('p', { class: 'actions' }, h('button', { type: 'submit' }, t('저장')))));
  }

  const picture = (which: 'cover' | 'face', label: string, about: string): HTMLElement => {
    const has = b.pictures[which];
    const change = async (): Promise<void> => {
      const [one] = await pick();
      if (!one) return;
      const r = await fetch(`/blog/api/v1/blog/pictures/${which}/${encodeURIComponent(one.file.name)}`, { method: 'PUT', credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' }, body: one.file });
      const said = await r.json().catch(() => ({}));
      if (!r.ok) { flash('error', said?.error?.message ?? t('요청이 실패했습니다 ({status})', { status: r.status })); return; }
      b = said as BlogOf;
      draw();
    };
    return h('div', { class: 'value', 'data-picture': which }, h('span', { class: 'label' }, label, help(about)),
      h('div', { class: 'inline-field' }, has && h('img', { class: `blog-${which}`, src: `${at(d.address, b.href)}/_/${which}?v=${has}`, alt: '' }), button(has ? t('바꾸기…') : t('그림 고르기…'), change, 'secondary')),
      has ? button(t('빼기'), async () => { b = await blog.del(`/blog/pictures/${which}`) as BlogOf; draw(); }, 'link') : h('span'));
  };

  function look(): HTMLElement {
    const preview = h('div', { class: 'look-preview' }, h('div', { class: 'look-sample' }, h('strong', { class: 'blog-sample' }, b.title),
      h('span', { class: 'muted small' }, b.about || t('이 블로그를 읽는 사람 모두에게 이렇게 보입니다.')), h('span', { class: 'look-sample-accent' }, t('강조 색'))));
    const wear = (of: LookPrefs): void => {
      const tk = lookTokens(frame.look, of), dark = (document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark';
      for (const [k, v] of Object.entries({ ...(dark ? tk.dark : tk.light), ...tk.both })) preview.style.setProperty(`--${k}`, v);
    };
    wear(b.look);
    previewFonts((['type', 'heading', 'mono'] as const).flatMap(k => frame.look[k].find(c => c.id === b.look[k])?.fonts ?? []));
    const first = (k: 'palette' | 'corner' | FontKind): string => frame.look[k][0]?.id ?? '';
    const back = (on: boolean, change: Partial<LookPrefs>): HTMLElement => (on ? button(t('기본값으로'), () => keepLook(change), 'link') : h('span'));
    const swatch = (c: LookChoice): (HTMLElement | string)[] => {
      const dot = h('span', { class: 'swatch', 'aria-hidden': 'true' });
      if (c.light?.accent && c.dark?.accent) { dot.style.setProperty('--swatch-light', c.light.accent); dot.style.setProperty('--swatch-dark', c.dark.accent); }
      return [dot, c.label];
    };
    const tray = (k: 'palette' | 'corner', label: string): HTMLElement => h('div', { class: 'value' }, h('span', { class: 'label' }, label),
      choice(frame.look[k].map(c => [c.id, k === 'palette' ? swatch(c) : c.label]), k === 'palette' && b.look.accent ? '' : b.look[k] ?? first(k),
        v => keepLook({ [k]: v === first(k) ? undefined : v, ...(k === 'palette' ? { accent: undefined } : {}) }, `[data-look=${k}] [aria-pressed=true]`), { 'aria-label': label, 'data-look': k }),
      back(!!b.look[k] || (k === 'palette' && !!b.look.accent), { [k]: undefined, ...(k === 'palette' ? { accent: undefined } : {}) }));
    const now = normalizeHex(b.look.accent ?? frame.look.palette.find(c => c.id === b.look.palette)?.light?.accent ?? getComputedStyle(document.documentElement).getPropertyValue('--light-accent')) ?? '';
    const colour = h('input', { id: 'accent', type: 'color', value: now });
    colour.addEventListener('input', () => wear({ ...b.look, accent: colour.value }));
    colour.addEventListener('change', () => keepLook({ accent: colour.value }, '#accent'));
    const font = (k: FontKind, label: string): HTMLElement => {
      const groups = frame.look[k].map(c => [c.id, c.group && frame.look.groups[c.group] ? `${c.label} (${frame.look.groups[c.group]})` : c.label] as [string, string]);
      const el = select(k, groups, b.look[k] ?? first(k), async v => keepLook({ [k]: v === first(k) ? undefined : v }, `#${k}`));
      el.id = k;
      return h('div', { class: 'value' }, h('label', { for: k }, label), el, back(!!b.look[k], { [k]: undefined }));
    };
    const theirs = prefs.look ?? {}, has = OWN.some(k => theirs[k]) || !!theirs.colors;
    return section(t('모양'), preview,
      h('p', { class: 'actions' },
        has && button(t('내 사이트 모양 가져오기'), () => act(null, () => { const own = Object.fromEntries(OWN.filter(k => theirs[k]).map(k => [k, theirs[k]])) as LookPrefs, made = tones(theirs);
          return keep(() => (theirs.colors ? { look: { ...own, accent: own.accent ?? made.light.accent }, tones: made } : { look: own, tones: own.accent ? made : undefined })); }), 'secondary'),
        Object.keys(b.look).length > 0 && button(t('모양을 기본값으로'), () => act(null, () => keep(() => ({ look: {} }))), 'link'),
        help(t('비워 두면 읽는 사람이 쓰는 사이트의 모양 그대로 보입니다. 밝고 어두움과 글자 크기는 언제나 읽는 사람의 것입니다.'))),
      tray('palette', t('색')),
      h('div', { class: 'value' }, h('label', { for: 'accent' }, t('강조 색')), h('div', { class: 'inline-field look-color' }, colour), back(!!b.look.accent, { accent: undefined })),
      tray('corner', t('모서리')), font('type', t('본문 글꼴')), font('heading', t('제목 글꼴')), font('mono', t('코드 글꼴')),
      h('div', { class: 'value' }, h('span', { class: 'label' }, t('글 목록')),
        choice([['lines', t('줄')], ['cards', t('그림 카드')]], b.list, v => void act(null, () => keep(() => ({ list: v }), '[data-row=list] [aria-pressed=true]')), { 'aria-label': t('글 목록'), 'data-row': 'list' }), h('span')));
  }

  function draw(focus?: string): void {
    replace(body, words(), section(t('그림'), picture('cover', t('표지'), t('블로그의 머리에 넓게 보입니다.')), picture('face', t('대표 그림'), t('이름 옆에 둥글게 보입니다.'))), look());
    if (focus) body.querySelector<HTMLElement>(focus)?.focus();
  }
  draw();
  replace(main(), pageHead(t('블로그 꾸미기'), undefined, undefined, { up: { href: '/blog', label: t('글 목록') }, says: h('a', { href: at(d.address, b.href), target: '_blank', rel: 'noopener' }, name(d.address, b.href)) }), body);
}
