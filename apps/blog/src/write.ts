// A post being written (docs/blog.md): its words, what they look like, and the files beside them. What is saved is seen by
// its writer; what is published is a copy of that, and stays as it is until it is published again.

import { LANGS, act, button, dialog, flash, go, h, help, main, menuButton, pageHead, replace, tag } from '/auth/static/site.js';
import type { AppContext, Json } from '/auth/static/site.js';
import { size } from '/apps/site/shared/1/filekind.js';
import type { Big } from '/apps/site/shared/1/post.js';
import { dropped, pick } from '/apps/site/shared/1/upload.js';
import { blockNote } from './block';
import type { Block } from './block';
import { at, blog, deeds, name, outside, seen, state } from './blog';
import type { Limits } from './blog';
import { t } from './i18n';

interface Post { id: string; slug: string; href: string; author: string; title: string; summary: string; tags: string[]; lang: string; version: number; updated: number;
                 state: 'draft' | 'shown' | 'changed'; blocked: Block | null; body: string; files: { name: string; size: number; type: string }[];
                 address: string; opens: Record<string, string>; limits: Limits; guide: string }

export async function postPage(ctx: AppContext, id: string): Promise<void> {
  // what draws a post brings the markdown with it: asked for here, where one is drawn, and not by the list
  const [first, { drawPost, sizeIn, resize, widely }] = await Promise.all([blog.get(`/posts/${id}`) as Promise<Post>, import('/apps/site/shared/1/post.js')]);
  let p = first;
  const { limits, opens } = p;
  const place = { address: p.address, limits, opens, guide: p.guide };
  const field = (name: 'title' | 'summary' | 'slug', more: Record<string, unknown>) => h('input', { name, autocomplete: 'off', oninput: () => changed(), ...more });
  const title = field('title', { required: true, maxlength: limits.title }), summary = field('summary', { maxlength: limits.summary });
  const slug = field('slug', { required: true, spellcheck: false }), tags = h('input', { name: 'tags', autocomplete: 'off', oninput: () => changed() });
  const lang = h('select', { name: 'lang', onchange: () => changed() }, LANGS.map(([k, name]: [string, string]) => h('option', { value: k }, name)));
  const words = h('textarea', { name: 'body', maxlength: limits.body, spellcheck: false, 'aria-label': t('본문') });
  const post = h('div', { class: 'note-body post' });
  const read = h('div', { class: 'blog-read', role: 'region', 'aria-label': t('보이는 모습'), 'data-none': t('쓴 글이 여기에 보입니다.'), tabindex: '0' }, post);
  const files = h('ul', { class: 'blog-files' }), head = h('div'), said = h('span', { class: 'muted small', role: 'status' });

  const kept = (): Json => ({ title: title.value.trim(), summary: summary.value.trim(), slug: slug.value.trim(), lang: lang.value, body: words.value,
                              tags: tags.value.split(/[\s,#]+/).filter(Boolean) });
  const dirty = (): boolean => { const v = kept(); return Object.keys(v).some(k => JSON.stringify(v[k]) !== JSON.stringify((p as Json)[k])); };
  const raw = (name: string): string => `/blog/api/v1/posts/${id}/files/${encodeURIComponent(name)}`;

  // ── as it is read ──
  let timer = 0;
  /** The drawing follows the words; asked again while it draws, it draws once more. */
  let drawing: Promise<void> | null = null, again = false;
  async function draw(): Promise<void> {
    if (drawing) { again = true; return; }
    do { again = false; drawing = drawPost(post, words.value, { raw, opens }); await drawing; } while (again);
    drawing = null;
    read.toggleAttribute('data-empty', !words.value.trim());
    if (stand() !== stood) drawFiles();
    together();
  }
  const together = (): void => { read.scrollTop = words.scrollTop / Math.max(1, words.scrollHeight - words.clientHeight) * (read.scrollHeight - read.clientHeight); };
  words.addEventListener('input', () => { changed(); clearTimeout(timer); timer = window.setTimeout(() => void draw(), 250); });
  words.addEventListener('scroll', together, { passive: true });

  // ── saved, and published ──
  function changed(): void { replace(said, dirty() ? t('저장하지 않은 변경이 있습니다.') : ''); }
  function take(next: Json, fields = false): void {
    p = { ...next, ...place } as Post;
    if (fields) {
      for (const [el, v] of [[title, p.title], [summary, p.summary], [slug, p.slug], [tags, p.tags.join(' ')], [lang, p.lang], [words, p.body]] as const) if (el.value !== v) el.value = v;
    }
    drawHead(); drawFiles(); changed(); drawBlock();
  }
  async function save(): Promise<void> {
    const sent = kept(), asked = words.value;
    const next = await blog.put(`/posts/${id}`, { ...sent, version: p.version });
    take(next, words.value === asked);
  }
  async function publish(): Promise<void> {
    if (dirty()) await save();
    take(await blog.post(`/posts/${id}/publish`));
    if (p.blocked) flash('ok', t('올렸습니다. 관리자가 읽을 수 있고, 풀리면 이대로 공개됩니다.'));
    else flash('ok', t('공개했습니다.'), { label: t('보기'), run: () => { seen(p.address, p.href); } });
  }
  function drawHead(): void {
    replace(head, h('div', { class: 'blog-tools' },
      h('p', { class: 'actions' }, button(t('저장'), save, 'secondary'), p.state !== 'shown' ? button(p.blocked ? t('고친 것 올리기') : p.state === 'draft' ? t('공개하기') : t('고친 것 공개하기'), publish) : null,
        menuButton(() => [{ title: p.title, items: deeds(p, p.address, gone => { if (gone) { p = { ...p, ...kept() }; go('/blog'); } else void blog.get(`/posts/${id}`).then(x => take(x)); }) }]), said),
      h('span', null, state(p), ' ', p.state !== 'draft' && !p.blocked && outside(at(p.address, p.href), name(p.address, p.href)))));
  }

  /** Why nobody reads it now, where an administrator blocked it. Drawn again only when that changes: an answer half written stays. */
  const note = h('div');
  let noted = '';
  function drawBlock(): void {
    const b = p.blocked, now = JSON.stringify(b);
    if (now === noted) return;
    noted = now;
    replace(note, b && blockNote(b, t('밖에서는 이 글을 읽을 수 없습니다. 고친 것을 올리고 답을 남기면 관리자가 읽고 풉니다.'), p.guide,
      async text => { take(await blog.post(`/posts/${id}/answer`, { text })); }));
  }

  // ── the files beside it ──
  /** Puts words where the writing is; a figure stands on a line of its own. */
  function put(names: string[], narrow: string[] = []): void {
    const from = words.selectionStart, before = words.value.slice(0, from), after = words.value.slice(words.selectionEnd);
    const text = names.map(n => `![${narrow.includes(n) ? '|text' : ''}](${/[\s()]/.test(n) ? `<${n}>` : n})`).join('\n\n');
    const lead = before && !before.endsWith('\n\n') ? (before.endsWith('\n') ? '\n' : '\n\n') : '', end = after.startsWith('\n\n') ? '' : after.startsWith('\n') ? '\n' : '\n\n';
    words.value = before + lead + text + end + after;
    words.focus();
    const to = (before + lead + text).length;
    words.setSelectionRange(to, to);
    words.dispatchEvent(new Event('input'));
  }
  /** A page with a look of its own stands as wide as the lines at first; one that wears the site's look takes the page's width. */
  const foreign = async (name: string, text: () => Promise<string>): Promise<boolean> => /\.html$/i.test(name) && !(await text()).includes('/auth/static/figure.css');
  async function attach(all: { file: File; path: string }[]): Promise<void> {
    const put_: string[] = [], narrow: string[] = [];
    for (const { file, path } of all) {
      const name = path.split('/').pop()!;
      if (file.size > limits.file) { flash('error', t('{name}: 파일 하나는 {size}까지입니다.', { name, size: size(limits.file) })); continue; }
      if (p.files.some(f => f.name === name) && !await dialog(t('이미 있는 이름'), h('p', null, t('{name} 을(를) 새 파일로 바꿉니다. 공개된 글은 다시 공개할 때까지 그대로입니다.', { name })), { ok: t('바꾸기') })) continue;
      const r = await fetch(raw(name), { method: 'PUT', credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' }, body: file });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { flash('error', `${name}: ${d?.error?.message ?? d?.error ?? t('요청이 실패했습니다 ({status})', { status: r.status })}`); continue; }
      take(d);
      put_.push(name);
      if (await foreign(name, () => file.text())) narrow.push(name);
    }
    const fresh = put_.filter(n => !words.value.includes(n));
    if (fresh.length) put(fresh, narrow); else if (put_.length) { post.replaceChildren(); void draw(); }
  }
  /** Which of the files stand in the words: the list says so, and follows. */
  const stand = (): string => p.files.map(f => Number(!!sizeIn(words.value, f.name))).join('');
  let stood = '';
  /** How big a figure is: written into the words, where it can be read and changed by hand too. */
  async function sized(name: string, now: Big): Promise<void> {
    const own = /\d/.test(now.width), usual = widely(name) ? 'wide' : 'text';
    const kind = h('select', { name: 'kind', onchange: () => { exact.hidden = kind.value !== 'own'; } },
      [['text', t('글줄에 맞춤')], ['wide', t('화면 폭에 맞춤')], ['own', t('직접 정하기')]].map(([value, said]) => h('option', { value }, said)));
    const width = h('input', { name: 'width', autocomplete: 'off', pattern: '\\s*\\d{1,4}\\s*(%|px)?\\s*', placeholder: '600', value: own ? now.width : '' });
    const height = h('input', { name: 'height', type: 'number', min: 50, max: 4000, placeholder: t('자료의 키대로'), value: now.height || '' });
    const exact = h('label', { hidden: !own }, t('폭 (px 또는 %)'), width);
    kind.value = own ? 'own' : now.width || usual;
    if (!await dialog(t('{name}의 크기', { name }), h('div', { class: 'blog-make' }, h('label', null, t('폭'), kind), exact, h('label', null, t('높이 (px)'), height)), { ok: t('정하기') })) return;
    const said = kind.value === 'own' ? width.value.replace(/\s|px/g, '') : kind.value === usual ? '' : kind.value;
    words.value = resize(words.value, name, { width: said, height: Number(height.value) || 0 });
    words.dispatchEvent(new Event('input'));
  }
  function drawFiles(): void {
    stood = stand();
    replace(files, p.files.map(f => h('li', null, h('span', { class: 'name' }, h('a', { href: raw(f.name), target: '_blank', rel: 'noopener' }, f.name)), h('span', { class: 'muted small' }, size(f.size)),
      !words.value.includes(f.name) && tag(t('본문에 없음')),
      sizeIn(words.value, f.name) && button(t('크기…'), () => sized(f.name, sizeIn(words.value, f.name)!), 'link'),
      button(t('넣기'), async () => put([f.name], await foreign(f.name, async () => (await fetch(raw(f.name))).text()) ? [f.name] : []), 'link'),
      button(t('지우기…'), async () => {
        if (!await dialog(t('{name} 지우기', { name: f.name }), h('p', null, words.value.includes(f.name) ? t('본문에 이 파일이 쓰였습니다. 지우면 그 자리가 빕니다. 되돌릴 수 없습니다.') : t('되돌릴 수 없습니다.')), { ok: t('지우기'), danger: true })) return;
        take(await blog.del(`/posts/${id}/files/${encodeURIComponent(f.name)}`));
      }, 'link'))));
  }
  words.addEventListener('paste', ev => {
    const got = [...(ev.clipboardData?.files ?? [])];
    if (!got.length) return;
    ev.preventDefault();
    const stamp = new Date().toISOString().slice(0, 19).replace(/\D/g, '');
    void act(null, () => attach(got.map((file, i) => ({ file, path: file.name && file.name !== 'image.png' ? file.name : `image-${stamp}${i ? `-${i}` : ''}.png` }))));
  });

  const page = h('div', { class: 'blog-write' }, head,
    h('label', null, t('제목'), title), h('label', null, t('한 줄 설명'), help(t('목록과 검색, 공유한 링크에 보입니다.')), summary),
    h('div', { class: 'cols' }, h('label', null, t('주소'), help(t('공개한 뒤에 바꾸면 전의 주소는 새 주소로 이어집니다.')), slug),
      h('label', null, t('태그'), help(t('빈칸으로 나눕니다.')), tags), h('label', null, t('글의 언어'), lang)),
    h('div', { class: 'blog-pair' }, words, read),
    h('div', null, h('p', { class: 'actions' }, button(t('파일 붙이기…'), async () => attach(await pick()), 'secondary'),
      help(t('그림, PDF, 영상, 만져 보는 자료(HTML)를 이 화면에 끌어다 놓아도 됩니다. 본문에서는 ![설명](파일 이름)으로 놓습니다. 설명은 그림 아래에 보입니다. 크기는 아래 목록의 크기에서 고릅니다.'))), files));
  const over = (ev: DragEvent): boolean => !!ev.dataTransfer?.types.includes('Files');
  page.addEventListener('dragover', ev => { if (over(ev)) { ev.preventDefault(); page.classList.add('drop'); } });
  page.addEventListener('dragleave', ev => { if (!page.contains(ev.relatedTarget as Node | null)) page.classList.remove('drop'); });
  page.addEventListener('drop', ev => {
    page.classList.remove('drop');
    if (!over(ev)) return;
    ev.preventDefault();
    const got = dropped(ev.dataTransfer!);
    void act(null, async () => attach(await got));
  });
  page.addEventListener('keydown', ev => { if ((ev.metaKey || ev.ctrlKey) && ev.key === 's') { ev.preventDefault(); void act(null, save); } });
  replace(main(), pageHead(p.title), note, page);
  take(p, true);
  ctx.guard(page, dirty);
  await draw();
}
