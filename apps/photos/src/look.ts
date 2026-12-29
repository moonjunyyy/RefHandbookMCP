// This device's part of the looking (docs/photos.md §4). A photo to search by is looked at here when the person lets this
// device help, and only its 384 numbers leave it; while a library's photos are still to be looked at, the pages take a few at
// a time, look, and send what they saw. Whether this device helps is the device's own (kept here, not with the account): a
// phone on its battery and the computer at home are the same person's.

import { ApiError, h, message, num, replace, toggle } from '/auth/static/site.js';
import { API, photos, unpack } from './lib';
import type { Library } from './lib';
import type { Model } from './look-worker';
import { t } from './i18n';

const SHORT = 256, LONG = 8, KEY = 'photos.helps';
const at = new URL('/apps/photos/model/', location.origin);

export const helps = (): boolean => { try { return localStorage.getItem(KEY) === '1'; } catch { return false; } };
export const setHelps = (on: boolean): void => { try { localStorage.setItem(KEY, on ? '1' : '0'); } catch { /* this visit alone */ } };

/** A picture as the site keeps them small (photowork.py read): upright, its short side 256, no longer than eight times that, a jpeg. */
export async function small(file: Blob): Promise<ArrayBuffer> {
  const whole = await createImageBitmap(file, { imageOrientation: 'from-image' });
  const wide = Math.min(whole.width, LONG * whole.height), tall = Math.min(whole.height, LONG * whole.width), k = SHORT / Math.min(wide, tall);
  const w = Math.max(SHORT, Math.round(wide * k)), high = Math.max(SHORT, Math.round(tall * k));
  const canvas = new OffscreenCanvas(w, high), g = canvas.getContext('2d')!;
  g.imageSmoothingQuality = 'high';
  g.fillStyle = '#fff';  // colour: ok — under a picture that is see-through, as the server lays it (photoindex.py)
  g.fillRect(0, 0, w, high);
  g.drawImage(whole, Math.floor((whole.width - wide) / 2), 0, wide, tall, 0, 0, w, high);
  whole.close();
  return (await canvas.convertToBlob({ type: 'image/jpeg', quality: .85 })).arrayBuffer();
}

export const base64 = (bytes: ArrayBuffer | Int8Array): string => {
  const b = bytes instanceof ArrayBuffer ? new Uint8Array(bytes) : new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let s = '';
  for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192));
  return btoa(s);
};

// ── the threads that look ──

interface Eyes { model: Model; many: number; see(picture: ArrayBuffer): Promise<Int8Array>; shut(): void }
let open: Promise<Eyes> | null = null;

/** Half of what this device has, three at most, and one on a phone: whoever sits at it goes on with something else. */
const threads = (): number => (matchMedia('(pointer: coarse)').matches ? 1 : Math.max(1, Math.min(3, Math.floor((navigator.hardwareConcurrency || 2) / 2))));

async function start(many: number): Promise<Eyes> {
  const r = await fetch(new URL('model.json', at));
  if (!r.ok) throw new Error(t('이 사이트에는 아직 모습을 살피는 모델이 없습니다.'));
  const model = await r.json() as Model, address = new URL(model.file, at).href;
  let n = 0;
  const asked = new Map<number, { yes: (v: Int8Array) => void; no: (e: Error) => void; of: Worker }>();
  const all = await Promise.all(Array.from({ length: many }, async () => {
    const w = new Worker(new URL('./look-worker.ts', import.meta.url), { type: 'module' });
    w.addEventListener('message', ev => { const a = asked.get(ev.data.n); asked.delete(ev.data.n); if (ev.data.wrong) a?.no(new Error(ev.data.wrong)); else a?.yes(ev.data.look); });
    w.addEventListener('error', ev => { for (const [k, a] of asked) if (a.of === w) { asked.delete(k); a.no(new Error(ev.message || 'worker')); } });
    await new Promise<Int8Array>((yes, no) => { asked.set(++n, { yes, no, of: w }); w.postMessage({ n, open: { model, address } }); });
    return w;
  }));
  const free = [...all], line: (() => void)[] = [];
  return {
    model, many,
    async see(picture) {
      if (!free.length) await new Promise<void>(go => line.push(go));
      const w = free.pop()!;
      try { return await new Promise<Int8Array>((yes, no) => { asked.set(++n, { yes, no, of: w }); w.postMessage({ n, picture }, [picture]); }); }
      finally { free.push(w); line.shift()?.(); }
    },
    shut() { for (const w of all) w.terminate(); },
  };
}
function eyes(): Promise<Eyes> {
  open ??= start(threads()).catch(e => { open = null; throw e; });
  return open;
}

