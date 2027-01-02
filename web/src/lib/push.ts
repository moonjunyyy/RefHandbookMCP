// This browser, as one the site tells things in (docs/notices.md): turned on by a press, kept as it is now while the site is
// used, and the notifications of what is settled put away. What is sent and to whom is portal/notices.py's; what is drawn of it
// while no page is open, static/push.js's.

import { api, ApiError, frame, lang } from '/auth/static/site.js';

export const push = api('/apps/site/api/v1/push');
const HERE = 'push-device';  // which device this is, in this browser (static/leave.js forgets it)
const DAY = 86400e3;
const scope = (): string => `${frame.signin}/static/`;

interface Here { id: string; said?: string; at?: number }
const here = {
  get: (): Here | null => { try { return JSON.parse(localStorage.getItem(HERE) ?? 'null') as Here | null; } catch { return null; } },
  put: (v: Here | null): void => { try { if (v) localStorage.setItem(HERE, JSON.stringify(v)); else localStorage.removeItem(HERE); } catch { /* storage may be off */ } },
};

/** What this browser can do: `phone`: only as an app on the home screen, as an iPhone has it; `blocked`: its person said no. */
export type Can = 'yes' | 'no' | 'phone' | 'blocked';
export function can(): Can {
  const apple = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) return apple ? 'phone' : 'no';
  return Notification.permission === 'denied' ? 'blocked' : 'yes';
}

const worker = async (): Promise<ServiceWorkerRegistration | undefined> => navigator.serviceWorker?.getRegistration(scope());

/** The worker once it runs: no browser is subscribed through one that does not yet. */
async function running(): Promise<ServiceWorkerRegistration> {
  const reg = await navigator.serviceWorker.register(`${scope()}push.js`, { scope: scope() });
  const next = reg.installing ?? reg.waiting;
  if (!reg.active && next) {
    await new Promise<void>((ok, no) => next.addEventListener('statechange', () => {
      if (next.state === 'activated') ok(); else if (next.state === 'redundant') no(new Error('the worker was not taken'));
    }));
  }
  return reg;
}

const bytes = (key: string): Uint8Array<ArrayBuffer> => Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));

async function subscribe(reg: ServiceWorkerRegistration, key: string): Promise<PushSubscription> {
  const want = { userVisibleOnly: true, applicationServerKey: bytes(key) };
  try {
    return await reg.pushManager.subscribe(want);
  } catch (e) {  // it is registered for a key this site had before
    const had = await reg.pushManager.getSubscription();
    if (!had) throw e;
    await had.unsubscribe();
    return reg.pushManager.subscribe(want);
  }
}

const gives = (sub: PushSubscription): { endpoint?: string; keys?: Record<string, string> } => { const { endpoint, keys } = sub.toJSON(); return { endpoint, keys }; };
const said = (sub: PushSubscription): string => JSON.stringify([frame.uid, sub.endpoint, lang()]);

/** Registers this browser; false when its person says no to the browser's own question, which comes of the press and nothing before it. */
export async function turnOn(key: string): Promise<boolean> {
  if (await Notification.requestPermission() !== 'granted') return false;
  const sub = await subscribe(await running(), key);
  const { id } = await push.post('/devices', gives(sub)) as { id: string };
  here.put({ id, said: said(sub), at: Date.now() });
  return true;
}

/** This browser is told nothing any more. What the site knows of it goes by whoever calls. */
export async function turnOff(): Promise<void> {
  here.put(null);
  await (await (await worker())?.pushManager.getSubscription())?.unsubscribe();
}

/** Which of the devices this browser is, if it is one. */
export async function thisOne(): Promise<string | null> {
  const h = here.get();
  return h && await (await worker())?.pushManager.getSubscription() ? h.id : null;
}

/** Puts away the notifications of what does not stand any more: answered, read or done, here or anywhere. */
async function tidy(reg: ServiceWorkerRegistration): Promise<void> {
  const up = (await reg.getNotifications()).filter(n => n.data?.tag);
  if (!up.length) return;
  const stands = await push.get('/standing') as Record<string, string[]>;
  for (const n of up) if (!(n.data.ids as string[]).some(id => stands[n.data.tag]?.includes(id))) n.close();
}

/** Whether a subscription is for this key of the site's. One made for another brings nothing. */
function isFor(sub: PushSubscription, key: string): boolean {
  const had = sub.options?.applicationServerKey, want = bytes(key);
  return !had || (had.byteLength === want.length && new Uint8Array(had).every((x, i) => x === want[i]));
}

/** Once a page is open: what is settled is put away; and when it changed, and once a day, the site is told of this browser as it is
 * now (its address, its language), registered for the key the site has now. One that was taken off on another device is off here too. */
export async function keep(): Promise<void> {
  const reg = await worker();
  if (!reg || !frame.uid) return;
  await tidy(reg);
  const h = here.get();
  if (!h || Notification.permission !== 'granted') return;
  let sub = await reg.pushManager.getSubscription();
  if (sub && h.said === said(sub) && Date.now() - (h.at ?? 0) < DAY) return;
  const { key } = await push.get('') as { key?: string };
  if (!key) return;  // the site tells nobody anything now
  if (sub && !isFor(sub, key)) { await sub.unsubscribe(); sub = null; }
  sub ??= await subscribe(reg, key);
  try {
    await push.put(`/devices/${encodeURIComponent(h.id)}`, gives(sub));
    here.put({ id: h.id, said: said(sub), at: Date.now() });
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) await turnOff();
    else throw e;
  }
}
