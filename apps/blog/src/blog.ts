// One's own blog (docs/blog.md): the posts one has, and one of them with its words, what they look like, and the files
// beside them; how the blog itself looks is look.ts. What is saved is seen by its writer; what is published is a copy of that, and stays as it is
// until it is published again.

import { LANGS, act, ago, api, button, dialog, empty, flash, form, go, h, help, link, main, menuButton, meta, pageHead, replace, section, tag } from '/auth/static/site.js';
import type { AppContext, Child, Json, LookPrefs, MenuItem } from '/auth/static/site.js';
import { size } from '/apps/site/shared/1/filekind.js';
import { dropped, pick } from '/apps/site/shared/1/upload.js';
import { n_, t } from './i18n';

export const blog = api('/blog/api/v1');

export interface Limits { title: number; summary: number; body: number; file: number; about: number; links: number; types: string[] }
/** One's blog, as its owner has it: `pictures` are the digests of the ones it has. */
export interface BlogOf { name: string; title: string; about: string; href: string; look: LookPrefs; links: { label: string; url: string }[];
                          list: string; pin: string | null; pictures: { cover?: string; face?: string } }
export interface Mine { me: string; address: string; blog: BlogOf | null; posts: Json[]; limits: Limits; loose?: Json[]; others?: Json[] }
interface Post { id: string; slug: string; href: string; author: string; title: string; summary: string; tags: string[]; lang: string; version: number; updated: number;
                 state: 'draft' | 'shown' | 'changed'; body: string; files: { name: string; size: number; type: string }[];
                 address: string; opens: Record<string, string>; limits: Limits }

const STATE: Record<string, [string, string]> = { draft: [n_('초안'), ''], shown: [n_('공개'), 'ok'], changed: [n_('고친 뒤 공개하지 않음'), 'warn'] };
const state = (p: Json): HTMLElement => tag(t(STATE[p.state][0]), STATE[p.state][1]);
export const at = (address: string, href: string): string => address + encodeURI(href);
export const name = (address: string, href: string): string => new URL(address).host + href;  // as a person reads it

/** Where a post or a blog is read. */
const outside = (href: string, text: string): HTMLElement => h('a', { href, target: '_blank', rel: 'noopener' }, text);
const seen = (address: string, href: string): void => { window.open(at(address, href), '_blank', 'noopener'); };

/** What is done to a post besides writing it; `done`: afterwards. `pin`: the one that stands first in its blog now. */
function deeds(p: Json, address: string, done: (gone: boolean) => void, pin?: string | null): MenuItem[] {
  return [
    ...(p.state !== 'draft' ? [
      { label: t('공개된 글 보기'), run: () => seen(address, p.href) },
      ...(p.author ? [{ label: p.id === pin ? t('고정 풀기') : t('맨 앞에 고정'), run: async () => { await blog.post(`/posts/${p.id}/pin`, { on: p.id !== pin }); done(false); } }] : []),
      { label: t('공개 거두기'), detail: t('초안으로 돌아갑니다. 글과 파일은 그대로 남습니다.'), run: async () => { await blog.post(`/posts/${p.id}/withdraw`); done(false); } }] : []),
    { label: t('지우기'), danger: true, run: async () => {
      if (!await dialog(t('{title} 지우기', { title: p.title }), h('p', null, t('글과 붙인 파일을 지웁니다. 되돌릴 수 없습니다.')), { ok: t('지우기'), danger: true })) return;
      await blog.del(`/posts/${p.id}`);
      done(true);
    } }];
}

const again = (): void => void postsPage();
/** A post in a list: what it is, how it stands, and its ⋯. */
const row = (p: Json, title: HTMLElement, marks: Child, items: MenuItem[], ...more: Child[]): HTMLElement => h('li', { 'data-post': p.id },
  h('div', { class: 'what' }, title, marks, p.summary && h('p', null, p.summary), meta(...more, (p.tags ?? []).map((x: string) => [' · ', x]))),
  menuButton(() => [{ title: p.title, items }]));

