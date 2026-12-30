// The making of a photo folder: what is asked of a folder that is to be one, wherever it was picked (the photo folders' own page,
// or the files').

import { act, dialog, flash, go, h, help, toggle } from '/auth/static/site.js';
import { t } from './i18n';
import { pageOf, photos } from './lib';

export interface Asked { name: HTMLInputElement; fields: HTMLElement[]; said(): { name: string; books: boolean } }

export function asked(called = ''): Asked {
  const name = h('input', { type: 'text', maxlength: 60, autocomplete: 'off', value: called });
  let books = false;
  return { name, said: () => ({ name: name.value, books }), fields: [h('label', null, t('이름'), name),
    h('p', null, toggle(t('만화·스캔한 책을 모은 폴더'), false, async on => { books = on; }), help(t('그림을 책의 쪽으로 봅니다. 모습을 살펴보거나 정리를 제안하지 않습니다. 한 폴더만 책이면 나중에 그 폴더에서 정합니다. zip·cbz 로 묶은 책은 정하지 않아도 풀지 않고 책으로 봅니다.')))] };
}

export const make = (place: string, path: string, said: { name: string; books: boolean }): Promise<unknown> => act(null, async () => {
  const lib = await photos.post('', { place, path, ...said });
  flash('ok', t('사진을 읽기 시작했습니다. 읽는 대로 보입니다.'));
  go(pageOf(lib.id));
});

/** A folder that was picked already. */
export async function makeOf(place: string, path: string): Promise<void> {
  const a = asked(path.split('/').pop());
  if (await dialog(t('사진 폴더로 만들기'), h('div', { class: 'fields' }, a.fields), { ok: t('만들기') })) await make(place, path, a.said());
}