/** What to search by a picture with: its vector, seen here, or the small picture for the site to look at. */
export async function asking(file: Blob): Promise<{ look: string } | { picture: string }> {
  const s = await small(file);
  if (helps()) try { return { look: base64(await (await eyes()).see(s.slice(0))) }; } catch (e) { console.warn('photos: looked at by the site instead', e); }
  return { picture: base64(s) };
}

// ── helping with a library ──

/** The line that says how far the looking is, with the switch for this device; it goes on while it stands in the page. */
export function helping(lib: Library, done: () => void): HTMLElement | null {
  if (!lib.looks.ready || lib.looked >= lib.look) return null;
  let looked = lib.looked, mine = 0, since = 0, on = false;
  const bar = h('progress', { max: lib.look || 1, value: looked }), said = h('span', { class: 'small muted' });
  const draw = (): void => {
    bar.value = looked;
    const rate = mine && performance.now() > since + 1000 ? mine * 1000 / (performance.now() - since) : 0;
    replace(said, t('모습 살펴보기 {n} / {all}', { n: num(looked) === '-' ? 0 : num(looked), all: num(lib.look) }),
      mine > 0 && ` · ${t('이 기기가 {n}장', { n: num(mine) })}`, rate > 0 && ` (${t('1초에 {n}장', { n: rate.toLocaleString(undefined, { maximumFractionDigits: 1 }) })})`,
      !lib.looks.here && !on && ` · ${t('이 사이트는 스스로 살펴보지 않습니다. 기기가 거들어야 나아갑니다.')}`);
  };
  const wrong = h('p', { class: 'small', hidden: true });
  const line = h('div', { class: 'helping' }, bar, said, toggle(t('이 기기도 거들기'), helps(), async want => { setHelps(want); if (want) void go(); else on = false; draw(); }), wrong);

  async function go(): Promise<void> {
    if (on) return;
    on = true;
    since = performance.now();
    wrong.hidden = true;
    try {
      const e = await eyes();
      since = performance.now();
      const one = async (): Promise<boolean> => {  // false: nothing was left to take
        const r = await fetch(`${API}/${lib.id}/work?n=${4 * e.many}`, { credentials: 'same-origin' });
        if (!r.ok) throw new Error(t('일감을 받지 못했습니다 ({status}).', { status: r.status }));
        const { head, files } = unpack(await r.arrayBuffer());
        looked = head.looked;
        const mineNow = head.items.filter((x: { id: number }) => x.id !== head.known).length;
        if (!mineNow) return false;
        const looks = await Promise.all(files.map(async (f, i) => ({ id: head.items[i].id, look: base64(await e.see(f.slice().buffer)) })));
        const { kept } = await photos.post(`/${lib.id}/work`, { model: e.model.sha256, known: head.known, looks });
        mine += kept; looked += kept;
        draw();
        return true;
      };
      while (on && line.isConnected && await one()) await new Promise(r => { window.setTimeout(r, document.hidden ? 250 : 0); });
      if (on && line.isConnected && looked >= lib.look) done();
      else if (on && line.isConnected) window.setTimeout(() => { on = false; if (helps() && line.isConnected) void go(); }, 15000);  // the rest is lent to others now
      return;
    } catch (e) {
      on = false;
      replace(wrong, e instanceof ApiError || e instanceof Error ? message(e) : String(e));
      wrong.hidden = false;
      if (e instanceof ApiError && e.status === 409) { setHelps(false); line.querySelector('input')!.checked = false; }  // this device sees otherwise than the site
    }
  }
  line.addEventListener('now', ev => { const n = (ev as CustomEvent<{ look: number; looked: number }>).detail; lib = { ...lib, look: n.look }; bar.max = n.look || 1; if (!on) looked = n.looked; draw(); });
  draw();
  if (helps()) window.setTimeout(() => void go(), 400);  // once it stands in the page
  return line;
}
