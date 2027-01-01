// Files sent from the person's computer to a place of the site, in pieces (portal/uploads.py; docs/files.md §2): one
// protocol for every place, so the file view (lib/explorer.ts) uploads the same way into /work, a vault or a storage
// root. A piece is as long as the place says (its answer's `chunk`), under the site's body limit; a piece that did not
// arrive is sent again from where the place says the file stands. A name that is taken is never overwritten: the
// person chooses to put the file beside it under a free name, or to leave it.

import { ApiError, dialog, frame, h, replace } from '/auth/static/site.js';
import { t } from './i18n';

/** A file to send, and its path under the folder it is sent into (a folder's files keep their place in it). */
export interface Item { file: File; path: string }
export interface Sent { path: string; size: number }

const RETRIES = 3;

async function send(method: string, url: string, body?: unknown, raw?: Blob): Promise<any> {
  const headers: Record<string, string> = { Accept: 'application/json', 'X-Requested-With': 'fetch' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (raw) headers['Content-Type'] = 'application/octet-stream';
  let r: Response;
  try {
    r = await fetch(url, { method, headers, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)), credentials: 'same-origin' });
  } catch {
    throw new ApiError(0, 'network', t('서버에 닿지 않습니다. 잠시 뒤 다시 시도하세요.'));
  }
  const text = await r.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { /* not JSON: the status speaks */ }
  if (r.ok) return data;
  if (r.status === 401) location.assign(`${frame.signin}/login?next=${encodeURIComponent(location.pathname + location.search)}`);
  const e = data?.error ?? data?.detail;
  const why = typeof e === 'string' ? e : e?.message;
  throw new ApiError(r.status, e?.code ?? 'http', why || t('요청이 실패했습니다 ({status})', { status: r.status }));
}

/** The files a drop carries, a dropped folder with what it holds. The entries are taken while the drop is under way. */
export function dropped(dt: DataTransfer): Promise<Item[]> {
  const entries = [...dt.items].map(i => (i.kind === 'file' ? i.webkitGetAsEntry?.() : null));
  if (!entries.some(Boolean)) return Promise.resolve([...dt.files].map(file => ({ file, path: file.name })));
  const out: Item[] = [];
  const walk = async (e: FileSystemEntry, at: string): Promise<void> => {
    const path = at ? `${at}/${e.name}` : e.name;
    if (e.isFile) {
      out.push({ file: await new Promise<File>((ok, no) => (e as FileSystemFileEntry).file(ok, no)), path });
      return;
    }
    const reader = (e as FileSystemDirectoryEntry).createReader();
    for (;;) {  // a folder is read in batches until one comes back empty
      const batch = await new Promise<FileSystemEntry[]>((ok, no) => reader.readEntries(ok, no));
      if (!batch.length) break;
      for (const c of batch) await walk(c, path);
    }
  };
  return (async () => { for (const e of entries) if (e) await walk(e, ''); return out; })();
}

/** The person picks files (or a folder, with what it holds) from their computer; none when they close the picker. */
export function pick(folder = false): Promise<Item[]> {
  return new Promise(resolve => {
    const input = h('input', { type: 'file', multiple: true, hidden: true, class: 'upload-pick' }) as HTMLInputElement;
    if (folder) input.webkitdirectory = true;
    input.addEventListener('change', () => {
      resolve([...(input.files ?? [])].map(file => ({ file, path: (folder && file.webkitRelativePath) || file.name })));
      input.remove();
    });
    input.addEventListener('cancel', () => { resolve([]); input.remove(); });
    document.body.append(input);
    input.click();
  });
}

/** What is being sent, as it goes: a row per file with its progress, and a stop. */
function board(): { row(name: string): { at(done: number, size: number): void; end(note: string): void; stopped(): boolean }; close(): void } {
  const list = h('ul', { class: 'plain' });
  const panel = h('div', { class: 'uploads', role: 'status', 'aria-live': 'polite' }, h('strong', null, t('올리는 중')), list);
  document.body.append(panel);
  return {
    row(name) {
      let stop = false;
      const bar = h('progress', { max: 1, value: 0 }) as HTMLProgressElement;
      const note = h('span', { class: 'muted small' });
      const cancel = h('button', { type: 'button', class: 'secondary small', 'aria-label': t('{name} 올리기 멈추기', { name }) }, '×');
      cancel.addEventListener('click', () => { stop = true; cancel.disabled = true; });
      list.append(h('li', null, h('span', { class: 'name' }, name), bar, note, cancel));
      return {
        at(done, size) { bar.value = size ? done / size : 1; },
        end(text) { bar.value = 1; replace(note, text); cancel.remove(); },
        stopped: () => stop,
      };
    },
    close() { window.setTimeout(() => panel.remove(), 2500); },
  };
}

/** Sends `items` into the place whose uploads are at `base`, under the folder `dir`. The paths they stand at now. */
export async function upload(base: string, dir: string, items: Item[]): Promise<Sent[]> {
  const sent: Sent[] = [];
  if (!items.length) return sent;
  const shown = board();
  let always: boolean | null = null;  // the answer to a taken name, kept for the rest when the person says so
  try {
    for (const { file, path: rel } of items) {
      const path = dir ? `${dir}/${rel}` : rel;
      const row = shown.row(rel);
      let up: any;
      try {
        try {
          up = await send('POST', base, { path, size: file.size });
        } catch (e) {
          if (!(e instanceof ApiError && e.status === 409)) throw e;
          let beside: boolean | null = always;
          if (beside === null) {
            const rest = h('input', { type: 'checkbox' }) as HTMLInputElement;
            beside = await dialog(t('이미 있는 이름'), h('div', null,
              h('p', null, t('{path} 이(가) 이미 있습니다. 덮어쓰지 않습니다.', { path })),
              items.length > 1 ? h('label', { class: 'check' }, rest, t('남은 것에도 같게')) : null),
              { ok: t('옆에 다른 이름으로 올리기'), cancel: t('건너뛰기') });
            if (rest.checked) always = beside;
          }
          if (!beside) { row.end(t('건너뜀')); continue; }
          up = await send('POST', base, { path, size: file.size, rename: true });
        }
        let tries = 0;
        while (!up.done) {
          if (row.stopped()) {
            await send('DELETE', `${base}/${up.id}`).catch(() => undefined);
            break;
          }
          const at: number = up.offset;
          row.at(at, file.size);
          try {
            const r = await send('PUT', `${base}/${up.id}?offset=${at}`, undefined, file.slice(at, at + up.chunk));
            up = r.done ? r : { ...up, offset: r.offset };
            tries = 0;
          } catch (e) {
            // a piece that did not arrive, or arrived twice: go on from where the place says the file stands
            if (!(e instanceof ApiError && (e.status === 0 || e.status === 409 || e.status >= 500)) || ++tries > RETRIES) throw e;
            up = { ...up, offset: (await send('GET', `${base}/${up.id}`)).offset };
          }
        }
        if (up.done) {
          sent.push({ path: up.path, size: up.size });
          row.end(up.path === path ? t('올렸습니다') : t('{path} 로 올렸습니다', { path: up.path.slice(up.path.lastIndexOf('/') + 1) }));
        } else row.end(t('멈췄습니다'));
      } catch (e) {
        row.end(e instanceof Error ? e.message : String(e));
      }
    }
  } finally {
    shown.close();
  }
  return sent;
}
