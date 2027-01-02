// One's own blog (docs/blog.md): the posts one has, and what is done to one of them besides writing it. A post being written
// is write.ts, how the blog looks is look.ts: each is fetched by whoever opens it.

import { act, ago, api, button, dialog, empty, form, go, h, help, link, main, menuButton, meta, pageHead, replace, section, tag } from '/auth/static/site.js';
import type { Child, Json, LookPrefs, MenuItem } from '/auth/static/site.js';
import { askBlock, until } from './block';
import type { Block, Blocks } from './block';
import { n_, t } from './i18n';
import { dated } from '/apps/site/shared/1/dated.js';

export const blog = api('/blog/api/v1');

export interface Limits { title: number; summary: number; body: number; file: number; about: number; links: number; types: string[] }
/** One's blog, as its owner has it: `pictures` are the digests of the ones it has. */
export interface BlogOf { name: string; title: string; about: string; href: string; look: LookPrefs; links: { label: string; url: string }[];
                          list: string; pin: string | null; pictures: { cover?: string; face?: string } }
export interface Mine { me: string; address: string; blog: BlogOf | null; posts: Json[]; limits: Limits; loose?: Json[]; others?: Json[];
                       blocked?: { id: string; author: string; title: string; blocked: Block }[]; blocks?: Blocks }

const STATE: Record<string, [string, string]> = { draft: [n_('초안'), ''], shown: [n_('공개'), 'ok'], changed: [n_('고친 뒤 공개하지 않음'), 'warn'] };
export const state = (p: Json): HTMLElement => (p.blocked ? tag(t('막힘'), 'bad') : tag(t(STATE[p.state][0]), STATE[p.state][1]));
export const at = (address: string, href: string): string => address + encodeURI(href);
export const name = (address: string, href: string): string => new URL(address).host + href;  // as a person reads it

/** Where a post or a blog is read. */
export const outside = (href: string, text: string): HTMLElement => h('a', { href, target: '_blank', rel: 'noopener' }, text);
export const seen = (address: string, href: string): void => { window.open(at(address, href), '_blank', 'noopener'); };