export async function postsPage(): Promise<void> {
  const d = await blog.get('/posts') as Mine, mine = d.blog;
  const written = (p: Json, more: MenuItem[] = []): HTMLElement => row(p, link(`/blog/${p.id}`, p.title), [state(p), p.id === mine?.pin && [' ', tag(t('고정'))]],
    [{ label: t('고치기'), run: () => go(`/blog/${p.id}`) }, ...more, ...deeds(p, d.address, again, mine?.pin)], ago(p.updated * 1000));
  const take = async (all: Json[]): Promise<void> => {
    for (const p of [...all].sort((x, y) => (x.at ?? 0) - (y.at ?? 0))) await blog.post(`/posts/${p.id}/take`);
    again();
  };
  // for an administrator: what is read on the blogs' host and is in nobody's blog, and what others have for anyone to read
  const loose = d.loose?.length ? section([t('아직 누구의 블로그에도 없는 글'), ' ', help(t('사이트와 함께 온 글과, 블로그를 만들지 않은 사람이 전에 쓴 글입니다. 읽는 사람에게는 지금도 보입니다.'))],
    mine && h('p', { class: 'actions' }, button(t('모두 내 블로그로 가져오기'), () => take(d.loose!), 'secondary')),
    h('ul', { class: 'blog-mine' }, d.loose.map(p => written(p, mine ? [{ label: t('내 블로그로 가져오기'), run: () => take([p]) }] : [])))) : null;
  const others = d.others?.length ? section(t('다른 사람의 공개된 글'),
    h('ul', { class: 'blog-mine' }, d.others.map(p => row(p, outside(at(d.address, p.href), p.title), null, [
      { label: t('공개된 글 보기'), run: () => seen(d.address, p.href) },
      { label: t('공개 거두기'), danger: true, detail: t('쓴 사람의 초안으로 돌아갑니다.'), run: async () => {
        if (!await dialog(t('{title} 공개 거두기', { title: p.title }), h('p', null, t('밖에서 볼 수 없게 됩니다. 글은 쓴 사람에게 남고, 쓴 사람이 다시 공개할 수 있습니다.')), { ok: t('공개 거두기'), danger: true })) return;
        await blog.post(`/posts/${p.id}/withdraw`); again();
      } }], p.author, p.blog && [' · ', p.blog.title], [' · ', ago(p.at * 1000)])))) : null;
  const own = (mine || d.posts.length > 0) && section('', d.posts.length ? h('ul', { class: 'blog-mine' }, d.posts.map(p => written(p))) : empty(t('아직 글이 없습니다.')));
  replace(main(), pageHead(mine?.title ?? t('블로그')),
    mine ? h('div', { class: 'blog-tools' }, h('p', { class: 'actions' }, button(t('새 글'), create), link('/blog/look', t('블로그 꾸미기'))), outside(at(d.address, mine.href), name(d.address, mine.href)))
      : null,
    !d.posts.length && loose, own, d.posts.length > 0 && loose,  // the posts there are stand first, whoever's they are
    !mine && makeBlog(d, take), others);
}

/** What a blog is called and where it is: asked once, before the first post, and changed on the page of its look. */
export function called(address: string, limits: Limits, b?: BlogOf | null): { fields: HTMLElement[]; said: () => Json } {
  const title = h('input', { name: 'title', required: true, maxlength: limits.title, autocomplete: 'off', value: b?.title ?? '' });
  const at_ = h('input', { name: 'name', required: true, maxlength: 30, spellcheck: false, autocapitalize: 'none', autocomplete: 'off', value: b?.name ?? '' });
  const about = h('textarea', { name: 'about', rows: 3, maxlength: limits.about }, b?.about ?? '');
  return { said: () => ({ title: title.value, name: at_.value, about: about.value }), fields: [
    h('label', null, t('블로그 이름'), title),
    h('label', null, t('주소'), help(t('누구나 보는 주소입니다. 로그인 이름과 달라도 됩니다. 나중에 바꾸면 전의 주소는 새 주소로 이어집니다.')),
      h('span', { class: 'blog-at' }, h('span', { class: 'muted' }, `${new URL(address).host}/@`), at_)),
    h('label', null, t('소개'), help(t('블로그의 머리에 보입니다. 비워도 됩니다.')), about)] };
}

function makeBlog(d: Mine, take: (all: Json[]) => Promise<void>): HTMLElement {
  const c = called(d.address, d.limits), too = h('input', { type: 'checkbox', checked: true });
  return section(t('내 블로그 만들기'), form({ class: 'blog-make' }, async (_, b) => { await act(b, async () => { await blog.put('/blog', c.said()); if (d.loose?.length && too.checked) await take(d.loose); else again(); }); },
    ...c.fields, d.loose?.length ? h('label', { class: 'check' }, too, ' ', t('위의 글 {n}편도 내 블로그로 가져오기', { n: d.loose.length })) : null, h('p', { class: 'actions' }, h('button', { type: 'submit' }, t('만들기')))));
}

async function create(): Promise<void> {
  const title = h('input', { name: 'title', required: true, autocomplete: 'off' });
  if (!await dialog(t('새 글'), h('label', null, t('제목'), title), { ok: t('쓰기') })) return;
  const p = await act(null, () => blog.post('/posts', { title: title.value })) as Json;
  if (p) go(`/blog/${p.id}`);
}

