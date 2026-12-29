// An app's store: what the person keeps with it, under their account (portal/apps.py, `storage = true`), read and written
// by one client — the browser's copy kept per account, so that a save that failed is not lost and nobody sees another's;
// saves of a key in the order they were made; a pause of quiet for what changes with every keystroke.

import { frame } from './frame';

export interface Store {
  /** Whose store it is: the account's, or (null) only this browser's — nobody is signed in. */
  uid: string | null;
  /** The keys the account holds, or null when nobody is signed in or the site does not answer. Asking for a key the
   * account lacks is a 404, so a page that may come before its keys do (a first visit) reads this first. */
  keys(): Promise<Set<string> | null>;
  /** The value, or null when there is none. When the site does not answer, the copy this browser has of it. With
   * `held` (what keys() said), a key the account lacks is not asked for: this browser's copy, or null. */
  get<T>(key: string, held?: Set<string> | null): Promise<T | null>;
  /** Keep a value. False: the account did not take it, and it stays in this browser. */
  put(key: string, value: unknown): Promise<boolean>;
  /** Forget a value, here and in the account. False: the account still has it. */
  drop(key: string): Promise<boolean>;
  /** Keep a value once `ms` pass without another for the same key. */
  putSoon(key: string, value: unknown, ms: number, done?: (ok: boolean) => void): void;
  /** Send what waits for its pause of quiet now (a page being left). */
  flush(): void;
}

export function store(app: string): Store {
  const uid = frame.uid;
  const at = (key: string) => `/apps/${app}/api/store/${encodeURIComponent(key)}`;
  const name = (key: string) => `store:${app}:${uid ?? ''}:${key}`;
  const last = new Map<string, Promise<boolean>>();
  const waiting = new Map<string, { timer: number; send: () => void }>();

  function kept<T>(key: string): T | null {
    try { const raw = localStorage.getItem(name(key)); return raw === null ? null : JSON.parse(raw) as T; } catch { return null; }
  }
  function keep(key: string, value: unknown): void {
    try { localStorage.setItem(name(key), JSON.stringify(value)); } catch { /* full, or refused: the account has it */ }
  }
  /** Ask the account for a change of `key`, after those asked for before. */
  const change = (key: string, how: RequestInit): Promise<boolean> => {
    if (!uid) return Promise.resolve(true);
    const sent = (last.get(key) ?? Promise.resolve(true)).then(async () => {
      try { return (await fetch(at(key), { credentials: 'same-origin', ...how })).ok; } catch { return false; }
    });
    last.set(key, sent);
    void sent.finally(() => { if (last.get(key) === sent) last.delete(key); });
    return sent;
  };
  const put = (key: string, value: unknown): Promise<boolean> => {
    keep(key, value);
    return change(key, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) });
  };
  return {
    uid, put,
    async keys(): Promise<Set<string> | null> {
      if (!uid) return null;
      try {
        const r = await fetch(`/apps/${app}/api/store`, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
        if (r.ok) return new Set(((await r.json()) as { keys: { key: string }[] }).keys.map(k => k.key));
      } catch { /* no answer */ }
      return null;
    },
    async get<T>(key: string, held?: Set<string> | null): Promise<T | null> {
      if (!uid || (held && !held.has(key))) return kept<T>(key);
      try {
        const r = await fetch(at(key), { credentials: 'same-origin' });
        if (r.ok) { const value = await r.json() as T; keep(key, value); return value; }
      } catch { /* no answer: the copy here */ }
      return kept<T>(key);
    },
    async drop(key: string): Promise<boolean> {
      window.clearTimeout(waiting.get(key)?.timer);
      waiting.delete(key);
      const gone = await change(key, { method: 'DELETE' });
      if (gone) try { localStorage.removeItem(name(key)); } catch { /* storage may be off */ }
      return gone;
    },
    putSoon(key, value, ms, done) {
      keep(key, value);
      window.clearTimeout(waiting.get(key)?.timer);
      const send = () => { waiting.delete(key); void put(key, value).then(ok => done?.(ok)); };
      waiting.set(key, { timer: window.setTimeout(send, ms), send });
    },
    flush() { for (const w of [...waiting.values()]) { window.clearTimeout(w.timer); w.send(); } },
  };
}
