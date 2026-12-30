// What the mail's pages share: the service, its shapes, and a few words made of them (portal/mail.py says what each is).

import { api, dayKey, locale, num } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import type { Tables, Where } from '/apps/site/shared/1/conditions.js';

export const mail = api('/mail/api/v1');

export interface Person { name: string; address: string }
export interface Service { id: string; name: string; host: string; port: number; domains: string[]; password: string; about: string }
export interface Box { id: string; address: string; service: string; host: string; port: number; login: string; folders: { id: string; name: string }[]; since: string; paused: boolean;
                       state: string; why: string; said: string; stopped: boolean; ok: number; n: number; through: number; reading: boolean }
export interface Boxes { boxes: Box[]; rules: number; most: number; every: number; ago: number; services: Service[] }
export interface Rule { id: string; name: string; if: Where; n?: number }
export interface Rules { rules: Rule[]; tables: Tables; most: number }
export interface Short { id: string; box: string; subject: string; from: Person; at: number; seen: boolean; star: boolean; opened: boolean; rules: string[]; files: number; begins: string; next: string }
export interface Listed { messages: Short[]; more: boolean; rules: { id: string; name: string; n: number }[]; boxes: { id: string; address: string }[]; all: number; unread: number }
export interface FileOf { n: number; name: string; type: string; size: number; cid: string }
export interface Message { id: string; box: string; address: string; subject: string; from: Person; to: Person[]; at: number; seen: boolean; star: boolean; opened: boolean; rules: { id: string; name: string }[];
                           text: string; page: string; cut: boolean; files: FileOf[]; there: string }

export const who = (p: Person): string => p.name || p.address;
/** A count that may be none. */
export const n = (x: number): string => (x ? num(x) : '0');
/** When, as short as it tells it: today the hour, this year the day, else the year too. */
export function brief(at: number, now = new Date()): string {
  const d = new Date(at * 1000);
  if (dayKey(d) === dayKey(now)) return d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
  return d.toLocaleDateString(locale(), d.getFullYear() === now.getFullYear() ? { month: 'short', day: 'numeric' } : { year: 'numeric', month: 'numeric', day: 'numeric' });
}
export const bytes = (x: number): string => (x < 1024 ? `${x} B` : x < 1 << 20 ? `${Math.round(x / 1024)} KB` : `${(x / (1 << 20)).toFixed(1)} MB`);

const SOON = 3000, LATER = 60_000;  // ms before the service is asked again: while a mailbox is gone through, and while there is nothing but what may come
/** Asks again and again while `el` stands on the page. `drawn` draws the answer, and says whether more is to come soon. */
export function follow(el: HTMLElement, ask: () => Promise<Json>, drawn: (d: Json) => boolean, soon = true): void {
  setTimeout(async () => {
    if (!el.isConnected) return;
    const d = document.hidden ? null : await ask().catch(() => null);
    if (el.isConnected) follow(el, ask, drawn, d === null ? soon : drawn(d));
  }, soon ? SOON : LATER);
}
