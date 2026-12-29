// What the folders of a library are to it (docs/photos.md §1): photos, where new ones come in, left out of the sorting, books. The
// folders stand as the tree they are, as many as one likes are picked at once, and one press says what they are. What is said of a
// folder holds for all that is under it.

import { act, button, dialog, flash, h, help, num, replace, section, tag, toggle } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { mark } from '/apps/site/shared/1/filekind.js';
import { many } from '/apps/site/shared/1/many.js';
import type { One } from '/apps/site/shared/1/many.js';
import { t } from './i18n';
import { bookish, photos } from './lib';
import type { Library } from './lib';
import { above, nodes, under, zipOf } from './tree';
import type { Node } from './tree';

type Role = 'inbox' | 'leave' | 'books';
type Said = Pick<Library, Role>;
const ROLES: Role[] = ['books', 'leave', 'inbox'];

/** What is said of a folder itself, and of the nearest one it is in that something is said of. */
const own = (lib: Said, path: string): Role | '' => ROLES.find(r => lib[r].includes(path)) ?? '';
const over = (lib: Said, path: string): Role | '' => { for (let p = above(path); p; p = above(p)) { const r = own(lib, p); if (r) return r; } return ''; };

/** The lists once these folders are `role` ('': photos): of folders in one another the outermost alone, for the others go with it. */
export function given(lib: Said, some: string[], role: Role | ''): Said {
  const tops = some.filter(p => !some.some(q => q !== p && under(p, q)));
  const stays = (r: Role) => lib[r].filter(p => p === '' || !(some.includes(p) || ((r === role || role === 'books') && tops.some(q => under(p, q)))));
  const out: Said = { inbox: stays('inbox'), leave: stays('leave'), books: stays('books') };
  if (role) out[role] = [...out[role], ...tops];
  return out;
}

/** The section of a library's settings. `changed` is told of the library as it is after each change. */
export function folders(get: () => Library, changed: (lib: Library) => void): HTMLElement {
  const words: Record<Role, string> = { inbox: t('새 사진'), leave: t('제외'), books: t('책') };
  const whole = h('div', { class: 'folders-whole' }), tools = h('div', { class: 'actions' });
  const ready = (): void => { tools.inert = !list.picked.size; tools.ariaDisabled = String(tools.inert); };  // they stand there all the while: the list does not move under the pointer

  async function say(next: Partial<Said>, text = ''): Promise<void> {
    const { id, inbox, leave, books } = get();
    await photos.patch(`/${id}`, next);
    changed(await photos.get(`/${id}`));
    draw();
    if (text) flash('ok', text, { label: t('되돌리기'), run: () => void act(null, () => say({ inbox, leave, books })) });
  }
  const give = (role: Role | '') => async (): Promise<void> => {
    const some = [...list.picked], lib = get(), next = given(lib, some, role);
    if (ROLES.every(r => next[r].join('\n') === lib[r].join('\n'))) { flash('error', t('위의 폴더에 정한 것을 따릅니다. 위의 폴더를 바꾸세요.')); return; }
    await say(next, t('폴더 {n}곳을 바꿨습니다.', { n: num(some.length) }));
    list.clear();
  };

  function rows(): One[] {
    const lib = get(), all = nodes(lib), out: One[] = [];
    const line = (path: string, name: string, n: number | null, deep: number): void => {
      const mine = own(lib, path), from = mine ? '' : over(lib, path);
      const note: Child = [mine && tag(words[mine]), from && h('span', { class: 'small muted' }, words[from]), h('span', { class: 'small muted' }, n === null ? t('사진 없음') : t('{n}장', { n: num(n) }))];
      out.push({ id: path, name, full: path, mark: mark({ name: '', kind: 'dir' }), note: h('span', { class: 'folder-said' }, note), deep, fixed: from === 'books' });
    };
    const walk = (n: Node, deep: number): void => { for (const k of n.kids) if (!zipOf(k.path)) { line(k.path, k.name, k.all, deep); walk(k, deep + 1); } };
    const top = all.get('');
    if (top) walk(top, 0);
    for (const p of new Set(ROLES.flatMap(r => lib[r]))) if (p && !all.has(p) && !zipOf(p)) line(p, p, null, 0);  // said of a folder no photo is in now
    return out;
  }
  const list = many([], { label: t('폴더'), find: t('폴더 찾기'), tools, changed: () => ready() });
  replace(tools, button(t('정리에서 제외'), give('leave')), button(t('책 폴더로'), give('books'), 'secondary'), button(t('새 사진 폴더로'), give('inbox'), 'secondary'), button(t('보통 사진으로'), give(''), 'secondary'));

  async function outside(): Promise<void> {
    const field = h('input', { type: 'text', autocomplete: 'off', placeholder: 'Camera/Phone' });
    if (!await dialog(t('새 사진이 들어오는 다른 폴더'), h('label', null, t('저장소 맨 위에서부터의 경로'), field), { ok: t('더하기') }) || !field.value.trim()) return;
    await say({ inbox: [...get().inbox, `/${field.value.trim().replace(/^\/+|\/+$/g, '')}`] });
  }
  function draw(): void {
    const lib = get(), all = bookish(lib), but = (xs: string[]): string[] => xs.filter(x => x !== '');
    replace(whole, toggle(t('모두 책으로 보기'), all, on => say({ books: on ? ['', ...lib.books] : but(lib.books) })),
      !all && toggle(t('맨 위에 놓인 사진도 정리에 모으기'), lib.inbox.includes(''), on => say({ inbox: on ? ['', ...lib.inbox] : but(lib.inbox) })),
      !all && button(t('저장소의 다른 폴더에서도 받기…'), outside, 'link'));
    list.el.hidden = all;
    list.draw(rows());
    ready();
  }
  draw();
  const about = [[t('보통 사진'), t('정하지 않은 폴더는 모두 이렇습니다. 든 사진이 서로의 본보기이면서, 자리가 맞는지도 계속 봅니다.')], [words.leave, t('이 폴더로는 사진을 제안하지 않고, 든 사진도 묻지 않습니다. 사진은 그대로 보입니다.')], [words.books, t('그림을 책의 쪽으로 봅니다. 모습을 살펴보지 않고, 제안하지도 않습니다.')], [words.inbox, t('여기 있는 사진은 본보기가 되지 않고, 모두 정리를 기다립니다.')]];
  const el = section([t('폴더'), ' ', help([about.map(([a, b]) => [h('b', null, a), ': ', b, h('br')]), t('폴더에 정한 것은 그 안의 폴더에도 미칩니다.')])], whole, list.el);
  el.id = 'folders';
  return el;
}
