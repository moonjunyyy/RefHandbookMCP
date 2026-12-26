/**
 * What this browser kept before the site's store client did (web/frame/store.ts): the names of the versions before
 * accounts, which say of nobody whose they are, and an account's own copies under the names this app gave them.
 * The first are brought in only when the person says they are theirs; the second are read when the account has nothing.
 */
import type { Store } from '/auth/static/site.js';

export type StoreKey = 'saved-sets' | 'draft' | 'custom-words' | 'settings';

const NAMES: Record<StoreKey, string> = {
  'saved-sets': 'geultarae_saved_sets',
  draft: 'geultarae_draft',
  'custom-words': 'geultarae_custom_word_pool_v2',
  settings: 'geultarae_settings',
};
const mark = (uid: string): string => `geultarae_legacy_imported:uid:${encodeURIComponent(uid)}`;

function read(name: string): unknown {
  try {
    const raw = localStorage.getItem(name);
    return raw === null ? null : JSON.parse(raw);
  } catch {
    return null;
  }
}

/** A value of the person's: the account's, or the copy this browser kept for them under the old name. */
export async function load<T>(store: Store, key: StoreKey): Promise<T | null> {
  return (await store.get<T>(key)) ?? (store.uid ? (read(`${NAMES[key]}:uid:${encodeURIComponent(store.uid)}`) as T | null) : null);
}

/** The keys this browser holds with nobody's name on them. */
export function legacyKeys(store: Store): StoreKey[] {
  if (!store.uid) return [];
  try {
    if (localStorage.getItem(mark(store.uid)) === '1') return [];
    return (Object.keys(NAMES) as StoreKey[]).filter(key => localStorage.getItem(NAMES[key]) !== null);
  } catch {
    return [];
  }
}

/** Bring them into the account, each only where the account has nothing yet. */
export async function importLegacy(store: Store): Promise<{ imported: number; failed: number }> {
  let imported = 0, failed = 0;
  for (const key of legacyKeys(store)) {
    if ((await store.get(key)) !== null) continue;
    const value = read(NAMES[key]);
    if (value === null) continue;
    if (await store.put(key, value)) imported++;
    else failed++;
  }
  if (!failed && store.uid) {
    try { localStorage.setItem(mark(store.uid), '1'); } catch { /* the account has them all the same */ }
  }
  return { imported, failed };
}
