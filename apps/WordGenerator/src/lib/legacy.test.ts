import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Store } from '/auth/static/site.js';
import { importLegacy, legacyKeys, load } from './legacy';

/** The person's store (`server`), and a browser with localStorage. */
function site(uid: string | null, server = new Map<string, unknown>()) {
  const local = new Map<string, string>();
  vi.stubGlobal('localStorage', { getItem: (k: string) => local.get(k) ?? null, setItem: (k: string, v: string) => void local.set(k, v) });
  const store = { uid, get: async (k: string) => server.get(k) ?? null, put: async (k: string, v: unknown) => { server.set(k, v); return true; },
                  putSoon: () => undefined, flush: () => undefined } as unknown as Store;
  return { local, server, store };
}

beforeEach(() => vi.unstubAllGlobals());

describe('what this browser kept before', () => {
  it('is brought to the account only when asked, and once', async () => {
    const { local, server, store } = site('alice');
    local.set('geultarae_draft', JSON.stringify({ title: '예전 초안' }));
    expect(await load(store, 'draft')).toBeNull();  // nobody's name is on it
    expect(legacyKeys(store)).toEqual(['draft']);
    expect(await importLegacy(store)).toEqual({ imported: 1, failed: 0 });
    expect(server.get('draft')).toEqual({ title: '예전 초안' });
    expect(legacyKeys(store)).toEqual([]);
  });

  it('never replaces what the account has', async () => {
    const { local, server, store } = site('alice', new Map([['draft', { title: '계정의 초안' }]]));
    local.set('geultarae_draft', JSON.stringify({ title: '예전 초안' }));
    expect(await importLegacy(store)).toEqual({ imported: 0, failed: 0 });
    expect(server.get('draft')).toEqual({ title: '계정의 초안' });
  });

  it("reads the person's own old copy when the account has nothing, and nobody else's", async () => {
    const { local, store } = site('alice');
    local.set('geultarae_draft:uid:bob', JSON.stringify({ title: '밥의 초안' }));
    expect(await load(store, 'draft')).toBeNull();
    local.set('geultarae_draft:uid:alice', JSON.stringify({ title: '앨리스의 초안' }));
    expect(await load(store, 'draft')).toEqual({ title: '앨리스의 초안' });
  });
});
