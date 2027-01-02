// What speaks for a folder in the case of one photo (docs/photos.md §3): rule by rule how much each says for it and, where the photo
// is put away already, for the folder it is in; how many of the photos near it are in either; and those of each most like it. It is
// asked of the folders as they are now.

import { dialog, go, h, help, link } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { blockOf } from '/apps/site/shared/1/blocks.js';
import type { Flow } from '/apps/site/shared/1/blocks.js';
import { ruleWords } from './kit';
import type { Tables } from './kit';
import { t } from './i18n';
import { actsOf, cell, folderName, openPhoto, pageOf, percent, photos, menuOf, thumb } from './lib';
import type { Library, Photo } from './lib';

interface Why { photo: Photo; folders: string[]; score: number[]; rules: { block: string; rule: number; said: (number | null)[]; n?: number[]; of?: number }[]; near: Photo[][]; plainly: number; enough: [number, number] }

/** What is asked of another folder before a photo is called out of place, in words. */
export const plainly = (times: number, least: number, most: number): string => t('다른 폴더의 점수가 지금 폴더의 {times}배 이상이고, 그 폴더에 원래 든 사진들이 받는 만큼({least}–{most} 안에서)은 될 때 자리가 맞지 않는 것으로 봅니다.', { times, least: percent(least), most: percent(most) });

export async function because(lib: Library, tables: Tables, flow: Flow, p: Photo, to: string): Promise<void> {
  const d = await photos.get(`/${lib.id}/why?${new URLSearchParams({ photo: String(p.id), to })}`) as Why;
  const names = d.folders.map((f, i) => (i ? t('지금 폴더: {name}', { name: folderName(f) }) : folderName(f)));
  const bar = (x: number | null, i: number): HTMLElement => { const b = h('span', { class: i ? 'trial-shown' : 'trial-first' }); b.style.width = percent(x ?? 0); return h('span', { class: 'trial-bar', 'aria-hidden': 'true' }, b); };
  /** What is said for each folder, one line a folder. */
  const lines = (head: Child, said: (number | null)[], more: (i: number) => Child = () => null): HTMLElement => h('li', { class: 'why-rule' }, h('p', null, head),
    said.map((x, i) => h('p', { class: 'why-line' }, h('span', null, names[i], ' ', h('span', { class: 'small muted' }, more(i))), h('b', null, x === null ? '–' : percent(x)), bar(x, i))));
  const rules = d.rules.map(r => {
    const b = blockOf(flow, r.block), rule = b?.kind === 'weigh' && b.rules[r.rule];
    return rule && lines([ruleWords(tables, rule), ' ', h('span', { class: 'small muted' }, tables.how.find(x => x[0] === rule.how)?.[1])], r.said, i => r.n && r.of! > 0 && t('가까운 {of}장 가운데 {n}장', { of: r.of!, n: r.n[i] }));
  }).filter(Boolean);
  const alike = d.near.map((some, i) => some.length > 0 && h('div', null, h('p', { class: 'small' }, t('{name} 에서 가장 닮은 사진', { name: names[i] })),
    h('ul', { class: 'shots small-shots' }, some.map(x => cell(lib.id, x, { open: () => openPhoto(lib, some, x, actsOf(lib, some)), more: () => menuOf(lib, some, x), marks: h('span', { class: 'shot-sure', title: t('닮은 정도') }, percent(x.near!)) })))));
  const el = h('div', { class: 'why' }, h('p', { class: 'why-photo' }, thumb(lib.id, p.id), h('code', null, p.name)),
    rules.length ? h('ul', { class: 'plain why-rules' }, lines([h('strong', null, t('점수')), ' ', help(t('규칙마다 폴더에 0–100%를 주고, 정책에서 정한 중요한 만큼 섞은 값입니다. 사진이 아직 어디에도 없는 것으로 치고 셉니다.'))], d.score), rules)
      : h('p', null, t('견주어 고른 것이 아니라 정책의 블록이 이 폴더를 바로 정했습니다.')),
    alike, d.folders.length > 1 && h('p', { class: 'small muted' }, plainly(d.plainly, ...d.enough)),
    h('p', { class: 'small' }, link(`${pageOf(lib.id, 'policy')}?photo=${p.id}`, t('정책에서 이 사진 따라가 보기'))));
  el.addEventListener('click', ev => { const a = (ev.target as Element).closest('a[href]'); if (a && !ev.ctrlKey && !ev.metaKey) { ev.preventDefault(); el.closest('dialog')?.close(''); go(a.getAttribute('href')!); } });
  await dialog(t('왜 {name} 인가', { name: folderName(to) }), el, { justClose: true });
}
