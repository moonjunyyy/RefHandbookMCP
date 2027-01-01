// What is done to a photo folder as a whole, from wherever it stands: its page of settings, or the list of them all. And the press that
// brings the disk to what was decided in the sorting (portal/photos.py apply).

import { act, dialog, flash, h, num } from '/auth/static/site.js';
import { t } from './i18n';
import { photos } from './lib';

/** What is said of photos that got other names, for theirs were taken. */
export const saidOf = (named: { name: string; new: string }[]): string => (!named.length ? '' : ` ${named.length === 1 ? t('이름이 겹쳐 새 이름을 붙였습니다: {name}', { name: named[0].new }) : t('이름이 겹친 {n}장에는 새 이름을 붙였습니다 ({name} 등).', { n: named.length, name: named[0].new })}`);

/** The files go where it was decided that the photos belong, a thousand at a time; all of it is taken back at once. */
export async function bring(id: string, after: () => unknown, tell: (n: number) => void = () => { /* nobody is told */ }): Promise<void> {
  let batch = '', moved = 0;
  const left: { path: string; why: string }[] = [], named: { name: string; new: string }[] = [];
  for (let more = 1; more > 0;) {
    const r = await photos.post(`/${id}/apply`, { batch, but: left.map(x => x.path) });
    batch = r.batch; moved += r.moved; more = r.more; left.push(...r.left); named.push(...r.named);
    if (more) tell(moved);
  }
  if (left.length) void dialog(t('{n}장은 그대로 두었습니다', { n: left.length }), h('ul', { class: 'plain small' }, left.slice(0, 20).map(x => h('li', null, h('code', null, x.path.split('/').pop()), ' ', x.why))), { justClose: true });
  if (moved) flash('ok', t('사진 {n}장을 옮겼습니다.', { n: num(moved) }) + saidOf(named), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${id}/undo`, { batch, decided: true }); await after(); }) });
  await after();
}

export async function rename(lib: { id: string; name: string }, after: () => unknown): Promise<void> {
  const name = h('input', { type: 'text', value: lib.name, maxlength: 60 });
  if (await dialog(t('이름 바꾸기'), h('label', null, t('이름'), name), { ok: t('저장') }) && name.value.trim()) await act(null, async () => { await photos.patch(`/${lib.id}`, { name: name.value }); await after(); });
}
export async function forget(lib: { id: string; name: string }, after: () => unknown): Promise<void> {
  if (await dialog(t('{name} 을(를) 사진 폴더에서 빼기', { name: lib.name }), h('p', null, t('사진과 폴더는 그대로 있습니다. 이 화면과 정책, 살펴본 결과만 지웁니다.')), { ok: t('빼기'), danger: true })) await act(null, async () => { await photos.del(`/${lib.id}`); await after(); });
}
