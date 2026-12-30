// The note of a day, lent to the page of today (parts.ts, docs/today.md): the file Obsidian's own daily notes would open — the
// vault says where it keeps them (portal/daily.py) — as it reads, and a line to write at its end. The first line written makes
// the note, begun as the vault's template begins one. The rest of the writing is done where notes are written.

import { act, api, button, h, link, menuButton, ref, replace } from '/auth/static/site.js';
import type { DayContext, Json } from '/auth/static/site.js';
import { t } from './i18n';

const vaults = api('/vault/api/v1');
const at = (vid: string, path: string): string => `${encodeURIComponent(vid)}/${path.split('/').map(encodeURIComponent).join('/')}`;
const pad = (n: number): string => String(n).padStart(2, '0');

export async function note(host: HTMLElement, d: DayContext): Promise<() => Promise<unknown>> {
  let vault = (await d.get<string>('vault')) ?? '';
  const head = h('div', { class: 'day-head' }), body = h('div', { class: 'note-body' });
  const line = h('textarea', { name: 'line', rows: 1, placeholder: t('이 날의 노트에 적고 Enter'), 'aria-label': t('이 날의 노트에 적을 것') });
  let now: Json = {};
  const draw = async (): Promise<void> => {
    const clock = new Date();
    now = await vaults.get(`/day?at=${d.day}T${pad(clock.getHours())}:${pad(clock.getMinutes())}${vault ? `&vault=${encodeURIComponent(vault)}` : ''}`);
    if (!now.vault) { replace(host, h('div', { class: 'day-head' }, h('h2', null, t('이 날의 노트'))), h('p', { class: 'small' }, link('/vault', t('볼트 추가')))); return; }
    const name = String(now.path).split('/').pop()!.replace(/\.md$/, ''), all = now.vaults as { id: string; name: string }[];
    replace(head, h('h2', null, now.there ? ref('note', `${now.vault}/${now.path}`, name) : name), h('span', { class: 'small muted' }, now.there ? now.path : t('아직 없습니다. 적으면 {path} 가 생깁니다.', { path: now.path })),
      all.length > 1 && menuButton(() => [{ title: t('어느 볼트에'), items: all.map(v => ({ label: v.name, disabled: v.id === now.vault, run: () => { vault = v.id; d.put('vault', v.id); return draw(); } })) }], t('어느 볼트에')));
    const text = String(now.text).trimStart(), own = `# ${name}\n`, shown = text.startsWith(own) ? text.slice(own.length) : text;  // its name stands over it already
    if (now.there && shown.trim()) {
      const { renderer } = await import('/apps/site/shared/1/markdown.js');
      body.innerHTML = renderer({ lines: true, note: x => `/vault/${at(now.vault, x.endsWith('.md') ? x : `${x}.md`)}`, raw: p => `/vault/api/v1/vaults/${encodeURIComponent(now.vault)}/raw?path=${encodeURIComponent(p)}` })(shown);
    } else replace(body);
    if (line.parentElement?.parentElement !== host) replace(host, head, body, h('form', { class: 'row day-line', onsubmit: (ev: Event) => { ev.preventDefault(); void add(null); } }, line, button(t('적기'), b => add(b), 'secondary')));
  };
  async function add(b: HTMLButtonElement | null): Promise<void> {
    const text = line.value.trim();
    if (!text) { line.focus(); return; }
    const begun = String(now.text);
    const kept = await act(b, async () => {
      if (now.there) await vaults.patch(`/notes/${at(now.vault, now.path)}`, { append: text });
      else await vaults.post('/notes', { vault: now.vault, path: now.path, text: `${begun}${begun && !begun.endsWith('\n') ? '\n' : ''}${text}\n` });
      return true;
    });
    if (!kept) return;
    line.value = '';
    await draw();
    line.focus();
  }
  line.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); void add(null); } });
  await draw();
  return draw;
}