export async function postPage(ctx: AppContext, id: string): Promise<void> {
  // what draws a post brings the markdown with it: asked for here, where one is drawn, and not by the list
  const [first, { drawPost }] = await Promise.all([blog.get(`/posts/${id}`) as Promise<Post>, import('/apps/site/shared/1/post.js')]);
  let p = first;
  const { limits, opens } = p;
  const place = { address: p.address, limits, opens };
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
    drawHead(); drawFiles(); changed();
  }
  async function save(): Promise<void> {
    const sent = kept(), asked = words.value;
    const next = await blog.put(`/posts/${id}`, { ...sent, version: p.version });
    take(next, words.value === asked);
  }
  async function publish(): Promise<void> {
    if (dirty()) await save();
    take(await blog.post(`/posts/${id}/publish`));
    flash('ok', t('공개했습니다.'), { label: t('보기'), run: () => { seen(p.address, p.href); } });
  }
  function drawHead(): void {
    replace(head, h('div', { class: 'blog-tools' },
      h('p', { class: 'actions' }, button(t('저장'), save, 'secondary'), p.state !== 'shown' ? button(p.state === 'draft' ? t('공개하기') : t('고친 것 공개하기'), publish) : null,
        menuButton(() => [{ title: p.title, items: deeds(p, p.address, gone => { if (gone) { p = { ...p, ...kept() }; go('/blog'); } else void blog.get(`/posts/${id}`).then(x => take(x)); }) }]), said),
      h('span', null, state(p), ' ', p.state !== 'draft' && outside(at(p.address, p.href), name(p.address, p.href)))));
  }

  // ── the files beside it ──
  /** Puts words where the writing is; a figure stands on a line of its own. */
  function put(names: string[]): void {
    const from = words.selectionStart, before = words.value.slice(0, from), after = words.value.slice(words.selectionEnd);
    const text = names.map(n => `![](${/[\s()]/.test(n) ? `<${n}>` : n})`).join('\n\n');
    const lead = before && !before.endsWith('\n\n') ? (before.endsWith('\n') ? '\n' : '\n\n') : '', end = after.startsWith('\n\n') ? '' : after.startsWith('\n') ? '\n' : '\n\n';
    words.value = before + lead + text + end + after;
    words.focus();
    const to = (before + lead + text).length;
    words.setSelectionRange(to, to);
    words.dispatchEvent(new Event('input'));
  }
  async function attach(all: { file: File; path: string }[]): Promise<void> {
    const put_: string[] = [];
    for (const { file, path } of all) {
      const name = path.split('/').pop()!;
      if (file.size > limits.file) { flash('error', t('{name}: 파일 하나는 {size}까지입니다.', { name, size: size(limits.file) })); continue; }
      if (p.files.some(f => f.name === name) && !await dialog(t('이미 있는 이름'), h('p', null, t('{name} 을(를) 새 파일로 바꿉니다. 공개된 글은 다시 공개할 때까지 그대로입니다.', { name })), { ok: t('바꾸기') })) continue;
      const r = await fetch(raw(name), { method: 'PUT', credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' }, body: file });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { flash('error', `${name}: ${d?.error?.message ?? d?.error ?? t('요청이 실패했습니다 ({status})', { status: r.status })}`); continue; }
      take(d);
      put_.push(name);
    }
    const fresh = put_.filter(n => !words.value.includes(n));
    if (fresh.length) put(fresh); else if (put_.length) { post.replaceChildren(); void draw(); }
  }
  function drawFiles(): void {
    replace(files, p.files.map(f => h('li', null, h('span', { class: 'name' }, h('a', { href: raw(f.name), target: '_blank', rel: 'noopener' }, f.name)), h('span', { class: 'muted small' }, size(f.size)),
      !words.value.includes(f.name) && tag(t('본문에 없음')),
      button(t('넣기'), () => put([f.name]), 'link'),
      button(t('지우기'), async () => { take(await blog.del(`/posts/${id}/files/${encodeURIComponent(f.name)}`)); }, 'link'))));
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
    h('div', null, h('p', { class: 'actions' }, button(t('파일 붙이기'), async () => attach(await pick()), 'secondary'),
      help(t('그림, PDF, 영상, 만져 보는 자료(HTML)를 이 화면에 끌어다 놓아도 됩니다. 본문에서는 ![설명](파일 이름)으로 놓습니다. 설명은 그림 아래에 보입니다.'))), files));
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
  replace(main(), pageHead(p.title), page);
  take(p, true);
  ctx.guard(page, dirty);
  await draw();
}