/** What is done to a post besides writing it; `done`: afterwards. `pin`: the one that stands first in its blog now. */
export function deeds(p: Json, address: string, done: (gone: boolean) => void, pin?: string | null): MenuItem[] {
  return [
    ...(p.state !== 'draft' ? [
      ...(p.blocked ? [] : [{ label: t('공개된 글 보기'), run: () => seen(address, p.href) }]),
      ...(p.author ? [{ label: p.id === pin ? t('고정 풀기') : t('맨 앞에 고정'), run: async () => { await blog.post(`/posts/${p.id}/pin`, { on: p.id !== pin }); done(false); } }] : []),
      { label: t('공개 거두기'), detail: t('초안으로 돌아갑니다. 글과 파일은 그대로 남습니다.'), run: async () => { await blog.post(`/posts/${p.id}/withdraw`); done(false); } }] : []),
    { label: t('지우기…'), danger: true, run: async () => {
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

/** A blocked post, as it would be read: for the administrator who is to say whether it may be. */
async function judged(p: { id: string; title: string }): Promise<void> {
  const [held, { drawPost }] = await Promise.all([blog.get(`/posts/${p.id}/held`), import('/apps/site/shared/1/post.js')]);
  const el = h('div', { class: 'note-body post' });
  await drawPost(el, held.body, { raw: (name: string) => `/blog/api/v1/posts/${p.id}/held/${encodeURIComponent(name)}`, opens: held.opens });
  await dialog(held.title, h('div', { class: 'blog-held' }, held.summary && h('p', null, held.summary), el, meta(t('{when} 올림', { when: ago(held.edited * 1000) }))), { justClose: true });
}

export async function postsPage(): Promise<void> {
  const d = await blog.get('/posts') as Mine, mine = d.blog;
  /** A list of posts by the day each was last changed (site-frame U121, R38). */
  const byDay = (els: HTMLElement[], times: { at: number; label?: string }[]): HTMLElement => {
    const ul = h('ul', { class: 'blog-mine' }, els);
    dated(ul, els.map((el, i) => ({ el, ...times[i] })));
    return ul;
  };
  const written = (p: Json, more: MenuItem[] = []): HTMLElement => row(p, link(`/blog/${p.id}`, p.title), [state(p), p.id === mine?.pin && [' ', tag(t('고정'))]],
    [{ label: t('편집'), run: () => go(`/blog/${p.id}`) }, ...more, ...deeds(p, d.address, again, mine?.pin)], ago(p.updated * 1000));
  const take = async (all: Json[]): Promise<void> => {
    for (const p of [...all].sort((x, y) => (x.at ?? 0) - (y.at ?? 0))) await blog.post(`/posts/${p.id}/take`);
    again();
  };
  // for an administrator: what is read on the blogs' host and is in nobody's blog, and what others have for anyone to read
  const loose = d.loose?.length ? section({ name: t('아직 누구의 블로그에도 없는 글'), n: d.loose.length, tools: mine && button(t('모두 내 블로그로 가져오기'), () => take(d.loose!), 'secondary'), about: t('사이트와 함께 온 글과, 블로그를 만들지 않은 사람이 전에 쓴 글입니다. 읽는 사람에게는 지금도 보입니다.') },
    h('ul', { class: 'blog-mine' }, d.loose.map(p => written(p, mine ? [{ label: t('내 블로그로 가져오기'), run: () => take([p]) }] : [])))) : null;
  const others = d.others?.length ? section({ name: t('다른 사람의 공개된 글'), n: d.others.length },
    h('ul', { class: 'blog-mine' }, d.others.map(p => row(p, outside(at(d.address, p.href), p.title), null, [
      { label: t('공개된 글 보기'), run: () => seen(d.address, p.href) },
      { label: t('막기…'), danger: true, detail: t('까닭을 적고, 정한 날까지 아무도 읽지 못하게 합니다.'), run: async () => {
        const said = await askBlock(p.title, d.blocks!, t('밖에서 볼 수 없게 됩니다. 글은 쓴 사람에게 그대로 남고, 쓴 사람은 까닭을 읽고 답할 수 있습니다.'));
        if (said && await act(null, () => blog.put(`/posts/${p.id}/block`, said))) again();
      } }], p.author, p.blog && [' · ', p.blog.title], [' · ', ago(p.at * 1000)])))) : null;
  const held = d.blocked?.length ? section({ name: t('막아 둔 글'), n: d.blocked.length },
    h('ul', { class: 'blog-mine' }, d.blocked!.map(p => row({ ...p, summary: `${p.blocked.title}: ${p.blocked.why}` }, p.title ? h('button', { class: 'link', onclick: () => void judged(p) }, h('b', null, p.title)) : h('b', null, t('쓴 사람이 공개를 거둔 글')), p.blocked.answer && [' ', tag(t('답이 왔음'), 'warn')], [
      ...(p.title ? [{ label: t('읽어 보기'), run: () => judged(p) }] : []),
      { label: t('풀기'), detail: t('쓴 사람이 마지막으로 올린 대로 다시 읽힙니다.'), run: async () => { await blog.del(`/posts/${p.id}/block`); again(); } }],
      p.author, ' · ', until(p.blocked), p.blocked.by && [' · ', t('막은 사람: {who}', { who: p.blocked.by })], p.blocked.answer && [' · ', t('남긴 답: {text}', { text: p.blocked.answer })])))) : null;
  const own = (mine || d.posts.length > 0) && section({ name: t('내 글'), n: d.posts.length, tools: mine && button(t('새 글…'), create, 'secondary') }, d.posts.length ? byDay(d.posts.map(p => written(p)), d.posts.map(p => ({ at: p.updated, label: p.id === mine?.pin ? t('고정') : undefined }))) : empty(t('아직 글이 없습니다.')));
  replace(main(), pageHead(mine?.title ?? t('블로그'), undefined, undefined, mine ? { tools: link('/blog/look', t('블로그 꾸미기')), says: outside(at(d.address, mine.href), name(d.address, mine.href)) } : {}),
    !d.posts.length && loose, own, d.posts.length > 0 && loose,  // the posts there are stand first, whoever's they are
    !mine && makeBlog(d, take), held, others);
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
